"""Single-user login routes.

Three routes:
  - `GET /login`  -- the login page. Renders a minimal standalone template
    (not base.html -- showing the full app chrome on the sign-in screen
    would be odd and would leak page nav to a signed-out browser).
    Redirects away when login isn't actually enforced (auth disabled) or
    the visitor is already authenticated.
  - `POST /login` -- verify the credentials and, on success, set the
    signed session cookie and redirect to the validated `next` target (or
    `/`). Wrong credentials re-render the form with an error -- no
    distinguishing "username wrong" vs "password wrong" messages, and the
    comparison itself is constant-time (src/auth.py::verify_credentials).
    Rate-limited per client IP (src/auth.py::login_rate_limited) -- too
    many failures in the window gets a 429 instead of even checking the
    submitted credentials.
  - `GET/POST /login/code` -- the second step when two-step sign-in is on (src/two_step.py): the password page leaves a
    five-minute signed note in its own cookie, and a correct authenticator or backup code turns it into a session.
    Failed codes count against the same per-IP limit, which only a correct code clears.
  - `POST /logout` -- clear the cookie and return to /login.

`next` is a same-origin relative path only, validated by the same
`_safe_next` guard routers/tasks.py's work-session actions use (open-
redirect safety for a client-submitted redirect target).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from urllib.parse import urlencode

from .. import access_tokens, auth, two_step
from ..deps import get_db, templates

router = APIRouter(tags=["auth"])


def _safe_next(next_url: str) -> str | None:
    """A same-origin relative path safe for a post-login redirect --
    rejects schemes, "//host" and so on that a client-submitted `next`
    could carry. Same rule as routers/tasks.py's `_safe_next`. The
    isinstance guard also covers direct router calls in tests that omit
    `next` (its Form default object)."""
    if isinstance(next_url, str) and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return None


@router.get("/login")
def login_page(request: Request, next: str = "", conn=Depends(get_db)):
    settings = request.app.state.settings
    if not auth.auth_enabled(settings, conn) or auth.skip_auth_applies(settings, request.scope):
        return RedirectResponse(url=_safe_next(next) or "/", status_code=302)
    # Already logged in -- skip the form and go straight to where they
    # were headed.
    token = request.cookies.get(auth.SESSION_COOKIE)
    if token:
        secret = auth.session_secret(settings, conn)
        if auth.read_session_token(secret, token):
            return RedirectResponse(url=_safe_next(next) or "/", status_code=302)
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "next_url": _safe_next(next) or "", "error": None},
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next: str = Form(""),
    conn=Depends(get_db),
):
    settings = request.app.state.settings
    if not auth.auth_enabled(settings, conn):
        return RedirectResponse(url="/", status_code=302)
    client_key = auth.client_ip(request)
    if auth.login_rate_limited(client_key):
        return templates.TemplateResponse(
            "login.html",
            {
                "request": request,
                "next_url": _safe_next(next) or "",
                "error": "Too many attempts. Try again in a few minutes.",
            },
            status_code=429,
        )
    if auth.verify_credentials(settings, username, password, conn):
        secret = auth.session_secret(settings, conn)
        if two_step.is_on(conn):
            # Failed attempts are cleared only once the code is right too, so the password cannot reset the code's limit.
            target = "/login/code" + (f"?{urlencode({'next': _safe_next(next)})}" if _safe_next(next) else "")
            response = RedirectResponse(url=target, status_code=303)
            response.set_cookie(two_step.PENDING_COOKIE, two_step.pending_token(secret, username),
                                max_age=two_step.PENDING_MAX_AGE_SECONDS, httponly=True, samesite="lax",
                                secure=auth.is_secure_request(request), path="/login")
            return response
        auth.clear_login_attempts(client_key)
        return _signed_in(request, conn, secret, username, next)
    auth.record_failed_login(client_key)
    return templates.TemplateResponse(
        "login.html",
        {"request": request, "next_url": _safe_next(next) or "", "error": "Incorrect username or password."},
        status_code=401,
    )


def _signed_in(request: Request, conn, secret: str, username: str, next_url: str) -> RedirectResponse:
    """Starts a session and sends the browser on to `next_url`."""
    token = auth.make_session_token(secret, username, sid=auth.start_session(conn))
    response = RedirectResponse(url=_safe_next(next_url) or "/", status_code=303)
    response.set_cookie(
        auth.SESSION_COOKIE,
        token,
        max_age=auth.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=auth.is_secure_request(request),
        path="/",
    )
    response.delete_cookie(two_step.PENDING_COOKIE, path="/login", samesite="lax", secure=auth.is_secure_request(request))
    return response


def _code_page(request: Request, next_url: str, error: str | None = None, status_code: int = 200):
    return templates.TemplateResponse(
        "login_code.html", {"request": request, "next_url": _safe_next(next_url) or "", "error": error}, status_code=status_code
    )


@router.get("/login/code")
def login_code_page(request: Request, next: str = "", conn=Depends(get_db)):
    """The second step: shown only to a browser that has just given the right password."""
    settings = request.app.state.settings
    if not auth.auth_enabled(settings, conn):
        return RedirectResponse(url="/", status_code=302)
    secret = auth.session_secret(settings, conn)
    if not two_step.read_pending(secret, request.cookies.get(two_step.PENDING_COOKIE)):
        return RedirectResponse(url="/login" + (f"?{urlencode({'next': _safe_next(next)})}" if _safe_next(next) else ""), status_code=302)
    return _code_page(request, next)


@router.post("/login/code")
def login_code_submit(request: Request, code: str = Form(""), next: str = Form(""), conn=Depends(get_db)):
    settings = request.app.state.settings
    if not auth.auth_enabled(settings, conn):
        return RedirectResponse(url="/", status_code=302)
    secret = auth.session_secret(settings, conn)
    username = two_step.read_pending(secret, request.cookies.get(two_step.PENDING_COOKIE))
    if not username:
        return RedirectResponse(url="/login", status_code=303)
    client_key = auth.client_ip(request)
    if auth.login_rate_limited(client_key):
        return _code_page(request, next, "Too many attempts. Try again in a few minutes.", 429)
    if two_step.check(conn, code):
        auth.clear_login_attempts(client_key)
        return _signed_in(request, conn, secret, username, next)
    auth.record_failed_login(client_key)
    return _code_page(request, next, "That code is not correct.", 401)


@router.post("/logout")
def logout(request: Request, conn=Depends(get_db)):
    from .. import vault_session

    vault_session.lock_all()
    access_tokens.end_web_tokens(conn)
    auth.end_session(conn, auth.session_id(request.cookies.get(auth.SESSION_COOKIE)))
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(
        auth.SESSION_COOKIE, path="/", samesite="lax", secure=auth.is_secure_request(request)
    )
    return response


@router.post("/logout-everywhere")
def logout_everywhere(request: Request, conn=Depends(get_db)):
    from .. import vault_session

    vault_session.lock_all()
    settings = request.app.state.settings
    access_tokens.end_web_tokens(conn)
    secret = auth.end_all_sessions(settings, conn)
    state = getattr(request.app, "state", None)
    if state is not None:
        state._cc_auth_secret = secret
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(
        auth.SESSION_COOKIE, path="/", samesite="lax", secure=auth.is_secure_request(request)
    )
    return response


@router.get("/setup")
def setup_page(request: Request, conn=Depends(get_db)):
    settings = request.app.state.settings
    if not auth.setup_required(settings, conn):
        return RedirectResponse(
            url="/login" if auth.auth_enabled(settings, conn) else "/", status_code=302
        )
    return templates.TemplateResponse(
        "setup.html",
        {
            "request": request,
            "error": None,
        },
    )


@router.post("/setup")
def setup_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    password_confirm: str = Form(""),
    conn=Depends(get_db),
):
    settings = request.app.state.settings
    if not auth.setup_required(settings, conn):
        return RedirectResponse(
            url="/login" if auth.auth_enabled(settings, conn) else "/", status_code=302
        )
    username = username.strip()
    error = None
    if not username:
        error = "Choose a username."
    elif not password:
        error = "Choose a password."
    elif len(password) < auth.MIN_PASSWORD_LENGTH:
        error = "Password must be at least 8 characters."
    elif password != password_confirm:
        error = "Passwords do not match."
    if error:
        return templates.TemplateResponse(
            "setup.html",
            {
                "request": request,
                "error": error,
            },
            status_code=400,
        )
    auth.set_persisted_credentials(conn, username, password)
    # The middleware caches "is this install configured" on app.state once
    # true (see AuthMiddleware._configured) -- set it here too so the very
    # next request (the redirect this response issues) doesn't race a
    # fresh DB read that a concurrent request could still see as
    # unconfigured.
    state = getattr(request.app, "state", None)
    if state is not None:
        state._cc_auth_configured = True
    secret = auth.rotate_session_secret(settings, conn)
    if state is not None:
        state._cc_auth_secret = secret
    token = auth.make_session_token(secret, username, sid=auth.start_session(conn))
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        auth.SESSION_COOKIE,
        token,
        max_age=auth.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=auth.is_secure_request(request),
        path="/",
    )
    return response