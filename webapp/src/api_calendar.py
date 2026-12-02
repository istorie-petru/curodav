"""Task and event writes shared by the REST API: add or change one task or one event (the phone apps use these).

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Plain fields only (title, description, dates, status, tags, location); creating repeating series, editing habits, contacts
and links stay in the web app. A repeating event is deleted one occurrence at a time. Same validation and University rules as
the web forms (validation.py, university_plan.py).
"""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from . import api_service, clock, db, duplicate, event_series, modules, tags, university_plan, validation
from .api_write import EditError

TASK_STATUSES = ["active", "in_progress", "waiting", "done", "archived"]
_PROGRESS = {"done": 100, "archived": 100}


def _tags(conn: sqlite3.Connection, value: Any, carried: list[str]) -> list[str]:
    """The named tags in their own spelling. Tags are never made here, so a name must be a tag or one the item carries."""
    if value is not None and not isinstance(value, list):
        raise EditError("invalid", "tags must be a list")
    kept = {c.lower(): c for c in carried}
    out: list[str] = []
    for name in (str(t).strip() for t in value or []):
        tag = tags.get_tag(conn, name)
        picked = tag["name"] if tag else kept.get(name.lower())
        if name and not picked:
            raise EditError("invalid", f"There is no tag named {name}")
        if picked and picked not in out:
            out.append(picked)
    try:
        tags.check_space(conn, out)
    except tags.SpaceConflict as exc:
        raise EditError("invalid", str(exc)) from None
    return out


def _university(conn: sqlite3.Connection, kind: str, uid: str) -> bool:
    return modules.is_enabled("academic") and university_plan.is_locked(conn, kind, uid)


def _check(error: dict | None) -> None:
    if error:
        raise EditError("invalid", f"{error['field']}: {error['message']}")


def save_task(conn: sqlite3.Connection, *, uid: str = "", fields: dict[str, Any]) -> dict[str, Any]:
    """Adds a task, or changes the one with `uid` (fields left out keep their value)."""
    existing = db.get_task(conn, uid) if uid else None
    if uid and (existing is None or existing.get("is_habit")):
        raise EditError("not_found", f"No task with uid {uid}")
    managed = bool(existing) and _university(conn, "task", uid)
    if managed and "due_at" in fields and fields["due_at"] and fields["due_at"] != (existing.get("due_at") or ""):
        raise EditError("conflict", "Change the deadline of an exam on the course sheet")
    base = dict(existing or {})
    for name in ("title", "description", "status", "start_at", "due_at"):
        if name in fields:
            base[name] = fields[name] if fields[name] not in ("",) or name in ("title", "description") else None
    if "tags" in fields:
        base["tags"] = _tags(conn, fields["tags"], (existing or {}).get("tags") or [])
    base.setdefault("description", "")
    base.setdefault("status", "active")
    base.setdefault("start_at", clock.today().isoformat())
    _check(validation.task_error(base.get("title"), base.get("start_at") or "", base.get("due_at") or "", base["status"],
                                 TASK_STATUSES))
    now = clock.now().isoformat()
    if not existing:
        base.update(uid=str(uuid.uuid4()), created_at=now, progress=_PROGRESS.get(base["status"], 0))
    base["updated_at"] = now
    if existing and "status" in fields:
        base["progress"] = _PROGRESS.get(base["status"], base.get("progress") or 0)
    try:
        db.upsert_task(conn, base)
    except db.MultipleProjectLabelsError as exc:
        raise EditError("invalid", str(exc)) from None
    if managed and base["title"] != existing.get("title"):
        university_plan.rename_everywhere(conn, "task", uid, base["title"])
    # A recurring task keeps its check-offs by day, as the web's Complete does; undoing today takes today's back.
    if existing and existing.get("recurrence") and "status" in fields:
        today = clock.today().isoformat()
        if base["status"] == "done" and existing.get("status") != "done":
            db.upsert_task_completion(conn, uid, today, now)
        elif existing.get("status") == "done" and base["status"] != "done":
            db.delete_task_completion(conn, uid, today)
    return api_service.get_task(conn, base["uid"])


