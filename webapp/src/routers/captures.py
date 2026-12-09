"""Curodav Captures for the phone and the web: a timeline, places, files that play, and chunked uploads that resume.

Reading needs read:images and writing write:images (the broader media scopes of older apps also work). A pairing made before
Captures existed already holds them. The router runs no SQL; it calls captures*.py.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from .. import captures, captures_albums, captures_dates, captures_folders, captures_index, captures_similar, captures_search, captures_timeline, captures_upload
from ..api_auth import require_any
from ..deps import get_db
from ..log import get_logger

router = APIRouter(prefix="/api/v1/captures", tags=["api-v1"])
logger = get_logger(__name__)
Read = Depends(require_any("read:images", "read:media"))
Write = Depends(require_any("write:images", "write:media"))
Fields = Annotated[dict[str, Any], Body()]


def _db_path(request: Request):
    return request.app.state.settings.db_path


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such upload, picture or video."}) from None
    except captures_upload.OffsetMismatch:
        raise  # the caller answers it with the offset to carry on from
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("")
def timeline(request: Request, cursor: str = "", limit: int = 60, day: str = "", inside: str | None = None, state: str = "", until: str = "",
             conn=Depends(get_db), token=Read):
    """A page of pictures and videos, newest first. The search filters (q, kind, place, camera, album, folder, name, favourites,
    shape, from, to) narrow it and add `count` on the first page; `album` alone is that album in its own order; `inside` is a
    folder's own items; `state` is archive or bin for those lists instead of the timeline; `until` (a day) makes the page reach back
    to that day in one go (up to 5000 items), for the scrubber."""
    if state not in captures_timeline.STATES:
        raise HTTPException(422, detail={"error": "invalid", "message": "state is archive or bin"})
    filters = _run(captures_search.clean, {k: request.query_params.get(k) for k in captures_search.KEYS})
    if inside is not None:
        return captures_timeline.page(conn, cursor, limit, scope=captures_folders.scope(_run(captures_search.folder_path, inside)))
    if set(filters) == {"album"}:
        return _run(captures_albums.items, conn, filters["album"], cursor, limit)
    scope = _run(captures_search.where, conn, filters)
    page = captures_timeline.page(conn, cursor, limit, day, state=state, scope=scope, until=until)
    if scope and not cursor:
        page["count"] = captures_search.count(conn, scope)
    return page


@router.get("/suggest")
def suggest(q: str = "", conn=Depends(get_db), token=Read):
    """Search suggestions for what is typed, grouped by kind; each entry carries the filter it becomes."""
    return {"groups": captures_search.suggest(conn, q)}


@router.get("/folders")
def folders(request: Request, path: str = "", conn=Depends(get_db), token=Read):
    """A real folder of the Photos folder: breadcrumb, subfolders with counts and covers, and its own item count."""
    return _run(captures_folders.listing, conn, _db_path(request), path)


@router.get("/days")
def days(before: str = "", limit: int = 60, kind: str = "", conn=Depends(get_db), token=Read):
    """The days that have something, with how many pictures and videos each holds."""
    return {"days": captures_timeline.days(conn, before, limit, kind), **captures_timeline.totals(conn)}


@router.get("/months")
def months(conn=Depends(get_db), token=Read):
    return {"months": captures_timeline.months(conn)}


@router.get("/places")
def places(conn=Depends(get_db), token=Read):
    """Where things were taken, a list of place names with counts."""
    return {"places": captures_timeline.places(conn)}


@router.get("/albums")
def albums(conn=Depends(get_db), token=Read):
    """Every album with its count and cover. An auto album's `rules` say what it gathers."""
    return {"albums": captures_albums.list_albums(conn)}


@router.get("/albums/choices")
def album_choices(conn=Depends(get_db), token=Read):
    return captures_albums.choices(conn)


@router.post("/albums/preview")
def album_preview(body: Fields, conn=Depends(get_db), token=Read):
    """How many items a set of rules matches."""
    return {"count": _run(captures_albums.count_matching, conn, body.get("rules"))}


@router.post("/albums", status_code=201)
def new_album(body: Fields, conn=Depends(get_db), token=Write):
    """`{name, kind: manual|auto, description?, sort?, rules?}`."""
    return captures_albums.get(conn, _run(captures_albums.save, conn, "", body))


@router.get("/albums/{uid}")
def album(uid: str, conn=Depends(get_db), token=Read):
    return _run(captures_albums.get, conn, uid)


@router.patch("/albums/{uid}")
def change_album(uid: str, body: Fields, conn=Depends(get_db), token=Write):
    _run(captures_albums.save, conn, uid, body)
    return captures_albums.get(conn, uid)


@router.delete("/albums/{uid}")
def delete_album(uid: str, conn=Depends(get_db), token=Write):
    """The album goes; its pictures stay."""
    _run(captures_albums.delete, conn, uid)
    return {"ok": True}


@router.post("/albums/{uid}/items")
def album_items(uid: str, body: Fields, conn=Depends(get_db), token=Write):
    """`{add, remove}`; in an auto album removing takes an item out and adding puts a taken-out one back."""
    return _run(captures_albums.change_items, conn, uid, body.get("add"), body.get("remove"))


@router.post("/items")
def change_many(body: Fields, conn=Depends(get_db), token=Write):
    """A selection, `{uids, favourite?, archived?, bin?: true, restore?: true}`: favourite or archive it, put it in the bin or take
    it out. The bin never removes a file, and nothing here deletes on the server what a phone deleted. Answers `{changed}`."""
    uids = body.get("uids")
    if body.get("bin") or body.get("restore"):
        return {"changed": _run(captures.bin_many, conn, uids, bool(body.get("restore")))}
    if body.get("favourite") is None and body.get("archived") is None:
        raise HTTPException(422, detail={"error": "invalid", "message": "Say favourite, archived, bin or restore."})
    return {"changed": _run(captures.mark_many, conn, uids, body.get("favourite"), body.get("archived"))}


