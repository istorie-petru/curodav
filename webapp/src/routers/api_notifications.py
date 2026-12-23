"""The bell of the phone apps: the same stored notifications and process list as the web's bell (src/notifications.py).

Any paired app's token may use it, like /api/v1/profile: each app shows the bell, whatever it was paired for.

- GET  /api/v1/notifications                    -> {summary, items, processes}
- POST /api/v1/notifications/read               -> all read, or one with {"id": n}
- POST /api/v1/notifications/clear              -> read ones removed
- POST /api/v1/notifications/processes/clear    -> finished processes removed
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends
from fastapi.responses import JSONResponse

from .. import api_contract, notifications
from ..api_auth import require_token
from ..api_contract import takes
from ..api_models import bodies
from ..api_models.common import Ok
from ..api_models.organiser import Notifications
from ..deps import get_db

router = api_contract.router("/api/v1/notifications")


@router.get("", response_model=Notifications, operation_id="notificationsEverything")
def everything(conn=Depends(get_db), token=Depends(require_token)):
    return JSONResponse({"summary": notifications.summary(conn), "items": notifications.latest(conn),
                         "processes": notifications.processes(conn)}, headers={"Cache-Control": "no-store"})


@router.post("/read", response_model=Ok, operation_id="notificationsRead")
def read(body: takes(bodies.NotificationReadBody, optional=True) = None, conn=Depends(get_db), token=Depends(require_token)):
    ident = (body or {}).get("id")
    notifications.mark_read(conn, int(ident) if isinstance(ident, int) else None)
    return {"ok": True}


@router.post("/clear", response_model=Ok, operation_id="notificationsClear")
def clear(conn=Depends(get_db), token=Depends(require_token)):
    notifications.clear_read(conn)
    return {"ok": True}


@router.post("/processes/clear", response_model=Ok, operation_id="notificationsClearProcesses")
def clear_processes(conn=Depends(get_db), token=Depends(require_token)):
    notifications.clear_finished(conn)
    return {"ok": True}
