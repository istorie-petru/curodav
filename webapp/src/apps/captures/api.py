"""Captures over the API, for its phone app and its web pages: a timeline, places, files that play, and chunked uploads that resume, at
/api/v1/captures.

The hub forwards these paths here. A phone signed in to an account (kit/devices.py, `POST /api/v1/captures/signin`) works with that
account; a phone paired with Curodav uses the hub's token, which needs read:images to read and write:images to change (the broader
media scopes of older apps also work), and is the admin's. The web page calls with a short token of its own (kit/signin.py,
`POST /captures/web-token`). Besides the account's own pictures, it gives what is shared with it (sharing.py): shared albums, and a
partner's photos in the timeline when the account chose to show them; People and search by look are the account's own. No SQL here.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from ... import api_contract
from ...api_contract import takes
from ...api_models import bodies, bodies_captures
from ...api_models import captures as m
from ...api_models.common import Ok
from ..kit.signin import bearer_scopes, connection
from . import albums as captures_albums, dates as captures_dates, folders as captures_folders, index as captures_index
from . import search as captures_search, sharing as captures_sharing, similar as captures_similar, store as captures, timeline as captures_timeline
from . import immich as captures_immich, upload as captures_upload, videos as captures_videos
from .ai import people as captures_people, smart as captures_smart, work as captures_ai_work
from .store import Owner, owner_of

router = api_contract.router("/api/v1/captures")


def _filters(q: str = "", look: str = "", person: str = "", kind: str = "", place: str = "", camera: str = "", album: str = "", folder: str = "",
             name: str = "", favourites: str = "", shape: str = "", since: Annotated[str, Query(alias="from")] = "", to: str = "") -> dict[str, str]:
    """The search filters as sent (search.KEYS)."""
    return {"q": q, "look": look, "person": person, "kind": kind, "place": place, "camera": camera, "album": album, "folder": folder, "name": name,
            "favourites": favourites, "shape": shape, "from": since, "to": to}


def _reader(request: Request, user: dict[str, Any] = Depends(bearer_scopes("read:images", "read:media", "write:images", "write:media"))) -> Owner:
    return owner_of(request.app.state.data, user)


def _writer(request: Request, user: dict[str, Any] = Depends(bearer_scopes("write:images", "write:media"))) -> Owner:
    return owner_of(request.app.state.data, user)


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such upload, picture or video."}) from None
    except captures_upload.OffsetMismatch:
        raise  # the caller answers it with the offset to carry on from
    except ValueError as exc:
        raise HTTPException(422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("", response_model=m.CapturesTimeline, operation_id="capturesTimeline")
def timeline(cursor: str = "", limit: int = 60, day: str = "", inside: str | None = None, state: str = "", until: str = "",
             wanted=Depends(_filters), conn=Depends(connection), who: Owner = Depends(_reader)):
    """A page of pictures and videos, newest first. The search filters (q, kind, place, camera, album, folder, name, favourites,
    shape, from, to) narrow it and add `count` and `months` on the first page; `album` alone is that album in its own order; `inside` is a
    folder's own items; `state` is archive or bin for those lists instead of the timeline; `until` (a day) makes the page reach back
    to that day in one go (up to 5000 items), for the scrubber."""
    if state not in captures_timeline.STATES:
        raise HTTPException(422, detail={"error": "invalid", "message": "state is archive or bin"})
    filters = _run(captures_search.clean, wanted)
    if inside is not None:
        return captures_timeline.page(conn, who, cursor, limit, scope=captures_folders.scope(_run(captures_search.folder_path, inside)))
    if set(filters) == {"album"}:  # a shared album's too, each item saying whose it is
        return _run(captures_sharing.page, conn, who, filters["album"], cursor, limit)
    scope = _run(captures_search.where, conn, who, filters)
    if not filters and not state and not day:  # the timeline itself, with the partners' photos the account chose to show
        page = captures_timeline.page(conn, who, cursor, limit, until=until, owners=captures_sharing.timeline_owners(conn, who))
        return {**page, "items": captures_sharing.mark(conn, who, page["items"])}
    page = captures_timeline.page(conn, who, cursor, limit, day, state=state, scope=scope, until=until)
    if scope and not cursor:
        page.update(count=captures_search.count(conn, who, scope), months=captures_timeline.months(conn, who, scope))
    return page


@router.get("/suggest", response_model=m.CapturesSuggestions, operation_id="capturesSuggest")
def suggest(q: str = "", conn=Depends(connection), who: Owner = Depends(_reader)):
    """Search suggestions for what is typed, grouped by kind; each entry carries the filter it becomes."""
    return {"groups": captures_search.suggest(conn, who, q)}


@router.get("/folders", response_model=m.CapturesFolderListing, operation_id="capturesFolders")
def folders(request: Request, path: str = "", conn=Depends(connection), who: Owner = Depends(_reader)):
    """A real folder of the account's folder: breadcrumb, subfolders with counts and covers, and its own item count."""
    return _run(captures_folders.listing, conn, who, path)


