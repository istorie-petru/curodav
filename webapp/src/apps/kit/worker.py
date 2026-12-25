"""What every app worker is made of: a FastAPI app on 127.0.0.1 behind the hub, its own security headers and cross-site check, the
sign-in pages, and a process that ends with the hub that started it.

The hub forwards the app's paths with the browser's Host and the client's address in X-Forwarded-For; the worker trusts those
headers only from 127.0.0.1. Settings come from the environment the hub gives it: CURODAV_APP_DATA, CURODAV_APP_PORT,
CURODAV_APP_SECRET and CURODAV_HUB_URL.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ...log import get_logger
from ...security_headers import SecurityHeadersMiddleware
from . import pages, sessions, signin
from .hub import Hub

logger = get_logger(__name__)
SAFE = frozenset({"GET", "HEAD", "OPTIONS"})


class SameOriginMiddleware:
    """A browser's change (POST, PUT, ...) that carries the app's session cookie must come from a page on the same address."""

    def __init__(self, app, cookie: str):
        self.app, self.cookie = app, cookie

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in SAFE:
            return await self.app(scope, receive, send)
        request = Request(scope)
        if self.cookie not in request.cookies:
            return await self.app(scope, receive, send)
        source = request.headers.get("origin") or request.headers.get("referer") or ""
        if source and urlsplit(source).netloc == request.headers.get("host"):
            return await self.app(scope, receive, send)
        return await JSONResponse({"ok": False, "detail": "The request came from another address"}, status_code=403)(scope, receive, send)


def _wants_page(request: Request) -> bool:
    return request.method == "GET" and "text/html" in request.headers.get("accept", "") and request.headers.get("x-requested-with") != "fetch"


def build(name: str, title: str, data: Path, own_templates: Path, hub: Hub, secret: str) -> FastAPI:
    """The bare app: state, middleware, sign-in routes and the answers for someone not signed in. The app adds its own routers."""
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.name, app.state.title, app.state.data, app.state.hub, app.state.secret = name, title, data, hub, secret
    app.state.db_path = data / f"{name}.sqlite"
    app.state.pages = pages.templates(own_templates)
    app.add_middleware(SameOriginMiddleware, cookie=sessions.cookie(name))
    app.add_middleware(SecurityHeadersMiddleware)

    @app.exception_handler(signin.SignInNeeded)
    async def sign_in(request: Request, exc: signin.SignInNeeded):
        if _wants_page(request):
            target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(f"/{name}/signin?next={quote(target)}", status_code=303)
        return JSONResponse({"error": "unauthorized", "message": "Sign in first."}, status_code=401)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        detail = exc.detail if isinstance(exc.detail, (dict, list)) else {"detail": exc.detail}
        return JSONResponse(detail, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.get(f"/{name}/health")
    def health():
        return {"ok": True}

    app.include_router(signin.router(name))
    app.include_router(signin.device_router(name))
    return app


def _follow_parent(parent: int) -> None:
    """The worker ends when the hub that started it is gone (it is then adopted by another process)."""
    while os.getppid() == parent:
        time.sleep(2)
    logger.info("The hub stopped; the app worker ends")
    os._exit(0)


def environment() -> tuple[Path, int, str, str]:
    data = Path(os.environ.get("CURODAV_APP_DATA", "")).expanduser()
    if not str(data) or str(data) == ".":
        raise SystemExit("CURODAV_APP_DATA is not set: an app worker is started by Curodav")
    data.mkdir(parents=True, exist_ok=True)
    return data, int(os.environ.get("CURODAV_APP_PORT", "0") or 0), os.environ.get("CURODAV_APP_SECRET", ""), os.environ.get("CURODAV_HUB_URL", "http://127.0.0.1:8000")


def serve(app: FastAPI, port: int) -> None:
    import uvicorn

    from ... import maintenance
    from . import store

    pages.speak_account_language()
    maintenance.start_database_care(app.state.db_path, store.connect)  # a year without updates: the app's own database is looked after too
    threading.Thread(target=_follow_parent, args=(os.getppid(),), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, proxy_headers=True, forwarded_allow_ips="127.0.0.1", log_level="warning", access_log=False)
