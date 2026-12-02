"""Duplicate a task or an event: a copy with the same fields, to be moved and edited afterwards in its own window.

A task copy starts open (a done or archived task is not copied as done). An event copy is always a single event, never a repeating one.
A University class is copied as an extra class of the same discipline and kind: a slot of one occurrence (`university_plan.add_class`),
so it counts in the discipline's attendance like any other class and a timetable edit leaves it alone.
Feature notes: curodav-notes/documentation/features/duplicate.md.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any

from . import clock, db, modules
from . import university_plan as up
from .api_write import EditError
from .log import get_logger

log = get_logger(__name__)

HTTP_STATUS = {"not_found": 404, "conflict": 409, "invalid": 422}


def duplicate_task(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """A copy of the task: same title, description, dates, tags, people and repeat rule, open again. Returns the new task."""
    task = db.get_task(conn, uid)
    if task is None or task.get("is_habit"):
        raise EditError("not_found", f"No task with uid {uid}")
    now = clock.now().isoformat()
    copy = {**task, "uid": str(uuid.uuid4()), "status": "active", "progress": 0, "completed_at": None, "created_at": now, "updated_at": now}
    try:
        db.upsert_task(conn, copy)
    except db.MultipleProjectLabelsError as exc:
        raise EditError("invalid", str(exc)) from None
    db.set_object_contacts(conn, "task", copy["uid"], [c["uid"] for c in db.list_object_contacts(conn, "task", uid)])
    log.info("duplicated task %s as %s", uid, copy["uid"])
    return db.get_task(conn, copy["uid"]) or copy


def _clock_part(value: str | None) -> str:
    return (value or "")[11:16]


def _duplicate_class(conn: sqlite3.Connection, event: dict[str, Any]) -> dict[str, Any]:
    slot = conn.execute("SELECT semester_uid, discipline_tag, kind FROM university_slots WHERE series_uid = ?", (event["series_uid"],)).fetchone()
    semester = up.get_semester(conn, slot["semester_uid"])
    if not semester:
        raise EditError("not_found", "The semester of that class is gone")
    start = _clock_part(event.get("start_at")) or "08:00"
    end = _clock_part(event.get("end_at"))
    if not end or end <= start:
        length = int(up.defaults(conn)["class_length"])
        end = (datetime.strptime(start, "%H:%M") + timedelta(minutes=length)).strftime("%H:%M")
    try:
        uid = up.add_class(conn, semester, slot["discipline_tag"], slot["kind"], event["start_at"][:10], start, end, event.get("location") or "")
    except up.PlanError as exc:
        raise EditError("invalid", str(exc)) from None
    copy = db.get_event(conn, uid) or {}
    db.upsert_event(conn, {**copy, "reminders": event.get("reminders") or [], "updated_at": clock.now().isoformat()})
    db.set_object_contacts(conn, "event", uid, [c["uid"] for c in db.list_object_contacts(conn, "event", event["uid"])])
    log.info("duplicated class %s as extra class %s", event["uid"], uid)
    return db.get_event(conn, uid) or copy


def duplicate_event(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """A copy of the event as a single event (one occurrence of a repeating event is copied alone); a class becomes an extra class. Returns the new event."""
    event = db.get_event(conn, uid)
    if event is None:
        raise EditError("not_found", f"No event with uid {uid}")
    if db.work_allocation_task_uid(conn, uid):
        raise EditError("conflict", "A work session belongs to its task: add another session from the task")
    if modules.is_enabled("academic") and up.is_class(conn, event):
        return _duplicate_class(conn, event)
    now = clock.now().isoformat()
    copy = {**event, "uid": str(uuid.uuid4()), "series_uid": None, "recurrence": None, "exdates": [], "status": "active", "created_at": now, "updated_at": now}
    try:
        db.upsert_event(conn, copy)
    except db.MultipleProjectLabelsError as exc:
        raise EditError("invalid", str(exc)) from None
    db.set_object_contacts(conn, "event", copy["uid"], [c["uid"] for c in db.list_object_contacts(conn, "event", uid)])
    log.info("duplicated event %s as %s", uid, copy["uid"])
    return db.get_event(conn, copy["uid"]) or copy
