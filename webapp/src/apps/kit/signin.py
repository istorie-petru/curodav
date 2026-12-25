"""The sign-in pages every app worker shares, under its own path (/captures/signin ...), and the dependencies that say who is asking.

A browser signs in with a local account (username, password, then a two-step code when it is on), finishes a new account with its
setup code, or sets a new password with its recovery password. The hub's owner signs in with "Sign in with Curodav": the hub's
OAuth consent page, behind the hub's own login, sends a code back here, and the admin account is opened. The phone apps use their
Curodav bearer token, which the hub vouches for (kit/hub.py); a hub token is the admin's. Anyone else signs a phone in with their
username and password (`device_router`) and gets a token of their own account for this app's phone API (kit/devices.py). A signed-in
page asks `POST /<app>/web-token` for a short token of its own for the same API (sessions.web_token).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from pydantic import BaseModel
from fastapi.responses import JSONResponse, RedirectResponse, Response

from ... import api_contract, api_problems
from ...api_contract import takes
from ...api_models import bodies
from ...api_models.common import Written
from ...log import get_logger
from . import accounts, devices, look, pages, sessions, store
from .hub import HubDown
from .pages import language

logger = get_logger(__name__)
OAUTH_AGE = 10 * 60
SCOPES = {"captures": "images"}  # what the hub calls an app's data in its token scopes, where it is not the app's name


class SignInNeeded(Exception):
    """A page asked for by someone not signed in: the app answers with its sign-in page (or 401 for a fetch)."""


def connection(request: Request) -> Iterator[sqlite3.Connection]:
    conn = store.connect(request.app.state.db_path)
    try:
        yield conn
    finally:
        conn.close()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _speak(account: dict[str, Any]) -> dict[str, Any]:
    language.set(account["language"] or "en")
    return account


def account(request: Request, conn: sqlite3.Connection = Depends(connection)) -> dict[str, Any]:
    """The signed-in account of a browser, from the app's own cookie."""
    found = sessions.account_of(conn, request.cookies.get(sessions.cookie(request.app.state.name)))
    if found is None:
        raise SignInNeeded()
    return _speak(accounts.get(conn, found))


def admin(user: dict[str, Any] = Depends(account)) -> dict[str, Any]:
    if not user["admin"]:
        raise HTTPException(403, "Only the admin can do this")
    return user


def bearer_scopes(*wanted: str) -> Callable[..., dict[str, Any]]:
    """A call of this app's API: a phone token of this app, or a page's own token, opens its own account (every scope); any other
    token the hub must accept with one of `wanted`, and the hub's tokens are the admin's."""
    def check(request: Request, conn: sqlite3.Connection = Depends(connection)) -> dict[str, Any]:
        page = sessions.account_of_media(conn, api_contract.media_cookie(request, request.app.state.name))
        if page is not None:
            return _speak(accounts.get(conn, page))
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, detail={"error": "unauthorized", "message": "A bearer token is required."}, headers={"WWW-Authenticate": "Bearer"})
        if sessions.limited("bearer:" + client_ip(request)):
            raise HTTPException(429, detail={"error": "rate_limited", "message": "Too many failed attempts; try later."})
        if token.startswith(sessions.WEB_PREFIX):
            owner, ours = sessions.account_of_web(conn, token)
            if owner is None:
                if not ours:
                    sessions.failed("bearer:" + client_ip(request))
                raise HTTPException(401, detail={"error": "expired_token" if ours else "invalid_token", "message": "This page's token has ended; it asks for a new one."},
                                    headers={"WWW-Authenticate": "Bearer"})
            return _speak(accounts.get(conn, owner))
        if token.startswith(devices.PREFIX):
            owner = devices.account_of(conn, token)
            if owner is None:
                sessions.failed("bearer:" + client_ip(request))
                raise HTTPException(401, detail={"error": "invalid_token", "message": "This phone is signed out; sign in again."}, headers={"WWW-Authenticate": "Bearer"})
            return _speak(accounts.get(conn, owner))
        try:
            info = request.app.state.hub.token(token, client_ip(request))
        except HubDown:
            raise HTTPException(503, detail={"error": "hub_down", "message": "Curodav did not answer; try again in a moment."}) from None
        if info is None:
            sessions.failed("bearer:" + client_ip(request))
            raise HTTPException(401, detail={"error": "invalid_token", "message": "The token is unknown, expired or revoked."}, headers={"WWW-Authenticate": "Bearer"})
        held = set(info.get("scopes") or [])
        if not held & set(wanted):
            raise HTTPException(403, detail={"error": "insufficient_scope", "message": f"This token may not use {wanted[0]}; change its access in Settings, API access."})
        return _speak(accounts.admin(conn))
    return check


