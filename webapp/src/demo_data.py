"""Demo data for a first visit: a small made-up study set (a book, notes that cite it, tasks) under the tag "Demo", loaded and removed
in one click. Everything it makes is recorded, so removing it leaves nothing else touched.

Feature document: curodav-notes/documentation/features/first-run.md
"""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta

from . import api_write, clock, db, tags

TAG = "Demo"
META = "demo_items"

_BOOK = {"title": "A Short Guide to Reading Well", "type": "book", "authors": [{"given": "Alex", "family": "Example"}], "year": "2024"}
_NOTES = (
    ("Welcome to the demo", "This is a note. Everything tagged **Demo** was made for you to look at, and the Settings page removes it in one click.\n\n"
     "Write with Markdown, link notes with [[A study note with a source]], and cite books by their handle."),
    ("A study note with a source", "A quote and its citation:\n\n> Read slowly and mark what you would want to find again.[^1]\n\n[^1]: [@{handle}]\n\n"
     "Highlights you make in a book's reader are collected in their own note, which you can cut and rearrange freely."),
    ("Week plan", "- Read two chapters\n- Write the summary note\n- Hand in the exercise\n"),
)


def items(conn: sqlite3.Connection) -> dict:
    try:
        return json.loads(db.get_app_meta(conn, META) or "{}")
    except ValueError:
        return {}


def loaded(conn: sqlite3.Connection) -> bool:
    return bool(items(conn))


def load(conn: sqlite3.Connection) -> bool:
    """Makes the demo set once; False when it is already there."""
    if loaded(conn):
        return False
    if tags.get_tag(conn, TAG) is None:
        tags.add_tag(conn, TAG, "Personal", "blue")
    book = db.upsert_citation(conn, dict(_BOOK))
    from . import citation_handles

    handle = citation_handles.ensure(conn, book)
    made = {"citation": book, "notes": [], "tasks": []}
    for title, body in _NOTES:
        made["notes"].append(api_write.create_note(conn, title=title, tag=TAG, markdown=body.replace("{handle}", handle), source="demo")["uid"])
    today = clock.today()
    for n, title in enumerate(("Read chapter one of the demo book", "Write the summary note", "Plan next week")):
        uid = f"demo-task-{n + 1}"
        db.upsert_task(conn, {"uid": uid, "title": title, "description": "", "status": "active", "due_at": (today + timedelta(days=n + 1)).isoformat(),
                              "tags": tags.labels_of(conn, [TAG])})
        made["tasks"].append(uid)
    db.set_app_meta(conn, META, json.dumps(made))
    return True


def remove(conn: sqlite3.Connection) -> bool:
    """Takes out what `load` made and nothing else; False when there is no demo set."""
    made = items(conn)
    if not made:
        return False
    for uid in made.get("notes", []):
        db.delete_notebook_document(conn, uid)
    for uid in made.get("tasks", []):
        db.delete_task(conn, uid)
    if made.get("citation"):
        db.delete_citation(conn, made["citation"])
    db.set_app_meta(conn, META, "")
    return True


def first_visit(conn: sqlite3.Connection, seen_key: str) -> bool:
    """True the first time it is asked on a database with no notes and no library entries; the guide counts as seen from then on."""
    if db.get_app_meta(conn, seen_key):
        return False
    db.set_app_meta(conn, seen_key, "1")
    return not db.list_notebook_documents(conn) and not conn.execute("SELECT 1 FROM citations LIMIT 1").fetchone()
