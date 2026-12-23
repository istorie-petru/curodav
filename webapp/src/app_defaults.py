"""Defaults that save a choice per item: where a new note's tag and a class's reminder start from. Stored in app_meta.

Feature notes: curodav-notes/documentation/features/notebook.md.
"""

from __future__ import annotations
from . import i18n

import sqlite3
from datetime import datetime, timedelta

from . import db

KEYS = {"note_tag": "default_note_tag", "class_reminder": "default_class_reminder", "event_reminder": "default_event_reminder",
        "event_length": "default_event_length", "exam_reminder": "default_exam_reminder", "class_length": "default_class_length",
        "passing_grade": "default_passing_grade", "quiet_start": "quiet_hours_start", "quiet_end": "quiet_hours_end",
        "calendar_view": "default_calendar_view", "habit_reminder": "default_habit_reminder", "tasks_view": "default_tasks_view"}
REMINDER_MINUTES = (5, 10, 15, 30, 60)


def reminder_text(minutes) -> str:
    """One reminder in words, the short way, the same everywhere: a row, its list, its menu, a settings choice
    (static/ui/kit/pickers.js reminderText says it the same way)."""
    try:
        m = int(minutes)
    except (TypeError, ValueError):
        return str(minutes)
    if m == 0:
        return i18n.gettext("At start time")
    if m % 10080 == 0:  # the largest whole unit: weeks, days, hours, minutes
        return i18n.gettext("1 week before") if m == 10080 else i18n.gettext("%(n)s weeks before", n=m // 10080)
    if m % 1440 == 0:
        return i18n.gettext("1 day before") if m == 1440 else i18n.gettext("%(n)s days before", n=m // 1440)
    if m % 60 == 0:
        return i18n.gettext("%(n)s h before", n=m // 60)
    return i18n.gettext("%(n)s min before", n=m)


def reminder_choices(minutes=REMINDER_MINUTES) -> list[tuple[str, str]]:
    """None, then each offset in the short words; made when asked, so they come in the reader's language."""
    return [("", i18n.gettext("None"))] + [(str(m), reminder_text(m)) for m in minutes]


def get(conn: sqlite3.Connection, name: str) -> str:
    return db.get_app_meta(conn, KEYS[name]) or ""


def put(conn: sqlite3.Connection, name: str, value: str) -> None:
    db.set_app_meta(conn, KEYS[name], value.strip())


LENGTH_CHOICES = [("", i18n.N_("None")), ("30", "30 minutes"), ("60", "1 hour"), ("90", "90 minutes"), ("120", "2 hours")]


def event_reminders(conn: sqlite3.Connection) -> list[int]:
    value = get(conn, "event_reminder")
    return [int(value)] if value.isdigit() else []


def event_end(conn: sqlite3.Connection, start: str | None) -> str | None:
    """The end a new timed event starts with: its start plus the default length, on the same day; None when none is set."""
    length = get(conn, "event_length")
    if not (start and length.isdigit() and "T" in start):
        return None
    moved = datetime.fromisoformat(start) + timedelta(minutes=int(length))
    return moved.strftime("%Y-%m-%dT%H:%M") if moved.date() == datetime.fromisoformat(start).date() else None


def class_reminders(conn: sqlite3.Connection) -> list[int]:
    value = get(conn, "class_reminder")
    return [int(value)] if value.isdigit() else []


HOUR_CHOICES = [("", "Off")] + [(f"{h:02d}:00", f"{h:02d}:00") for h in range(24)]
CALENDAR_VIEWS = [("fourweek", "4 weeks"), ("plan", "Plan"), ("week", "Week")]
TASKS_VIEWS = [("list", "List"), ("board", "Board"), ("habits", "Habits")]
TASKS_VIEW_URLS = {"list": "/tasks", "board": "/tasks/board", "habits": "/habits"}


def in_quiet_hours(conn: sqlite3.Connection, now: datetime) -> bool:
    """True while `now` falls between the quiet start and end (which may wrap past midnight); never when either is unset."""
    start, end = get(conn, "quiet_start"), get(conn, "quiet_end")
    if not (start and end) or start == end:
        return False
    clock_now = now.strftime("%H:%M")
    return start <= clock_now < end if start < end else clock_now >= start or clock_now < end


def view_of(conn: sqlite3.Connection, name: str, choices: list[tuple[str, str]]) -> str:
    value = get(conn, name)
    return value if value in dict(choices) else choices[0][0]


FOLDER_TEMPLATE = "folder_template:"


def folder_template(conn: sqlite3.Connection, label: str) -> str:
    """The template a new note in this shelf folder starts from; empty for a blank note."""
    return (db.get_app_meta(conn, FOLDER_TEMPLATE + label) or "") if label else ""


def put_folder_template(conn: sqlite3.Connection, label: str, template_uid: str) -> None:
    db.set_app_meta(conn, FOLDER_TEMPLATE + label, template_uid)
