"""Habits over the REST API: the list with today's state and streaks, one habit's days, and logging a day.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Streaks, due days and strength come from habit_view, so the phone and the web agree. Habits are made and changed in the
web app; the API only reads them and writes their days.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from . import clock, db, habit_view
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
