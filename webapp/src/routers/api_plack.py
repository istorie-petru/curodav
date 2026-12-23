"""Plack's library over /api/v1/media, beside what api_v1.py and api_video.py answer: the whole library as its page shows it, one
entry with its details and cover, collections, Library care, adding with a file, and Plack's settings. Reading needs read:media,
changing write:media.

canon: 7. Library, reader and Plack, 23. Spheres and the ecosystem
"""

from __future__ import annotations

from typing import Any

from fastapi import BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile

from .. import api_contract, api_discover, db, modules, plack_care, plack_collections, plack_web, video
from ..api_answers import etagged
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies_media
from ..api_models import media as m
from ..api_models.common import Uid
from ..api_write import EditError
from ..deps import get_db

router = api_contract.router("/api/v1/media")
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))
MAX_PICTURE = 10 * 1024 * 1024


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message})


def _run(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise _fail(404, "not_found", "That is no longer here.") from None
    except EditError as exc:
        raise _fail(404 if exc.code == "not_found" else 422, exc.code, str(exc)) from None
    except (ValueError, TypeError) as exc:
        raise _fail(422, "invalid", str(exc)) from None


def _ready(conn=Depends(get_db)):
    if not modules.is_enabled("library"):
        raise _fail(404, "not_found", "The Library is switched off on this server.")
    return conn


def _uids(body: dict[str, Any], key: str = "uids") -> list[str]:
    value = body.get(key) or []
    if not isinstance(value, list):
        raise _fail(422, "invalid", f"{key} is a list")
    return [str(u) for u in value]


@router.get("/library", response_model=m.MediaLibrary, operation_id="mediaLibrary")
def library(request: Request, tasks: BackgroundTasks, conn=Depends(_ready), token=Read):
    """Every entry with what a cover or a row shows, the collections, the genre list, the rating scale and the status words. Sent
    with an ETag: asked again with If-None-Match, an unchanged library is a short 304."""
    found = plack_web.library(conn)
    db_path = request.app.state.settings.db_path
    tasks.add_task(video.probe_pending, db_path)
    tasks.add_task(_warm_starter, db_path)
    return etagged(request, found)


# ---- one entry
@router.get("/items/{uid}", response_model=m.MediaEntry, operation_id="mediaItem")
def item(uid: str, conn=Depends(_ready), token=Read):
    """An entry's details, its rating with the criteria, its videos and its reference."""
    return _run(plack_web.item, conn, uid)


@router.patch("/items/{uid}", response_model=m.MediaEntry, operation_id="mediaDetails")
def details(uid: str, body: takes(bodies_media.MediaDetailsBody), conn=Depends(_ready), token=Write):
    """Any of title, authors, year, series, volume, publisher, isbn, summary, keywords, genres, started_on, finished_on."""
    return _run(plack_web.edit, conn, uid, body)


@router.delete("/items/{uid}", response_model=m.MediaDeleted, operation_id="mediaDelete")
def delete(uid: str, conn=Depends(_ready), token=Write):
    """Deletes the entry; its files go to the Explorer's Bin, `binned` of them."""
    return _run(plack_web.delete, conn, uid)


@router.put("/items/{uid}/mark", response_model=m.MediaMarked, operation_id="mediaMark")
def mark(uid: str, body: takes(bodies_media.MediaMarkBody), conn=Depends(_ready), token=Write):
    """{"status"}, {"rating"} or {"criteria": {name: value}}, in the library's own scale; answers the rating as it is now."""
    return _run(plack_web.track, conn, uid, body)


@router.put("/items/{uid}/cover", response_model=m.MediaEntry, operation_id="mediaSetCover")
async def set_cover(uid: str, file: UploadFile = File(...), conn=Depends(_ready), token=Write):
    return _run(plack_web.set_cover, conn, uid, await file.read(plack_web.COVER_MOST + 1))


@router.delete("/items/{uid}/cover", response_model=m.MediaEntry, operation_id="mediaClearCover")
def clear_cover(uid: str, conn=Depends(_ready), token=Write):
    """Takes the entry's own cover off; one found online shows again."""
    return _run(plack_web.clear_cover, conn, uid)


@router.delete("/items/{uid}/position", response_model=Uid, operation_id="mediaForgetPlace")
def forget_place(uid: str, conn=Depends(_ready), token=Write):
    """Forgets the place read or played; status, dates and watched episodes stay."""
    return _run(plack_web.forget_place, conn, uid)


# ---- collections
@router.post("/collections", status_code=201, response_model=Uid, operation_id="mediaNewCollection")
def new_collection(body: takes(bodies_media.MediaCollectionBody), conn=Depends(_ready), token=Write):
    """{"name", "description", "icon", "entries"} for a hand-picked one, or "rules" for one that fills itself."""
    return _run(plack_collections.save, conn, body)


@router.patch("/collections/{uid}", response_model=Uid, operation_id="mediaChangeCollection")
def change_collection(uid: str, body: takes(bodies_media.MediaCollectionBody), conn=Depends(_ready), token=Write):
    return _run(plack_collections.save, conn, body, uid)


@router.delete("/collections/{uid}", response_model=Uid, operation_id="mediaDeleteCollection")
def delete_collection(uid: str, conn=Depends(_ready), token=Write):
    """The collection goes; its entries stay in the library."""
    return _run(plack_collections.delete, conn, uid)


@router.post("/collections/{uid}/add", response_model=m.MediaCollectionAdded, operation_id="mediaAddToCollection")
def add_to_collection(uid: str, body: takes(bodies_media.EntriesBody), conn=Depends(_ready), token=Write):
    return _run(plack_collections.add, conn, uid, _uids(body, "entries"))


@router.post("/collections/{uid}/remove", response_model=Uid, operation_id="mediaRemoveFromCollection")
def remove_from_collection(uid: str, body: takes(bodies_media.EntriesBody), conn=Depends(_ready), token=Write):
    return _run(plack_collections.remove, conn, uid, _uids(body, "entries"))


@router.get("/collections/{uid}/picture", operation_id="mediaCollectionPictureFile", **api_contract.binary("image/jpeg", page=True))
def collection_picture_file(uid: str, conn=Depends(_ready), token=Read):
    """The picture of a collection; `picture` in the list is its address, new with every change."""
    data = _run(plack_collections.picture, conn, uid)
    kind = plack_collections.picture_type(data)
    if kind is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "This collection has no picture."})
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=31536000, immutable"})


