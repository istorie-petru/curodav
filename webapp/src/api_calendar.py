"""Task and event writes shared by the REST API: add or change one task or one event (the phone apps use these).

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Plain fields (title, description, dates, status, tags, location), and with calendar.repeats a repeat rule and reminders; a
change or deletion of a repeating event names which dates it covers (scope this, following or all), as the web's form does.
Editing habits, contacts and links stay in the web app. University classes and exams keep their own rules: their dates and
repeats are changed in the web app and a class is never deleted from here. Same validation as the web forms (validation.py,
university_plan.py).
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import timedelta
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


SCOPES = ("this", "following", "all")


def _rule(fields: dict[str, Any]) -> str | None:
    """The repeat rule a call sends: None when it names none, "" to stop repeating, else a rule the calendar can expand."""
    if "recurrence" not in fields or fields["recurrence"] is None:
        return None
    rule = str(fields["recurrence"]).strip().removeprefix("RRULE:")
    if rule and not event_series.valid_rule(rule):
        raise EditError("invalid", "recurrence: not a repeat rule the calendar understands")
    return rule


def _reminders(fields: dict[str, Any]) -> list[int] | None:
    value = fields.get("reminders")
    if value is None:
        return None
    if not isinstance(value, list) or not all(isinstance(m, int) and not isinstance(m, bool) and 0 <= m <= 40320 for m in value):
        raise EditError("invalid", "reminders: a list of minutes before, from 0 to 40320")
    return sorted(set(value))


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
    rule, minutes = _rule(fields), _reminders(fields)
    if managed and rule is not None and rule != (existing.get("recurrence") or ""):
        raise EditError("conflict", "University tasks do not repeat")
    base = dict(existing or {})
    if rule is not None:
        base["recurrence"] = rule or None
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
    if minutes is not None:
        db.set_task_reminders(conn, base["uid"], minutes)
        conn.commit()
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


def delete_event(conn: sqlite3.Connection, uid: str, scope: str = "this") -> dict[str, Any]:
    """Deletes one event; of a repeating series, the dates `scope` names (this one, it and the later ones, or all). University
    classes and exams stay in the web app."""
    if scope not in SCOPES:
        raise EditError("invalid", "scope: this, following or all")
    event = db.get_event(conn, uid)
    if event is None:
        raise EditError("not_found", f"No event with uid {uid}")
    if modules.is_enabled("academic") and (university_plan.is_class(conn, event) or university_plan.is_locked(conn, "event", uid)):
        raise EditError("conflict", "University classes and exams are changed in the web app")
    if event.get("series_uid"):
        event_series.delete_scope(conn, uid, scope)
    else:
        db.delete_event(conn, uid)
    return {"uid": uid, "deleted": True}


def save_event(conn: sqlite3.Connection, *, uid: str = "", fields: dict[str, Any], scope: str = "this") -> dict[str, Any]:
    """Adds an event, or changes the one with `uid`. A `recurrence` rule makes a new event, or a plain one, the first date of
    a series; on a date of a series, `scope` says which dates the change covers, and a new rule there is rebuilt from this
    date ("following") or for the whole series ("all"), as the web's form does."""
    if scope not in SCOPES:
        raise EditError("invalid", "scope: this, following or all")
    existing = db.get_event(conn, uid) if uid else None
    if uid and existing is None:
        raise EditError("not_found", f"No event with uid {uid}")
    rule, minutes = _rule(fields), _reminders(fields)
    series = event_series.get_series(conn, (existing or {}).get("series_uid"))
    if series is None:
        scope = "this"  # a single event: there is only this date
    base = dict(existing or {})
    if minutes is not None:
        base["reminders"] = minutes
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
        base.update(uid=str(uuid.uuid4()), created_at=now, recurrence=None, reminders=base.get("reminders") or [])
        base.setdefault("all_day", False)
        base.setdefault("exclude_saturday", False)
        base.setdefault("exclude_sunday", False)
    base["updated_at"] = now
    managed = bool(existing) and _university(conn, "event", uid)
    is_class = managed and university_plan.is_class(conn, existing)
    moved = bool(existing) and any((base.get(k) or "") != (existing.get(k) or "") for k in ("start_at", "end_at"))
    if managed and not is_class and moved:
        raise EditError("conflict", "Change the date of an exam on the course sheet")
    if managed and (scope != "this" or (rule is not None and rule != ((series or {}).get("rule") or ""))):
        raise EditError("conflict", "University classes and exams repeat as their course sheet says: change them in the web app")
    if not managed and (scope != "this" or (rule and not series)):
        return _save_repeating(conn, existing, base, rule, scope, series, fields)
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


