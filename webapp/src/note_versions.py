"""Earlier versions of a note: the content as it was before a change, so a change from the editor, the API or MCP can be undone.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

A version holds the title and Markdown from before a change, with what its names pointed at then (`refs`), and says who
made the change (`source`: web, api or mcp, with the token). The editor saves every few seconds, so a web save keeps a version only when the newest one came from
the API or MCP, or is older than WEB_EVERY. The last KEEP versions of each note are kept.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any

from . import clock

KEEP = 20
WEB_EVERY = timedelta(minutes=15)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS note_versions (
    uid TEXT PRIMARY KEY,
    note_uid TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    content_md TEXT NOT NULL DEFAULT '',
    refs TEXT NOT NULL DEFAULT '[]',
    revision TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    token_uid TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_note_versions_note ON note_versions(note_uid, created_at);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    _older_table(conn)


def _older_table(conn: sqlite3.Connection) -> bool:
    """Until migration 182 converts it, an older table lacks the Markdown columns (added here) and still has its NOT NULL block
    column; True while it does."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(note_versions)")}
    for column, sql in (("content_md", "ALTER TABLE note_versions ADD COLUMN content_md TEXT NOT NULL DEFAULT ''"),
                        ("refs", "ALTER TABLE note_versions ADD COLUMN refs TEXT NOT NULL DEFAULT '[]'")):
        if have and column not in have:
            conn.execute(sql)
    return "content_json" in have


def save(conn: sqlite3.Connection, note_uid: str, *, source: str, token_uid: str = "", summary: str = "") -> str | None:
    """Keeps the note as it is now; returns the version uid, or None when the note does not exist. Does not commit."""
    row = conn.execute("SELECT title, content_md, updated_at FROM notebook_documents WHERE uid = ?", (note_uid,)).fetchone()
    if row is None:
        return None
    refs = [list(r) for r in conn.execute("SELECT kind, name, target FROM note_refs WHERE note_uid = ? ORDER BY kind, name", (note_uid,))]
    return add(conn, note_uid, row["title"] or "", row["content_md"] or "", refs, revision=row["updated_at"] or "", source=source,
               token_uid=token_uid, summary=summary)


def add(conn: sqlite3.Connection, note_uid: str, title: str, markdown: str, refs: list, *, revision: str = "", source: str,
        token_uid: str = "", summary: str = "") -> str:
    """Keeps the given title and Markdown as a version of the note, the oldest beyond KEEP dropped. Does not commit."""
    uid = str(uuid.uuid4())
    row = (uid, note_uid, title, markdown, json.dumps(refs, ensure_ascii=False), revision, source, token_uid, summary[:200],
           clock.now().isoformat())
    if _older_table(conn):  # the old column gets an empty list there: the Markdown is the version
        conn.execute("INSERT INTO note_versions (uid, note_uid, title, content_md, refs, revision, source, token_uid, summary, "
                     "created_at, content_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{\"blocks\": []}')", row)
    else:
        conn.execute("INSERT INTO note_versions (uid, note_uid, title, content_md, refs, revision, source, token_uid, summary, "
                     "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
    conn.execute("DELETE FROM note_versions WHERE note_uid = ? AND uid NOT IN "
                 "(SELECT uid FROM note_versions WHERE note_uid = ? ORDER BY created_at DESC, rowid DESC LIMIT ?)",
                 (note_uid, note_uid, KEEP))
    return uid


def list_versions(conn: sqlite3.Connection, note_uid: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT uid, title, revision, source, summary, created_at FROM note_versions WHERE note_uid = ? "
                        "ORDER BY created_at DESC, rowid DESC", (note_uid,)).fetchall()
    return [dict(r) for r in rows]


def get_version(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM note_versions WHERE uid = ?", (uid,)).fetchone()
    return dict(row) if row else None


def blocks(conn: sqlite3.Connection, version: dict[str, Any]) -> list[dict[str, Any]]:
    """A version's body as blocks, its names read as they were meant when it was kept."""
    from . import db, notebook_markdown_names

    try:
        refs = [tuple(r) for r in json.loads(version.get("refs") or "[]")]
    except (ValueError, TypeError):
        refs = []
    return db.markdown_blocks(conn, version.get("content_md") or "", notebook_markdown_names.from_db(conn).with_pins(refs))


def save_before_web_save(conn: sqlite3.Connection, note_uid: str) -> str | None:
    """Keeps a version before the editor's save when the rule in the module docstring asks for one. Does not commit."""
    current = conn.execute("SELECT content_md FROM notebook_documents WHERE uid = ?", (note_uid,)).fetchone()
    if current is None or not (current["content_md"] or "").strip():
        return None
    row = conn.execute("SELECT source, created_at FROM note_versions WHERE note_uid = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                       (note_uid,)).fetchone()
    if row and row["source"] == "web" and clock.now() - datetime.fromisoformat(row["created_at"]) < WEB_EVERY:
        return None
    return save(conn, note_uid, source="web")