@router.put("/collections/{uid}/picture", response_model=Uid, operation_id="mediaCollectionPicture")
async def collection_picture(uid: str, file: UploadFile | None = File(None), conn=Depends(_ready), token=Write):
    """Keeps the picture sent; without a file it is removed."""
    return _run(plack_collections.set_picture, conn, uid, await file.read(MAX_PICTURE + 1) if file is not None else b"")


# ---- Library care: lists to look through, proposals reviewed before they are written, one Undo per run
@router.get("/care/missing", response_model=m.MediaMissing, operation_id="mediaCareMissing")
def care_missing(conn=Depends(_ready), token=Read):
    """Entries without an author, a year, a cover or genres, and what each lacks."""
    return {"items": plack_care.missing(conn)}


@router.get("/care/authors", response_model=m.MediaAuthorGroups, operation_id="mediaCareAuthors")
def care_authors(conn=Depends(_ready), token=Read):
    """Names that are spellings of one author."""
    return {"items": plack_care.author_groups(conn)}


@router.get("/care/duplicates", response_model=m.MediaDuplicates, operation_id="mediaCareDuplicates")
def care_duplicates(conn=Depends(_ready), token=Read):
    return {"items": plack_care.duplicates(conn), "rule": plack_care.doubles_rule(conn)}


@router.post("/care/doubles-rule", response_model=m.MediaDoublesRule, operation_id="mediaCareDoublesRule")
def care_doubles_rule(body: takes(bodies_media.DoublesRuleBody), conn=Depends(_ready), token=Write):
    """What counts as a double besides the same title; each left out stays as it was."""
    return _run(plack_care.set_doubles_rule, conn, body)


@router.get("/care/review", response_model=m.MediaReview, operation_id="mediaCareReview")
def care_review(conn=Depends(_ready), token=Read):
    """Details found online or in keywords that wait to be ticked."""
    return {"items": plack_care.review(conn)}


@router.get("/care/files", response_model=m.MediaCareFiles, operation_id="mediaCareFiles")
def care_files(conn=Depends(_ready), token=Read):
    """Books without an entry (new), entries whose book is gone (gone) and folders not named after their book (moved)."""
    return {"items": plack_care.files(conn)}


@router.get("/care/history", response_model=m.MediaChanges, operation_id="mediaCareHistory")
def care_history(conn=Depends(_ready), token=Read):
    return {"items": plack_care.history(conn)}


@router.post("/care/find", response_model=m.MediaLookedUp, operation_id="mediaCareFind")
def care_find(body: takes(bodies_media.WorksBody), conn=Depends(_ready), token=Write):
    """{"uids": [...]}: looked up online (at most 25 a run); what a sure match would fill waits in Review."""
    return _run(plack_care.find, conn, _uids(body))