@router.get("/days", response_model=m.CapturesDays, operation_id="capturesDays")
def days(before: str = "", limit: int = 60, kind: str = "", conn=Depends(connection), who: Owner = Depends(_reader)):
    """The days that have something, with how many pictures and videos each holds."""
    return {"days": captures_timeline.days(conn, who, before, limit, kind), **captures_timeline.totals(conn, who)}


@router.get("/months", response_model=m.CapturesMonths, operation_id="capturesMonths")
def months(conn=Depends(connection), who: Owner = Depends(_reader)):
    return {"months": captures_timeline.months(conn, who)}


@router.get("/summary", response_model=m.CapturesSummary, operation_id="capturesSummary")
def summary(conn=Depends(connection), who: Owner = Depends(_reader)):
    """Everything around the timeline in one answer: how many items, the months (with the partners' photos the account shows), places,
    the sidebar's albums, and what is switched on."""
    totals = captures_timeline.totals(conn, who)
    return {**totals, "months": captures_timeline.months(conn, who, owners=captures_sharing.timeline_owners(conn, who)),
            "places": captures_timeline.places(conn, who), "albums": captures_albums.sidebar(conn, who), "ai": captures_ai_work.offered(conn, who),
            "videos_playable": captures_videos.settings(conn)["on"], "immich": (captures_immich.status(conn, who) or {}).get("state", "")}


@router.get("/choices", response_model=m.CapturesSearchChoices, operation_id="capturesChoices")
def search_choices(conn=Depends(connection), who: Owner = Depends(_reader)):
    """What the filters offer: years, places, countries, cameras and albums."""
    return captures_search.choices(conn, who)


@router.get("/accounts", response_model=m.CapturesShareAccounts, operation_id="capturesAccounts")
def share_accounts(conn=Depends(connection), who: Owner = Depends(_reader)):
    """The other accounts on this Captures, the only ones anything can be shared with."""
    return {"accounts": captures_sharing.people(conn, who)}


@router.get("/places", response_model=m.CapturesPlaces, operation_id="capturesPlaces")
def places(conn=Depends(connection), who: Owner = Depends(_reader)):
    """Where things were taken, a list of place names with counts."""
    return {"places": captures_timeline.places(conn, who)}


@router.get("/albums", response_model=m.CapturesAlbums, operation_id="capturesAlbums")
def albums(conn=Depends(connection), who: Owner = Depends(_reader)):
    """The account's albums with their count and cover (an auto album's `rules` say what it gathers), then the albums shared with
    it, with `role` (viewer or contributor) and `owner_name`; `shared` marks an own album that has members."""
    return {"albums": captures_sharing.listing(conn, who)}


@router.get("/albums/choices", response_model=m.CapturesAlbumChoices, operation_id="capturesAlbumChoices")
def album_choices(conn=Depends(connection), who: Owner = Depends(_reader)):
    return captures_albums.choices(conn, who)


@router.post("/albums/preview", response_model=m.CapturesCount, operation_id="capturesAlbumPreview")
def album_preview(body: takes(bodies_captures.CapturesPreviewBody), conn=Depends(connection), who: Owner = Depends(_reader)):
    """How many items a set of rules matches."""
    return {"count": _run(captures_albums.count_matching, conn, who, body.get("rules"))}


