"""The versioned REST API, /api/v1: read-only JSON over `api_service`, for scripts and a future phone app.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Every route needs a bearer token holding the scope of its area (read:notes, read:calendar, read:university, read:media), and an
edit the matching write scope. Errors are
{"detail": {"error", "message"}}. A note answers with an ETag holding its revision, and an edit names it in If-Match.
A task, an event and a file answer with an ETag too (`updated_at`, `modified`). A change or a delete may name it in If-Match, or in the
body as `expected_updated`: when the item changed since, it is a 409 whose detail holds the item as it is now in `current`.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi.responses import FileResponse
from fastapi import Body, File, Form, UploadFile, Depends, Header, HTTPException, Query, Request, Response

from .. import api_contract, access_tokens, api_activity, api_calendar, api_files, api_finance, api_habits, api_history, api_discover, api_media, api_service, api_sources, api_write, book_define, book_search, db, i18n, note_versions, user_profile
from ..api_answers import expected, still, tagged
from ..api_contract import takes
from ..api_models import bodies, bodies_media, files, media, notes, organiser, university
from ..api_models.common import NoteMade, Ok, Uid
from ..api_models.finance import Account, FinanceOverview, LimitGone, MonthlyLimit, Transaction, Transactions
from ..api_auth import require, require_read, require_token
from ..deps import account_look, get_db

router = api_contract.router("/api/v1")

Limit = Annotated[int, Query(ge=1, le=api_service.MAX_LIMIT)]


def _log(conn, token: dict[str, Any], request: Request) -> None:
    what, where = api_activity.describe_request(conn, "GET", request.url.path, request.query_params.get("q", ""))
    access_tokens.log_activity(conn, token["uid"], "api", what, where)


def _found(read, *args, **kwargs):
    try:
        return read(*args, **kwargs)
    except api_service.NotFound:
        raise HTTPException(status_code=404, detail={"error": "not_found", "message": "Nothing has that uid."}) from None


@router.get("/server", response_model=organiser.ServerInfo, operation_id="server")
def server(token=Depends(require_token)):
    """Version, modules on and API features: an app that needs something newer says "update your server"."""
    return api_service.server()


@router.get("/token", response_model=organiser.TokenInfo, operation_id="tokenInfo")
def token_info(token=Depends(require_token)):
    """What the presented token may do: the apps beside the hub (Captures) ask this for a phone's token (canon 23)."""
    return {"scopes": sorted(access_tokens.normal_scopes(token.get("scopes"), "").split()), "kind": token.get("kind", ""), "name": token.get("name", "")}


@router.delete("/token", response_model=Ok, operation_id="tokenEnd")
def token_end(conn=Depends(get_db), token=Depends(require_token)):
    """Ends the presented token: an app that signed its admin in with Curodav needs it no longer (canon 23)."""
    access_tokens.revoke_token(conn, token["uid"])
    return {"ok": True}


@router.get("/profile", response_model=organiser.Profile, operation_id="profile")
def profile(conn=Depends(get_db), token=Depends(require_token)):
    """The account's name, bio and pictures, plus its theme key, accent hex and interface language so the phone apps can match the web."""
    return {**user_profile.get(conn), **account_look(conn), "language": i18n.interface_language(conn)}


@router.get("/apps", response_model=organiser.Apps, operation_id="apps")
def apps(conn=Depends(get_db), token=Depends(require_token)):
    """The hub's "All apps" (sidebar_apps.grouped), so an app that runs on its own can show the same panel. Names and headings are the
    English keys of the catalogs: the app translates them into its own reader's language."""
    from .. import modules, sidebar_apps

    groups = sidebar_apps.grouped(sidebar_apps.layout(conn, modules.is_enabled))
    return {"groups": [{"title": g["title"], "apps": [{"key": a["key"], "name": a["name"], "icon": a["icon"], "href": a["href"]} for a in g["apps"]]}
                       for g in groups]}


@router.get("/profile/{kind}", operation_id="profilePicture", **api_contract.binary("image/jpeg"))
def profile_picture(kind: str, conn=Depends(get_db), token=Depends(require_token)):
    """`avatar` or `banner`; the caller adds `?v=` with the version from /profile to cache it."""
    if kind not in ("avatar", "banner"):
        raise HTTPException(404, detail={"error": "not_found", "message": "No such picture."})
    try:
        data, media_type = user_profile.picture(conn, kind)
    except KeyError:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such picture."}) from None
    return Response(data, media_type=media_type, headers={"Cache-Control": "private, max-age=31536000"})


@router.get("/search", response_model=organiser.SearchResults, operation_id="search")
def search(request: Request, q: str, kinds: Annotated[list[str] | None, Query()] = None, limit: Limit = 20,
           conn=Depends(get_db), token=Depends(require_read)):
    _log(conn, token, request)
    return {"results": api_service.search(conn, q, api_service.kinds_for(token, kinds), limit)}