def hub_call(request: Request, conn: sqlite3.Connection = Depends(connection)) -> dict[str, Any]:
    """The hub's own call (search, counts, a scan), signed with the secret it gave this worker: it acts for the admin."""
    from .. import SECRET_HEADER

    sent = request.headers.get(SECRET_HEADER, "")
    if not request.app.state.secret or not hmac.compare_digest(sent.encode(), request.app.state.secret.encode()):
        raise HTTPException(403, "Not for you")
    return accounts.admin(conn)


def _safe_next(request: Request, target: str | None) -> str:
    home = f"/{request.app.state.name}"
    target = target or home
    return target if (target == home or target.startswith(home + "/") or target.startswith(home + "#")) and "//" not in target else home


def _cookie(request: Request, response, name: str, value: str, max_age: int, path: str | None = None) -> None:
    response.set_cookie(name, value, max_age=max_age, path=path or f"/{request.app.state.name}", httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")


def _signed_in(request: Request, conn: sqlite3.Connection, account_id: int, target: str):
    response = RedirectResponse(_safe_next(request, target), status_code=303)
    _cookie(request, response, sessions.cookie(request.app.state.name), sessions.start(conn, account_id), sessions.MAX_AGE)
    response.delete_cookie(sessions.pending_cookie(request.app.state.name), path=f"/{request.app.state.name}")
    return response


def router(name: str) -> APIRouter:
    """The sign-in routes of the app at /`name`."""
    r = APIRouter(prefix=f"/{name}", tags=[f"{name}-signin"])
    favicon = f"{name}/favicon.svg" if (pages.STATIC / name / "favicon.svg").is_file() else "favicon-32.png"

    def page(request: Request, mode: str, status: int = 200, **context):
        return request.app.state.pages.TemplateResponse(request, "kit_auth.html", {"mode": mode, "title": request.app.state.title, "base": f"/{name}",
                                                                                   "favicon": favicon,
                                                                                   "next": _safe_next(request, request.query_params.get("next")), **context},
                                                        status_code=status)

    @r.get("/signin")
    def signin_page(request: Request, conn: sqlite3.Connection = Depends(connection)):
        if sessions.account_of(conn, request.cookies.get(sessions.cookie(name))):
            return RedirectResponse(_safe_next(request, request.query_params.get("next")), status_code=303)
        return page(request, "signin")

    @r.post("/signin")
    def signin(request: Request, username: str = Form(""), password: str = Form(""), next: str = Form(""), conn: sqlite3.Connection = Depends(connection)):
        keys = ("ip:" + client_ip(request), "user:" + username.strip().lower())
        if sessions.limited(*keys):
            return page(request, "signin", 429, error="Too many tries. Wait a quarter of an hour and try again.")
        found = accounts.verify(conn, username, password)
        if found is None:
            sessions.failed(*keys)
            logger.info("A sign-in to %s failed from %s", name, client_ip(request))
            return page(request, "signin", 400, error="The username or the password is wrong.")
        sessions.clear(*keys)
        if found["two_step"]:
            response = RedirectResponse(f"/{name}/signin/code?next={quote(_safe_next(request, next))}", status_code=303)
            _cookie(request, response, sessions.pending_cookie(name), sessions.pending(conn, found["id"]), sessions.PENDING_AGE)
            return response
        return _signed_in(request, conn, found["id"], next)

    @r.get("/signin/code")
    def code_page(request: Request, conn: sqlite3.Connection = Depends(connection)):
        if sessions.read_pending(conn, request.cookies.get(sessions.pending_cookie(name))) is None:
            return RedirectResponse(f"/{name}/signin", status_code=303)
        return page(request, "code")

    @r.post("/signin/code")
    def code(request: Request, code: str = Form(""), next: str = Form(""), conn: sqlite3.Connection = Depends(connection)):
        account_id = sessions.read_pending(conn, request.cookies.get(sessions.pending_cookie(name)))
        if account_id is None:
            return RedirectResponse(f"/{name}/signin", status_code=303)
        keys = ("ip:" + client_ip(request), f"code:{account_id}")
        if sessions.limited(*keys):
            return page(request, "code", 429, error="Too many tries. Wait a quarter of an hour and try again.")
        if not accounts.check_code(conn, account_id, code):
            sessions.failed(*keys)
            return page(request, "code", 400, error="That code is not right; try the newest one.")
        sessions.clear(*keys)
        return _signed_in(request, conn, account_id, next)

    @r.get("/setup")
    def setup_page(request: Request):
        return page(request, "setup", code=request.query_params.get("code", ""))

    @r.post("/setup")
    def setup(request: Request, code: str = Form(""), password: str = Form(""), again: str = Form(""), conn: sqlite3.Connection = Depends(connection)):
        key = "ip:" + client_ip(request)
        if sessions.limited(key):
            return page(request, "setup", 429, error="Too many tries. Wait a quarter of an hour and try again.")
        if password != again:
            return page(request, "setup", 400, code=code, error="The two passwords are not the same.")
        try:
            found, recovery = accounts.finish_setup(conn, code, password)
        except accounts.AccountError as exc:
            sessions.failed(key)
            return page(request, "setup", 400, code=code, error=str(exc))
        response = page(request, "shown", recovery=recovery, username=found["username"])
        _cookie(request, response, sessions.cookie(name), sessions.start(conn, found["id"]), sessions.MAX_AGE)
        return response

    @r.get("/recover")
    def recover_page(request: Request):
        return page(request, "recover")

    @r.post("/recover")
    def recover(request: Request, username: str = Form(""), recovery: str = Form(""), password: str = Form(""), again: str = Form(""),
                conn: sqlite3.Connection = Depends(connection)):
        keys = ("ip:" + client_ip(request), "user:" + username.strip().lower())
        if sessions.limited(*keys):
            return page(request, "recover", 429, error="Too many tries. Wait a quarter of an hour and try again.")
        if password != again:
            return page(request, "recover", 400, error="The two passwords are not the same.")
        try:
            new = accounts.recover(conn, username, recovery, password)
        except accounts.AccountError as exc:
            sessions.failed(*keys)
            return page(request, "recover", 400, error=str(exc))
        sessions.clear(*keys)
        return page(request, "shown", recovery=new, username=username.strip().lower(), again=True)

    @r.post("/signout")
    def signout(request: Request, conn: sqlite3.Connection = Depends(connection)):
        sessions.end(conn, request.cookies.get(sessions.cookie(name)))
        response = RedirectResponse(f"/{name}/signin", status_code=303)
        response.delete_cookie(sessions.cookie(name), path=f"/{name}")
        return response

    @r.get("/look/{kind}")
    def look_picture(request: Request, kind: str, user: dict[str, Any] = Depends(account)):
        """The admin's profile picture or banner, copied from the hub at sign-in (kit/look.py); nobody else has one here."""
        got = look.picture(request.app.state.data, kind) if user["admin"] else None
        if got is None:
            raise HTTPException(404, "No such picture")
        return Response(got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=31536000"})

    @r.post("/web-token")
    def web_token(request: Request, user: dict[str, Any] = Depends(account), conn: sqlite3.Connection = Depends(connection)):
        """A page's own token for /api/v1/<app>, half an hour long; asking changes nothing about the sign-in."""
        session = request.cookies[sessions.cookie(name)]
        response = JSONResponse(sessions.web_token(conn, session), headers={"Cache-Control": "no-store"})
        api_contract.set_media_cookie(response, name, f"{api_contract.PREFIX}/{name}", sessions.media_secret(conn, session), sessions.MEDIA_AGE,
                                      request.url.scheme == "https")
        return response

    # ------------------------------------------------------------ Sign in with Curodav

    def _redirect_uri(request: Request) -> str:
        return f"{request.url.scheme}://{request.headers.get('host', 'localhost')}/{name}/signin/curodav/done"

    def _note_mac(conn, body: str) -> str:
        return hmac.new(sessions._key(conn), b"oauth." + body.encode(), hashlib.sha256).hexdigest()

    @r.get("/signin/curodav")
    def curodav_start(request: Request, conn: sqlite3.Connection = Depends(connection)):
        redirect_uri = _redirect_uri(request)
        client_id = store.hub_client(conn, redirect_uri)
        if not client_id:
            try:
                client_id = request.app.state.hub.register(redirect_uri, request.app.state.title)
            except HubDown as exc:
                return page(request, "signin", 503, error=f"Curodav did not answer ({exc}).")
            store.save_hub_client(conn, redirect_uri, client_id)
        state, verifier = secrets.token_urlsafe(16), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": "read:images",
                           "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})
        response = RedirectResponse(f"/oauth/authorize?{query}", status_code=303)
        body = f"{state}.{verifier}.{client_id}"
        _cookie(request, response, f"cdv_{name}_oauth", f"{body}.{_note_mac(conn, body)}", OAUTH_AGE, path=f"/{name}/signin/curodav")
        return response

    @r.get("/signin/curodav/done")
    def curodav_done(request: Request, code: str = "", state: str = "", error: str = "", conn: sqlite3.Connection = Depends(connection)):
        note = request.cookies.get(f"cdv_{name}_oauth", "")
        parts = note.rsplit(".", 1)
        body = parts[0] if len(parts) == 2 else ""
        if error or not body or not hmac.compare_digest(parts[1], _note_mac(conn, body)):
            return page(request, "signin", 400, error="Sign in with Curodav was cancelled or did not finish.")
        sent_state, verifier, client_id = body.split(".", 2)
        if not hmac.compare_digest(sent_state, state) or not code:
            return page(request, "signin", 400, error="Sign in with Curodav was cancelled or did not finish.")
        hub = request.app.state.hub
        try:
            access = hub.exchange(client_id, _redirect_uri(request), code, verifier)
            if access is None:
                return page(request, "signin", 400, error="Curodav did not accept the sign-in; try again.")
            profile = hub.profile(access)
            look.keep_admin(conn, request.app.state.data, hub, access, profile)  # the header wears the hub's theme, accent and pictures
            hub.revoke(access)
        except HubDown as exc:
            return page(request, "signin", 503, error=f"Curodav did not answer ({exc}).")
        owner = accounts.admin(conn, str(profile.get("name") or profile.get("display_name") or ""))
        logger.info("The admin signed in to %s with Curodav", name)
        response = _signed_in(request, conn, owner["id"], "")
        response.delete_cookie(f"cdv_{name}_oauth", path=f"/{name}/signin/curodav")
        return response

    return r


class PhoneAccount(BaseModel):
    id: int
    username: str
    name: str


class PhoneSignedIn(BaseModel):
    """What a phone's sign-in answers, typed so the phone clients follow the OpenAPI."""
    token: str
    account: PhoneAccount


def device_router(name: str) -> APIRouter:
    """A phone signs in to its owner's account of the app at /`name`: `POST /api/v1/<name>/signin` with `{username, password, code,
    device}` answers `{token, account}`; with two-step on and no code yet it answers 401 `code_needed`. Rate-limited like the page.
    `POST /api/v1/<name>/signout` with the token takes that phone off."""
    r = api_contract.router(f"/api/v1/{name}")

    def refuse(status: int, error: str, message: str):
        raise HTTPException(status, detail={"error": error, "message": message})

    @r.post("/signin", response_model=PhoneSignedIn, operation_id=f"{name}Signin")
    def phone_signin(request: Request, body: takes(bodies.SignInBody), conn: sqlite3.Connection = Depends(connection)) -> dict[str, Any]:
        username, password = str(body.get("username") or ""), str(body.get("password") or "")
        code, device = str(body.get("code") or ""), str(body.get("device") or "")
        keys = ("ip:" + client_ip(request), "user:" + username.strip().lower())
        if sessions.limited(*keys):
            refuse(429, "rate_limited", "Too many tries. Wait a quarter of an hour and try again.")
        found = accounts.verify(conn, username, password)
        if found is None:
            sessions.failed(*keys)
            logger.info("A phone sign-in to %s failed from %s", name, client_ip(request))
            refuse(401, "wrong", "The username or the password is wrong.")
        if found["two_step"]:
            if not code:
                refuse(401, "code_needed", "Write the code from your authenticator app.")
            if not accounts.check_code(conn, found["id"], code):
                sessions.failed(*keys)
                refuse(401, "wrong_code", "That code is not right; try the newest one.")
        sessions.clear(*keys)
        logger.info("A phone signed in to %s for account %s", name, found["id"])
        return {"token": devices.issue(conn, found["id"], device), "account": {"id": found["id"], "username": found["username"], "name": found["name"]}}

    @r.post("/signout", status_code=204, operation_id=f"{name}Signout")
    def phone_signout(request: Request, conn: sqlite3.Connection = Depends(connection)) -> None:
        token = request.headers.get("authorization", "").partition(" ")[2].strip()
        if token.startswith(devices.PREFIX):
            devices.sign_out(conn, token)

    @r.post("/problems", response_model=Written, operation_id=f"{name}ReportProblems")
    def problems(body: takes(bodies.ProblemsBody), user: dict[str, Any] = Depends(bearer_scopes(f"read:{SCOPES.get(name, name)}", f"write:{SCOPES.get(name, name)}"))):
        """`{"problems": [{"method", "path", "kind", "reason", "times"}]}`: what a page or a phone could not reach. Each becomes a
        line in Settings, Logs."""
        try:
            return {"written": api_problems.record(name, body.get("problems"))}
        except ValueError as exc:
            refuse(422, "invalid", str(exc))

    return r
