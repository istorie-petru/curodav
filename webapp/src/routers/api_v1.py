"""The versioned REST API, /api/v1: read-only JSON over `api_service`, for scripts and a future phone app.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Every route needs a bearer token holding the scope of its area (read:notes, read:calendar, read:university, read:media), and an
edit the matching write scope. Errors are
{"detail": {"error", "message"}}. A note answers with an ETag holding its revision, and an edit names it in If-Match.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi.responses import FileResponse
from fastapi import APIRouter, Body, File, Form, UploadFile, Depends, Header, HTTPException, Query, Request, Response

from .. import access_tokens, api_activity, api_calendar, api_files, api_finance, api_habits, api_history, api_discover, api_media, api_service, api_write, book_define, book_search, note_versions, user_profile
from ..api_auth import require, require_read, require_token
from ..deps import account_look, get_db

router = APIRouter(prefix="/api/v1", tags=["api-v1"])

Limit = Annotated[int, Query(ge=1, le=api_service.MAX_LIMIT)]


def _log(conn, token: dict[str, Any], request: Request) -> None:
    what, where = api_activity.describe_request(conn, "GET", request.url.path, request.query_params.get("q", ""))
    access_tokens.log_activity(conn, token["uid"], "api", what, where)


def _found(read, *args, **kwargs):
    try:
        return read(*args, **kwargs)
    except api_service.NotFound:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "Nothing has that uid."}) from None


@router.get("/server")
def server(token=Depends(require_token)):
    """Version, modules on and API features: an app that needs something newer says "update your server"."""
    return api_service.server()


@router.get("/profile")
def profile(conn=Depends(get_db), token=Depends(require_token)):
    """The account's name, bio and pictures, plus its theme key and accent hex so the phone apps can match the web."""
    return {**user_profile.get(conn), **account_look(conn)}


@router.get("/profile/{kind}")
def profile_picture(kind: str, conn=Depends(get_db), token=Depends(require_token)):
    """`avatar` or `banner`; the caller adds `?v=` with the version from /profile to cache it."""
    if kind not in ("avatar", "banner"):
        raise HTTPException(404, detail={"error": "not_found", "message": "No such picture."})
    try:
        data, media_type = user_profile.picture(conn, kind)
    except KeyError:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such picture."}) from None
    return Response(data, media_type=media_type, headers={"Cache-Control": "private, max-age=31536000"})


@router.get("/search")
def search(request: Request, q: str, kinds: Annotated[list[str] | None, Query()] = None, limit: Limit = 20,
           conn=Depends(get_db), token=Depends(require_read)):
    _log(conn, token, request)
    return {"results": api_service.search(conn, q, api_service.kinds_for(token, kinds), limit)}


