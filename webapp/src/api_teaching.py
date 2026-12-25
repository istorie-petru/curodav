"""Reading Teaching over the API and MCP: the classes, one class with its syllabus, timetable, examinations and readings,
and the notes its lessons link (the question bank was retired 2026-12-17). Nothing is changed here; Teaching is edited in its own pages. Needs read:teaching.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import module_kit as kit, teaching
from .api_write import EditError

_CARD = ("uid", "title", "class_name", "track", "tag", "lessons", "planned", "next_lesson", "next_exam")


def _plain(record: dict) -> dict[str, Any]:
    """A record without the bookkeeping columns a reader has no use for."""
    return {k: v for k, v in record.items() if k != "module"}


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """The classes with their next lesson and next examination, and how many notes the lessons link."""
    data = teaching.overview(conn)
    # `students` stays in the answer for older phones (api_kept.py) and is always 0: classes keep no student list since 2026-12-23.
    return {"year": teaching.school_year(conn), "classes": [{**{k: c.get(k) for k in _CARD}, "students": 0} for c in data["courses"]],
            "next_lesson": data["next_lesson"], "next_exam": data["next_exam"], "plans": data["plans"]}


def course(conn: sqlite3.Connection, uid: str, month: str = "") -> dict[str, Any]:
    """One class: its sheet, the timetable, syllabus units, examinations, readings, and the lessons of one month (YYYY-MM)."""
    if month and (len(month) != 7 or month[4] != "-" or not (month[:4] + month[5:]).isdigit()):
        raise EditError("invalid", "month must be YYYY-MM")
    view = teaching.course_view(conn, uid, month)
    if view is None:
        raise EditError("not_found", "No such class")
    return {"course": _plain(view["course"]), "year": view["year"], "month": view["month"],
            "timetable": [_plain(s) for s in view["slots"]], "units": [_plain(u) for u in view["units"]],
            "evaluations": [_plain(e) for e in view["evaluations"]], "readings": [_plain(r) for r in view["readings"]],
            "students": [], "lessons": view["rows"]}


def plans(conn: sqlite3.Connection, *, q: str = "", tag: str = "") -> list[dict[str, Any]]:
    """The notes lessons can link (teaching.list_plans), found by words in the title or a tag; how many lessons and exams link each."""
    used = teaching.plan_usage(conn)
    return [{**p, "linked": used.get(p["uid"], 0)} for p in teaching.list_plans(conn, q=q, tag=tag)]


def worksheets(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Worksheet designs: name, how many exams they print, stage and total points (blocks left out)."""
    return [{k: v for k, v in _plain(r).items() if k != "blocks"} for r in kit.list_records(conn, teaching.MODULE, "exam")]
