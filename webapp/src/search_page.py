"""What the /search page lists: the matches of one query grouped by kind, in the order and look of Home's Secretariat.

Each section is {"key", "title", "rows", "more"}; `rows` hold the item a Secretariat row needs (tasks with their tag pills,
events with their colour, habits as habit_view gives them), and `more` counts the matches left out. One kind picked in the
header's Filters shows up to MANY of that kind instead of FEW of each. Feature notes: curodav-notes features/search.md.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any
from urllib.parse import quote

from . import clock, db, habit_view, i18n, modules, search_index, tags

FEW, MANY = 6, 60

# (key, section title) in the order the page shows them; the left column takes the first three.
KINDS = [
    ("event", i18n.N_("Events")),
    ("task", i18n.N_("Tasks")),
    ("habit", i18n.N_("Habits")),
    ("note", i18n.N_("Notes")),
    ("contact", i18n.N_("Contacts")),
    ("academic", i18n.N_("Academic")),
    ("library", i18n.N_("Library")),
    ("other", i18n.N_("Pages and more")),
]
LEFT = ("event", "task", "habit")
_MODULE_ICONS = {"library": "book", "finance": "credit-card", "captures": "image"}


def kind_options() -> list[tuple[str, str]]:
    return [("", i18n.N_("All kinds"))] + KINDS


def _day(value: str | None) -> str:
    return (value or "")[:10]


def _events(conn: sqlite3.Connection, q: str, today: str) -> list[dict[str, Any]]:
    """Coming events soonest first, then past ones latest first."""
    rows = [r["entity"] for r in db.search_entities(conn, q=q, types=["event"])]
    tags.attach_items(conn, "event", rows)
    db.annotate_item_colors(conn, rows)
    coming = sorted((e for e in rows if _day(e.get("start_at")) >= today), key=lambda e: e.get("start_at") or "")
    past = sorted((e for e in rows if _day(e.get("start_at")) < today), key=lambda e: e.get("start_at") or "", reverse=True)
    return [{"kind": "event", "item": e} for e in coming + past]


def _tasks(conn: sqlite3.Connection, q: str, today: str) -> list[dict[str, Any]]:
    """Open tasks by due date (undated after), then done ones."""
    rows = [r["entity"] for r in db.search_entities(conn, q=q, types=["task"]) if r["entity"].get("status") != "archived"]
    tags.attach_items(conn, "task", rows)
    rows.sort(key=lambda t: (t.get("status") == "done", not t.get("due_at"), _day(t.get("due_at")), (t.get("title") or "").lower()))
    return [{"kind": "task", "item": t, "overdue": t.get("status") != "done" and bool(t.get("due_at")) and _day(t["due_at"]) < today}
            for t in rows]


def _habits(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    needle = q.lower()
    return [{"kind": "habit", "item": h} for h in habit_view.habit_items(conn) if needle in (h["title"] or "").lower()]


def _notes(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    looks = db.notebook_note_type_looks(conn)
    out = []
    for n in search_index.search_notes(conn, q, MANY + 1):
        look = looks.get(n.get("note_type") or "", db.NOTEBOOK_TYPE_LOOK_FALLBACK)
        out.append({"kind": "note", "item": {**n, "title": n.get("title") or i18n.N_("Untitled"), "type_icon": look["icon"],
                                             "type_color": look["color"]}})
    return out


def _contacts(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    return [{"kind": "contact", "item": r["entity"], "subtitle": r["subtitle"]} for r in db.search_entities(conn, q=q, types=["contact"])]


def _academic(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    """The current semester's disciplines, ways of evaluating and exams whose name matches; a discipline's name finds its exams too."""
    if not modules.is_enabled("academic"):
        return []
    from . import university_evaluation as ue, university_plan as up

    semester = up.current_semester(conn)
    if semester is None:
        return []
    needle = q.lower()
    out: list[dict[str, Any]] = []
    for d in up.disciplines(conn, semester):
        url = up.discipline_url(d["name"])
        if needle in d["name"].lower():
            out.append({"kind": "discipline", "item": d, "url": url})
        for way in ue.get_evaluation(conn, semester["uid"], d["name"], with_milestones=False):
            if needle in (way["name"] or "").lower():
                out.append({"kind": "way", "item": way, "url": url, "discipline": d})
    for m in ue.list_milestones(conn, semester["uid"]):
        if needle in (m["title"] or "").lower() or needle in (m["discipline"] or "").lower():
            out.append({"kind": "exam", "item": m, "url": up.discipline_url(m["discipline"])})
    return out


def _library(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    if not modules.is_enabled("library"):
        return []
    needle = q.lower()
    hits = [c for c in db.list_citations(conn) if needle in (c.get("title") or "").lower()]
    hits.sort(key=lambda c: (c.get("title") or "").lower())
    return [{"kind": "entry", "item": c} for c in hits]


def _other(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    """Pages, Notebook folders and what the other modules find (Finance, Captures), as plain links."""
    from .routers.search import _matching_pages

    needle = q.lower()
    out = [{"kind": "link", "title": p["title"], "url": p["url"], "subtitle": p["subtitle"], "icon": "layout"}
           for p in _matching_pages(conn, q, MANY)]
    folders = db.list_notebook_folders(conn)
    out += [{"kind": "link", "title": f["name"], "url": f"/notebook/folder?kind=space&name={quote(f['name'])}",
             "subtitle": i18n.N_("Notebook folder"), "icon": "folder"}
            for f in folders.get("spaces", []) if f.get("kind") != "unfiled" and needle in f["name"].lower()]
    out += [{"kind": "link", "title": r["title"], "url": r["url"], "subtitle": r.get("subtitle", ""), "icon": _MODULE_ICONS.get(r["module"], "file")}
            for r in modules.search(conn, q, MANY) if r["module"] != "library"]
    return out


def build(conn: sqlite3.Connection, q: str, kind: str, today: date | None = None) -> list[dict[str, Any]]:
    """The sections with at least one match; only `kind`'s when one is picked."""
    q = " ".join((q or "").split())
    if not q:
        return []
    day = (today or clock.today()).isoformat()
    finders = {"event": lambda: _events(conn, q, day), "task": lambda: _tasks(conn, q, day), "habit": lambda: _habits(conn, q),
               "note": lambda: _notes(conn, q), "contact": lambda: _contacts(conn, q), "academic": lambda: _academic(conn, q),
               "library": lambda: _library(conn, q), "other": lambda: _other(conn, q)}
    shown = MANY if kind else FEW
    out = []
    for key, title in KINDS:
        if kind and key != kind:
            continue
        rows = finders[key]()
        if rows:
            out.append({"key": key, "title": title, "rows": rows[:shown], "more": max(0, len(rows) - shown),
                        "left": key in LEFT})
    return out