@router.get("/similar")
def similar(request: Request, conn=Depends(get_db), token=Read):
    """Groups of alike photos from the same day, for review (`{groups, waiting}`); each visit works out more looks while `waiting`."""
    waiting = captures_similar.fill(conn, _db_path(request))
    return {"groups": captures_similar.groups(conn), "waiting": waiting}


@router.post("/similar/keep")
def keep_similar(body: Fields, conn=Depends(get_db), token=Write):
    """`{uids}`: keep these as they are; a group of kept items is not offered again. Nothing is binned or removed here."""
    return {"kept": _run(captures_similar.keep, conn, body.get("uids"))}


@router.post("/items/date")
def change_dates(body: Fields, conn=Depends(get_db), token=Write):
    """When a selection was taken: `{uids, day, time?}` gives a new date (each keeps its own time unless `time` is set),
    `{uids, shift_minutes}` moves the dates (a wrong camera clock), `{exact: {uid: taken_at}}` puts back the dates `before` named."""
    return _run(captures_dates.change, conn, body.get("uids"), str(body.get("day") or ""), str(body.get("time") or ""), body.get("shift_minutes", 0), body.get("exact"))


@router.post("/albums/{uid}/pin")
def pin_album(uid: str, body: Fields, conn=Depends(get_db), token=Write):
    """`{pinned: bool}`: a pinned album stays in the sidebar."""
    _run(captures_albums.pin, conn, uid, bool(body.get("pinned", True)))
    return {"ok": True}


@router.post("/albums/{uid}/restore")
def restore_album_items(uid: str, conn=Depends(get_db), token=Write):
    """Puts back every item taken out of an auto album: `{restored}`."""
    return {"restored": _run(captures_albums.restore_excluded, conn, uid)}


@router.post("/known")
def known(body: Fields, conn=Depends(get_db), token=Write):
    """Which of these SHA-256 hashes are already kept, so the phone sends only what is missing."""
    hashes = body.get("hashes")
    if not isinstance(hashes, list) or len(hashes) > 5000:
        raise HTTPException(422, detail={"error": "invalid", "message": "Send up to 5000 hashes."})
    return {"known": captures.known(conn, hashes)}


@router.post("/uploads", status_code=201)
def start_upload(request: Request, body: Fields, conn=Depends(get_db), token=Write):
    """Starts an upload, or finds the one for the same file: `{id, received}`, or `{duplicate}` when it is already kept."""
    made = _run(captures_upload.start, conn, _db_path(request), str(body.get("name", "")), body.get("size"), str(body.get("sha256", "")))
    return JSONResponse(made, status_code=200 if "duplicate" in made else 201)


@router.get("/uploads/{upload_id}")
def upload_status(request: Request, upload_id: str, conn=Depends(get_db), token=Read):
    return _run(captures_upload.status, conn, _db_path(request), upload_id)


@router.put("/uploads/{upload_id}")
async def upload_chunk(request: Request, upload_id: str, offset: int = 0, conn=Depends(get_db), token=Write):
    """One chunk of the file, starting at `offset`. A 409 says where the server is, so the phone can carry on from there."""
    chunk = await request.body()
    try:
        return {"received": _run(captures_upload.append, conn, _db_path(request), upload_id, offset, chunk)}
    except captures_upload.OffsetMismatch as mismatch:
        return JSONResponse({"error": "offset", "message": str(mismatch), "received": mismatch.received}, status_code=409)


@router.post("/uploads/{upload_id}/finish", status_code=201)
def finish_upload(request: Request, upload_id: str, body: Annotated[dict[str, Any] | None, Body()] = None, conn=Depends(get_db), token=Write):
    """Keeps the uploaded file. `{replaces: uid}` makes it the edited version of that item: same uid, date, albums and favourite;
    the file it replaces is kept in Photos/.edits."""
    uid, new = _run(captures_upload.finish, conn, _db_path(request), upload_id, str((body or {}).get("replaces") or ""))
    return {"uid": uid, "new": new}


@router.post("/scan")
def scan(request: Request, conn=Depends(get_db), token=Write):
    """Keeps what arrived in the Photos folder by itself (Syncthing)."""
    return captures_index.scan(conn, _db_path(request))


@router.get("/{uid}/rendition")
def rendition(request: Request, uid: str, w: int = 480, conn=Depends(get_db), token=Read):
    """A smaller copy as WebP with no metadata, at the next step of 160, 480, 960, 1600 or 2400 above `w`."""
    path = _run(captures_index.rendition, conn, _db_path(request), uid, w)
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000"})


@router.get("/{uid}/file")
def original(request: Request, uid: str, conn=Depends(get_db), token=Read):
    """The file as stored (a video plays from here: it answers Range requests, so it can seek)."""
    item = _run(captures.get, conn, uid)
    return FileResponse(_run(captures.file_of, conn, _db_path(request), uid), media_type=item["mime"] or None)


@router.get("/{uid}")
def item(uid: str, conn=Depends(get_db), token=Read):
    """One picture or video with the timeline's fields, `binned`, and `albums` (manual and auto) it shows in."""
    found = _run(captures_timeline.one, conn, uid)
    return {**found, "albums": [] if found["binned"] else captures_albums.albums_of(conn, uid)}