@router.get("/notes")
def list_notes(request: Request, space: str = "", tag: str = "", note_type: str = "", updated_since: str = "", cursor: str = "",
               limit: Limit = 30, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return api_service.list_notes(conn, space=space, tag=tag, note_type=note_type, updated_since=updated_since,
                                  cursor=cursor, limit=limit)


@router.get("/notes/{uid}")
def get_note(request: Request, response: Response, uid: str, include_blocks: bool = False, conn=Depends(get_db),
             token=Depends(require("read:notes"))):
    _log(conn, token, request)
    note = _found(api_service.get_note, conn, uid, include_blocks=include_blocks)
    response.headers["ETag"] = f'"{note["revision"]}"'
    return note


@router.get("/citations")
def list_citations(request: Request, q: str = "", types: Annotated[list[str] | None, Query()] = None, cursor: str = "",
                   limit: Limit = 30, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return api_service.list_citations(conn, q=q, types=types, cursor=cursor, limit=limit)


@router.get("/citations/{uid}")
def get_citation(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return _found(api_service.get_citation, conn, uid)


def _book(conn, caller, request: Request, run, *args, **kwargs):
    access_tokens.log_activity(conn, caller["uid"], "api", *api_activity.describe_request(conn, "GET", request.url.path, request.query_params.get("q", "")))
    try:
        return run(conn, *args, **kwargs)
    except book_search.BookError as exc:
        raise HTTPException(status_code=422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("/citations/{uid}/book/search")
def search_book(request: Request, uid: str, q: str, mode: str = "words", edition: str = "", format: str = "", limit: Limit = 10,
                conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _book(conn, token, request, book_search.search, uid, q, mode=mode, edition=edition, fmt=format, limit=limit)


@router.get("/citations/{uid}/book/contents")
def book_contents(request: Request, uid: str, edition: str = "", format: str = "", conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _book(conn, token, request, book_search.contents, uid, edition=edition, fmt=format)


@router.get("/citations/{uid}/book/read")
def read_book(request: Request, uid: str, hit: Annotated[int | None, Query(ge=0)] = None, section: Annotated[int | None, Query(ge=0)] = None,
              before: Annotated[int, Query(ge=0, le=5)] = 1, after: Annotated[int, Query(ge=0, le=5)] = 1, edition: str = "", format: str = "",
              conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _book(conn, token, request, book_search.read, uid, token=token["uid"], hit=hit, section=section, before=before, after=after, edition=edition, fmt=format)


@router.get("/entries")
def list_entries(request: Request, q: str = "", kind: str = "", subject: str = "", conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": api_service.list_entries(conn, q=q, kind=kind, subject=subject)}


@router.get("/entry-subjects")
def list_entry_subjects(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": api_service.list_entry_subjects(conn)}


@router.get("/entry-kinds")
def list_entry_kinds(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": api_service.list_entry_kinds(conn)}


@router.get("/entries/{uid}")
def get_entry(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return _found(api_service.get_entry, conn, uid)


@router.get("/tasks")
def list_tasks(request: Request, status: str = "", tag: str = "", due_before: str = "", due_after: str = "", cursor: str = "",
               limit: Limit = 30, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return api_service.list_tasks(conn, status=status, tag=tag, due_before=due_before, due_after=due_after, cursor=cursor,
                                  limit=limit)


@router.get("/tasks/{uid}")
def get_task(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return _found(api_service.get_task, conn, uid)


@router.get("/events")
def list_events(request: Request, start: str = "", end: str = "", tag: str = "", cursor: str = "", limit: Limit = 30,
                conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return api_service.list_events(conn, start=start, end=end, tag=tag, cursor=cursor, limit=limit)


@router.get("/events/{uid}")
def get_event(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return _found(api_service.get_event, conn, uid)


@router.get("/organisation")
def organisation(request: Request, conn=Depends(get_db), token=Depends(require_read)):
    _log(conn, token, request)
    return api_service.list_organisation(conn)


@router.get("/media/now")
def media_now(request: Request, finished_days: Annotated[int, Query(ge=0, le=3650)] = 60, conn=Depends(get_db),
              token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return api_service.media_now(conn, finished_days=finished_days)


@router.get("/library/stats")
def library_stats(request: Request, range: str = "year", conn=Depends(get_db), token=Depends(require("read:notes"))):
    """Reading statistics: time read, progress, books finished, streaks, for the week, month, year or all time."""
    _log(conn, token, request)
    return api_service.reading_stats(conn, range)


@router.get("/university")
def university_overview(request: Request, semester_uid: str = "", conn=Depends(get_db), token=Depends(require("read:university"))):
    _log(conn, token, request)
    return _found(api_service.university_overview, conn, semester_uid=semester_uid)


@router.get("/university/exams")
def list_exams(request: Request, semester_uid: str = "", discipline: str = "", upcoming: bool = False, conn=Depends(get_db),
               token=Depends(require("read:university"))):
    _log(conn, token, request)
    return _found(api_service.list_exams, conn, semester_uid=semester_uid, discipline=discipline, upcoming=upcoming)


@router.get("/university/disciplines/{name}")
def get_discipline(request: Request, name: str, semester_uid: str = "", conn=Depends(get_db), token=Depends(require("read:university"))):
    _log(conn, token, request)
    return _found(api_service.get_discipline, conn, name, semester_uid=semester_uid)


_EDIT_STATUS = {"conflict": 409, "not_found": 404, "invalid": 422, "forbidden": 403}


def _edit(run, *args, **kwargs):
    try:
        return run(*args, **kwargs)
    except api_write.EditError as exc:
        raise HTTPException(status_code=_EDIT_STATUS[exc.code], detail={"error": exc.code, "message": str(exc)}) from None


@router.patch("/notes/{uid}/blocks")
def edit_note(request: Request, response: Response, uid: str, body: Annotated[dict[str, Any], Body()],
              if_match: Annotated[str, Header()] = "", conn=Depends(get_db), token=Depends(require("write:notes"))):
    """Body: {"ops": [...], "summary": "..."} with the Markdown operations of MCP's edit_note (find, heading); the revision
    comes from If-Match (or "revision" in the body). The path keeps its old name so clients need no new URL."""
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PATCH", request.url.path))
    revision = if_match.strip().strip('"') or str(body.get("revision") or "")
    result = _edit(api_history.run_tracked, conn, "edit_note", {"uid": uid}, lambda: api_write.edit_note(
        conn, uid, revision, body.get("ops"), source="api", token_uid=token["uid"], summary=str(body.get("summary") or "")),
        source="api", token_uid=token["uid"])
    response.headers["ETag"] = f'"{result["revision"]}"'
    return result


@router.get("/notes/{uid}/versions")
def list_note_versions(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": note_versions.list_versions(conn, uid)}


@router.get("/note-versions/{version_uid}")
def get_note_version(request: Request, version_uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return _edit(api_write.get_version, conn, version_uid)


@router.post("/note-versions/{version_uid}/restore")
def restore_note_version(request: Request, version_uid: str, conn=Depends(get_db), token=Depends(require("write:notes"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_history.run_tracked, conn, "restore_note_version", {"version_uid": version_uid},
                 lambda: api_write.restore_version(conn, version_uid, source="api", token_uid=token["uid"]), source="api", token_uid=token["uid"])


@router.get("/reminders")
def reminder_settings(request: Request, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """How the web is set to remind, for a phone app that makes its reminders itself."""
    from .. import reminders
    return reminders.phone_settings(conn)


@router.get("/time-blocks")
def time_blocks(request: Request, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """Sleep and leisure time as set on the web, for the phone's own reminders and its calendar."""
    from .. import db
    return {"items": [{"uid": b["uid"], "kind": b["kind"], "label": b.get("label") or "", "start_time": b["start_time"], "end_time": b["end_time"],
                       "days": db.time_block_days(b)} for b in db.list_time_blocks(conn)]}


@router.post("/reminders/phone")
def phone_checkin(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """A phone app says which reminder types it now makes, so phone browsers stop getting them as Web Push."""
    from .. import reminders
    types = body.get("types")
    if not isinstance(types, list) or not all(isinstance(t, str) for t in types):
        raise HTTPException(422, {"error": "types_must_be_a_list"})
    _log(conn, token, request)
    return reminders.phone_checkin(conn, access_tokens.app_of(token) or "phone", types)


@router.post("/tasks", status_code=201)
def create_task(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
                token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.save_task, conn, fields=body)


@router.patch("/tasks/{uid}")
def change_task(request: Request, uid: str, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
                token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PATCH", request.url.path))
    return _edit(api_calendar.save_task, conn, uid=uid, fields=body)


@router.post("/events", status_code=201)
def create_event(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
                 token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.save_event, conn, fields=body)


@router.patch("/events/{uid}")
def change_event(request: Request, uid: str, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
                 token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PATCH", request.url.path))
    return _edit(api_calendar.save_event, conn, uid=uid, fields=body)


@router.post("/tasks/{uid}/duplicate", status_code=201)
def duplicate_task(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.duplicate_task, conn, uid)


@router.post("/events/{uid}/duplicate", status_code=201)
def duplicate_event(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.duplicate_event, conn, uid)


@router.delete("/tasks/{uid}")
def delete_task(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "DELETE", request.url.path))
    return _edit(api_calendar.delete_task, conn, uid)


@router.delete("/events/{uid}")
def delete_event(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "DELETE", request.url.path))
    return _edit(api_calendar.delete_event, conn, uid)


@router.get("/habits")
def list_habits(request: Request, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return api_habits.list_habits(conn)


@router.get("/habits/{uid}")
def get_habit(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return _edit(api_habits.get_habit, conn, uid)


@router.put("/habits/{uid}/days/{day}")
def set_habit_day(request: Request, uid: str, day: str, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
                  token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PUT", request.url.path))
    return _edit(api_habits.set_day, conn, uid, day, body)


@router.get("/files")
def list_files(request: Request, path: str = "", conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    return _edit(api_files.list_folder, conn, path)


@router.get("/files/search")
def search_files(request: Request, q: str, conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    return _edit(api_files.search, conn, q)


@router.get("/files/recent")
def recent_files(request: Request, limit: int = 50, conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    return api_files.recent(conn, limit)


@router.get("/files/thumbnail")
def file_thumbnail(request: Request, path: str, size: int = 256, conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    data = _edit(api_files.thumbnail, conn, path, size)
    return Response(data, media_type="image/png" if data[:4] == b"\x89PNG" else "image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/files/content")
def file_content(request: Request, path: str, conn=Depends(get_db), token=Depends(require("read:files"))):
    """The file's bytes, with Range support for streaming and resuming downloads."""
    _log(conn, token, request)
    return FileResponse(_edit(api_files.file_path, conn, path))


@router.put("/files/content")
def save_file(request: Request, path: str, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
              token=Depends(require("write:files"))):
    """Body: {"text": "..."}; saves a text file under Home that is the user's own (up to 2 MB)."""
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PUT", request.url.path))
    return _edit(api_files.save_text, conn, path, str(body.get("text") or ""))


def _file_write(request: Request, conn, token, method: str) -> None:
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, method, request.url.path))


@router.post("/files/folder", status_code=201)
def new_folder(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("write:files"))):
    """Body: {"path": parent folder, "name": new folder name}."""
    _file_write(request, conn, token, "POST")
    return _edit(api_files.make_folder, conn, str(body.get("path") or ""), str(body.get("name") or ""))


@router.post("/files/upload", status_code=201)
def upload_file(request: Request, path: Annotated[str, Form()] = "", conflict: Annotated[str, Form()] = "keep_both",
                file: UploadFile = File(...), conn=Depends(get_db), token=Depends(require("write:files"))):
    """Multipart: `path` is the folder, `file` the content; `conflict` (keep_both, replace, skip) says what to do when the name is taken."""
    _file_write(request, conn, token, "POST")
    return _edit(api_files.upload, conn, path, file.filename or "", file.file, conflict)


@router.post("/files/rename")
def rename_file(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("write:files"))):
    _file_write(request, conn, token, "POST")
    return _edit(api_files.rename, conn, str(body.get("path") or ""), str(body.get("name") or ""))


@router.post("/files/move")
def move_file(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("write:files"))):
    _file_write(request, conn, token, "POST")
    return _edit(api_files.move, conn, str(body.get("path") or ""), str(body.get("to") or ""))


@router.delete("/files")
def delete_file(request: Request, path: str, conn=Depends(get_db), token=Depends(require("write:files"))):
    """Moves to the trash; the answer's trash_id restores it (POST /files/trash/restore)."""
    _file_write(request, conn, token, "DELETE")
    return _edit(api_files.delete, conn, path)


@router.get("/files/trash")
def trash(request: Request, conn=Depends(get_db), token=Depends(require("write:files"))):
    _log(conn, token, request)
    return api_files.trash_list(conn)


@router.post("/files/trash/restore")
def trash_restore(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("write:files"))):
    _file_write(request, conn, token, "POST")
    return _edit(api_files.trash_restore, conn, str(body.get("id") or ""))


@router.delete("/files/trash", status_code=204)
def trash_purge(request: Request, id: str, conn=Depends(get_db), token=Depends(require("write:files"))):
    """Permanently removes one item from the trash."""
    _file_write(request, conn, token, "DELETE")
    _edit(api_files.trash_purge, conn, id)
    return Response(status_code=204)


# ---- Media: the library for the phone Media app ----

Body_ = Annotated[dict[str, Any], Body()]


@router.get("/media/items")
def media_items(request: Request, conn=Depends(get_db), token=Depends(require("read:media"))):
    _log(conn, token, request)
    return api_media.catalogue(conn)


@router.get("/media/browse")
def media_browse(request: Request, kind: str, genre: str = "", year: int = 0, conn=Depends(get_db), token=Depends(require("read:media"))):
    """Lists of things to add: trending, popular and highest rated, from the lookup sources."""
    _log(conn, token, request)
    return _edit(api_discover.browse, conn, kind, genre, year)


@router.get("/media/search")
def media_search(request: Request, kind: str, q: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    _log(conn, token, request)
    return _edit(api_discover.search, conn, kind, q)


@router.get("/media/browse/cover")
def media_browse_cover(request: Request, u: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    return Response(_edit(api_discover.cover, u, api_discover.covers_folder(request.app.state.settings.db_path)), media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/media/items", status_code=201)
def media_add(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("write:media"))):
    """Adds a browse or search result to the library, with its status and rating."""
    return _media_write(request, conn, token, api_discover.add, body)


@router.get("/media/items/{uid}/cover")
def media_cover(uid: str, size: int = 0, conn=Depends(get_db), token=Depends(require("read:media"))):
    """The cover; `size` asks for a smaller JPEG for grids."""
    found = _edit(api_media.cover_image, conn, uid, size)
    headers = {"Cache-Control": "private, max-age=86400"}
    return Response(found, media_type="image/jpeg", headers=headers) if isinstance(found, bytes) else FileResponse(found, headers=headers)


@router.get("/media/items/{uid}/citation")
def media_citation(uid: str, edition: str = "", conn=Depends(get_db), token=Depends(require("read:media"))):
    return _edit(api_media.citation, conn, uid, edition)


@router.get("/media/lookups")
def media_lookups(conn=Depends(get_db), token=Depends(require("read:media"))):
    return api_media.lookups(conn)


@router.get("/finance")
def finance_overview(request: Request, conn=Depends(get_db), token=Depends(require("read:finance"))):
    _log(conn, token, request)
    return _edit(api_finance.overview, conn)


@router.get("/finance/transactions")
def finance_transactions(request: Request, since: str = "", offset: int = 0, limit: int = api_finance.MAX_PAGE,
                         conn=Depends(get_db), token=Depends(require("read:finance"))):
    _log(conn, token, request)
    return _edit(api_finance.list_transactions, conn, since, offset, limit)


def _money_write(request: Request, conn, token, run, *args):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))
    return _edit(run, conn, *args)


@router.post("/finance/transactions", status_code=201)
def finance_add(request: Request, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db), token=Depends(require("write:finance"))):
    return _money_write(request, conn, token, api_finance.add_transaction, body)


@router.put("/finance/transactions/{uid}")
def finance_change(request: Request, uid: str, body: Annotated[dict[str, Any], Body()], conn=Depends(get_db),
                   token=Depends(require("write:finance"))):
    return _money_write(request, conn, token, api_finance.change_transaction, uid, body)


@router.delete("/finance/transactions/{uid}")
def finance_delete(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:finance"))):
    return _money_write(request, conn, token, api_finance.delete_transaction, uid)


@router.get("/media/define")
def media_define(q: str = "", lang: str = "en", token=Depends(require("read:media"))):
    """The dictionary the web reader shows for selected words."""
    return book_define.define(q, lang)


@router.get("/media/items/{uid}/rating")
def media_rating(uid: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    return _edit(api_media.rating, conn, uid)


@router.get("/media/stats")
def media_stats(range: str = "year", conn=Depends(get_db), token=Depends(require("read:media"))):
    """Reading statistics for the week, month, year or all time."""
    return api_service.reading_stats(conn, range)


@router.get("/media/items/{uid}/file")
def media_file(request: Request, uid: str, edition: str, format: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    """A book file, with Range support so a download can resume."""
    _log(conn, token, request)
    path, fmt = _edit(api_media.book_file, conn, uid, edition, format)
    return FileResponse(path, filename=f"book.{fmt.lower()}")


@router.get("/media/items/{uid}/reading")
def media_reading(uid: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    return _edit(api_media.reading, conn, uid)


def _media_write(request: Request, conn, token, run, *args):
    result = _edit(run, conn, *args)
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))
    return result


@router.put("/media/items/{uid}/position")
def media_position(uid: str, body: Body_, conn=Depends(get_db), token=Depends(require("write:media"))):
    """Body: {"cfi", "fraction", "at"}. Not logged: a reader sends it every few pages."""
    return _edit(api_media.save_position, conn, uid, body)


@router.post("/media/items/{uid}/time")
def media_time(uid: str, body: Body_, conn=Depends(get_db), token=Depends(require("write:media"))):
    """Body: {"seconds", "day"}. Not logged, like the position."""
    return _edit(api_media.add_reading_time, conn, uid, body)


@router.post("/media/items/{uid}/highlights", status_code=201)
def media_add_highlight(request: Request, uid: str, body: Body_, conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.add_highlight, uid, body)


@router.patch("/media/items/{uid}/highlights/{highlight}")
def media_change_highlight(request: Request, uid: str, highlight: str, body: Body_, conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.change_highlight, uid, highlight, body)


@router.delete("/media/items/{uid}/highlights/{highlight}", status_code=204)
def media_remove_highlight(request: Request, uid: str, highlight: str, conn=Depends(get_db), token=Depends(require("write:media"))):
    _media_write(request, conn, token, api_media.remove_highlight, uid, highlight)
    return Response(status_code=204)


@router.post("/media/items/{uid}/bookmarks", status_code=201)
def media_add_bookmark(request: Request, uid: str, body: Body_, conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.add_bookmark, uid, body)


@router.delete("/media/items/{uid}/bookmarks/{bookmark}", status_code=204)
def media_remove_bookmark(request: Request, uid: str, bookmark: str, conn=Depends(get_db), token=Depends(require("write:media"))):
    _media_write(request, conn, token, api_media.remove_bookmark, uid, bookmark)
    return Response(status_code=204)


@router.patch("/media/items/{uid}/tracking")
def media_tracking(request: Request, uid: str, body: Body_, conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.track, uid, body)
