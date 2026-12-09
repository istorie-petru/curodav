"""/api/v1/documents: building documents and Texign's recipes, themes and defaults.

Reading needs `read:notes` (recipes, being files, `read:files`); building or changing anything needs `read:notes` and `write:files`.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import access_tokens, api_activity
from ..api_auth import require
from ..api_write import EditError
from ..deps import get_db
from . import service

router = APIRouter(prefix="/api/v1/documents", tags=["api-v1"])
_STATUS = {"not_found": 404, "invalid": 422, "forbidden": 403}
Payload = Annotated[dict[str, Any], Body()]


def _run(conn, token: dict, request: Request, call, *args):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))
    try:
        return call(conn, *args)
    except EditError as exc:
        raise HTTPException(_STATUS.get(exc.code, 400), detail={"error": exc.code, "message": str(exc)}) from None


def _writer(token: dict = Depends(require("write:files"))) -> dict:
    if not access_tokens.has_scope(token, "read:notes"):
        raise HTTPException(403, detail={"error": "forbidden", "message": "This needs the read:notes scope too"})
    return token


@router.post("", status_code=202)
def build(request: Request, body: Payload, conn=Depends(get_db), token=Depends(_writer)):
    """Body: a spec, or {"text": "--article a.md --tag x"}, or {"recipe": name, ...changes}."""
    data = dict(body)
    return _run(conn, token, request, service.build, data, str(data.pop("recipe", "") or ""))


@router.post("/check")
def check(request: Request, body: Payload, conn=Depends(get_db), token=Depends(require("read:notes"))):
    """What to fix before building (unknown sources, missing notes, figures without captions, skipped headings) and the length."""
    data = dict(body)
    return _run(conn, token, request, service.check, data, str(data.pop("recipe", "") or ""))


@router.get("/front")
def front(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.front)


@router.patch("/front")
def change_front(request: Request, body: Payload, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.change_front, body)


@router.get("/jobs")
def builds(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.builds)


@router.get("/jobs/{job_id}")
def job(request: Request, job_id: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.job, job_id)


@router.get("/options")
def options(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.options)


@router.patch("/settings")
def change_settings(request: Request, body: Payload, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.change_settings, body)


@router.put("/themes/{name}")
def save_theme(request: Request, name: str, body: Payload, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.save_theme, name, body.get("colors") or {}, str(body.get("base") or "texign"))


@router.delete("/themes/{name}")
def delete_theme(request: Request, name: str, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.delete_theme, name)


@router.get("/recipes")
def recipes(request: Request, conn=Depends(get_db), token=Depends(require("read:files"))):
    return _run(conn, token, request, service.recipes)


@router.put("/recipes/{name}")
def save_recipe(request: Request, name: str, body: Payload, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.save_recipe, name, body)


@router.delete("/recipes/{name}")
def delete_recipe(request: Request, name: str, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.delete_recipe, name)