def duplicate_task(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """A copy of the task (open again, same fields, tags and people)."""
    return api_service.get_task(conn, duplicate.duplicate_task(conn, uid)["uid"])


def duplicate_event(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """A copy of the event as a single event; a University class becomes an extra class of its course."""
    return api_service.get_event(conn, duplicate.duplicate_event(conn, uid)["uid"])


def delete_task(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    task = db.get_task(conn, uid)
    if task is None or task.get("is_habit"):
        raise EditError("not_found", f"No task with uid {uid}")
    db.delete_task(conn, uid)
    db.delete_checklist_items_for_task(conn, uid)
    return {"uid": uid, "deleted": True}


def delete_event(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Deletes one event; of a repeating series, this occurrence only. University classes and exams stay in the web app."""
    event = db.get_event(conn, uid)
    if event is None:
        raise EditError("not_found", f"No event with uid {uid}")
    if modules.is_enabled("academic") and (university_plan.is_class(conn, event) or university_plan.is_locked(conn, "event", uid)):
        raise EditError("conflict", "University classes and exams are changed in the web app")
    if event.get("series_uid"):
        event_series.delete_scope(conn, uid, "this")
    else:
        db.delete_event(conn, uid)
    return {"uid": uid, "deleted": True}


def save_event(conn: sqlite3.Connection, *, uid: str = "", fields: dict[str, Any]) -> dict[str, Any]:
    """Adds an event, or changes the one with `uid`."""
    existing = db.get_event(conn, uid) if uid else None
    if uid and existing is None:
        raise EditError("not_found", f"No event with uid {uid}")
    base = dict(existing or {})
    for name in ("title", "description", "start_at", "end_at", "location", "meeting_url"):
        if name in fields:
            base[name] = fields[name] or (None if name in ("end_at", "location", "meeting_url") else "")
    if "all_day" in fields:
        base["all_day"] = bool(fields["all_day"])
    if "tags" in fields:
        base["tags"] = _tags(conn, fields["tags"], (existing or {}).get("tags") or [])
    base.setdefault("description", "")
    base.setdefault("status", "active")
    _check(validation.event_error(base.get("title"), base.get("start_at") or "", base.get("end_at") or ""))
    now = clock.now().isoformat()
    if not existing:
        base.update(uid=str(uuid.uuid4()), created_at=now, recurrence=None, reminders=[])
        base.setdefault("all_day", False)
        base.setdefault("exclude_saturday", False)
        base.setdefault("exclude_sunday", False)
    base["updated_at"] = now
    managed = bool(existing) and _university(conn, "event", uid)
    is_class = managed and university_plan.is_class(conn, existing)
    moved = bool(existing) and any((base.get(k) or "") != (existing.get(k) or "") for k in ("start_at", "end_at"))
    if managed and not is_class and moved:
        raise EditError("conflict", "Change the date of an exam on the course sheet")
    # A work session's title belongs to its task, as in the web form.
    work_task = db.work_allocation_task_uid(conn, uid) if existing else None
    renamed = base.get("title") if existing and base.get("title") != existing.get("title") else None
    if work_task:
        base["title"] = existing.get("title")
    if is_class and moved:
        start, end = base.get("start_at") or "", base.get("end_at") or ""
        if end <= start:
            raise EditError("invalid", "The class ends before it starts")
        base.update(start_at=existing.get("start_at"), end_at=existing.get("end_at"))
    try:
        db.upsert_event(conn, base)
    except db.MultipleProjectLabelsError as exc:
        raise EditError("invalid", str(exc)) from None
    if work_task and renamed:
        task = db.get_task(conn, work_task)
        if task:
            db.upsert_task(conn, {**task, "title": renamed, "updated_at": now})
    if managed:
        if renamed:
            university_plan.rename_everywhere(conn, "event", uid, renamed)
        if not is_class and "location" in fields:
            university_plan.set_exam_location(conn, uid, base.get("location") or "")
    if is_class and moved:
        from . import university_attendance

        university_attendance.move_class(conn, uid, start, end)
    return api_service.get_event(conn, base["uid"])
