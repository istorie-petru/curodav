"""Pineart in the browser: its one page and the reads and writes its script makes, signed in by the normal session. The
screens are Pineart's own, built from tools/pineart-web. Feature document: curodav-notes/documentation/features/web-pineart.md
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from .. import art, art_edit, clock, user_profile, web_themes
from ..deps import get_db, templates

router = APIRouter(prefix="/pineart", tags=["pineart"])
Fields = Annotated[dict[str, Any], Body()]


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, "That is no longer here.") from None
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from None


def _list(body: dict[str, Any], key: str) -> list[str]:
    value = body.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise HTTPException(422, f"{key} is a list of text.")
    return value


def _done(uid: str = "") -> dict[str, str]:
    return {"uid": uid}


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("pineart.html", {"request": request, "themes": web_themes.choices(request)})


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/data")
def collection(conn=Depends(get_db)):
    shown = art.items(conn, True)  # the page itself keeps sensitive pictures out of ordinary browsing
    return {"items": shown, "boards": art.boards(conn, shown, clock.today()), **art.library(conn)}


@router.get("/image/{uid}")
def image(uid: str, size: int = 0, own: bool = False, conn=Depends(get_db)):
    """The picture; `size` asks for a smaller copy, `own` for this file even when another version is chosen."""
    headers = {"Cache-Control": "private, max-age=31536000"}
    mine = _run(user_profile.art_picture, conn, uid)
    if mine:
        return Response(mine[0], media_type=mine[1], headers=headers)
    if own:
        path, mime = _run(art.own_file, conn, uid)
        return FileResponse(path, media_type=mime, headers=headers)
    if size:
        return FileResponse(_run(art.thumbnail, conn, uid, size), headers=headers)
    path, mime = _run(art.file_of, conn, uid)
    return FileResponse(path, media_type=mime, headers=headers)


@router.get("/near-duplicates")
def near_duplicates(conn=Depends(get_db)):
    return {"pairs": art_edit.near_duplicates(conn)}


@router.post("/items", status_code=201)
async def save(file: UploadFile = File(...), title: str = Form(""), tags: str = Form(""), board: str = Form(""), conn=Depends(get_db)):
    data = await file.read(art.MAX_BYTES + 1)
    uid, new = _run(art.add, conn, data, title=title, tags=tags.split(","), board=board)
    return {"uid": uid, "new": new}


@router.post("/bulk")
def bulk(body: Fields, conn=Depends(get_db)):
    _run(art_edit.bulk, conn, _list(body, "uids"), add=_list(body, "add"), remove=_list(body, "remove"), board=str(body.get("board") or ""),
         delete=body.get("delete") is True)
    return _done()


@router.post("/items/{uid}")
def change_item(uid: str, body: Fields, conn=Depends(get_db)):
    if "tags" in body:
        _list(body, "tags")
    _run(art_edit.change_item, conn, uid, body)
    return _done(uid)


@router.post("/items/{uid}/delete")
def delete_item(uid: str, body: Fields, conn=Depends(get_db)):
    _run(art_edit.purge if body.get("forever") is True else art_edit.trash, conn, uid)
    return _done(uid)


@router.post("/items/{uid}/restore")
def restore_item(uid: str, conn=Depends(get_db)):
    _run(art_edit.restore, conn, uid)
    return _done(uid)


@router.post("/items/{uid}/versions", status_code=201)
async def add_version(uid: str, file: UploadFile = File(...), conn=Depends(get_db)):
    data = await file.read(art.MAX_BYTES + 1)
    return _done(_run(art_edit.add_version, conn, uid, data, ""))


@router.post("/items/{uid}/shown")
def show_version(uid: str, body: Fields, conn=Depends(get_db)):
    _run(art_edit.show_version, conn, uid, str(body.get("version") or uid))
    return _done(uid)


@router.post("/items/{uid}/versions/detach")
def detach_version(uid: str, body: Fields, conn=Depends(get_db)):
    _run(art_edit.detach_version, conn, uid, str(body.get("version") or ""))
    return _done(uid)


@router.post("/items/{uid}/crop", status_code=201)
def crop(uid: str, body: Fields, conn=Depends(get_db)):
    box = body.get("box")
    if not isinstance(box, list) or not all(isinstance(v, (int, float)) for v in box):
        raise HTTPException(422, "box is four numbers.")
    made = _run(art_edit.crop, conn, uid, box, str(body.get("target") or "version"), str(body.get("board") or ""), int(body.get("width") or 0))
    if body.get("target") == "version" and body.get("show") is True:
        _run(art_edit.show_version, conn, uid, made)
    return _done(made)


@router.post("/keywords")
def save_keyword(body: Fields, conn=Depends(get_db)):
    """`keyword` names the one to add or change; `name`, when given, renames it."""
    fields = {k: v for k, v in body.items() if k != "keyword" and v is not None}
    return {"name": _run(art_edit.save_keyword, conn, str(body.get("keyword") or ""), fields)}


@router.post("/keywords/merge")
def merge_keyword(body: Fields, conn=Depends(get_db)):
    return {"name": _run(art_edit.merge_keyword, conn, str(body.get("keyword") or ""), str(body.get("into") or ""))}


@router.post("/keywords/delete")
def delete_keyword(body: Fields, conn=Depends(get_db)):
    _run(art_edit.delete_keyword, conn, str(body.get("keyword") or ""))
    return _done()


@router.post("/categories")
def save_category(body: Fields, conn=Depends(get_db)):
    fields = {k: v for k, v in body.items() if k != "category" and v is not None}
    return {"name": _run(art_edit.save_category, conn, str(body.get("category") or ""), fields)}


@router.post("/categories/delete")
def delete_category(body: Fields, conn=Depends(get_db)):
    _run(art_edit.delete_category, conn, str(body.get("category") or ""))
    return _done()


@router.post("/rules", status_code=201)
def add_rule(body: Fields, conn=Depends(get_db)):
    return _done(_run(art_edit.add_rule, conn, body))


@router.post("/rules/{uid}/delete")
def delete_rule(uid: str, conn=Depends(get_db)):
    _run(art_edit.delete_rule, conn, uid)
    return _done()


@router.post("/boards", status_code=201)
def add_board(body: Fields, conn=Depends(get_db)):
    return _done(_run(art_edit.save_board, conn, "", body))


@router.post("/boards/change")
def change_board(body: Fields, conn=Depends(get_db)):
    return _done(_run(art_edit.save_board, conn, str(body.get("uid") or "-"), body))


@router.post("/boards/delete")
def delete_board(body: Fields, conn=Depends(get_db)):
    _run(art_edit.delete_board, conn, str(body.get("uid") or ""))
    return _done()


@router.post("/boards/items")
def board_items(body: Fields, conn=Depends(get_db)):
    _run(art_edit.board_items, conn, str(body.get("uid") or ""), add=_list(body, "add"), remove=_list(body, "remove"), order=_list(body, "order"))
    return _done()


@router.post("/links", status_code=201)
def save_link(body: Fields, conn=Depends(get_db)):
    return _done(_run(art_edit.save_link, conn, str(body.get("uid") or ""), body))


@router.post("/links/{uid}/cover")
async def link_cover(uid: str, file: UploadFile = File(...), conn=Depends(get_db)):
    data = await file.read(art.MAX_BYTES + 1)
    _run(art_edit.set_link_cover, conn, uid, data)
    return _done(uid)


@router.post("/links/{uid}/delete")
def delete_link(uid: str, conn=Depends(get_db)):
    _run(art_edit.delete_link, conn, uid)
    return _done()


@router.post("/profile")
def profile(body: Fields, conn=Depends(get_db)):
    _run(art_edit.set_profile, conn, body)
    return _done()