def _save_repeating(conn: sqlite3.Connection, existing: dict[str, Any] | None, base: dict[str, Any], rule: str | None, scope: str,
                    series: dict[str, Any] | None, fields: dict[str, Any]) -> dict[str, Any]:
    """A new repeating event, a plain one given a rule, or a change to more than one date of a series: each date stays a row
    of its own (event_series.py)."""
    try:
        if not series:  # it becomes the first date of a new series
            event_series.create_series(conn, dict(base, recurrence=None), rule)
        elif rule is not None and rule != series["rule"]:
            event_series.change_rule(conn, existing["uid"], scope, rule, dict(base, series_uid=None), None)
        else:
            start0, end0 = event_series._minute(existing["start_at"]), event_series._minute(existing.get("end_at"))
            start1, end1 = event_series._minute(base["start_at"]), event_series._minute(base.get("end_at"))
            changed = {k: base.get(k) for k in ("title", "description", "location", "meeting_url", "all_day", "reminders") if k in fields}
            event_series.apply_edit(conn, existing["uid"], scope, changed, (start1 - start0) if start0 and start1 else timedelta(0),
                                    (end1 - end0) if end0 and end1 else timedelta(0), base.get("tags") if "tags" in fields else None, None,
                                    exact=(base["start_at"], base.get("end_at")))
    except db.MultipleProjectLabelsError as exc:
        raise EditError("invalid", str(exc)) from None
    return api_service.get_event(conn, base["uid"])


# ---- Time allocations ----

MAX_ALLOCATION_DAYS = 42


def list_allocations(conn: sqlite3.Connection, start: str, end: str = "") -> dict[str, Any]:
    """Each day's time allocations from `start` to `end` (YYYY-MM-DD, at most 42 days), rules and hand-made ones together."""
    from datetime import date, timedelta

    try:
        first = date.fromisoformat(start)
        last = date.fromisoformat(end) if end else first
    except ValueError:
        raise EditError("bad_day", "start and end are days, YYYY-MM-DD") from None
    if last < first or (last - first).days >= MAX_ALLOCATION_DAYS:
        raise EditError("bad_range", "end is on or after start, at most 42 days on")
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    by_day = db.day_allocations(conn, days)
    return {"items": [{k: v for k, v in item.items() if k != "url"} for d in days for item in by_day[d.isoformat()]]}


def add_allocation(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """Time made by hand for one day (kind, day, start, end, aim, tasks); it takes its hours out of any rule's that day."""
    import re
    from datetime import date

    kind, day, start, end = body.get("kind"), str(body.get("day") or ""), str(body.get("start") or ""), str(body.get("end") or "")
    hhmm = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        raise EditError("bad_day", "day is YYYY-MM-DD") from None
    if kind not in db.ALLOCATION_KINDS or not (hhmm.match(start) and hhmm.match(end) and end > start):
        raise EditError("bad_time", "a kind (" + ", ".join(db.ALLOCATION_KINDS) + "), and hours HH:MM that end after they start")
    tasks_given = body.get("tasks") or []
    if not isinstance(tasks_given, list):
        raise EditError("invalid", "tasks is a list of task uids")
    uid = db.create_allocation(conn, kind, day, start, end, aim=str(body.get("aim") or "").strip())
    db.make_room(conn, uid)
    if kind in db.CARRIES_TASKS and tasks_given:
        db.set_allocation_tasks(conn, uid, [t for t in tasks_given if isinstance(t, str) and db.get_task(conn, t)])
    made = next(i for i in db.day_allocations(conn, [date.fromisoformat(day)])[day] if i["uid"] == uid)
    return {k: v for k, v in made.items() if k != "url"}  # the web window's address is not the API's
