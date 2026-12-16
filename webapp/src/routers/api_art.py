"""Art over /api/v1/media/art for the phone Media app: the pictures, boards, related pictures and saving a new one.
Reading needs read:media, saving write:media.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from .. import art, art_edit, clock, modules, user_profile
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
    """Every picture and board, with the keywords, categories, graph rules, links, profile and bin. Pictures with a
    keyword marked sensitive are left out unless asked for."""
    shown = art.items(conn, sensitive)
    return {"items": shown, "boards": art.boards(conn, shown, clock.today()), **art.library(conn, sensitive)}


@router.get("/items/{uid}/image")
def image(uid: str, size: int = 0, conn=Depends(_ready), token=Read):
    """The picture; `size` asks for a smaller copy for walls or for the screen."""
    headers = {"Cache-Control": "private, max-age=31536000"}
    mine = _run(user_profile.art_picture, conn, uid)
    if mine:
        return Response(mine[0], media_type=mine[1], headers=headers)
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


Fields = Annotated[dict[str, Any], Body()]


def _list(body: dict[str, Any], key: str) -> list[str]:
    value = body.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise HTTPException(422, detail={"error": "invalid", "message": f"{key} is a list of text."})
    return value


@router.patch("/items/{uid}")
def change_item(uid: str, body: Fields, conn=Depends(_ready), token=Write):
    if "tags" in body:
        _list(body, "tags")
    _run(art_edit.change_item, conn, uid, body)
    return {"uid": uid}


@router.post("/bulk")
def bulk(body: Fields, conn=Depends(_ready), token=Write):
    _run(art_edit.bulk, conn, _list(body, "uids"), add=_list(body, "add"), remove=_list(body, "remove"), board=str(body.get("board") or ""),
         delete=body.get("delete") is True)
    return {}


@router.delete("/items/{uid}")
def delete_item(uid: str, forever: bool = False, conn=Depends(_ready), token=Write):
    _run(art_edit.purge if forever else art_edit.trash, conn, uid)
    return {"uid": uid}


@router.post("/items/{uid}/restore")
def restore_item(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.restore, conn, uid)
    return {"uid": uid}


@router.post("/items/{uid}/versions", status_code=201)
async def add_version(uid: str, file: UploadFile = File(...), label: str = Form(""), conn=Depends(_ready), token=Write):
    data = await file.read(art.MAX_BYTES + 1)
    return {"uid": _run(art_edit.add_version, conn, uid, data, label)}


@router.put("/items/{uid}/shown")
def show_version(uid: str, body: Fields, conn=Depends(_ready), token=Write):
    _run(art_edit.show_version, conn, uid, str(body.get("version") or uid))
    return {"uid": uid}


@router.delete("/items/{uid}/versions/{version}")
def detach_version(uid: str, version: str, conn=Depends(_ready), token=Write):
    _run(art_edit.detach_version, conn, uid, version)
    return {"uid": uid}


@router.post("/items/{uid}/crop", status_code=201)
def crop(uid: str, body: Fields, conn=Depends(_ready), token=Write):
    box = body.get("box")
    if not isinstance(box, list) or not all(isinstance(v, (int, float)) for v in box):
        raise HTTPException(422, detail={"error": "invalid", "message": "box is four numbers."})
    return {"uid": _run(art_edit.crop, conn, uid, box, str(body.get("target") or "new"), str(body.get("board") or ""))}


@router.get("/near-duplicates")
def near_duplicates(conn=Depends(_ready), token=Read):
    return {"pairs": art_edit.near_duplicates(conn)}


@router.put("/keywords/{name}")
def save_keyword(name: str, body: Fields, conn=Depends(_ready), token=Write):
    return {"name": _run(art_edit.save_keyword, conn, name, body)}


@router.post("/keywords/{name}/merge")
def merge_keyword(name: str, body: Fields, conn=Depends(_ready), token=Write):
    return {"name": _run(art_edit.merge_keyword, conn, name, str(body.get("into") or ""))}


@router.delete("/keywords/{name}")
def delete_keyword(name: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_keyword, conn, name)
    return {}


@router.put("/categories/{name}")
def save_category(name: str, body: Fields, conn=Depends(_ready), token=Write):
    return {"name": _run(art_edit.save_category, conn, name, body)}


@router.delete("/categories/{name}")
def delete_category(name: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_category, conn, name)
    return {}


@router.post("/rules", status_code=201)
def add_rule(body: Fields, conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.add_rule, conn, body)}


@router.delete("/rules/{uid}")
def delete_rule(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_rule, conn, uid)
    return {}


@router.post("/boards", status_code=201)
def add_board(body: Fields, conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_board, conn, "", body)}


@router.patch("/boards/{uid}")
def change_board(uid: str, body: Fields, conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_board, conn, uid, body)}


@router.delete("/boards/{uid}")
def delete_board(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_board, conn, uid)
    return {}


@router.put("/boards/{uid}/items")
def board_items(uid: str, body: Fields, conn=Depends(_ready), token=Write):
    _run(art_edit.board_items, conn, uid, add=_list(body, "add"), remove=_list(body, "remove"), order=_list(body, "order"))
    return {}


@router.post("/links", status_code=201)
def add_link(body: Fields, conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_link, conn, "", body)}


@router.patch("/links/{uid}")
def change_link(uid: str, body: Fields, conn=Depends(_ready), token=Write):
    return {"uid": _run(art_edit.save_link, conn, uid, body)}


@router.put("/links/{uid}/cover")
async def link_cover(uid: str, file: UploadFile = File(...), conn=Depends(_ready), token=Write):
    data = await file.read(art.MAX_BYTES + 1)
    _run(art_edit.set_link_cover, conn, uid, data)
    return {"uid": uid}


@router.delete("/links/{uid}")
def delete_link(uid: str, conn=Depends(_ready), token=Write):
    _run(art_edit.delete_link, conn, uid)
    return {}


@router.put("/profile")
def profile(body: Fields, conn=Depends(_ready), token=Write):
    _run(art_edit.set_profile, conn, body)
    return {}
