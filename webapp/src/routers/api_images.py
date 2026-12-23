"""The picture collection for every app: a paged list, albums, renditions, upload and slots (a copy of a picture where another
feature keeps its own). Reading needs read:images and writing write:images; the broader media scopes of older apps also work.
Not tied to the Library switch.

Feature document: curodav-notes/documentation/audit-images-pineart-2026-12-05.md
"""

from __future__ import annotations


from fastapi import Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import api_contract, art, art_images
from ..api_auth import require_any
from ..api_contract import takes
from ..api_models import bodies
from ..api_models import images as m
from ..api_models.art import ArtSaved
from ..deps import get_db

router = api_contract.router("/api/v1/images")
Read = Depends(require_any("read:images", "read:media"))
Write = Depends(require_any("write:images", "write:media"))


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such picture."}) from None
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("", response_model=m.ImagePage, operation_id="imagesList")
def pictures(q: str = "", album: str = "", cursor: str = "", limit: int = 60, sensitive: bool = False, fit: float = 0, conn=Depends(get_db), token=Read):
    """A page of pictures, newest first; `fit` (width over height) keeps those that suit that shape. Pictures with a sensitive keyword are left out unless asked for."""
    return _run(art_images.page, conn, q, album, cursor, limit, sensitive, fit)


@router.get("/albums", response_model=m.ImageAlbums, operation_id="imagesAlbums")
def albums(sensitive: bool = False, conn=Depends(get_db), token=Read):
    return {"albums": art_images.albums(conn, sensitive)}


@router.get("/{uid}", operation_id="imagesFile", **api_contract.binary("image/webp"))
def rendition(uid: str, w: int = 480, sensitive: bool = False, conn=Depends(get_db), token=Read):
    """The picture as WebP, as wide as the next step of 160, 480, 960, 1600 or 2400 above `w`."""
    return FileResponse(_run(art_images.rendition, conn, uid, w, sensitive), media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000"})


@router.post("", status_code=201, response_model=ArtSaved, operation_id="imagesUpload")
async def upload(file: UploadFile = File(...), title: str = Form(""), album: str = Form(""), conn=Depends(get_db), token=Write):
    """Keeps one picture, once however often it is sent; `album` is a board filled by hand."""
    data = await file.read(art.MAX_BYTES + 1)
    uid, new = _run(art.add, conn, data, title=title, board=album)
    return {"uid": uid, "new": new}


@router.put("/slots/{kind}/{target:path}", response_model=m.ImageSlot, operation_id="imagesSlot")
def slot(kind: str, target: str, body: takes(bodies.ImageSlotBody), conn=Depends(get_db), token=Write):
    """Copies a picture to where `kind` (profile, contact, banner, cover, playlist) keeps its own, cut to `box` (left, top, right, bottom as
    fractions) or the middle. `target` is the avatar or banner of the profile, a contact, page, entry or playlist uid; empty for Home's banner."""
    box = body.get("box")
    if box is not None and not (isinstance(box, list) and all(isinstance(v, (int, float)) for v in box)):
        raise HTTPException(422, detail={"error": "invalid", "message": "box is four numbers."})
    uid = body.get("uid")
    if not isinstance(uid, str) or not uid:
        raise HTTPException(422, detail={"error": "invalid", "message": "uid names the picture."})
    _run(art_images.set_slot, conn, kind, target, uid, box)
    return {"kind": kind, "target": target, "uid": uid}
