"""Curodav Captures in the browser: one page with the timeline, places, a viewer and uploads, behind the normal login.

The phone uses routers/captures.py with its token; this is the same data for a signed-in browser. No SQL here.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

import uuid

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from .. import captures, captures_albums, captures_dates, captures_folders, captures_index, captures_similar, captures_search, captures_timeline, captures_upload
from ..deps import get_db, templates
from ..log import get_logger

router = APIRouter(prefix="/captures", tags=["captures"])
logger = get_logger(__name__)
Fields = Annotated[dict[str, Any], Body()]


def _db_path(request: Request):
    return request.app.state.settings.db_path


def _found(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise HTTPException(404, "Not found") from None


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("captures.html", {"request": request})


@router.get("/data/items")
def items(request: Request, cursor: str = "", limit: int = 120, state: str = "", inside: str | None = None, until: str = "", conn=Depends(get_db)):
    """A page of the timeline. The search filters (captures_search.KEYS) narrow it and add `count` and `months` on the first page;
    `album` alone is that album in its own order; `inside` is a folder's own items."""
    filters = _checked(captures_search.clean, {k: request.query_params.get(k) for k in captures_search.KEYS})
    if inside is not None:
        return captures_timeline.page(conn, cursor, limit, scope=captures_folders.scope(_checked(captures_search.folder_path, inside)))
    scope = _checked(captures_search.where, conn, filters)
    if set(filters) == {"album"}:
        page = _found(captures_albums.items, conn, filters["album"], cursor, limit)
    else:
        page = captures_timeline.page(conn, cursor, limit, state=state, scope=scope, until=until)
    if scope and not cursor:
        page.update(count=captures_search.count(conn, scope), months=captures_timeline.months(conn, scope))
    return page


@router.get("/data/summary")
def summary(conn=Depends(get_db)):
    return {**captures_timeline.totals(conn), "months": captures_timeline.months(conn), "places": captures_timeline.places(conn),
            "albums": captures_albums.sidebar(conn)}


@router.get("/data/suggest")
def suggest(q: str = "", conn=Depends(get_db)):
    """What the search box offers for what is typed, grouped by kind; each entry carries the filter it becomes."""
    return {"groups": captures_search.suggest(conn, q)}


@router.get("/data/choices")
def search_choices(conn=Depends(get_db)):
    """What the filter chips offer: years, places, countries, cameras and albums."""
    return captures_search.choices(conn)


@router.get("/data/folders")
def folders(request: Request, path: str = "", conn=Depends(get_db)):
    """A real folder of libraries/Photos: its breadcrumb, its subfolders and how many items sit directly in it."""
    return _checked(captures_folders.listing, conn, _db_path(request), path)


@router.get("/image/{uid}")
def image(request: Request, uid: str, w: int = 480, conn=Depends(get_db)):
    path = _found(captures_index.rendition, conn, _db_path(request), uid, w)
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000"})


@router.get("/file/{uid}")
def original(request: Request, uid: str, download: bool = False, conn=Depends(get_db)):
    item = _found(captures.get, conn, uid, True)
    path = _found(captures.file_of, conn, _db_path(request), uid, True)
    return FileResponse(path, media_type=item["mime"] or None, filename=path.name if download else None)


@router.post("/upload")
def upload(request: Request, file: UploadFile = File(...), conn=Depends(get_db)):
    """One file from the browser: `{uid, new}`. A file already kept is not stored twice."""
    name = captures.clean_name(file.filename or "")
    if not captures.kind_of(name):
        raise HTTPException(422, "Only pictures and videos can be added")
    part = captures.cache(_db_path(request), "uploads") / f"web-{uuid.uuid4().hex}.part"
    written = 0
    try:
        with part.open("wb") as out:
            while chunk := file.file.read(1 << 20):
                written += len(chunk)
                if written > captures_upload.MAX_BYTES:
                    raise HTTPException(413, "The file is too large")
                out.write(chunk)
        uid, new = captures.add(conn, _db_path(request), part, name)
    finally:
        part.unlink(missing_ok=True)
    return {"uid": uid, "new": new}


@router.post("/items")
def change_many(body: Fields, conn=Depends(get_db)):
    """Favourite, archive or bin a selection: `{uids, favourite?, archived?, binned?}`."""
    uids = body.get("uids")
    if "binned" in body:
        return {"changed": _checked(captures.bin_many, conn, uids, not body["binned"])}
    return {"changed": _checked(captures.mark_many, conn, uids, body.get("favourite"), body.get("archived"))}


@router.get("/data/similar")
def similar(request: Request, conn=Depends(get_db)):
    """Groups of alike photos from the same day, for review (`{groups, waiting}`); each visit works out more looks while `waiting`."""
    waiting = captures_similar.fill(conn, _db_path(request))
    return {"groups": captures_similar.groups(conn), "waiting": waiting}