@router.post("/care/suggest-genres", response_model=m.MediaLookedUp, operation_id="mediaCareSuggest")
def care_suggest(body: takes(bodies_media.WorksBody), conn=Depends(_ready), token=Write):
    return _run(plack_care.suggest_genres, conn, _uids(body))


@router.post("/care/apply", response_model=m.MediaApplied, operation_id="mediaCareApply")
def care_apply(body: takes(bodies_media.ReviewPicksBody), conn=Depends(_ready), token=Write):
    """{"picks": [{"uid", "fields": [names]}]}: writes the ticked proposals as one run."""
    picks = body.get("picks") or []
    if not isinstance(picks, list) or not all(isinstance(p, dict) for p in picks):
        raise _fail(422, "invalid", "picks is a list of proposals")
    return _run(plack_care.apply, conn, picks)


@router.post("/care/merge-doubles", response_model=m.MediaDoublesMerged, operation_id="mediaCareMergeDoubles")
def care_merge_doubles(body: takes(bodies_media.MergeDoublesBody), conn=Depends(_ready), token=Write):
    """The entry kept takes over the others' tracking, ratings, highlights, collections and missing details; the others are
    deleted, their files to the Explorer's Bin."""
    return _run(plack_care.merge_doubles, conn, str(body.get("keep") or ""), _uids(body, "others"))


@router.post("/care/own", response_model=m.MediaOwnDetails, operation_id="mediaCareOwn")
def care_own(body: takes(bodies_media.OwnDetailsBody), conn=Depends(_ready), token=Write):
    """Keep my own details: lookups (the whole-library run and picked ones) leave these entries alone; own=false lets them in again."""
    return _run(plack_care.set_own, conn, _uids(body), body.get("own") is not False)


@router.get("/care/first-words/{uid}", response_model=m.MediaFirstWords, operation_id="mediaCareFirstWords")
def care_first_words(uid: str, conn=Depends(_ready), token=Read):
    return _run(plack_care.first_words, conn, uid)


@router.post("/care/dismiss", response_model=m.MediaDismissed, operation_id="mediaCareDismiss")
def care_dismiss(body: takes(bodies_media.WorksBody), conn=Depends(_ready), token=Write):
    return _run(plack_care.dismiss, conn, _uids(body))


@router.post("/care/merge-authors", response_model=m.MediaMerged, operation_id="mediaCareMerge")
def care_merge(body: takes(bodies_media.MergeAuthorsBody), conn=Depends(_ready), token=Write):
    """{"names": [...], "into": name}."""
    return _run(plack_care.merge_authors, conn, _uids(body, "names"), str(body.get("into") or ""))


@router.post("/care/files/add", response_model=m.MediaStarted, operation_id="mediaCareFilesAdd")
def care_files_add(conn=Depends(_ready), token=Write):
    """Books without an entry get one, in the background."""
    return _run(plack_care.add_unlisted, conn)


@router.post("/care/files/tidy", response_model=m.MediaTidied, operation_id="mediaCareFilesTidy")
def care_files_tidy(body: takes(bodies_media.BooksBody), conn=Depends(_ready), token=Write):
    """{"books": [store uuids]}: each moves to the Author/Title folder its details give; one Undo."""
    return _run(plack_care.tidy_folders, conn, _uids(body, "books"))


@router.post("/care/files/forget", response_model=m.MediaForgotten, operation_id="mediaCareFilesForget")
def care_files_forget(body: takes(bodies_media.EditionsBody), conn=Depends(_ready), token=Write):
    """{"editions": [...]}: entries whose book is gone become Cited works."""
    return _run(plack_care.forget_gone, conn, _uids(body, "editions"))


@router.get("/care/overview", response_model=m.MediaCareOverview, operation_id="mediaCareOverview")
def care_overview(conn=Depends(_ready), token=Read):
    """Review in one call: figures, proposals not skipped, book files to look at, the run."""
    return plack_care.overview(conn)


@router.get("/care/job", response_model=m.MediaCareJob, operation_id="mediaCareJob")
def care_job(token=Read):
    return plack_care.job()


@router.post("/care/run", response_model=m.MediaCareJob, operation_id="mediaCareRun")
def care_run(request: Request, body: takes(bodies_media.CareRunBody), conn=Depends(_ready), token=Write):
    """Tidies the whole library (no `uids`) or looks up the entries given, in the background: sure matches are written as one
    change with one Undo, the rest wait in Review."""
    uids = _uids(body) if body.get("uids") is not None else None
    return _run(plack_care.start, request.app.state.settings.db_path, uids)


