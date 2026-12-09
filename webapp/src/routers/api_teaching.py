"""Reading Teaching over /api/v1/teaching: the overview, one class, lesson plans, the question bank and worksheet designs. Needs
read:teaching; answers 404 while the Teaching module is off.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .. import access_tokens, api_activity, api_teaching, modules, teaching
from ..api_auth import require
from ..api_write import EditError
from ..deps import get_db

router = APIRouter(prefix="/api/v1/teaching", tags=["api-v1"])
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


@router.get("")
def overview(request: Request, conn=Depends(get_db), token=Read):
    return _run(request, conn, token, api_teaching.overview)


@router.get("/courses/{uid}")
def course(request: Request, uid: str, month: str = "", conn=Depends(get_db), token=Read):
    """One class; `month` (YYYY-MM) picks the lessons listed, this month by default."""
    return _run(request, conn, token, api_teaching.course, uid, month)


@router.get("/plans")
def plans(request: Request, q: str = "", tag: str = "", keyword: str = "", conn=Depends(get_db), token=Read):
    return {"items": _run(request, conn, token, api_teaching.plans, q=q, tag=tag, keyword=keyword)}


@router.get("/questions")
def questions(request: Request, q: str = "", type: str = "", keyword: list[str] = Query(default=[]), conn=Depends(get_db), token=Read):
    return {"items": _run(request, conn, token, api_teaching.questions, q=q, qtype=type, keywords=keyword)}


@router.get("/worksheets")
def worksheets(request: Request, conn=Depends(get_db), token=Read):
    return {"items": _run(request, conn, token, api_teaching.worksheets)}