@router.post("/similar/keep")
def keep_similar(body: Fields, conn=Depends(get_db)):
    """`{uids}`: keep these as they are; a group of kept items is not offered again. Nothing is binned or removed here."""
    return {"kept": _checked(captures_similar.keep, conn, body.get("uids"))}


@router.post("/items/date")
def change_dates(body: Fields, conn=Depends(get_db)):
    """When a selection was taken: `{uids, day, time?}` gives a new date (each keeps its own time unless `time` is set),
    `{uids, shift_minutes}` moves the dates (a wrong camera clock), `{exact: {uid: taken_at}}` puts back the dates `before` named."""
    return _checked(captures_dates.change, conn, body.get("uids"), str(body.get("day") or ""), str(body.get("time") or ""), body.get("shift_minutes", 0), body.get("exact"))


@router.get("/data/albums")
def albums(conn=Depends(get_db)):
    return {"albums": captures_albums.list_albums(conn)}


@router.get("/data/albums/choices")
def album_choices(conn=Depends(get_db)):
    """The years, countries, places and cameras an auto album's rules can pick from."""
    return captures_albums.choices(conn)


@router.get("/data/albums/{uid}")
def album(uid: str, conn=Depends(get_db)):
    return _found(captures_albums.get, conn, uid)


@router.get("/data/item/{uid}/albums")
def albums_of(uid: str, conn=Depends(get_db)):
    return {"albums": captures_albums.manual_albums_of(conn, uid)}


@router.post("/albums/preview")
def album_preview(body: Fields, conn=Depends(get_db)):
    """How many pictures and videos a set of rules matches, while they are being written."""
    return {"count": _checked(captures_albums.count_matching, conn, body.get("rules"))}


@router.post("/albums")
def new_album(body: Fields, conn=Depends(get_db)):
    uid = _checked(captures_albums.save, conn, "", body)
    return captures_albums.get(conn, uid)


@router.post("/albums/{uid}")
def change_album(uid: str, body: Fields, conn=Depends(get_db)):
    _checked(captures_albums.save, conn, uid, body)
    return captures_albums.get(conn, uid)


@router.post("/albums/{uid}/delete")
def delete_album(uid: str, conn=Depends(get_db)):
    """The album goes; its pictures stay."""
    _found(captures_albums.delete, conn, uid)
    return {"ok": True}


@router.post("/albums/{uid}/items")
def album_items(uid: str, body: Fields, conn=Depends(get_db)):
    """`{add, remove}`: in an auto album, removing takes an item out and adding puts a taken-out one back."""
    return _checked(captures_albums.change_items, conn, uid, body.get("add"), body.get("remove"))


@router.post("/albums/{uid}/pin")
def pin_album(uid: str, body: Fields, conn=Depends(get_db)):
    """`{pinned}`: a pinned album stays in the sidebar."""
    _found(captures_albums.pin, conn, uid, bool(body.get("pinned", True)))
    return {"ok": True}


@router.post("/albums/{uid}/restore")
def restore_album_items(uid: str, conn=Depends(get_db)):
    """Puts back every item taken out of an auto album."""
    return {"restored": _found(captures_albums.restore_excluded, conn, uid)}


@router.post("/item/{uid}")
def change(uid: str, body: Fields, conn=Depends(get_db)):
    """Favourite or archive one item (`{favourite, archived}`, either or both)."""
    _found(captures.mark, conn, uid, body.get("favourite"), body.get("archived"))
    return {"ok": True}


@router.post("/item/{uid}/delete")
def delete(uid: str, conn=Depends(get_db)):
    """To the bin: the file itself stays in the folder."""
    _found(captures.bin_item, conn, uid)
    return {"ok": True}


@router.post("/item/{uid}/restore")
def restore(uid: str, conn=Depends(get_db)):
    _found(captures.bin_item, conn, uid, True)
    return {"ok": True}


def _checked(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise HTTPException(404, "Not found") from None
    except captures_upload.OffsetMismatch:
        raise
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/uploads")
def start_upload(request: Request, body: Fields, conn=Depends(get_db)):
    return _checked(captures_upload.start, conn, _db_path(request), str(body.get("name", "")), body.get("size"), str(body.get("sha256", "")))


@router.put("/uploads/{upload_id}")
async def upload_chunk(request: Request, upload_id: str, offset: int = 0, conn=Depends(get_db)):
    chunk = await request.body()
    try:
        return {"received": _checked(captures_upload.append, conn, _db_path(request), upload_id, offset, chunk)}
    except captures_upload.OffsetMismatch as mismatch:
        return JSONResponse({"received": mismatch.received}, status_code=409)


@router.post("/uploads/{upload_id}/finish")
def finish_upload(request: Request, upload_id: str, conn=Depends(get_db)):
    uid, new = _checked(captures_upload.finish, conn, _db_path(request), upload_id)
    return {"uid": uid, "new": new}