@router.post("/care/skip", response_model=m.MediaSkipped, operation_id="mediaCareSkip")
def care_skip(body: takes(bodies_media.CareSkipBody), conn=Depends(_ready), token=Write):
    """{"keys": [...], "skip": true}: proposals hidden until shown again ({"keys": [], "skip": false} shows them all)."""
    return _run(plack_care.skip, conn, _uids(body, "keys"), body.get("skip") is not False)


@router.post("/care/undo/{change}", response_model=m.MediaUndone, operation_id="mediaCareUndo")
def care_undo(change: str, conn=Depends(_ready), token=Write):
    return {"change": _run(plack_care.undo, conn, change)}


# ---- finding and adding
@router.get("/year", response_model=m.MediaYear, operation_id="mediaYear")
def year(conn=Depends(_ready), token=Read):
    """This year's reading: seconds read and books finished."""
    return plack_web.year(conn)


@router.get("/search/kinds", response_model=m.MediaFoundByKind, operation_id="mediaSearchKinds")
def search_kinds(kinds: str, q: str, conn=Depends(_ready), token=Read):
    """Looks in the sources of several kinds at once (`kinds` joined by commas), a section for each."""
    return _run(api_discover.search_many, conn, [k for k in kinds.split(",") if k], q)


@router.get("/author", response_model=m.MediaFoundList, operation_id="mediaAuthor")
def author(name: str, conn=Depends(_ready), token=Read):
    """Other works by an author, from the sources."""
    return _run(api_discover.by_author, conn, name)


@router.get("/starter", response_model=m.MediaStarter, operation_id="mediaStarter")
def starter(request: Request, tasks: BackgroundTasks, conn=Depends(_ready), token=Read):
    """The shelves Search shows before anything is typed, kept on disk so they show at once; old ones are fetched again after."""
    db_path = request.app.state.settings.db_path
    found = _run(api_discover.starter, conn, api_discover.starter_file(db_path))
    if found.pop("stale"):
        tasks.add_task(_refresh_starter, db_path)
    return found


def _refresh_starter(db_path) -> None:
    with db.connect(db_path) as conn:
        api_discover.starter_refresh(conn, api_discover.starter_file(db_path))


def _warm_starter(db_path) -> None:
    """Opening Plack makes the starter shelves once, so the first visit to Search finds them ready."""
    if not api_discover.starter_file(db_path).exists():
        _refresh_starter(db_path)


@router.post("/add", status_code=201, response_model=m.MediaAdded, operation_id="mediaAddEntry")
def add(body: takes(bodies_media.MediaAddBody), conn=Depends(_ready), token=Write):
    """The Add window: {"chosen", "kind", "status", "token"}; the token names a file sent to /media/incoming before. A manga folder
    comes as "folder" (plack_web.add_manga) instead of a token."""
    chosen = body.get("chosen") if isinstance(body.get("chosen"), dict) else {}
    folder = body.get("folder") if isinstance(body.get("folder"), dict) else None
    return _run(plack_web.add, conn, chosen, str(body.get("kind") or ""), str(body.get("status") or ""), str(body.get("token") or ""), folder)


@router.post("/incoming", status_code=201, response_model=m.MediaIncoming, operation_id="mediaIncoming")
def incoming(file: UploadFile = File(...), part: bool = False, conn=Depends(_ready), token=Write):
    """A file is sent once and kept aside; the answer is what it says about itself, and its token for /media/add. `part`: one file
    of a manga folder, only kept until Add joins them."""
    return _run(plack_web.receive, conn, file.filename or "", file.file, part)


@router.delete("/incoming/{waiting}", response_model=m.MediaIncomingDropped, operation_id="mediaIncomingDrop")
def incoming_drop(waiting: str, conn=Depends(_ready), token=Write):
    return _run(plack_web.drop_waiting, conn, waiting)


# ---- Plack's own settings
@router.get("/settings", response_model=m.MediaSettings, operation_id="mediaSettings")
def settings(conn=Depends(_ready), token=Read):
    return plack_web.settings(conn)


@router.put("/settings", response_model=m.MediaSettings, operation_id="mediaSaveSettings")
def save_settings(body: takes(bodies_media.MediaSettingsBody), conn=Depends(_ready), token=Write):
    """{"genres": [...] or null, "scale": key, "source": {"key", "on"}}."""
    return _run(plack_web.save_settings, conn, body)
