"""The explorer's book editing: table cells and the bulk bar (Tidy, Swap, Undo). Set details and Find details online left with the
Library (5.9.0): Plack's library care does both."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import library_edit
from ..deps import get_db

router = APIRouter(prefix="/explorer/books", tags=["explorer"])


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
