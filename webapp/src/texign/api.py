"""/api/v1/documents: building documents and Texign's recipes, themes and defaults.

Reading needs `read:notes` (recipes, being files, `read:files`); building or changing anything needs `read:notes` and `write:files`.
"""

from __future__ import annotations


from fastapi import Body, Depends, HTTPException, Request

from .. import api_contract, access_tokens, api_activity
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies
from ..api_models import documents as m
from ..api_write import EditError
from ..deps import get_db
from . import service

router = api_contract.router("/api/v1/documents")
_STATUS = {"not_found": 404, "invalid": 422, "forbidden": 403}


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


@router.post("", status_code=202, response_model=m.DocumentJob, operation_id="documentsBuild")
def build(request: Request, body: takes(bodies.DocumentBody), conn=Depends(get_db), token=Depends(_writer)):
    """Body: a spec, or {"text": "--article a.md --tag x"}, or {"recipe": name, ...changes}."""
    data = dict(body)
    return _run(conn, token, request, service.build, data, str(data.pop("recipe", "") or ""))


@router.post("/check", response_model=m.DocumentChecks, operation_id="documentsCheck")
def check(request: Request, body: takes(bodies.DocumentBody), conn=Depends(get_db), token=Depends(require("read:notes"))):
    """What to fix before building (unknown sources, missing notes, figures without captions, skipped headings) and the length."""
    data = dict(body)
    return _run(conn, token, request, service.check, data, str(data.pop("recipe", "") or ""))


@router.get("/front", response_model=m.DocumentFrontAnswer, operation_id="documentsFront")
def front(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.front)


@router.patch("/front", response_model=m.DocumentFrontAnswer, operation_id="documentsChangeFront")
def change_front(request: Request, body: takes(bodies.DocumentFrontBody), conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.change_front, body)


@router.get("/jobs", response_model=m.DocumentJobs, operation_id="documentsBuilds")
def builds(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.builds)


@router.get("/jobs/{job_id}", response_model=m.DocumentJob, operation_id="documentsJob")
def job(request: Request, job_id: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.job, job_id)


@router.get("/options", response_model=m.DocumentOptions, operation_id="documentsOptions")
def options(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _run(conn, token, request, service.options)


@router.patch("/settings", response_model=m.DocumentDefaultsAnswer, operation_id="documentsChangeSettings")
def change_settings(request: Request, body: takes(bodies.DocumentChoicesBody), conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.change_settings, body)


@router.put("/themes/{name}", response_model=m.DocumentThemeSaved, operation_id="documentsSaveTheme")
def save_theme(request: Request, name: str, body: takes(bodies.DocumentThemeBody), conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.save_theme, name, body.get("colors") or {}, str(body.get("base") or "texign"))


@router.delete("/themes/{name}", response_model=m.DocumentDeleted, operation_id="documentsDeleteTheme")
def delete_theme(request: Request, name: str, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.delete_theme, name)


@router.get("/recipes", response_model=m.DocumentRecipes, operation_id="documentsRecipes")
def recipes(request: Request, conn=Depends(get_db), token=Depends(require("read:files"))):
    return _run(conn, token, request, service.recipes)


@router.put("/recipes/{name}", response_model=m.DocumentRecipe, operation_id="documentsSaveRecipe")
def save_recipe(request: Request, name: str, body: takes(bodies.DocumentSpecBody), conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.save_recipe, name, body)


@router.delete("/recipes/{name}", response_model=m.DocumentDeleted, operation_id="documentsDeleteRecipe")
def delete_recipe(request: Request, name: str, conn=Depends(get_db), token=Depends(_writer)):
    return _run(conn, token, request, service.delete_recipe, name)
