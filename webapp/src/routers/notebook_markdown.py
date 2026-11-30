"""What the Notebook's raw (Markdown) editor asks the server: the names a note's Markdown uses, and generated text for the
citations typed into it. Mounted before the notebook router, whose /{uid} would catch these addresses.

Plan: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/5-build-plan.md, step 4.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from .. import api_endnotes, citation_handles, notebook_markdown_names
from ..deps import get_db

router = APIRouter(prefix="/notebook/markdown", tags=["notebook-markdown"])


@router.get("/names")
def names(conn=Depends(get_db)):
    """Note titles, glossary terms, contacts, tasks, events and citation handles, each by id."""
    found = notebook_markdown_names.from_db(conn)
    return JSONResponse({"notes": found.notes, "entries": found.entries, "contacts": found.contacts, "tasks": found.tasks,
                         "events": found.events, "handles": found.handles})


@router.post("/citations")
async def citations(request: Request, conn=Depends(get_db)):
    """The note's endnote markers in reading order; pending citations come back generated (Ibid. and op. cit. by their place)."""
    body = await request.json()
    markers = body.get("markers") if isinstance(body, dict) else None
    if not isinstance(markers, list) or not all(isinstance(m, dict) for m in markers):
        return JSONResponse({"field": "markers", "message": "markers must be a list"}, status_code=400)
    clean = [{str(k): str(v) for k, v in m.items()} for m in markers]
    return JSONResponse({"markers": api_endnotes.resolve_markers(conn, clean)})


@router.post("/handle")
async def handle(request: Request, conn=Depends(get_db)):
    """The handle a source is cited by, made now if this is its first citation."""
    body = await request.json()
    ref = body.get("ref") if isinstance(body, dict) else None
    if not isinstance(ref, str) or not ref.strip():
        return JSONResponse({"field": "ref", "message": "ref must name a library source"}, status_code=400)
    made = citation_handles.ensure(conn, ref.strip())
    if not made:
        return JSONResponse({"field": "ref", "message": "No library source has that id"}, status_code=404)
    return JSONResponse({"handle": made})
