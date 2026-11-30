"""Art over /api/v1/media/art for the phone Media app: the pictures, boards, related pictures and saving a new one.
Reading needs read:media, saving write:media.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import art, clock, modules
from ..api_auth import require
from ..deps import get_db

router = APIRouter(prefix="/api/v1/media/art", tags=["api-v1"])
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))


def _ready(conn=Depends(get_db)):
    if not modules.is_enabled(art.MODULE_KEY):
        raise HTTPException(404, detail={"error": "not_found", "message": "The Library is switched off on this server."})
    return conn


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such picture."}) from None
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("")
def collection(sensitive: bool = False, conn=Depends(_ready), token=Read):
    """Every picture and board. Pictures with a tag marked sensitive are left out unless asked for."""
    shown = art.items(conn, sensitive)
    return {"items": shown, "boards": art.boards(conn, shown, clock.today())}


@router.get("/items/{uid}/image")
def image(uid: str, size: int = 0, conn=Depends(_ready), token=Read):
    """The picture; `size` asks for a smaller copy for walls or for the screen."""
    headers = {"Cache-Control": "private, max-age=31536000"}
    if size:
        path = _run(art.thumbnail, conn, uid, size)
        return FileResponse(path, headers=headers)
    path, mime = _run(art.file_of, conn, uid)
    return FileResponse(path, media_type=mime, headers=headers)


@router.get("/items/{uid}/related")
def related(uid: str, sensitive: bool = False, conn=Depends(_ready), token=Read):
    return {"items": _run(art.related, art.items(conn, sensitive), uid)}


@router.post("/items", status_code=201)
async def save(file: UploadFile = File(...), title: str = Form(""), tags: str = Form(""), board: str = Form(""), source_url: str = Form(""),
               conn=Depends(_ready), token=Write):
    """Keeps one picture; `tags` is comma-separated. A picture already kept gains the tags and board."""
    data = await file.read(art.MAX_BYTES + 1)
    uid, new = _run(art.add, conn, data, title=title, tags=tags.split(","), board=board, source_url=source_url)
    return {"uid": uid, "new": new}
