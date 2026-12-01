"""The explorer's book editing: table cells, the bulk bar and its windows, and reviewing details found online."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import book_find, db, library_edit, media, tags
from ..deps import get_db, templates

router = APIRouter(prefix="/explorer/books", tags=["explorer"])

FIELD_NAMES = {"title": "Title", "subtitle": "Subtitle", "author": "Author", "year": "Year", "publisher": "Publisher", "isbn": "ISBN", "cover": "Cover"}


def _uids(value) -> list[str]:
    items = value.split(",") if isinstance(value, str) else value if isinstance(value, list) else []
    return [str(u) for u in items if u][: library_edit.MOST]


def _answer(conn, undo: dict) -> JSONResponse:
    """What the page needs after a change: how to undo it, and each changed book as it is now."""
    return JSONResponse({"ok": True, "undo": undo, "rows": {uid: library_edit.row_of(conn, uid) for uid in undo}})


def _apply(conn, change) -> JSONResponse:
    try:
        return _answer(conn, change())
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.get("/row")
def one_row(uid: str, conn=Depends(get_db)):
    row = library_edit.row_of(conn, uid)
    if row is None:
        raise HTTPException(404)
    return row


@router.post("/apply")
async def apply_changes(request: Request, conn=Depends(get_db)):
    payload = await request.json()
    changes = payload.get("changes")
    if not isinstance(changes, dict) or not all(isinstance(v, dict) for v in changes.values()):
        return JSONResponse({"error": "Nothing to change"}, status_code=400)
    # A cover is only taken away here (undoing one found online); covers arrive through the review window or the cover window.
    changes = {uid: {f: v for f, v in fields.items() if f != "cover" or v == ""} for uid, fields in changes.items()}
    return _apply(conn, lambda: library_edit.apply(conn, changes))


@router.post("/tidy")
async def tidy(request: Request, conn=Depends(get_db)):
    uids = _uids((await request.json()).get("uids"))
    return _apply(conn, lambda: library_edit.apply(conn, library_edit.tidy_changes(conn, uids)))


@router.post("/swap")
async def swap(request: Request, conn=Depends(get_db)):
    uids = _uids((await request.json()).get("uids"))
    return _apply(conn, lambda: library_edit.apply(conn, library_edit.swap_changes(conn, uids)))


@router.get("/set")
def set_modal(request: Request, uids: str = "", conn=Depends(get_db)):
    keep = [{"uid": "", "name": "Leave as it is"}]
    spaces = library_edit.space_names(conn)
    return templates.TemplateResponse("library_set_fields_modal.html", {
        "request": request, "count": len(_uids(uids)),
        "types": keep + [{"uid": k, "name": v} for k, v in db.type_options(conn, db.CITATION_TYPES)],
        "statuses": keep + [{"uid": k or "none", "name": v} for k, v in media.status_options("read")],
        "spaces": keep + [{"uid": s, "name": s} for s in spaces]})


@router.get("/find")
def find_modal(request: Request, uids: str = ""):
    return templates.TemplateResponse("library_find_modal.html", {"request": request, "uids": _uids(uids)})


@router.get("/find/one")
def find_one(request: Request, uid: str, conn=Depends(get_db)):
    found = book_find.find(conn, uid)
    if found is None:
        raise HTTPException(404)
    return templates.TemplateResponse("_library_found.html", {"request": request, "found": found, "results": book_find.proposals(found), "names": FIELD_NAMES})


@router.get("/found")
def found_modal(request: Request, conn=Depends(get_db)):
    waiting = [{"found": f, "results": book_find.proposals(f)} for f in book_find.waiting(conn)]
    return templates.TemplateResponse("library_find_modal.html", {"request": request, "uids": [], "stored": waiting, "total": book_find.waiting_count(conn), "names": FIELD_NAMES})


@router.post("/found/dismiss")
async def found_dismiss(request: Request, conn=Depends(get_db)):
    book_find.settle(conn, _uids((await request.json()).get("uids")))
    return JSONResponse({"ok": True})


@router.post("/find/apply")
async def find_apply(request: Request, conn=Depends(get_db)):
    picks = (await request.json()).get("picks")
    if not isinstance(picks, dict) or not all(isinstance(v, dict) for v in picks.values()):
        return JSONResponse({"error": "Nothing to apply"}, status_code=400)
    picks = {uid: {f: str(v) for f, v in fields.items()} for uid, fields in picks.items()}
    return _apply(conn, lambda: book_find.apply(conn, picks))
