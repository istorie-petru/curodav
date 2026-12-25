"""The Curodav pipe: folder sync away from home through the existing Cloudflare tunnel (canon 5.1, FS-9; plan of 2026-12-23).

At home a paired computer's Syncthing talks to the server's straight over the LAN. Away, the router can't forward a port, so
the desktop carries Syncthing's own connection inside one WebSocket to https://<domain>/sync/pipe, and here it goes on to the
server's Syncthing on 127.0.0.1 and nowhere else.

Cloudflare ends the outer HTTPS, so it could read what is inside; but what is inside is Syncthing's own TLS between the two
pinned device IDs, end to end, so Cloudflare only ever carries ciphertext.

The handshake is locked like every sealed sync call: X-Curodav-Computer, X-Curodav-Challenge (from GET /api/v1/sync/challenge)
and X-Curodav-Signature over the challenge, "GET" and "/sync/pipe". Anything else is refused with the plain 404 of a missing page
before the WebSocket opens. A computer may hold a few pipes at once (Syncthing reconnects), no more.
"""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket
from fastapi.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect

from .. import db, sync_computers
from .. import syncthing_service as st
from ..log import get_logger

logger = get_logger(__name__)
router = APIRouter()
PATH = "/sync/pipe"
MAX_PIPES = 4
CHUNK = 64 * 1024
_open: dict[str, int] = {}


async def _refuse(ws: WebSocket) -> None:
    try:
        await ws.send_denial_response(JSONResponse({"detail": "Not Found"}, status_code=404))
    except RuntimeError:  # a server without the denial extension: a plain close before accepting (403)
        await ws.close()


def _check(ws: WebSocket) -> dict:
    with db.connect(ws.app.state.settings.db_path, reuse_schema=True) as conn:
        return sync_computers.verify(conn, ws, b"")


@router.websocket(PATH)
async def pipe(ws: WebSocket) -> None:
    try:
        computer = await asyncio.to_thread(_check, ws)
    except sync_computers.Refused:
        await _refuse(ws)
        return
    cid = computer["computer_id"]
    if _open.get(cid, 0) >= MAX_PIPES:
        await _refuse(ws)
        return
    try:
        reader, writer = await asyncio.open_connection("127.0.0.1", st.sync_port())
    except OSError:
        await _refuse(ws)  # Syncthing is not running here: the desktop tries again later
        return
    _open[cid] = _open.get(cid, 0) + 1

    async def up() -> None:  # desktop -> server Syncthing
        while True:
            data = await ws.receive_bytes()
            writer.write(data)
            await writer.drain()

    async def down() -> None:  # server Syncthing -> desktop
        while True:
            data = await reader.read(CHUNK)
            if not data:
                return
            await ws.send_bytes(data)

    tasks: list[asyncio.Task] = []
    try:
        await ws.accept()  # inside the try: a pipe that fails to open still gives its place back and closes Syncthing's side
        logger.info("Sync pipe opened for %s", computer.get("name"))
        tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        with contextlib.suppress(Exception):
            writer.close()
        with contextlib.suppress(Exception, WebSocketDisconnect):
            await ws.close()
        _open[cid] = max(0, _open.get(cid, 1) - 1)
        logger.info("Sync pipe closed for %s", computer.get("name"))
