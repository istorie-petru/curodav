"""The bell of the phone apps: the same stored notifications and process list as the web's bell (src/notifications.py).

Any paired app's token may use it, like /api/v1/profile: each app shows the bell, whatever it was paired for.

- GET  /api/v1/notifications                    -> {summary, items, processes}
- POST /api/v1/notifications/read               -> all read, or one with {"id": n}
- POST /api/v1/notifications/clear              -> read ones removed
- POST /api/v1/notifications/processes/clear    -> finished processes removed
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from .. import notifications
from ..api_auth import require_token
from ..deps import get_db

router = APIRouter(prefix="/api/v1/notifications", tags=["api-v1"])


@router.get("")
def everything(conn=Depends(get_db), token=Depends(require_token)):
    return JSONResponse({"summary": notifications.summary(conn), "items": notifications.latest(conn),
                         "processes": notifications.processes(conn)}, headers={"Cache-Control": "no-store"})


@router.post("/read")
def read(body: dict[str, Any] | None = Body(None), conn=Depends(get_db), token=Depends(require_token)):
    ident = (body or {}).get("id")
    notifications.mark_read(conn, int(ident) if isinstance(ident, int) else None)
    return {"ok": True}


@router.post("/clear")
def clear(conn=Depends(get_db), token=Depends(require_token)):
    notifications.clear_read(conn)
    return {"ok": True}


@router.post("/processes/clear")
def clear_processes(conn=Depends(get_db), token=Depends(require_token)):
    notifications.clear_finished(conn)
    return {"ok": True}
