"""The hub's side of the apps beside it: requests for an app's paths go to its worker on 127.0.0.1, streamed both ways, so a video
seeks and a large upload never sits in memory.

The hub's own cookies stay with the hub: only the app's own cookies (cdv_<name>... and cdv_media_<name>) go on, and a client can never send the hub's
secret header. The worker gets the browser's Host and the client's address in X-Forwarded-For. While the app cannot serve yet (its
data still in the hub, `App.waiting`) the hub answers itself; when the worker does not answer, a short "starting" page.
This runs in front of the hub's sign-in: the app signs its people in itself.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx

from .. import api_contract, modules
from ..log import get_logger
from . import SECRET_HEADER, App, app_for, port

logger = get_logger(__name__)
DROP = {b"host", b"connection", b"keep-alive", b"proxy-connection", b"te", b"trailer", b"upgrade", b"cookie", b"x-forwarded-for",
        b"x-forwarded-proto", b"x-forwarded-host", b"forwarded", b"x-real-ip", SECRET_HEADER.encode()}
DROP_BACK = {"connection", "keep-alive", "transfer-encoding", "server", "date"}


class AppForwardMiddleware:
    def __init__(self, app, transport: Callable[[App], httpx.AsyncBaseTransport | None] | None = None, db_path: Callable[[], object] | None = None):
        self.app = app
        self.transport = transport or (lambda _app: None)
        self.db_path = db_path

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        target = app_for(scope["path"])
        if target is None or not modules.is_enabled(target.module):
            return await self.app(scope, receive, send)
        waiting = target.waiting(self._db_path(scope))
        if waiting:
            return await _answer(scope, send, 503, waiting)
        return await self._forward(target, scope, receive, send)

    def _db_path(self, scope):
        if self.db_path is not None:
            return self.db_path()
        settings = getattr(getattr(scope.get("app"), "state", None), "settings", None)
        if settings is not None:
            return settings.db_path
        from ..config import load_settings

        return load_settings().db_path

    async def _forward(self, target: App, scope, receive, send):
        headers = [(k, v) for k, v in scope["headers"] if k.lower() not in DROP]
        host = next((v for k, v in scope["headers"] if k.lower() == b"host"), b"localhost")
        headers.append((b"host", host))
        cookies = [c.strip() for k, v in scope["headers"] if k.lower() == b"cookie" for c in v.decode("latin-1").split(";")]
        own = "; ".join(c for c in cookies if c.startswith((f"cdv_{target.name}", f"{api_contract.MEDIA_COOKIE}{target.name}=")))
        if own:
            headers.append((b"cookie", own.encode("latin-1")))
        client = scope.get("client") or ("", 0)
        headers += [(b"x-forwarded-for", (client[0] or "unknown").encode()), (b"x-forwarded-proto", scope.get("scheme", "http").encode())]
        url = f"http://127.0.0.1:{port(target.name)}{scope.get('raw_path', scope['path'].encode()).decode('latin-1')}"
        if scope.get("query_string"):
            url += "?" + scope["query_string"].decode("latin-1")

        async def body():
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                yield message.get("body", b"")
                if not message.get("more_body"):
                    return

        method = scope["method"]
        client_ = httpx.AsyncClient(transport=self.transport(target), timeout=httpx.Timeout(None, connect=3.0))
        try:
            request = client_.build_request(method, url, headers=headers, content=body() if method not in ("GET", "HEAD") else None)
            answer = await client_.send(request, stream=True)
        except httpx.HTTPError:
            await client_.aclose()
            return await _answer(scope, send, 503, f"{target.name.capitalize()} is starting; open this page again in a moment.")
        try:
            await send({"type": "http.response.start", "status": answer.status_code,
                        "headers": [(k.encode("latin-1"), v.encode("latin-1")) for k, v in answer.headers.multi_items() if k.lower() not in DROP_BACK]})
            async for chunk in answer.aiter_raw():
                await send({"type": "http.response.body", "body": chunk, "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})
        except httpx.HTTPError:
            logger.warning("The %s worker stopped in the middle of an answer", target.name)
        finally:
            await answer.aclose()
            await client_.aclose()


async def _answer(scope, send, status: int, message: str) -> None:
    wants_json = scope["path"].startswith("/api/") or any(k == b"accept" and b"application/json" in v for k, v in scope["headers"])
    if wants_json:
        body, kind = json.dumps({"error": "unavailable", "message": message}).encode(), b"application/json"
    else:
        from html import escape

        body = (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                f'<title>Curodav</title></head><body style="font:16px/1.5 system-ui,sans-serif;max-width:36rem;margin:15vh auto;padding:0 1rem">'
                f"<p>{escape(message)}</p></body></html>").encode()
        kind = b"text/html; charset=utf-8"
    await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", kind), (b"content-length", str(len(body)).encode()),
                                                                             (b"retry-after", b"30"), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})
