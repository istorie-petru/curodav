"""Bearer-token gate for /api/v1 and /mcp, with a per-address limit on failed attempts.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

These paths skip the session-cookie middleware (auth.API_PATHS) and accept only `Authorization: Bearer`, so a
browser session can never be used to reach them and they stay closed on an install without a login. The one other way in is a web
app's media cookie, for the files its pictures and players load (api_contract.media_cookie).
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Request

from . import access_tokens, api_contract, apps, clock
from .auth import client_ip
from .deps import get_db
from .routers.settings_api_access import base_url

FAILED_MAX = 30
FAILED_WINDOW_SECONDS = 15 * 60

_failed: dict[str, list[float]] = {}


def resource_metadata_url(request: Request) -> str:
    return f"{base_url(request)}/.well-known/oauth-protected-resource/mcp"


def _recent_failures(key: str) -> list[float]:
    now = clock.now().timestamp()
    kept = [t for t in _failed.get(key, []) if now - t < FAILED_WINDOW_SECONDS]
    if kept:
        _failed[key] = kept
    else:
        _failed.pop(key, None)
    if len(_failed) > 10_000:
        for old in [k for k, v in _failed.items() if not v or now - v[-1] >= FAILED_WINDOW_SECONDS]:
            _failed.pop(old, None)
    return kept


def reset_rate_limits() -> None:
    _failed.clear()


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value.strip() else None


def _deny(request: Request, status: int, error: str, message: str) -> HTTPException:
    challenge = f'Bearer resource_metadata="{resource_metadata_url(request)}"'
    if error:
        challenge += f', error="{error}"'
    return HTTPException(status_code=status, detail={"error": error or "unauthorized", "message": message},
                         headers={"WWW-Authenticate": challenge})


def _media(request: Request, conn) -> dict[str, Any] | None:
    """The token of a page's media cookie. One that ended counts as no token at all, not as a guess: a page may ask for a hundred
    covers at once, and the address it shares with a phone must not be shut out for that."""
    for app in access_tokens.WEB_APPS:
        secret = api_contract.media_cookie(request, app)
        token = access_tokens.check_media(conn, app, secret) if secret else None
        if token and access_tokens.web_token_reaches(token, request.url.path):
            return token
    return None


def authenticate(request: Request, conn, scope: str | None = "read") -> dict[str, Any]:
    key = client_ip(request)
    if len(_recent_failures(key)) >= FAILED_MAX:
        raise HTTPException(status_code=429, detail={"error": "rate_limited", "message": "Too many failed attempts; try later."},
                            headers={"Retry-After": str(FAILED_WINDOW_SECONDS)})
    secret = _bearer(request)
    if secret and secret.startswith(apps.TOKEN_PREFIX):
        return _app_worker(request, secret, scope, key)
    token = _media(request, conn) if secret is None else access_tokens.check_token(conn, secret, None)
    if token is None or (secret and access_tokens.is_media(token)):
        if secret and access_tokens.ran_out(conn, secret):
            raise _deny(request, 401, "expired_token", "The token ran out.")
        if secret:
            _failed.setdefault(key, []).append(clock.now().timestamp())
            raise _deny(request, 401, "invalid_token", "The token is unknown, expired or revoked.")
        raise _deny(request, 401, "", "A bearer token is required.")
    request.state.api_caller = token.get("name") or ""  # for the log of failed calls (api_log.py)
    if access_tokens.is_web(token) and not access_tokens.web_token_reaches(token, request.url.path):
        raise _deny(request, 403, "insufficient_scope", "This web app's token is for its own part of the API.")
    if scope is not None and not access_tokens.has_scope(token, scope):
        raise _deny(request, 403, "insufficient_scope", f"This token may not use {scope}; change its access in Settings, API access.")
    return token


def _app_worker(request: Request, secret: str, scope: str | None, key: str) -> dict[str, Any]:
    """An app worker's own token (src/apps): its area of the data, and only the hub contract's routes."""
    token = apps.token_of(secret)
    if token is None:
        _failed.setdefault(key, []).append(clock.now().timestamp())
        raise _deny(request, 401, "invalid_token", "The token is unknown, expired or revoked.")
    request.state.api_caller = token["name"]
    if not apps.app_token_reaches(token, request.url.path):
        raise _deny(request, 403, "insufficient_scope", "An app's own token is for the hub contract only.")
    if scope is not None and not access_tokens.has_scope(token, scope):
        raise _deny(request, 403, "insufficient_scope", f"This token may not use {scope}.")
    return token


def require(scope: str):
    """A dependency that lets a request through when its token holds `scope` ("read" is any reading at all)."""
    def check(request: Request, conn=Depends(get_db)) -> dict[str, Any]:
        return authenticate(request, conn, scope)
    return check


def require_any(*scopes: str):
    """Like `require`, for a call that either of several scopes opens (the narrow one an app asks for, the broad one older apps hold)."""
    def check(request: Request, conn=Depends(get_db)) -> dict[str, Any]:
        token = authenticate(request, conn, None)
        if not any(access_tokens.has_scope(token, s) for s in scopes):
            raise _deny(request, 403, "insufficient_scope", f"This token may not use {scopes[0]}; change its access in Settings, API access.")
        return token
    return check


require_read = require("read")


def require_token(request: Request, conn=Depends(get_db)) -> dict[str, Any]:
    """Any token in force, whatever its scopes: only for what every connected app shows, the user's profile."""
    return authenticate(request, conn, None)
