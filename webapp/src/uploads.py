"""Large uploads: the size limit, which follows the free disk space, and sending a big request in pieces.

Cloudflare Tunnel refuses a request over 100 MB, so the page (static/uploads.js) sends a big form as parts to
`PUT /uploads/parts/{id}` and then makes the real request with `X-Upload-Id`; this middleware hands the route the joined body.
It sits inside the sign-in and CSRF checks, so both apply to every part.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import time
from pathlib import Path
from typing import BinaryIO

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

MB = 1024 * 1024
FLOOR = 512 * MB  # a file of this size is always accepted while the disk has room
CEILING = 4096 * MB
MARGIN = 200 * MB  # free space an upload must leave
MAX_PART = 40 * MB  # under nginx's former 50 MB, so parts also pass an old server configuration
PREFIX = "/uploads/parts/"
_ID = re.compile(r"^[0-9a-f]{32}$")


def data_dir() -> Path:
    from . import config

    return Path(os.environ.get("CC_DB_PATH") or config.default_db_path()).parent


def temp_dir() -> Path:
    path = data_dir() / "upload_tmp"
    path.mkdir(parents=True, exist_ok=True)
    return path


def free_bytes() -> int:
    folder = data_dir()
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return shutil.disk_usage(folder).free


def max_bytes() -> int:
    """The largest single file: `CC_MAX_UPLOAD_MB` when set, else a quarter of the free disk space between 512 MB and 4 GB."""
    raw = os.environ.get("CC_MAX_UPLOAD_MB", "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw) * MB
    return max(FLOOR, min(CEILING, free_bytes() // 4))


def label(size: int | None = None) -> str:
    size = max_bytes() if size is None else size
    return f"{size / (1024 * MB):.1f}".removesuffix(".0") + " GB" if size >= 1024 * MB else f"{size // MB} MB"


def too_large() -> str:
    return f"The file is too large (at most {label()})"


def stream(source: bytes | BinaryIO) -> BinaryIO:
    return io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source


def size_of(source) -> int:
    if isinstance(source, (bytes, bytearray)):
        return len(source)
    here = source.tell()
    end = source.seek(0, os.SEEK_END)
    source.seek(here)
    return end


def head(source, n: int = 16) -> bytes:
    f = stream(source)
    f.seek(0)
    data = f.read(n)
    f.seek(0)
    return data


def save(source, path: Path) -> int:
    """Writes the source to `path` without holding it in memory; returns the size."""
    f = stream(source)
    f.seek(0)
    with open(path, "wb") as out:
        shutil.copyfileobj(f, out, MB)
        return out.tell()


def _drop_stale(folder: Path) -> None:
    for old in folder.glob("*.part"):
        try:
            if time.time() - old.stat().st_mtime > 24 * 3600:
                old.unlink()
        except OSError:
            pass


class ChunkedUploadMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        if scope["path"].startswith(PREFIX) and scope["method"] == "PUT":
            response = await self._part(scope, receive)
            return await response(scope, receive, send)
        upload = dict(scope["headers"]).get(b"x-upload-id")
        if upload is None or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        name = upload.decode("latin-1")
        path = temp_dir() / f"{name}.part"
        if not _ID.match(name) or not path.is_file():
            response = JSONResponse({"ok": False, "detail": "The upload was lost. Send the file again.", "error": "The upload was lost. Send the file again."}, status_code=400)
            return await response(scope, receive, send)
        headers = [(k, v) for k, v in scope["headers"] if k not in (b"content-length", b"x-upload-id", b"transfer-encoding")]
        headers.append((b"content-length", str(path.stat().st_size).encode()))
        done = False
        with open(path, "rb") as body:
            async def joined():
                nonlocal done
                if done:
                    return await receive()
                chunk = await run_in_threadpool(body.read, MB)
                done = len(chunk) < MB
                return {"type": "http.request", "body": chunk, "more_body": not done}

            try:
                await receive()  # the empty body of the real request
                await self.app({**scope, "headers": headers}, joined, send)
            finally:
                path.unlink(missing_ok=True)

    async def _part(self, scope, receive):
        name = scope["path"][len(PREFIX):]
        query = dict(pair.split("=", 1) for pair in scope.get("query_string", b"").decode("latin-1").split("&") if "=" in pair)
        offset = query.get("offset", "")
        if not _ID.match(name) or not offset.isdigit():
            return JSONResponse({"detail": "Not a part of an upload"}, status_code=400)
        chunks, size, more = [], 0, True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return JSONResponse({"detail": "Interrupted"}, status_code=400)
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            more = message.get("more_body", False)
            if size > MAX_PART:
                return JSONResponse({"detail": "That part is too large"}, status_code=413)
        folder = temp_dir()
        path = folder / f"{name}.part"
        if int(offset) == 0:
            _drop_stale(folder)
        have = path.stat().st_size if path.is_file() and int(offset) else 0
        if int(offset) > have:
            return JSONResponse({"detail": "A part is missing", "size": have}, status_code=409)
        if free_bytes() - size < MARGIN:
            path.unlink(missing_ok=True)
            return JSONResponse({"detail": "The server is out of disk space"}, status_code=507)

        def write() -> int:
            with open(path, "r+b" if int(offset) else "wb") as out:
                out.seek(int(offset))
                for chunk in chunks:
                    out.write(chunk)
                out.truncate()
                return out.tell()

        return JSONResponse({"size": await run_in_threadpool(write)})
