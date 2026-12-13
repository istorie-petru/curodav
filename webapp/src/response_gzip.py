"""Compressing what the server sends: pages, scripts and data, never files that are already compressed.

Songs, videos, pictures, books and archives gain nothing from gzip, and compressing them on the fly cost the CPU most of a
song's stream time, dropped the Content-Length and sent a compressed 206 answer to a Range request (seeking). They go out
as they are.
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.middleware.gzip import GZipMiddleware, GZipResponder, IdentityResponder
from starlette.types import Message, Receive, Scope, Send

# Content types sent as they are. SVG is text and is still compressed.
STORED = ("audio/", "video/", "image/", "font/woff", "application/zip", "application/gzip", "application/x-gzip", "application/pdf",
          "application/epub", "application/octet-stream", "application/x-7z", "application/x-rar", "application/x-cbr",
          "application/vnd.comicbook", "application/x-cbz", "application/x-tar")


def stored(content_type: str) -> bool:
    kind = content_type.split(";")[0].strip().lower()
    return kind.startswith(STORED) and kind != "image/svg+xml"


class _Responder(GZipResponder):
    async def send_with_compression(self, message: Message) -> None:
        await super().send_with_compression(message)
        if message["type"] == "http.response.start" and stored(Headers(raw=message["headers"]).get("content-type", "")):
            self.content_type_is_excluded = True  # starlette's own switch for "send this body untouched"


class TextGZipMiddleware(GZipMiddleware):
    """GZipMiddleware that leaves already compressed files alone."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if "gzip" in Headers(scope=scope).get("Accept-Encoding", ""):
            responder = _Responder(self.app, self.minimum_size, compresslevel=self.compresslevel)
        else:
            responder = IdentityResponder(self.app, self.minimum_size)
        await responder(scope, receive, send)
