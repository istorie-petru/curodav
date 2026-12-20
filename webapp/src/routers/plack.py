"""Curodav Plack in the browser: its one page and the data its script reads and writes, signed in by the normal session.

The phone uses /api/v1/media with its token; this is the same library for a signed-in browser. Its host name, set under
Settings > Modules or starting with "plack.", opens it at its root, as Sound's does. No SQL here.
Canon: curodav-notes/documentation/canon.md, section 7.
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from .. import api_discover, api_media, db, plack_care, plack_collections, plack_web, video, video_library
from ..api_write import EditError
from ..deps import get_db, templates

router = APIRouter(prefix="/plack", tags=["plack"])
Body_ = Annotated[dict[str, Any], Body()]
TYPES = {".webm": "video/webm", ".mkv": "video/x-matroska"}


def _run(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise HTTPException(404, "Not found") from None
    except EditError as exc:
        raise HTTPException(404 if exc.code == "not_found" else 422, str(exc)) from None
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("plack.html", {"request": request, "add_accept": plack_web.ADD_ACCEPT})


@router.get("/read/{uid}")
def read(request: Request, uid: str, conn=Depends(get_db)):
    """The Library's reader full screen inside Plack (István 2026-12-13): the same reading engine, highlights and progress."""
    from .media import reader_response
    return reader_response(request, conn, uid, plack=True)


@router.get("/data/library")
def library(request: Request, tasks: BackgroundTasks, conn=Depends(get_db)):
    """Sent with an ETag, so an unchanged library is a short 304."""
    found = plack_web.library(conn)
    tasks.add_task(video.probe_pending, request.app.state.settings.db_path)
    tasks.add_task(_warm_starter, request.app.state.settings.db_path)
    body = json.dumps(found, ensure_ascii=False, separators=(",", ":")).encode()
    tag = '"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
    if tag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.put("/data/item/{uid}/details")
def details(uid: str, body: Body_, conn=Depends(get_db)):
    """Details edited in the inspector: title, authors, year, series, volume, publisher, isbn, summary, keywords, started_on, finished_on."""
    return _run(plack_web.edit, conn, uid, body)


@router.get("/data/settings")
def settings(conn=Depends(get_db)):
    return plack_web.settings(conn)


@router.put("/data/settings")
def save_settings(body: Body_, conn=Depends(get_db)):
    """{"genres": [...] | null, "scale": key, "source": {"key", "on"}}: Plack's own Settings page."""
    return _run(plack_web.save_settings, conn, body)


@router.post("/data/item/{uid}/cover")
async def item_cover(uid: str, file: UploadFile | None = File(None), conn=Depends(get_db)):
    data = await file.read(plack_web.COVER_MOST + 1) if file is not None else b""
    return _run(plack_web.set_cover, conn, uid, data)


@router.post("/data/item/{uid}/cover/remove")
def item_cover_remove(uid: str, conn=Depends(get_db)):
    return _run(plack_web.clear_cover, conn, uid)


@router.post("/data/item/{uid}/forget-place")
def forget_place(uid: str, conn=Depends(get_db)):
    return _run(plack_web.forget_place, conn, uid)


@router.post("/data/item/{uid}/delete")
def delete(uid: str, conn=Depends(get_db)):
    return _run(plack_web.delete, conn, uid)


# ---- Collections (István 2026-12-17): in the sidebar where Series were, hand-picked or filled by rules ----
@router.post("/data/collections")
def new_collection(body: Body_, conn=Depends(get_db)):
    return _run(plack_collections.save, conn, body)


@router.put("/data/collections/{uid}")
def change_collection(uid: str, body: Body_, conn=Depends(get_db)):
    return _run(plack_collections.save, conn, body, uid)


@router.post("/data/collections/{uid}/add")
def add_to_collection(uid: str, body: Body_, conn=Depends(get_db)):
    return _run(plack_collections.add, conn, uid, list(body.get("entries") or []))


@router.post("/data/collections/{uid}/remove")
def remove_from_collection(uid: str, body: Body_, conn=Depends(get_db)):
    return _run(plack_collections.remove, conn, uid, list(body.get("entries") or []))


@router.post("/data/collections/{uid}/delete")
def delete_collection(uid: str, conn=Depends(get_db)):
    return _run(plack_collections.delete, conn, uid)


