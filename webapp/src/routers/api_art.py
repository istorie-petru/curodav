"""Art over /api/v1/media/art for the phone Media app: the pictures, boards, related pictures and saving a new one.
Reading needs read:media, saving write:media.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from .. import api_contract, art, art_edit, clock, modules, user_profile
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies_media
from ..api_models import art as m
from ..api_models.common import Nothing, Uid
from ..deps import get_db

router = api_contract.router("/api/v1/media/art")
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
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("", response_model=m.ArtCollection, operation_id="artCollection")
def collection(sensitive: bool = False, since: str = Query("", description="A cursor from an earlier answer: only what changed since then"), conn=Depends(_ready), token=Read):
    """Every picture and board, with the keywords, categories, graph rules, links, profile and bin. Pictures with a
    keyword marked sensitive are left out unless asked for."""
    shown = art.items(conn, sensitive)
    from .. import list_changes

    kept = list_changes.answer(conn, "art sensitive" if sensitive else "art", shown, "uid", since)
    return {**kept, "boards": art.boards(conn, shown, clock.today()), **art.library(conn, sensitive)}


@router.get("/items/{uid}/image", operation_id="artImage", **api_contract.binary("image/jpeg", page=True))
def image(uid: str, size: int = 0, own: bool = False, conn=Depends(_ready), token=Read):
    """The picture; `size` asks for a smaller copy for walls or for the screen, `own` for this file even when another version is chosen."""
    headers = {"Cache-Control": "private, max-age=31536000"}
    mine = _run(user_profile.art_picture, conn, uid)
    if mine:
        return Response(mine[0], media_type=mine[1], headers=headers)
    if own:
        path, mime = _run(art.own_file, conn, uid)
        return FileResponse(path, media_type=mime, headers=headers)
    if size:
        path = _run(art.thumbnail, conn, uid, size)
        return FileResponse(path, headers=headers)
    path, mime = _run(art.file_of, conn, uid)
    return FileResponse(path, media_type=mime, headers=headers)


@router.get("/items/{uid}/related", response_model=m.ArtRelated, operation_id="artRelated")
def related(uid: str, sensitive: bool = False, conn=Depends(_ready), token=Read):
    return {"items": _run(art.related, art.items(conn, sensitive), uid)}


@router.post("/items", status_code=201, response_model=m.ArtSaved, operation_id="artSave")
async def save(file: UploadFile = File(...), title: str = Form(""), tags: str = Form(""), board: str = Form(""), source_url: str = Form(""),
               conn=Depends(_ready), token=Write):
    """Keeps one picture; `tags` is comma-separated. A picture already kept gains the tags and board."""
    data = await file.read(art.MAX_BYTES + 1)
    uid, new = _run(art.add, conn, data, title=title, tags=tags.split(","), board=board, source_url=source_url)
    return {"uid": uid, "new": new}


def _list(body: dict[str, Any], key: str) -> list[str]:
    value = body.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise HTTPException(422, detail={"error": "invalid", "message": f"{key} is a list of text."})
    return value


@router.patch("/items/{uid}", response_model=Uid, operation_id="artChangeItem")
def change_item(uid: str, body: takes(bodies_media.ArtItemBody), conn=Depends(_ready), token=Write):
    if "tags" in body:
        _list(body, "tags")
    _run(art_edit.change_item, conn, uid, body)
    return {"uid": uid}


@router.post("/bulk", response_model=Nothing, operation_id="artBulk")
def bulk(body: takes(bodies_media.ArtBulkBody), conn=Depends(_ready), token=Write):
    _run(art_edit.bulk, conn, _list(body, "uids"), add=_list(body, "add"), remove=_list(body, "remove"), board=str(body.get("board") or ""),
         delete=body.get("delete") is True)
    return {}


@router.delete("/items/{uid}", response_model=Uid, operation_id="artDeleteItem")
def delete_item(uid: str, forever: bool = False, conn=Depends(_ready), token=Write):
    _run(art_edit.purge if forever else art_edit.trash, conn, uid)
    return {"uid": uid}


@router.post("/items/{uid}/restore", response_model=Uid, operation_id="artRestoreItem")
def restore_item(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.restore, conn, uid)
    return {"uid": uid}


@router.post("/items/{uid}/versions", status_code=201, response_model=Uid, operation_id="artAddVersion")
async def add_version(uid: str, file: UploadFile = File(...), label: str = Form(""), conn=Depends(_ready), token=Write):
    data = await file.read(art.MAX_BYTES + 1)
    return {"uid": _run(art_edit.add_version, conn, uid, data, label)}


@router.put("/items/{uid}/shown", response_model=Uid, operation_id="artShowVersion")
def show_version(uid: str, body: takes(bodies_media.ArtShownBody), conn=Depends(_ready), token=Write):
    _run(art_edit.show_version, conn, uid, str(body.get("version") or uid))
    return {"uid": uid}


@router.delete("/items/{uid}/versions/{version}", response_model=Uid, operation_id="artDetachVersion")
def detach_version(uid: str, version: str, conn=Depends(_ready), token=Write):
    _run(art_edit.detach_version, conn, uid, version)
    return {"uid": uid}


@router.post("/items/{uid}/crop", status_code=201, response_model=Uid, operation_id="artCrop")
def crop(uid: str, body: takes(bodies_media.ArtCropBody), conn=Depends(_ready), token=Write):
    """`{box, target?, board?, width?, show?}`: `box` is left, top, right and bottom as fractions; `target` is a new picture (new) or
    another version of this one (version), which `show` makes the one shown; `width` makes it smaller, in pixels."""
    box = body.get("box")
    if not isinstance(box, list) or not all(isinstance(v, (int, float)) for v in box):
        raise HTTPException(422, detail={"error": "invalid", "message": "box is four numbers."})
    target, width = str(body.get("target") or "new"), body.get("width") or 0
    if not isinstance(width, int):
        raise HTTPException(422, detail={"error": "invalid", "message": "width is a number of pixels."})
    made = _run(art_edit.crop, conn, uid, box, target, str(body.get("board") or ""), width)
    if target == "version" and body.get("show") is True:
        _run(art_edit.show_version, conn, uid, made)
    return {"uid": made}


@router.get("/near-duplicates", response_model=m.ArtNearDuplicates, operation_id="artNearDuplicates")
def near_duplicates(conn=Depends(_ready), token=Read):
    return {"pairs": art_edit.near_duplicates(conn)}


@router.put("/keywords/{name:path}", response_model=m.ArtName, operation_id="artSaveKeyword")
def save_keyword(name: str, body: takes(bodies_media.ArtKeywordBody), conn=Depends(_ready), token=Write):
    return {"name": _run(art_edit.save_keyword, conn, name, body)}


@router.post("/keywords/{name:path}/merge", response_model=m.ArtName, operation_id="artMergeKeyword")
def merge_keyword(name: str, body: takes(bodies_media.ArtMergeBody), conn=Depends(_ready), token=Write):
    return {"name": _run(art_edit.merge_keyword, conn, name, str(body.get("into") or ""))}


@router.delete("/keywords/{name:path}", response_model=Nothing, operation_id="artDeleteKeyword")
def delete_keyword(name: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_keyword, conn, name)
    return {}


@router.put("/categories/{name:path}", response_model=m.ArtName, operation_id="artSaveCategory")
def save_category(name: str, body: takes(bodies_media.ArtCategoryBody), conn=Depends(_ready), token=Write):
    return {"name": _run(art_edit.save_category, conn, name, body)}


@router.delete("/categories/{name:path}", response_model=Nothing, operation_id="artDeleteCategory")
def delete_category(name: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_category, conn, name)
    return {}


@router.post("/rules", status_code=201, response_model=Uid, operation_id="artAddRule")
def add_rule(body: takes(bodies_media.ArtRuleBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.add_rule, conn, body)}


@router.delete("/rules/{uid}", response_model=Nothing, operation_id="artDeleteRule")
def delete_rule(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_rule, conn, uid)
    return {}


@router.post("/boards", status_code=201, response_model=Uid, operation_id="artAddBoard")
def add_board(body: takes(bodies_media.ArtBoardBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_board, conn, "", body)}


@router.patch("/boards/{uid}", response_model=Uid, operation_id="artChangeBoard")
def change_board(uid: str, body: takes(bodies_media.ArtBoardBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_board, conn, uid, body)}


@router.delete("/boards/{uid}", response_model=Nothing, operation_id="artDeleteBoard")
def delete_board(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_board, conn, uid)
    return {}


@router.put("/boards/{uid}/items", response_model=Nothing, operation_id="artBoardItems")
def board_items(uid: str, body: takes(bodies_media.ArtBoardItemsBody), conn=Depends(_ready), token=Write):
    _run(art_edit.board_items, conn, uid, add=_list(body, "add"), remove=_list(body, "remove"), order=_list(body, "order"))
    return {}


@router.post("/links", status_code=201, response_model=Uid, operation_id="artAddLink")
def add_link(body: takes(bodies_media.ArtLinkBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_link, conn, "", body)}


@router.patch("/links/{uid}", response_model=Uid, operation_id="artChangeLink")
def change_link(uid: str, body: takes(bodies_media.ArtLinkBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_link, conn, uid, body)}


@router.put("/links/{uid}/cover", response_model=Uid, operation_id="artLinkCover")
async def link_cover(uid: str, file: UploadFile = File(...), conn=Depends(_ready), token=Write):
    data = await file.read(art.MAX_BYTES + 1)
    _run(art_edit.set_link_cover, conn, uid, data)
    return {"uid": uid}


@router.delete("/links/{uid}", response_model=Nothing, operation_id="artDeleteLink")
def delete_link(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_link, conn, uid)
    return {}


@router.put("/profile", response_model=Nothing, operation_id="artProfile")
def profile(body: takes(bodies_media.ArtProfileBody), conn=Depends(_ready), token=Write):
    _run(art_edit.set_profile, conn, body)
    return {}
