"""Reading Teaching over /api/v1/teaching: the overview, one class, the notes its lessons link and worksheet designs. Needs
read:teaching; answers 404 while the Teaching module is off.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from .. import api_contract, access_tokens, api_activity, api_teaching, modules, teaching
from ..api_auth import require
from ..api_models import teaching as m
from ..api_write import EditError
from ..deps import get_db

router = api_contract.router("/api/v1/teaching")
Read = Depends(require("read:teaching"))
_STATUS = {"not_found": 404, "invalid": 422}


def _run(request: Request, conn, token, fn, *args, **kwargs):
    if not modules.is_enabled(teaching.MODULE):
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "Teaching is turned off"})
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "GET", request.url.path))
    try:
        return fn(conn, *args, **kwargs)
    except EditError as exc:
        raise HTTPException(status_code=_STATUS.get(exc.code, 422), detail={"error": exc.code, "message": str(exc)}) from None


@router.get("", response_model=m.TeachingOverview, operation_id="teachingOverview")
def overview(request: Request, conn=Depends(get_db), token=Read):
    return _run(request, conn, token, api_teaching.overview)


@router.get("/courses/{uid}", response_model=m.TeachingCourseDetail, operation_id="teachingCourse")
def course(request: Request, uid: str, month: str = "", conn=Depends(get_db), token=Read):
    """One class; `month` (YYYY-MM) picks the lessons listed, this month by default."""
    return _run(request, conn, token, api_teaching.course, uid, month)


@router.get("/plans", response_model=m.TeachingPlans, operation_id="teachingPlans")
def plans(request: Request, q: str = "", tag: str = "", conn=Depends(get_db), token=Read):
    return {"items": _run(request, conn, token, api_teaching.plans, q=q, tag=tag)}


@router.get("/worksheets", response_model=m.TeachingWorksheets, operation_id="teachingWorksheets")
def worksheets(request: Request, conn=Depends(get_db), token=Read):
    return {"items": _run(request, conn, token, api_teaching.worksheets)}