@router.post("/data/collections/{uid}/picture")
async def collection_picture(uid: str, file: UploadFile | None = File(None), conn=Depends(get_db)):
    data = await file.read() if file is not None else b""
    return _run(plack_collections.set_picture, conn, uid, data)


@router.get("/collection/{uid}/picture")
def collection_picture_file(uid: str, conn=Depends(get_db)):
    data = _run(plack_collections.picture, conn, uid)
    kind = plack_collections.picture_type(data)
    if kind is None:
        raise HTTPException(404, "Not found")
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=31536000, immutable"})


# ---- Library care (István 2026-12-17): lists to look through, proposals reviewed before they are written, one Undo per run ----
@router.get("/care/{section}")
def care(section: str, conn=Depends(get_db)):
    lists = {"missing": plack_care.missing, "authors": plack_care.author_groups, "duplicates": plack_care.duplicates,
             "review": plack_care.review, "files": plack_care.files, "history": plack_care.history}
    if section not in lists:
        raise HTTPException(404, "Not found")
    return {"items": lists[section](conn)}


@router.post("/care/find")
def care_find(body: Body_, conn=Depends(get_db)):
    """{"uids": [...]}: looked up online (at most 25 a run); what a sure match would fill waits in Review."""
    return _run(plack_care.find, conn, [str(u) for u in body.get("uids") or []])


@router.post("/care/suggest-genres")
def care_suggest(body: Body_, conn=Depends(get_db)):
    return _run(plack_care.suggest_genres, conn, [str(u) for u in body.get("uids") or []])


@router.post("/care/apply")
def care_apply(body: Body_, conn=Depends(get_db)):
    """{"picks": [{"uid", "fields": [names]}]}: writes the ticked proposals as one run."""
    return _run(plack_care.apply, conn, list(body.get("picks") or []))


@router.post("/care/dismiss")
def care_dismiss(body: Body_, conn=Depends(get_db)):
    return _run(plack_care.dismiss, conn, [str(u) for u in body.get("uids") or []])


@router.post("/care/merge-authors")
def care_merge(body: Body_, conn=Depends(get_db)):
    """{"names": [...], "into": name}."""
    return _run(plack_care.merge_authors, conn, list(body.get("names") or []), str(body.get("into") or ""))


@router.post("/care/files/add")
def care_files_add(conn=Depends(get_db)):
    return _run(plack_care.add_unlisted, conn)


@router.post("/care/files/tidy")
def care_files_tidy(body: Body_, conn=Depends(get_db)):
    """{"books": [store uuids]}: each moves to the Author/Title folder its details give; one Undo."""
    return _run(plack_care.tidy_folders, conn, [str(u) for u in body.get("books") or []])


@router.post("/care/files/forget")
def care_files_forget(body: Body_, conn=Depends(get_db)):
    """{"editions": [...]}: entries whose book is gone become Cited works."""
    return _run(plack_care.forget_gone, conn, [str(u) for u in body.get("editions") or []])


@router.post("/care/undo/{change}")
def care_undo(change: str, conn=Depends(get_db)):
    return {"change": _run(plack_care.undo, conn, change)}


@router.get("/data/year")
def year(conn=Depends(get_db)):
    return plack_web.year(conn)


@router.get("/data/item/{uid}")
def item(uid: str, conn=Depends(get_db)):
    return _run(plack_web.item, conn, uid)


@router.put("/data/item/{uid}/track")
def track(uid: str, body: Body_, conn=Depends(get_db)):
    """{"status"}, {"rating"} or {"criteria": {name: value}}, in the library's own scale."""
    return _run(plack_web.track, conn, uid, body)


@router.get("/data/browse")
def browse(kind: str, genre: str = "", year: int = 0, conn=Depends(get_db)):
    """Trending, popular and highest rated from the lookup sources."""
    return _run(api_discover.browse, conn, kind, genre, year)


@router.get("/data/search")
def search(kind: str, q: str, conn=Depends(get_db)):
    """`kind` is one kind, or several joined by commas (no kind picked): those answer a section per kind."""
    kinds = [k for k in kind.split(",") if k]
    if len(kinds) == 1:
        return _run(api_discover.search, conn, kinds[0], q)
    return _run(api_discover.search_many, conn, kinds, q)


@router.get("/data/author")
def author(name: str, conn=Depends(get_db)):
    return _run(api_discover.by_author, conn, name)


