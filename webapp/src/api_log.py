"""Every API call that fails is written to the log (Settings, Logs) with its route and the reason: the phones' /api/v1, the web
apps' own calls and an app beside the hub alike. `ApiFailureMiddleware` sits outside everything else, so it also sees what sign-in
or the forwarding to an app's worker answered.

A 5xx is an error, a 4xx a warning. The same failure is written once in REPEAT_SECONDS, with how often it came. A picture a song,
book or person simply does not have (404) is an ordinary answer and only shows in the full log.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import re
import threading
import time

from .log import get_logger

logger = get_logger(__name__)
REPEAT_SECONDS = 60
READ = 4096  # as much of an error's body as is looked at for its reason
PATHS = ("/api/", "/sound/", "/plack/", "/pineart/", "/captures/", "/mcp", "/oauth/token", "/oauth/register", "/web-token/")
_PICTURE = re.compile(r"/(cover|picture|poster|photo|image|thumbnail)$|/profile/(avatar|banner)$|^/(music/artist/picture|plack/cover/|pineart/image/)")
_ID = re.compile(r"/(\d+|[0-9a-f]{8}-[0-9a-f-]{27}|[0-9a-f]{16,})(?=/|$)")
_seen: dict[tuple[str, int, str, str], tuple[float, int]] = {}
_lock = threading.Lock()


def reason_of(body: bytes) -> str:
    """The plain reason in an error's body: `{"detail": {"error", "message"}}`, FastAPI's list of wrong fields, or a sentence."""
    try:
        found = json.loads(body)
    except ValueError:
        return ""
    detail = found.get("detail", found) if isinstance(found, dict) else found
    if isinstance(detail, dict):
        return ": ".join(str(x) for x in (detail.get("error"), detail.get("message")) if x)[:300]
    if isinstance(detail, list):  # which fields were wrong, never what was sent in them
        return "; ".join(f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', '')}" for e in detail if isinstance(e, dict))[:300]
    return str(detail)[:300]


def failed(method: str, path: str, status: int, reason: str, who: str = "") -> None:
    """One failed call. The same one again within REPEAT_SECONDS is only counted."""
    route = _ID.sub("/…", path)
    key, now = (method, status, route, reason), time.monotonic()
    with _lock:
        last, more = _seen.get(key, (0.0, 0))
        if last and now - last < REPEAT_SECONDS:
            _seen[key] = (last, more + 1)
            return
        if len(_seen) > 500:
            _seen.clear()
        _seen[key] = (now, 0)
    line = f"{method} {path} answered {status}{f' ({reason})' if reason else ''}{f', asked by {who}' if who else ''}{f'; {more} more times before this' if more else ''}"
    if status >= 500:
        logger.error(line)
    elif status == 404 and _PICTURE.search(path):
        logger.debug(line)
    else:
        logger.warning(line)


def forget() -> None:
    """Starts counting anew (tests)."""
    with _lock:
        _seen.clear()


class ApiFailureMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(PATHS):
            return await self.app(scope, receive, send)
        status, body = 0, b""

        async def watch(message):
            nonlocal status, body
            if message["type"] == "http.response.start":
                status = message["status"]
            elif status >= 400 and len(body) < READ:
                body += message.get("body", b"")[:READ]
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except Exception as error:  # the traceback is logged where it is answered; this names the call
            failed(scope["method"], scope["path"], 500, type(error).__name__, (scope.get("state") or {}).get("api_caller", ""))
            raise
        finally:
            if status >= 400:
                failed(scope["method"], scope["path"], status, reason_of(_plain(body)), (scope.get("state") or {}).get("api_caller", ""))


def _plain(body: bytes) -> bytes:
    """An answer sent compressed is read too."""
    if body[:2] != b"\x1f\x8b":
        return body
    import zlib

    try:
        return zlib.decompressobj(31).decompress(body)
    except zlib.error:
        return b""