@router.get("/notes", response_model=notes.NotePage, operation_id="listNotes")
def list_notes(request: Request, space: str = "", tag: str = "", note_type: str = "", updated_since: str = "", cursor: str = "",
               limit: Limit = 30, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return api_service.list_notes(conn, space=space, tag=tag, note_type=note_type, updated_since=updated_since,
                                  cursor=cursor, limit=limit)


@router.get("/notes/{uid}", response_model=notes.Note, operation_id="getNote")
def get_note(request: Request, response: Response, uid: str, include_blocks: bool = False, conn=Depends(get_db),
             token=Depends(require("read:notes"))):
    _log(conn, token, request)
    note = _found(api_service.get_note, conn, uid, include_blocks=include_blocks)
    response.headers["ETag"] = f'"{note["revision"]}"'
    return note


@router.get("/sources", response_model=notes.SourcePage, operation_id="listSources")
def list_sources(request: Request, q: str = "", limit: Limit = 50, conn=Depends(get_db), token=Depends(require("read:notes"))):
    """Notebook Sources, the works notes cite, by title."""
    _log(conn, token, request)
    return api_sources.list_sources(conn, q=q, limit=limit)


@router.get("/sources/{ref}", response_model=notes.SourceDetail, operation_id="getSource")
def get_source(request: Request, ref: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    """One source by its ref or handle, with the notes that cite it."""
    _log(conn, token, request)
    return _found(_edit, api_sources.get_source, conn, ref)


@router.post("/sources", response_model=notes.Source, operation_id="createSource")
def create_source(request: Request, body: takes(bodies.SourceBody), conn=Depends(get_db), token=Depends(require("write:notes"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_sources.save_source, conn, body)


@router.patch("/sources/{ref}", response_model=notes.Source, operation_id="updateSource")
def update_source(request: Request, ref: str, body: takes(bodies.SourceBody), conn=Depends(get_db), token=Depends(require("write:notes"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PATCH", request.url.path))
    return _found(_edit, api_sources.save_source, conn, body, ref)


@router.get("/citations", response_model=notes.CitationPage, operation_id="listCitations")
def list_citations(request: Request, q: str = "", types: Annotated[list[str] | None, Query()] = None, cursor: str = "",
                   limit: Limit = 30, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return api_service.list_citations(conn, q=q, types=types, cursor=cursor, limit=limit)


@router.get("/citations/{uid}", response_model=notes.CitationDetail, operation_id="getCitation")
def get_citation(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return _found(api_service.get_citation, conn, uid)


def _book(conn, caller, request: Request, run, *args, **kwargs):
    access_tokens.log_activity(conn, caller["uid"], "api", *api_activity.describe_request(conn, "GET", request.url.path, request.query_params.get("q", "")))
    try:
        return run(conn, *args, **kwargs)
    except book_search.BookError as exc:
        raise HTTPException(status_code=422, detail={"error": "invalid", "message": str(exc)}) from None


@router.get("/citations/{uid}/book/search", response_model=notes.BookHits, operation_id="searchBook")
def search_book(request: Request, uid: str, q: str, mode: str = "words", edition: str = "", format: str = "", limit: Limit = 10,
                conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _book(conn, token, request, book_search.search, uid, q, mode=mode, edition=edition, fmt=format, limit=limit)


@router.get("/citations/{uid}/book/contents", response_model=notes.BookContents, operation_id="bookContents")
def book_contents(request: Request, uid: str, edition: str = "", format: str = "", conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _book(conn, token, request, book_search.contents, uid, edition=edition, fmt=format)


@router.get("/citations/{uid}/book/read", response_model=notes.BookPassage, operation_id="readBook")
def read_book(request: Request, uid: str, hit: Annotated[int | None, Query(ge=0)] = None, section: Annotated[int | None, Query(ge=0)] = None,
              before: Annotated[int, Query(ge=0, le=5)] = 1, after: Annotated[int, Query(ge=0, le=5)] = 1, edition: str = "", format: str = "",
              conn=Depends(get_db), token=Depends(require("read:notes"))):
    return _book(conn, token, request, book_search.read, uid, token=token["uid"], hit=hit, section=section, before=before, after=after, edition=edition, fmt=format)


@router.get("/entries", response_model=notes.Entries, operation_id="listEntries")
def list_entries(request: Request, q: str = "", kind: str = "", subject: str = "", conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": api_service.list_entries(conn, q=q, kind=kind, subject=subject)}


@router.get("/entry-subjects", response_model=notes.EntrySubjects, operation_id="listEntrySubjects")
def list_entry_subjects(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": api_service.list_entry_subjects(conn)}


@router.get("/entry-kinds", response_model=notes.EntryKinds, operation_id="listEntryKinds")
def list_entry_kinds(request: Request, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": api_service.list_entry_kinds(conn)}


@router.get("/entries/{uid}", response_model=notes.EntryDetail, operation_id="getEntry")
def get_entry(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return _found(api_service.get_entry, conn, uid)


@router.get("/tasks", response_model=organiser.TaskPage, operation_id="listTasks")
def list_tasks(request: Request, status: str = "", tag: str = "", due_before: str = "", due_after: str = "", cursor: str = "",
               limit: Limit = 30, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return api_service.list_tasks(conn, status=status, tag=tag, due_before=due_before, due_after=due_after, cursor=cursor,
                                  limit=limit)


@router.get("/tasks/{uid}", response_model=organiser.Task, operation_id="getTask")
def get_task(request: Request, response: Response, uid: str, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return tagged(response, _found(api_service.get_task, conn, uid))


@router.get("/events", response_model=organiser.EventPage, operation_id="listEvents")
def list_events(request: Request, start: str = "", end: str = "", tag: str = "", cursor: str = "", limit: Limit = 30,
                conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return api_service.list_events(conn, start=start, end=end, tag=tag, cursor=cursor, limit=limit)


@router.get("/events/{uid}", response_model=organiser.Event, operation_id="getEvent")
def get_event(request: Request, response: Response, uid: str, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return tagged(response, _found(api_service.get_event, conn, uid))


@router.get("/time-allocations", response_model=organiser.TimeAllocations, operation_id="listTimeAllocations")
def list_time_allocations(request: Request, start: str, end: str = "", conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """Each day's time allocations from `start` to `end` (both YYYY-MM-DD, at most 42 days), rules and hand-made ones together."""
    _log(conn, token, request)
    try:
        return api_calendar.list_allocations(conn, start, end)
    except api_write.EditError as exc:
        raise HTTPException(400, detail={"error": exc.code, "message": str(exc)}) from None


@router.post("/time-allocations", status_code=201, response_model=organiser.TimeAllocation, operation_id="createTimeAllocation")
def create_time_allocation(request: Request, body: takes(bodies.TimeAllocationBody), conn=Depends(get_db),
                           token=Depends(require("write:calendar"))):
    """Time made by hand for one day; it takes its hours out of any rule's that day."""
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    try:
        return api_calendar.add_allocation(conn, body)
    except api_write.EditError as exc:
        raise HTTPException(400, detail={"error": exc.code, "message": str(exc)}) from None


@router.delete("/time-allocations/{uid}", response_model=Ok, operation_id="deleteTimeAllocation")
def delete_time_allocation(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    """Takes away time made by hand; a rule's changed day is freed instead, and the rule stays."""
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "DELETE", request.url.path))
    row = db.get_allocation(conn, uid)
    if row is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "No such allocation"})
    if row["rule_uid"]:
        db.update_allocation(conn, uid, skipped=1)
    else:
        db.delete_allocation(conn, uid)
    return {"ok": True}


@router.get("/organisation", response_model=organiser.Organisation, operation_id="organisation")
def organisation(request: Request, conn=Depends(get_db), token=Depends(require_read)):
    _log(conn, token, request)
    return api_service.list_organisation(conn)


@router.get("/media/now", response_model=notes.CitationsNow, operation_id="mediaNow")
def media_now(request: Request, finished_days: Annotated[int, Query(ge=0, le=3650)] = 60, conn=Depends(get_db),
              token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return api_service.media_now(conn, finished_days=finished_days)


@router.get("/library/stats", response_model=notes.ReadingStats, operation_id="libraryStats")
def library_stats(request: Request, range: str = "year", conn=Depends(get_db), token=Depends(require("read:notes"))):
    """Reading statistics: time read, progress, books finished, streaks, for the week, month, year or all time."""
    _log(conn, token, request)
    return api_service.reading_stats(conn, range)


@router.get("/university", response_model=university.UniversityOverview, operation_id="universityOverview")
def university_overview(request: Request, semester_uid: str = "", conn=Depends(get_db), token=Depends(require("read:university"))):
    _log(conn, token, request)
    return _found(api_service.university_overview, conn, semester_uid=semester_uid)


@router.get("/university/exams", response_model=university.UniversityExams, operation_id="listExams")
def list_exams(request: Request, semester_uid: str = "", discipline: str = "", upcoming: bool = False, conn=Depends(get_db),
               token=Depends(require("read:university"))):
    _log(conn, token, request)
    return _found(api_service.list_exams, conn, semester_uid=semester_uid, discipline=discipline, upcoming=upcoming)


@router.get("/university/next", response_model=university.UniversityNext, operation_id="universityNext")
def university_next(request: Request, conn=Depends(get_db), token=Depends(require("read:university"))):
    """The next class, and the next exam, deadline or homework, for a card on the phone. Each is null when there is none, and all three
    are without a current semester."""
    _log(conn, token, request)
    return api_service.university_next(conn)


@router.get("/university/disciplines/{name}", response_model=university.UniversityDisciplineDetail, operation_id="getDiscipline")
def get_discipline(request: Request, name: str, semester_uid: str = "", conn=Depends(get_db), token=Depends(require("read:university"))):
    _log(conn, token, request)
    return _found(api_service.get_discipline, conn, name, semester_uid=semester_uid)


_EDIT_STATUS = {"conflict": 409, "not_found": 404, "invalid": 422, "forbidden": 403}


def _same_task(conn, uid: str, seen: str) -> None:
    if seen and (task := db.get_task(conn, uid)) and not task.get("is_habit"):
        still(seen, api_service.get_task(conn, uid), "task")


def _same_event(conn, uid: str, seen: str) -> None:
    if seen and db.get_event(conn, uid):
        still(seen, api_service.get_event(conn, uid), "event")


def _same_file(conn, path: str, seen: str) -> None:
    if seen:
        item, moved = _edit(api_files.present, conn, path)
        still(seen, item, (item or {}).get("type", "file"), moved=moved)


def _edit(run, *args, **kwargs):
    try:
        return run(*args, **kwargs)
    except api_write.EditError as exc:
        raise HTTPException(status_code=_EDIT_STATUS[exc.code], detail={"error": exc.code, "message": str(exc)}) from None


@router.patch("/notes/{uid}/blocks", response_model=notes.NoteEdited, operation_id="editNote")
def edit_note(request: Request, response: Response, uid: str, body: takes(bodies.NoteEditBody),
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


@router.get("/notes/{uid}/versions", response_model=notes.NoteVersions, operation_id="listNoteVersions")
def list_note_versions(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return {"items": note_versions.list_versions(conn, uid)}


@router.get("/note-versions/{version_uid}", response_model=notes.NoteVersionText, operation_id="getNoteVersion")
def get_note_version(request: Request, version_uid: str, conn=Depends(get_db), token=Depends(require("read:notes"))):
    _log(conn, token, request)
    return _edit(api_write.get_version, conn, version_uid)


@router.post("/note-versions/{version_uid}/restore", response_model=notes.NoteRestored, operation_id="restoreNoteVersion")
def restore_note_version(request: Request, version_uid: str, conn=Depends(get_db), token=Depends(require("write:notes"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_history.run_tracked, conn, "restore_note_version", {"version_uid": version_uid},
                 lambda: api_write.restore_version(conn, version_uid, source="api", token_uid=token["uid"]), source="api", token_uid=token["uid"])


@router.get("/reminders", response_model=organiser.ReminderSettings, operation_id="reminderSettings")
def reminder_settings(request: Request, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """How the web is set to remind, for a phone app that makes its reminders itself."""
    from .. import reminders
    return reminders.phone_settings(conn)


@router.get("/time-blocks", response_model=organiser.TimeBlocks, operation_id="timeBlocks")
def time_blocks(request: Request, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """Sleep and leisure time as set on the web, for the phone's own reminders and its calendar."""
    from .. import db
    return {"items": [{"uid": b["uid"], "kind": b["kind"], "label": b.get("label") or "", "start_time": b["start_time"], "end_time": b["end_time"],
                       "days": db.time_block_days(b)} for b in db.list_time_blocks(conn)]}


@router.post("/reminders/phone", response_model=organiser.ReminderSettings, operation_id="phoneCheckin")
def phone_checkin(request: Request, body: takes(bodies.ReminderTypesBody), conn=Depends(get_db), token=Depends(require("read:calendar"))):
    """A phone app says which reminder types it now makes, so phone browsers stop getting them as Web Push."""
    from .. import reminders
    types = body.get("types")
    if not isinstance(types, list) or not all(isinstance(t, str) for t in types):
        raise HTTPException(422, {"error": "types_must_be_a_list"})
    _log(conn, token, request)
    return reminders.phone_checkin(conn, access_tokens.app_of(token) or "phone", types)


@router.post("/tasks", status_code=201, response_model=organiser.Task, operation_id="createTask")
def create_task(request: Request, body: takes(bodies.TaskBody), conn=Depends(get_db),
                token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.save_task, conn, fields=body)


@router.patch("/tasks/{uid}", response_model=organiser.Task, operation_id="changeTask", responses={409: {"model": organiser.TaskConflict}})
def change_task(request: Request, response: Response, uid: str, body: takes(bodies.TaskBody), if_match: Annotated[str, Header()] = "", conn=Depends(get_db),
                token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PATCH", request.url.path))
    _same_task(conn, uid, expected(if_match, body))
    return tagged(response, _edit(api_calendar.save_task, conn, uid=uid, fields=body))


@router.post("/events", status_code=201, response_model=organiser.Event, operation_id="createEvent")
def create_event(request: Request, body: takes(bodies.EventBody), conn=Depends(get_db),
                 token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.save_event, conn, fields=body)


@router.patch("/events/{uid}", response_model=organiser.Event, operation_id="changeEvent", responses={409: {"model": organiser.EventConflict}})
def change_event(request: Request, response: Response, uid: str, body: takes(bodies.EventBody), if_match: Annotated[str, Header()] = "",
                 scope: Literal["this", "following", "all"] = Query("this", description="the dates of a repeating event the change covers (calendar.repeats)"),
                 conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PATCH", request.url.path))
    _same_event(conn, uid, expected(if_match, body))
    return tagged(response, _edit(api_calendar.save_event, conn, uid=uid, fields=body, scope=scope))


@router.post("/tasks/{uid}/duplicate", status_code=201, response_model=organiser.Task, operation_id="duplicateTask")
def duplicate_task(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.duplicate_task, conn, uid)


@router.post("/events/{uid}/duplicate", status_code=201, response_model=organiser.Event, operation_id="duplicateEvent")
def duplicate_event(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "POST", request.url.path))
    return _edit(api_calendar.duplicate_event, conn, uid)


@router.delete("/tasks/{uid}", response_model=organiser.CalendarDeleted, operation_id="deleteTask", responses={409: {"model": organiser.TaskConflict}})
def delete_task(request: Request, uid: str, if_match: Annotated[str, Header()] = "", conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "DELETE", request.url.path))
    _same_task(conn, uid, expected(if_match))
    return _edit(api_calendar.delete_task, conn, uid)


@router.delete("/events/{uid}", response_model=organiser.CalendarDeleted, operation_id="deleteEvent", responses={409: {"model": organiser.EventConflict}})
def delete_event(request: Request, uid: str, if_match: Annotated[str, Header()] = "",
                 scope: Literal["this", "following", "all"] = Query("this", description="the dates of a repeating event deleted (calendar.repeats)"),
                 conn=Depends(get_db), token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "DELETE", request.url.path))
    _same_event(conn, uid, expected(if_match))
    return _edit(api_calendar.delete_event, conn, uid, scope)


@router.get("/habits", response_model=organiser.HabitList, operation_id="listHabits")
def list_habits(request: Request, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return api_habits.list_habits(conn)


@router.get("/habits/{uid}", response_model=organiser.HabitDetail, operation_id="getHabit")
def get_habit(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("read:calendar"))):
    _log(conn, token, request)
    return _edit(api_habits.get_habit, conn, uid)


@router.put("/habits/{uid}/days/{day}", response_model=organiser.HabitDetail, operation_id="setHabitDay")
def set_habit_day(request: Request, uid: str, day: str, body: takes(bodies.HabitDayBody), conn=Depends(get_db),
                  token=Depends(require("write:calendar"))):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PUT", request.url.path))
    return _edit(api_habits.set_day, conn, uid, day, body)


@router.get("/files", response_model=files.FileFolder, operation_id="listFiles")
def list_files(request: Request, path: str = "", conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    return _edit(api_files.list_folder, conn, path)


@router.get("/files/search", response_model=files.FileSearch, operation_id="searchFiles")
def search_files(request: Request, q: str, conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    return _edit(api_files.search, conn, q)


@router.get("/files/recent", response_model=files.FileList, operation_id="recentFiles")
def recent_files(request: Request, limit: int = 50, conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    return api_files.recent(conn, limit)


@router.get("/files/thumbnail", operation_id="fileThumbnail", **api_contract.binary("image/webp"))
def file_thumbnail(request: Request, path: str, size: int = 256, conn=Depends(get_db), token=Depends(require("read:files"))):
    _log(conn, token, request)
    data = _edit(api_files.thumbnail, conn, path, size)
    return Response(data, media_type="image/png" if data[:4] == b"\x89PNG" else "image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/files/content", operation_id="fileContent", **api_contract.binary("application/octet-stream"))
def file_content(request: Request, path: str, conn=Depends(get_db), token=Depends(require("read:files"))):
    """The file's bytes, with Range support for streaming and resuming downloads."""
    _log(conn, token, request)
    item, _ = _edit(api_files.present, conn, path)
    return FileResponse(_edit(api_files.file_path, conn, path), headers={"ETag": f'"{item["modified"]}"'} if item else None)


@router.put("/files/content", response_model=files.FileItem, operation_id="saveFile", responses={409: {"model": files.FileConflict}})
def save_file(request: Request, response: Response, path: str, body: takes(bodies.FileTextBody), if_match: Annotated[str, Header()] = "",
              conn=Depends(get_db), token=Depends(require("write:files"))):
    """Body: {"text": "..."}; saves a text file under Home that is the user's own (up to 2 MB). With If-Match (the ETag of the read,
    the file's `modified`), a file that changed since is refused with 409 and the file as it is now."""
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, "PUT", request.url.path))
    _same_file(conn, path, expected(if_match, body))
    return tagged(response, _edit(api_files.save_text, conn, path, str(body.get("text") or "")))


def _file_write(request: Request, conn, token, method: str) -> None:
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, method, request.url.path))


@router.post("/files/folder", status_code=201, response_model=files.FileItem, operation_id="newFolder")
def new_folder(request: Request, body: takes(bodies.FileNameBody), conn=Depends(get_db), token=Depends(require("write:files"))):
    """Body: {"path": parent folder, "name": new folder name}."""
    _file_write(request, conn, token, "POST")
    return _edit(api_files.make_folder, conn, str(body.get("path") or ""), str(body.get("name") or ""))


@router.post("/files/upload", status_code=201, response_model=files.FileUploaded, operation_id="uploadFile")
def upload_file(request: Request, path: Annotated[str, Form()] = "", conflict: Annotated[str, Form()] = "keep_both",
                file: UploadFile = File(...), conn=Depends(get_db), token=Depends(require("write:files"))):
    """Multipart: `path` is the folder, `file` the content; `conflict` (keep_both, replace, skip) says what to do when the name is taken."""
    _file_write(request, conn, token, "POST")
    return _edit(api_files.upload, conn, path, file.filename or "", file.file, conflict)


@router.post("/files/rename", response_model=files.FileItem, operation_id="renameFile", responses={409: {"model": files.FileConflict}})
def rename_file(request: Request, response: Response, body: takes(bodies.FileNameBody), if_match: Annotated[str, Header()] = "", conn=Depends(get_db), token=Depends(require("write:files"))):
    _file_write(request, conn, token, "POST")
    _same_file(conn, str(body.get("path") or ""), expected(if_match, body))
    return tagged(response, _edit(api_files.rename, conn, str(body.get("path") or ""), str(body.get("name") or "")))


@router.post("/files/move", response_model=files.FileItem, operation_id="moveFile", responses={409: {"model": files.FileConflict}})
def move_file(request: Request, response: Response, body: takes(bodies.FileMoveBody), if_match: Annotated[str, Header()] = "", conn=Depends(get_db), token=Depends(require("write:files"))):
    _file_write(request, conn, token, "POST")
    _same_file(conn, str(body.get("path") or ""), expected(if_match, body))
    return tagged(response, _edit(api_files.move, conn, str(body.get("path") or ""), str(body.get("to") or "")))


@router.delete("/files", response_model=files.FileBinned, operation_id="deleteFile", responses={409: {"model": files.FileConflict}})
def delete_file(request: Request, path: str, if_match: Annotated[str, Header()] = "", conn=Depends(get_db), token=Depends(require("write:files"))):
    """Moves to the trash; the answer's trash_id restores it (POST /files/trash/restore)."""
    _file_write(request, conn, token, "DELETE")
    _same_file(conn, path, expected(if_match))
    return _edit(api_files.delete, conn, path)


@router.get("/files/trash", response_model=files.FileTrash, operation_id="trash")
def trash(request: Request, conn=Depends(get_db), token=Depends(require("write:files"))):
    _log(conn, token, request)
    return api_files.trash_list(conn)


@router.post("/files/trash/restore", response_model=files.FileItem, operation_id="trashRestore")
def trash_restore(request: Request, body: takes(bodies.TrashBody), conn=Depends(get_db), token=Depends(require("write:files"))):
    _file_write(request, conn, token, "POST")
    return _edit(api_files.trash_restore, conn, str(body.get("id") or ""))


@router.delete("/files/trash", status_code=204, operation_id="trashPurge")
def trash_purge(request: Request, id: str, conn=Depends(get_db), token=Depends(require("write:files"))):
    """Permanently removes one item from the trash."""
    _file_write(request, conn, token, "DELETE")
    _edit(api_files.trash_purge, conn, id)
    return Response(status_code=204)


# ---- Media: the library for the phone Media app ----


@router.get("/media/items", response_model=notes.Catalogue, operation_id="mediaItems")
def media_items(request: Request, since: str = Query("", description="A cursor from an earlier answer: only what changed since then"), conn=Depends(get_db), token=Depends(require("read:media"))):
    from .. import list_changes

    _log(conn, token, request)
    return list_changes.answer(conn, "media items", api_media.catalogue(conn)["items"], "uid", since)


@router.get("/media/browse", response_model=notes.BrowseLists, operation_id="mediaBrowse")
def media_browse(request: Request, kind: str, genre: str = "", year: int = 0, conn=Depends(get_db), token=Depends(require("read:media"))):
    """Lists of things to add: trending, popular and highest rated, from the lookup sources."""
    _log(conn, token, request)
    return _edit(api_discover.browse, conn, kind, genre, year)


@router.get("/media/search", response_model=media.MediaFoundList, operation_id="mediaSearch")
def media_search(request: Request, kind: str, q: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    _log(conn, token, request)
    return _edit(api_discover.search, conn, kind, q)


@router.get("/media/browse/cover", operation_id="mediaBrowseCover", **api_contract.binary("image/webp", page=True))
def media_browse_cover(request: Request, u: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    return Response(_edit(api_discover.cover, u, api_discover.covers_folder(request.app.state.settings.db_path)), media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/media/items", status_code=201, response_model=Uid, operation_id="mediaAdd")
def media_add(request: Request, body: takes(bodies_media.MediaNewBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    """Adds a browse or search result to the library, with its status and rating."""
    return _media_write(request, conn, token, api_discover.add, body)


@router.get("/media/items/{uid}/cover", operation_id="mediaCover", **api_contract.binary("image/jpeg", page=True))
def media_cover(uid: str, size: int = 0, conn=Depends(get_db), token=Depends(require("read:media"))):
    """The cover; `size` asks for a smaller JPEG for grids."""
    found = _edit(api_media.cover_image, conn, uid, size)
    headers = {"Cache-Control": "private, max-age=86400"}
    return Response(found, media_type="image/jpeg", headers=headers) if isinstance(found, bytes) else FileResponse(found, headers=headers)


@router.get("/media/items/{uid}/citation", response_model=notes.CitationForms, operation_id="mediaCitation")
def media_citation(uid: str, edition: str = "", conn=Depends(get_db), token=Depends(require("read:media"))):
    return _edit(api_media.citation, conn, uid, edition)


@router.post("/media/items/{uid}/note", status_code=201, response_model=NoteMade, operation_id="mediaNewNote")
def media_new_note(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:media"))):
    """A new note about the entry, with the entry in its bibliography; `url` is where it opens on the web."""
    return _media_write(request, conn, token, api_media.new_note, uid)


@router.get("/media/lookups", response_model=notes.LookupSources, operation_id="mediaLookups")
def media_lookups(conn=Depends(get_db), token=Depends(require("read:media"))):
    return api_media.lookups(conn)


@router.get("/finance", response_model=FinanceOverview, operation_id="financeOverview")
def finance_overview(request: Request, conn=Depends(get_db), token=Depends(require("read:finance"))):
    _log(conn, token, request)
    return _edit(api_finance.overview, conn)


@router.get("/finance/transactions", response_model=Transactions, operation_id="financeTransactions")
def finance_transactions(request: Request, since: str = "", offset: int = 0, limit: int = api_finance.MAX_PAGE,
                         conn=Depends(get_db), token=Depends(require("read:finance"))):
    _log(conn, token, request)
    return _edit(api_finance.list_transactions, conn, since, offset, limit)


def _money_write(request: Request, conn, token, run, *args):
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))
    return _edit(run, conn, *args)


@router.post("/finance/transactions", response_model=Transaction, status_code=201, operation_id="financeAdd")
def finance_add(request: Request, body: takes(bodies.MoneyBody), conn=Depends(get_db), token=Depends(require("write:finance"))):
    return _money_write(request, conn, token, api_finance.add_transaction, body)


@router.put("/finance/transactions/{uid}", response_model=Transaction, operation_id="financeChange")
def finance_change(request: Request, uid: str, body: takes(bodies.MoneyBody), conn=Depends(get_db),
                   token=Depends(require("write:finance"))):
    return _money_write(request, conn, token, api_finance.change_transaction, uid, body)


@router.delete("/finance/transactions/{uid}", response_model=Uid, operation_id="financeDelete")
def finance_delete(request: Request, uid: str, conn=Depends(get_db), token=Depends(require("write:finance"))):
    return _money_write(request, conn, token, api_finance.delete_transaction, uid)


@router.post("/finance/accounts", status_code=201, response_model=Account, operation_id="financeAddAccount")
def finance_add_account(request: Request, body: takes(bodies.MoneyAccountBody), conn=Depends(get_db), token=Depends(require("write:finance"))):
    """Body: {"uid", "name", "type": cash, bank, savings or credit_card, "currency", "opening_balance", "opening_date", "abbreviation"}. The
    phone makes the uid; sent twice it makes one account. Balance, date and currency may be left out: 0, today, the default one."""
    return _money_write(request, conn, token, api_finance.add_account, body)


@router.put("/finance/limits", response_model=MonthlyLimit, operation_id="financeSetLimit")
def finance_set_limit(request: Request, body: takes(bodies.MoneyLimitBody), conn=Depends(get_db), token=Depends(require("write:finance"))):
    """Body: {"tag", "amount", "currency"}: what the tag may cost in a month. Makes the limit or changes the one there is."""
    return _money_write(request, conn, token, api_finance.set_limit, body)


@router.delete("/finance/limits/{tag:path}", response_model=LimitGone, operation_id="financeDeleteLimit")
def finance_delete_limit(request: Request, tag: str, currency: str = "", conn=Depends(get_db), token=Depends(require("write:finance"))):
    """Takes a tag's limit away: in `currency`, or in every one."""
    return _money_write(request, conn, token, api_finance.delete_limit, tag, currency)


@router.get("/media/define", response_model=notes.WordDefinition, operation_id="mediaDefine")
def media_define(q: str = "", lang: str = "en", token=Depends(require("read:media"))):
    """The dictionary the web reader shows for selected words."""
    return book_define.define(q, lang)


@router.get("/media/items/{uid}/rating", response_model=media.MediaRating, operation_id="mediaRating")
def media_rating(uid: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    return _edit(api_media.rating, conn, uid)


@router.get("/media/stats", response_model=notes.ReadingStats, operation_id="mediaStats")
def media_stats(range: str = "year", conn=Depends(get_db), token=Depends(require("read:media"))):
    """Reading statistics for the week, month, year or all time."""
    return api_service.reading_stats(conn, range)


@router.get("/media/items/{uid}/file", operation_id="mediaFile", **api_contract.binary("application/octet-stream"))
def media_file(request: Request, uid: str, edition: str, format: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    """A book file, with Range support so a download can resume."""
    _log(conn, token, request)
    path, fmt = _edit(api_media.book_file, conn, uid, edition, format)
    return FileResponse(path, filename=f"book.{fmt.lower()}")


@router.get("/media/items/{uid}/reading", response_model=notes.BookReading, operation_id="mediaReading")
def media_reading(uid: str, conn=Depends(get_db), token=Depends(require("read:media"))):
    return _edit(api_media.reading, conn, uid)


def _media_write(request: Request, conn, token, run, *args):
    result = _edit(run, conn, *args)
    access_tokens.log_activity(conn, token["uid"], "api", *api_activity.describe_request(conn, request.method, request.url.path))
    return result


@router.put("/media/items/{uid}/position", response_model=notes.ReadingPlaceSaved, operation_id="mediaPosition")
def media_position(uid: str, body: takes(bodies_media.MediaPositionBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    """Body: {"cfi", "fraction", "at"}. Not logged: a reader sends it every few pages."""
    return _edit(api_media.save_position, conn, uid, body)


@router.post("/media/items/{uid}/time", response_model=notes.ReadingTime, operation_id="mediaTime")
def media_time(uid: str, body: takes(bodies_media.MediaTimeBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    """Body: {"seconds", "day"}. Not logged, like the position."""
    return _edit(api_media.add_reading_time, conn, uid, body)


@router.post("/media/items/{uid}/highlights", status_code=201, response_model=Uid, operation_id="mediaAddHighlight")
def media_add_highlight(request: Request, uid: str, body: takes(bodies_media.HighlightBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.add_highlight, uid, body)


@router.patch("/media/items/{uid}/highlights/{highlight}", response_model=Uid, operation_id="mediaChangeHighlight")
def media_change_highlight(request: Request, uid: str, highlight: str, body: takes(bodies_media.HighlightChangeBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.change_highlight, uid, highlight, body)


@router.delete("/media/items/{uid}/highlights/{highlight}", status_code=204, operation_id="mediaRemoveHighlight")
def media_remove_highlight(request: Request, uid: str, highlight: str, conn=Depends(get_db), token=Depends(require("write:media"))):
    _media_write(request, conn, token, api_media.remove_highlight, uid, highlight)
    return Response(status_code=204)


@router.post("/media/items/{uid}/bookmarks", status_code=201, response_model=Uid, operation_id="mediaAddBookmark")
def media_add_bookmark(request: Request, uid: str, body: takes(bodies_media.BookmarkBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.add_bookmark, uid, body)


@router.delete("/media/items/{uid}/bookmarks/{bookmark}", status_code=204, operation_id="mediaRemoveBookmark")
def media_remove_bookmark(request: Request, uid: str, bookmark: str, conn=Depends(get_db), token=Depends(require("write:media"))):
    _media_write(request, conn, token, api_media.remove_bookmark, uid, bookmark)
    return Response(status_code=204)


@router.patch("/media/items/{uid}/tracking", response_model=Uid, operation_id="mediaTracking")
def media_tracking(request: Request, uid: str, body: takes(bodies_media.MediaTrackingBody), conn=Depends(get_db), token=Depends(require("write:media"))):
    return _media_write(request, conn, token, api_media.track, uid, body)
