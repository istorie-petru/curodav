"""Habits over the REST API: the list with today's state and streaks, one habit's days, logging a day, making and
changing a habit, archiving it, and pausing it for some days.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Streaks, due days and strength come from habit_view, so the phone and the web agree. A habit is a task with is_habit set,
stored exactly as the web's habit form stores it.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import date, timedelta
from typing import Any

from . import clock, db, habit_view, tags
from .api_write import EditError

MAX_NOTE = 500
_FIELDS = ("uid", "title", "is_quantity", "target", "unit", "today", "today_value", "done_today", "partial_today", "current_streak",
           "longest_streak", "streak_unit", "completion_rate", "strength", "due_today", "period_done", "period_target", "is_period",
           "is_avoid", "relapsed_today", "paused_today", "paused_until", "recurrence_label", "icon", "color", "reminder_time")


def _out(item: dict[str, Any]) -> dict[str, Any]:
    week = [{"date": d["iso"], "value": d["value"], "done": d["done"], "partial": d["partial"], "off_day": d["off_day"] or d["excluded"],
             "future": d["is_future"]} for d in item["week"]]
    tags = [t if isinstance(t, str) else t.get("name", "") for t in item["tags"]]
    return {k: item.get(k) for k in _FIELDS} | {"tags": tags, "week": week}


def list_habits(conn: sqlite3.Connection) -> dict[str, Any]:
    return {"items": [_out(i) for i in habit_view.habit_items(conn)]}


def _habit(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    task = db.get_task(conn, uid)
    if task is None or not task.get("is_habit") or task.get("deleted_at"):
        raise EditError("not_found", f"No habit with uid {uid}")
    return task


def get_habit(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """One habit with every logged day."""
    task = _habit(conn, uid)
    week_start = db.get_app_meta(conn, habit_view.WEEK_START_KEY) or "monday"
    item = habit_view.habit_item(conn, task, clock.today(), week_start=week_start)
    days = [{"date": c["due_date"], "value": c.get("value") or 0, "note": c.get("note") or ""} for c in db.list_task_completions(conn, uid)]
    return _out(item) | {"days": days}


def set_day(conn: sqlite3.Connection, uid: str, day: str, body: dict[str, Any]) -> dict[str, Any]:
    """Writes one day. A value or note left out stays; a day with neither is removed."""
    _habit(conn, uid)
    try:
        when = date.fromisoformat(day)
    except ValueError:
        raise EditError("invalid", "the day must be a date such as 2026-01-31") from None
    if when > clock.today():
        raise EditError("invalid", "a day in the future cannot be logged")
    day = when.isoformat()
    old = db.get_task_completion(conn, uid, day) or {}
    value, note = body.get("value"), body.get("note")
    if value is None:
        value = old.get("value") or 0
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1_000_000:
        raise EditError("invalid", "value must be a number of 0 or more")
    if note is not None and not isinstance(note, str):
        raise EditError("invalid", "note must be text")
    note = (old.get("note") or "") if note is None else note.strip()[:MAX_NOTE]
    if value == 0 and not note:
        db.delete_task_completion(conn, uid, day)
    else:
        db.upsert_task_completion(conn, uid, day, clock.now().isoformat(), value, note)
    return get_habit(conn, uid)


WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MAX_TITLE = 200
MAX_PAUSE_DAYS = 366


def _repeat(value: Any) -> tuple[str, int | None]:
    """{"every": "day"} | {"every": "days", "days": ["MO", "TH"]} | {"every": "week"|"month", "times": 3}
    as the stored rule and times per period."""
    if not isinstance(value, dict):
        raise EditError("invalid", 'repeat must be an object such as {"every": "day"}')
    every = value.get("every")
    if every == "day":
        return "FREQ=DAILY", None
    if every == "days":
        days = [d for d in WEEKDAYS if d in (value.get("days") or [])]
        if not days:
            raise EditError("invalid", "repeat.days must name at least one of " + ", ".join(WEEKDAYS))
        return "FREQ=WEEKLY;BYDAY=" + ",".join(days), None
    if every in ("week", "month"):
        times = value.get("times", 1)
        if isinstance(times, bool) or not isinstance(times, int) or not 1 <= times <= (7 if every == "week" else 31):
            raise EditError("invalid", "repeat.times must be a whole number of times per " + every)
        return ("FREQ=WEEKLY" if every == "week" else "FREQ=MONTHLY"), (times if times > 1 else None)
    raise EditError("invalid", "repeat.every must be day, days, week or month")


def save_habit(conn: sqlite3.Connection, *, uid: str = "", fields: dict[str, Any]) -> dict[str, Any]:
    """Makes a habit, or changes the one with `uid`; fields left out keep their value. Fields: title, description, repeat,
    target (an amount a day, 1 for a plain tick), unit, avoid (true for a habit to break), icon, color, reminder_time
    ("HH:MM" or ""), tags, archived."""
    known = {"title", "description", "repeat", "target", "unit", "avoid", "icon", "color", "reminder_time", "tags", "archived"}
    unknown = sorted(set(fields) - known)
    if unknown:
        raise EditError("invalid", f"unknown fields: {', '.join(unknown)}")
    existing = _habit(conn, uid) if uid else None
    row = dict(existing or {})
    if "title" in fields or not existing:
        title = fields.get("title")
        if not isinstance(title, str) or not title.strip():
            raise EditError("invalid", "a habit needs a title")
        row["title"] = title.strip()[:MAX_TITLE]
    if "description" in fields:
        row["description"] = str(fields["description"] or "")
    if "repeat" in fields or not existing:
        row["recurrence"], row["habits_per_period"] = _repeat(fields.get("repeat", {"every": "day"}))
    if "target" in fields:
        target = fields["target"]
        if isinstance(target, bool) or not isinstance(target, (int, float)) or not 1 <= target <= 1_000_000:
            raise EditError("invalid", "target must be a number of 1 or more")
        row["target_per_day"] = float(target)
    if "unit" in fields:
        row["habit_unit"] = str(fields["unit"] or "").strip()[:24] or None
    if "avoid" in fields:
        row["habit_kind"] = "avoid" if fields["avoid"] else None
    if "archived" in fields:
        row["status"] = "archived" if fields["archived"] else "active"
    if "tags" in fields:
        if not isinstance(fields["tags"], list) or not all(isinstance(t, str) for t in fields["tags"]):
            raise EditError("invalid", "tags must be a list of names")
    when = str(fields.get("reminder_time") or "")
    if when and (len(when) != 5 or when[2] != ":" or not (when[:2] + when[3:]).isdigit() or int(when[:2]) > 23 or int(when[3:]) > 59):
        raise EditError("invalid", "reminder_time must be HH:MM, or empty for none")
    icon = fields.get("icon", (existing or {}).get("habit_icon"))
    color = fields.get("color", (existing or {}).get("habit_color"))
    if icon and icon not in habit_view.habit_icon_choices():
        raise EditError("invalid", "unknown icon")
    if color and color not in habit_view.HABIT_COLORS:
        raise EditError("invalid", "color must be one of " + ", ".join(habit_view.HABIT_COLORS))
    now = clock.now().isoformat()
    if not existing:
        row.update(uid=str(uuid.uuid4()), created_at=now, description=row.get("description", ""), status=row.get("status", "active"),
                   start_at=clock.today().isoformat(), progress=0.0, target_per_day=row.get("target_per_day", 1.0), is_habit=1, tags=[])
    row["updated_at"] = now
    try:
        db.upsert_task(conn, row)
    except db.MultipleProjectLabelsError as exc:
        raise EditError("invalid", str(exc)) from None
    if "tags" in fields:
        tags.record(conn, "task", row["uid"], [t.strip() for t in fields["tags"] if t.strip()])
    if "reminder_time" in fields:
        db.set_task_reminder_time(conn, row["uid"], when or None)
    if "icon" in fields or "color" in fields:
        db.set_task_habit_look(conn, row["uid"], icon or None, color or None)
    if row.get("status") == "archived":
        return {"uid": row["uid"], "archived": True}
    return get_habit(conn, row["uid"])


def pause(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Pauses one habit from `start` (today when left out) to `end`, both included: its streak waits, nothing is due."""
    _habit(conn, uid)
    try:
        start = date.fromisoformat(str(body.get("start") or clock.today().isoformat()))
        end = date.fromisoformat(str(body.get("end") or ""))
    except ValueError:
        raise EditError("invalid", "start and end must be dates such as 2026-01-31") from None
    if end < start or end - start > timedelta(days=MAX_PAUSE_DAYS):
        raise EditError("invalid", "end must be on or after start, and within a year of it")
    db.add_habit_pause(conn, str(uuid.uuid4()), uid, start.isoformat(), end.isoformat(), clock.now().isoformat())
    return get_habit(conn, uid)


def resume(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Ends this habit's pauses that cover today or lie ahead; past pauses stay, so old streaks keep their gaps."""
    _habit(conn, uid)
    today = clock.today().isoformat()
    for p in db.list_habit_pauses(conn):
        if p["task_uid"] == uid and p["end_date"] >= today:
            db.delete_habit_pause(conn, p["uid"])
    return get_habit(conn, uid)