@router.post("/albums", status_code=201, response_model=m.CapturesOwnAlbum, operation_id="capturesNewAlbum")
def new_album(body: takes(bodies_captures.CapturesNewAlbumBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{name, kind: manual|auto, description?, sort?, rules?}`."""
    return captures_albums.get(conn, who, _run(captures_albums.save, conn, who, "", body))


@router.get("/albums/{uid}", response_model=m.CapturesAlbum, operation_id="capturesAlbum")
def album(uid: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """An album, the account's own or one shared with it (`role`, `owner_name`)."""
    return _run(captures_sharing.summary, conn, who, uid)


@router.get("/albums/{uid}/members", response_model=m.CapturesAlbumMembers, operation_id="capturesAlbumMembers")
def album_members(uid: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """Who the account's album is shared with, and the accounts it could be shared with."""
    return {"members": _run(captures_sharing.members, conn, who, uid), "accounts": captures_sharing.people(conn, who)}


@router.post("/albums/{uid}/share", response_model=m.CapturesMembers, operation_id="capturesShareAlbum")
def share_album(uid: str, body: takes(bodies_captures.CapturesShareBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{account, role: viewer|contributor}`: shares the account's album with another account on this Captures, or changes its role."""
    return {"members": _run(captures_sharing.share, conn, who, uid, body.get("account"), str(body.get("role") or "viewer"))}


@router.post("/albums/{uid}/unshare", response_model=m.CapturesMembers, operation_id="capturesUnshareAlbum")
def unshare_album(uid: str, body: takes(bodies_captures.CapturesUnshareBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{account}`: takes an account off the album, with the photos it put in."""
    return {"members": _run(captures_sharing.unshare, conn, who, uid, body.get("account"))}


@router.post("/albums/{uid}/leave", response_model=Ok, operation_id="capturesLeaveAlbum")
def leave_album(uid: str, conn=Depends(connection), who: Owner = Depends(_writer)):
    """Leaves an album shared with the account; the photos it put in leave with it."""
    _run(captures_sharing.leave, conn, who, uid)
    return {"ok": True}


@router.patch("/albums/{uid}", response_model=m.CapturesOwnAlbum, operation_id="capturesChangeAlbum")
def change_album(uid: str, body: takes(bodies_captures.CapturesAlbumChangeBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    _run(captures_albums.save, conn, who, uid, body)
    return captures_albums.get(conn, who, uid)


@router.delete("/albums/{uid}", response_model=Ok, operation_id="capturesDeleteAlbum")
def delete_album(uid: str, conn=Depends(connection), who: Owner = Depends(_writer)):
    """The album goes; its pictures stay."""
    _run(captures_albums.delete, conn, who, uid)
    return {"ok": True}


@router.post("/albums/{uid}/items", response_model=m.CapturesAlbumItemsChanged, operation_id="capturesAlbumItems")
def album_items(uid: str, body: takes(bodies_captures.CapturesAlbumItemsBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{add, remove}`; in an auto album removing takes an item out and adding puts a taken-out one back. A contributor adds and
    takes out its own photos of an album shared with it."""
    return _run(captures_sharing.change_items, conn, who, uid, body.get("add"), body.get("remove"))


@router.post("/items", response_model=m.CapturesChanged, operation_id="capturesChangeMany")
def change_many(body: takes(bodies_captures.CapturesItemsBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """A selection, `{uids, favourite?, archived?, bin?: true, restore?: true}`: favourite or archive it, put it in the bin or take
    it out. The bin never removes a file, and nothing here deletes on the server what a phone deleted. Answers `{changed}`."""
    uids = body.get("uids")
    if body.get("bin") or body.get("restore"):
        return {"changed": _run(captures.bin_many, conn, who, uids, bool(body.get("restore")))}
    if body.get("favourite") is None and body.get("archived") is None:
        raise HTTPException(422, detail={"error": "invalid", "message": "Say favourite, archived, bin or restore."})
    return {"changed": _run(captures.mark_many, conn, who, uids, body.get("favourite"), body.get("archived"))}


@router.get("/similar", response_model=m.CapturesSimilar, operation_id="capturesSimilar")
def similar(request: Request, conn=Depends(connection), who: Owner = Depends(_reader)):
    """Groups of alike photos, for review. Without the AI, photos from the same day by their small copies, and each visit works out
    more while `waiting`; with it (`by_look`), any two photos by their look, `waiting` for the AI worker."""
    waiting = captures_similar.fill(conn, who)
    return {"groups": captures_similar.groups(conn, who), "waiting": waiting, "by_look": captures_similar.by_vectors(conn, who)}


@router.post("/similar/keep", response_model=m.CapturesKept, operation_id="capturesKeepSimilar")
def keep_similar(body: takes(bodies.UidsBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{uids}`: keep these as they are; a group of kept items is not offered again. Nothing is binned or removed here."""
    return {"kept": _run(captures_similar.keep, conn, who, body.get("uids"))}


@router.post("/items/date", response_model=m.CapturesDatesChanged, operation_id="capturesChangeDates")
def change_dates(body: takes(bodies_captures.CapturesDatesBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """When a selection was taken: `{uids, day, time?}` gives a new date (each keeps its own time unless `time` is set),
    `{uids, shift_minutes}` moves the dates (a wrong camera clock), `{exact: {uid: taken_at}}` puts back the dates `before` named."""
    return _run(captures_dates.change, conn, who, body.get("uids"), str(body.get("day") or ""), str(body.get("time") or ""), body.get("shift_minutes", 0), body.get("exact"))


@router.post("/albums/{uid}/pin", response_model=Ok, operation_id="capturesPinAlbum")
def pin_album(uid: str, body: takes(bodies_captures.CapturesPinBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{pinned: bool}`: a pinned album stays in the sidebar."""
    _run(captures_albums.pin, conn, who, uid, bool(body.get("pinned", True)))
    return {"ok": True}


@router.post("/albums/{uid}/restore", response_model=m.CapturesRestored, operation_id="capturesRestoreAlbumItems")
def restore_album_items(uid: str, conn=Depends(connection), who: Owner = Depends(_writer)):
    """Puts back every item taken out of an auto album: `{restored}`."""
    return {"restored": _run(captures_albums.restore_excluded, conn, who, uid)}


@router.post("/known", response_model=m.CapturesKnown, operation_id="capturesKnown")
def known(body: takes(bodies_captures.CapturesHashesBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """Which of these SHA-256 hashes are already kept, so the phone sends only what is missing."""
    hashes = body.get("hashes")
    if not isinstance(hashes, list) or len(hashes) > 5000:
        raise HTTPException(422, detail={"error": "invalid", "message": "Send up to 5000 hashes."})
    return {"known": captures.known(conn, who, hashes)}


@router.post("/uploads", status_code=201, response_model=m.CapturesUploadStarted, operation_id="capturesStartUpload")
def start_upload(request: Request, body: takes(bodies_captures.CapturesUploadBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """Starts an upload, or finds the one for the same file: `{id, received}`, or `{duplicate}` when it is already kept."""
    made = _run(captures_upload.start, conn, who, str(body.get("name", "")), body.get("size"), str(body.get("sha256", "")))
    return JSONResponse(made, status_code=200 if "duplicate" in made else 201)


@router.get("/uploads/{upload_id}", response_model=m.CapturesUploadStatus, operation_id="capturesUploadStatus")
def upload_status(request: Request, upload_id: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    return _run(captures_upload.status, conn, who, upload_id)


@router.put("/uploads/{upload_id}", response_model=m.CapturesReceived, operation_id="capturesUploadChunk", **api_contract.takes_bytes())
async def upload_chunk(request: Request, upload_id: str, offset: int = 0, conn=Depends(connection), who: Owner = Depends(_writer)):
    """One chunk of the file, starting at `offset`. A 409 says where the server is, so the phone can carry on from there."""
    chunk = await request.body()
    try:
        return {"received": _run(captures_upload.append, conn, who, upload_id, offset, chunk)}
    except captures_upload.OffsetMismatch as mismatch:
        return JSONResponse({"error": "offset", "message": str(mismatch), "received": mismatch.received}, status_code=409)


@router.post("/uploads/{upload_id}/finish", status_code=201, response_model=m.CapturesFileKept, operation_id="capturesFinishUpload")
def finish_upload(request: Request, upload_id: str, body: takes(bodies_captures.CapturesFinishBody, optional=True) = None, conn=Depends(connection), who: Owner = Depends(_writer)):
    """Keeps the uploaded file. `{replaces: uid}` makes it the edited version of that item: same uid, date, albums and favourite;
    the file it replaces is kept in the account's .edits."""
    uid, new = _run(captures_upload.finish, conn, who, upload_id, str((body or {}).get("replaces") or ""))
    return {"uid": uid, "new": new}


@router.post("/files", status_code=201, response_model=m.CapturesFileKept, operation_id="capturesAddFile")
def add_file(file: Annotated[UploadFile, File()], conn=Depends(connection), who: Owner = Depends(_writer)):
    """One file in one piece, for a browser that cannot work out its hash. A file the account already keeps is not stored twice."""
    name = captures.clean_name(file.filename or "")
    if not captures.kind_of(name):
        raise HTTPException(422, detail={"error": "invalid", "message": "Only pictures and videos can be added."})
    part = captures.parts(who.data) / f"web-{uuid.uuid4().hex}.part"
    written = 0
    try:
        with part.open("wb") as out:
            while chunk := file.file.read(1 << 20):
                written += len(chunk)
                if written > captures_upload.MAX_BYTES:
                    raise HTTPException(413, detail={"error": "too_large", "message": "The file is too large."})
                out.write(chunk)
        uid, new = _run(captures.add, conn, who, part, name)
    finally:
        part.unlink(missing_ok=True)
    return {"uid": uid, "new": new}


@router.post("/scan", response_model=m.CapturesScan, operation_id="capturesScan")
def scan(request: Request, conn=Depends(connection), who: Owner = Depends(_writer)):
    """Keeps what arrived in the account's folder by itself (Syncthing)."""
    return captures_index.scan(conn, who)


# ---------------------------------------------------------------- people and search by look: the account's own

@router.get("/people", response_model=m.CapturesPeople, operation_id="capturesPeople")
def people(hidden: bool = False, conn=Depends(connection), who: Owner = Depends(_reader)):
    """The account's people (`people`, how many are `hidden`, whether search by look is `smart`); `off` while faces are off."""
    if not captures_ai_work.offered(conn, who)["faces"]:
        return {"people": [], "hidden": 0, "smart": captures_smart.available(conn, who), "off": True}
    return {"people": captures_people.listing(conn, who, hidden), "hidden": len(captures_people.listing(conn, who, True)),
            "smart": captures_smart.available(conn, who), "off": False}


@router.get("/people/{person}", response_model=m.CapturesPersonFaces, operation_id="capturesPerson")
def person(person: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """A person with their `faces` (each with the picture it is in); their pictures are the timeline with `person`."""
    return {**_run(captures_people.get, conn, who, person), "faces": _run(captures_people.faces_of, conn, who, person)}


@router.patch("/people/{person}", response_model=m.CapturesPerson, operation_id="capturesChangePerson")
def change_person(person: str, body: takes(bodies_captures.CapturesPersonBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{name?, hidden?}`."""
    hidden = body.get("hidden")
    return _run(captures_people.change, conn, who, person, body.get("name"), None if hidden is None else bool(hidden))


@router.post("/people/{person}/merge", response_model=m.CapturesPerson, operation_id="capturesMergePeople")
def merge_people(person: str, body: takes(bodies_captures.CapturesMergeBody), conn=Depends(connection), who: Owner = Depends(_writer)):
    """`{others}`: these people's faces become this person's."""
    return _run(captures_people.merge, conn, who, person, body.get("others"))


@router.post("/faces/{face}/apart", response_model=Ok, operation_id="capturesFaceApart")
def face_apart(face: str, conn=Depends(connection), who: Owner = Depends(_writer)):
    """This face is not the person it was put with; it is never put back by itself."""
    _run(captures_people.take_away, conn, who, face)
    return {"ok": True}


@router.get("/faces/{face}", operation_id="capturesFaceImage", **api_contract.binary("image/webp", page=True))
def face_image(face: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """A face, cut round from its picture, as WebP."""
    return FileResponse(_run(captures_people.face_image, conn, who, face), media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


# ---------------------------------------------------------------- one item: one's own, or one shared with the account

def _whose(request: Request, conn, who: Owner, uid: str) -> tuple[Owner, str]:
    """The owner of an item the account may see, and how long the phone may keep it: another's is asked again each time."""
    owner = _run(captures_sharing.reach, conn, request.app.state.data, who, uid)
    return owner, "private, max-age=31536000" if owner.id == who.id else "private, no-cache"


@router.get("/{uid}/rendition", operation_id="capturesRendition", **api_contract.binary("image/webp", page=True))
def rendition(request: Request, uid: str, w: int = 480, conn=Depends(connection), who: Owner = Depends(_reader)):
    """A smaller copy as WebP with no metadata, at the next step of 160, 480, 960, 1600 or 2400 above `w`."""
    owner, cache = _whose(request, conn, who, uid)
    return FileResponse(_run(captures_index.rendition, conn, owner, uid, w), media_type="image/webp", headers={"Cache-Control": cache})


@router.get("/{uid}/file", operation_id="capturesOriginal", **api_contract.binary("application/octet-stream", page=True))
def original(request: Request, uid: str, download: bool = False, conn=Depends(connection), who: Owner = Depends(_reader)):
    """The file as stored (a video plays from here: it answers Range requests, so it can seek); `download` names it, so a browser saves it."""
    owner, cache = _whose(request, conn, who, uid)
    item = _run(captures.get, conn, owner, uid)
    path = _run(captures.file_of, conn, owner, uid)
    return FileResponse(path, media_type=item["mime"] or None, filename=path.name if download else None, headers={"Cache-Control": cache.replace("max-age=31536000", "max-age=86400")})


@router.get("/{uid}/play", operation_id="capturesPlay", **api_contract.binary("video/mp4", page=True))
def play(request: Request, uid: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """A video for the player: its playable copy when one was made (videos.py), else the original."""
    owner, cache = _whose(request, conn, who, uid)
    item = _run(captures.get, conn, owner, uid)
    copy = captures_videos.playable(conn, owner, uid) if item["kind"] == "video" else None
    path = copy or _run(captures.file_of, conn, owner, uid)
    return FileResponse(path, media_type="video/mp4" if copy else item["mime"] or None, headers={"Cache-Control": cache})


@router.get("/{uid}/albums", response_model=m.CapturesAlbumIds, operation_id="capturesAlbumsWith")
def albums_with(uid: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """The manual albums one of the account's pictures is in, its own and the ones it contributed it to."""
    return {"albums": captures_sharing.albums_with(conn, who, uid)}


@router.get("/{uid}/people", response_model=m.CapturesPeopleIn, operation_id="capturesPeopleIn")
def people_in(uid: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """The named or gathered people in one of the account's own pictures."""
    _run(captures.get, conn, who, uid)
    return {"people": captures_people.in_item(conn, who, uid)}


@router.get("/{uid}", response_model=m.CapturesItemDetail, operation_id="capturesItem")
def item(request: Request, uid: str, conn=Depends(connection), who: Owner = Depends(_reader)):
    """One picture or video with the timeline's fields, `binned`, and `albums` (manual and auto) it shows in. Another account's
    shared item comes with `theirs` and `by`, no albums, and is never a favourite here."""
    owner, _ = _whose(request, conn, who, uid)
    found = _run(captures_timeline.one, conn, owner, uid)
    if owner.id != who.id:
        return {**captures_sharing.mark(conn, who, [{**found, "owner": owner.id}])[0], "albums": []}
    return {**found, "albums": [] if found["binned"] else captures_albums.albums_of(conn, who, uid)}