@router.get("/data/starter")
def starter(request: Request, tasks: BackgroundTasks, conn=Depends(get_db)):
    """The shelves Search shows before anything is typed, kept on disk so they show at once; old ones are fetched again after."""
    db_path = request.app.state.settings.db_path
    found = _run(api_discover.starter, conn, api_discover.starter_file(db_path))
    if found.pop("stale"):
        tasks.add_task(_refresh_starter, db_path)
    return found


def _refresh_starter(db_path):
    with db.connect(db_path) as conn:
        api_discover.starter_refresh(conn, api_discover.starter_file(db_path))


def _warm_starter(db_path):
    """Opening Plack makes the starter shelves once, so the first visit to Search finds them ready."""
    if not api_discover.starter_file(db_path).exists():
        _refresh_starter(db_path)


@router.get("/data/found-cover")
def found_cover(request: Request, u: str):
    """A search result's picture, fetched by the server so the browser talks to no one else."""
    return Response(_run(api_discover.cover, u, api_discover.covers_folder(request.app.state.settings.db_path)), media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/data/add")
def add(body: Body_, conn=Depends(get_db)):
    """Adds a search or browse result as an entry without a file (a Cited work), with its status."""
    body = {k: v for k, v in body.items() if k not in ("progress", "progress_total")}
    return _run(api_discover.add, conn, body)


@router.post("/data/new")
def add_new(body: Body_, conn=Depends(get_db)):
    """The Add window: {"chosen", "kind", "status", "token"}; the token names a file sent to /data/incoming before. A manga
    folder comes as "folder" (plack_web.add_manga) instead of a token."""
    chosen = body.get("chosen") if isinstance(body.get("chosen"), dict) else {}
    folder = body.get("folder") if isinstance(body.get("folder"), dict) else None
    return _run(plack_web.add, conn, chosen, str(body.get("kind") or ""), str(body.get("status") or ""), str(body.get("token") or ""), folder)


@router.post("/data/incoming")
def incoming(file: UploadFile = File(...), part: bool = False, conn=Depends(get_db)):
    """A dropped file is sent once and kept aside; the answer is what it says about itself, and its token for Add. `part`:
    one file of a manga folder, only kept until Add joins them."""
    return _run(plack_web.receive, conn, file.filename or "", file.file, part)


@router.post("/data/incoming/{token}/drop")
def incoming_drop(token: str, conn=Depends(get_db)):
    return plack_web.drop_waiting(conn, token)


@router.get("/cover/{uid}")
def cover(uid: str, size: int = 0, conn=Depends(get_db)):
    found = _run(api_media.cover_image, conn, uid, size)
    headers = {"Cache-Control": "private, max-age=86400"}
    return Response(found, media_type="image/jpeg", headers=headers) if isinstance(found, bytes) else FileResponse(found, headers=headers)


@router.get("/video/{video_id}")
def video_one(video_id: int, conn=Depends(get_db)):
    _run(video.read_now, conn, video_id)
    return {**_run(video_library.one, conn, video_id), "state": _run(video.prepared, conn, video_id)[1]}


@router.post("/video/{video_id}/prepare")
def video_prepare(video_id: int, conn=Depends(get_db)):
    """Repackages, once, a file the browser cannot play as it is; answers ready, running or why it failed."""
    return {"state": _run(video.prepare, conn, video_id)}


@router.get("/video/{video_id}/file")
def video_file(video_id: int, conn=Depends(get_db)):
    path, state = _run(video.prepared, conn, video_id)
    if state != "ready":
        raise HTTPException(409, "This video is being prepared")
    return FileResponse(path, media_type=TYPES.get(path.suffix.lower(), "video/mp4"))  # answers Range requests


@router.get("/video/{video_id}/subtitles/{which}")
def video_subtitles(video_id: int, which: str, conn=Depends(get_db)):
    return Response(_run(video.subtitles, conn, video_id, which), media_type="text/vtt; charset=utf-8")


@router.put("/video/{video_id}/place")
def video_place(video_id: int, body: Body_, conn=Depends(get_db)):
    """{"position", "duration"} in seconds, or {"watched": true|false}. Playing to the end marks the entry on."""
    if "watched" in body:
        return _run(video_library.set_watched, conn, video_id, bool(body["watched"]))
    return _run(video_library.save_place, conn, video_id, float(body.get("position") or 0), float(body.get("duration") or 0))
