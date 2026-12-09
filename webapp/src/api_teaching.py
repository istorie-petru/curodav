"""Reading Teaching over the API and MCP: the classes, one class with its syllabus, timetable, examinations, readings and students,
the lesson plans and the question bank. Nothing is changed here; Teaching is edited in its own pages. Needs read:teaching.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import module_kit as kit, teaching
from .api_write import EditError

_CARD = ("uid", "title", "class_name", "track", "tag", "students", "lessons", "planned", "next_lesson", "next_exam")


def _plain(record: dict) -> dict[str, Any]:
    """A record without the bookkeeping columns a reader has no use for."""
    return {k: v for k, v in record.items() if k != "module"}


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """The classes with their next lesson and next examination, and how many lesson plans and bank questions there are."""
    data = teaching.overview(conn)
    return {"year": teaching.school_year(conn), "classes": [{k: c.get(k) for k in _CARD} for c in data["courses"]],
            "next_lesson": data["next_lesson"], "next_exam": data["next_exam"], "plans": data["plans"], "questions": data["bank"]}


def course(conn: sqlite3.Connection, uid: str, month: str = "") -> dict[str, Any]:
    """One class: its sheet, the timetable, syllabus units, examinations, readings, students, and the lessons of one month (YYYY-MM)."""
    if month and (len(month) != 7 or month[4] != "-" or not (month[:4] + month[5:]).isdigit()):
        raise EditError("invalid", "month must be YYYY-MM")
    view = teaching.course_view(conn, uid, month)
    if view is None:
        raise EditError("not_found", "No such class")
    return {"course": _plain(view["course"]), "year": view["year"], "month": view["month"],
            "timetable": [_plain(s) for s in view["slots"]], "units": [_plain(u) for u in view["units"]],
            "evaluations": [_plain(e) for e in view["evaluations"]], "readings": [_plain(r) for r in view["readings"]],
            "students": [_plain(s) for s in view["students"]], "lessons": view["rows"]}


def plans(conn: sqlite3.Connection, *, q: str = "", tag: str = "", keyword: str = "") -> list[dict[str, Any]]:
    """Lesson plans (notes), found by words in the title or keywords, a tag, or a keyword; how many lessons and exams link each."""
    used = teaching.plan_usage(conn)
    return [{**p, "linked": used.get(p["uid"], 0)} for p in teaching.list_plans(conn, q=q, tag=tag, keyword=keyword)]


def questions(conn: sqlite3.Connection, *, q: str = "", qtype: str = "", keywords: list[str] | None = None) -> list[dict[str, Any]]:
    """The question bank: questions and texts with type, options, answer and keywords. Questions inside a text carry its uid as parent."""
    if qtype and qtype not in teaching.QUESTION_TYPES:
        raise EditError("invalid", f"type must be one of {', '.join(teaching.QUESTION_TYPES)}")
    return [_plain(r) for r in teaching.bank_overview(conn, q=q, qtype=qtype, keywords=[k for k in keywords or [] if k.strip()] or None)]


def worksheets(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Worksheet designs: name, how many exams they print, stage and total points (blocks left out)."""
    return [{k: v for k, v in _plain(r).items() if k != "blocks"} for r in kit.list_records(conn, teaching.MODULE, "exam")]
