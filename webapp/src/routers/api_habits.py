"""Making, changing, archiving and pausing habits over /api/v1/habits (reading and logging days are in api_v1). Needs
write:calendar, as tasks do.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Request

from .. import api_contract, access_tokens, api_activity, api_habits, api_write
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies
from ..api_models import organiser as m
from ..deps import get_db

router = api_contract.router("/api/v1/habits")
Write = Depends(require("write:calendar"))
_STATUS = {"not_found": 404, "invalid": 422, "conflict": 409, "forbidden": 403}


def _edit(request: Request, conn, token, method: str, run, *args, **kwargs):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, method, request.url.path))
    try:
        return run(*args, **kwargs)
    except api_write.EditError as exc:
        raise HTTPException(status_code=_STATUS.get(exc.code, 422), detail={"error": exc.code, "message": str(exc)}) from None


@router.post("", status_code=201, response_model=m.HabitSaved, operation_id="habitCreate")
def create(request: Request, body: takes(bodies.HabitBody), conn=Depends(get_db), token=Write):
    """{"title", "repeat": {"every": "day"}, "target", "unit", "avoid", "icon", "color", "reminder_time", "tags"}."""
    return _edit(request, conn, token, "POST", api_habits.save_habit, conn, fields=body)


@router.patch("/{uid}", response_model=m.HabitSaved, operation_id="habitChange")
def change(request: Request, uid: str, body: takes(bodies.HabitBody), conn=Depends(get_db), token=Write):
    """Any of the create fields, and "archived": true to stop tracking it (false brings it back)."""
    return _edit(request, conn, token, "PATCH", api_habits.save_habit, conn, uid=uid, fields=body)


@router.post("/{uid}/pause", response_model=m.HabitDetail, operation_id="habitPause")
def pause(request: Request, uid: str, body: takes(bodies.HabitPauseBody), conn=Depends(get_db), token=Write):
    """{"start": "2026-12-20", "end": "2026-12-27"}; start defaults to today."""
    return _edit(request, conn, token, "POST", api_habits.pause, conn, uid, body)


@router.post("/{uid}/resume", response_model=m.HabitDetail, operation_id="habitResume")
def resume(request: Request, uid: str, conn=Depends(get_db), token=Write):
    return _edit(request, conn, token, "POST", api_habits.resume, conn, uid)
