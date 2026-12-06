"""The picture collection for the web page's picker (the same calls as /api/v1/images, behind the session login).

Feature document: curodav-notes/documentation/audit-images-pineart-2026-12-05.md
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from .. import art_images
from ..deps import get_db
from .api_images import _run

router = APIRouter(prefix="/picker", tags=["picker"])


@router.get("/list")
def pictures(q: str = "", album: str = "", cursor: str = "", limit: int = 60, fit: float = 0, conn=Depends(get_db)):
    return _run(art_images.page, conn, q, album, cursor, limit, False, fit)


@router.get("/albums")
def albums(conn=Depends(get_db)):
    return {"albums": art_images.albums(conn, False)}


@router.get("/{uid}")
def rendition(uid: str, w: int = 480, conn=Depends(get_db)):
    return FileResponse(_run(art_images.rendition, conn, uid, w, False), media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000"})
