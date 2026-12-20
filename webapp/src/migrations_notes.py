"""Migrations for notes (rules/backend-conventions.md, rule 3).

Migration 182 leaves Markdown as the only form of a note (canon.md, Curodav Markdown): every note's Markdown is written again
from its blocks, what each name in it stands for is kept in `note_refs`, and the block column goes. A note whose Markdown does
not hold everything its blocks did keeps those blocks in `notebook_json_archive` for a release (István 2026-12-19, option a),
and is listed in the log. Note versions get the same change. The database file is copied first (destructive).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

from .log import get_logger

logger = get_logger(__name__)

ARCHIVE_SQL = ("CREATE TABLE IF NOT EXISTS notebook_json_archive (uid TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', "
               "content_json TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', archived_at TEXT NOT NULL)")


_TABLE_INFO = {"notebook_documents": "PRAGMA table_info(notebook_documents)", "note_versions": "PRAGMA table_info(note_versions)"}


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(_TABLE_INFO[table])}


def _blocks(text: str) -> list[dict] | None:
    try:
        blocks = json.loads(text or "{}").get("blocks")
    except (ValueError, AttributeError):
        return None
    return blocks if isinstance(blocks, list) else None


def lost_in_markdown(conn: sqlite3.Connection, blocks: list[dict], markdown: str, names) -> list[str]:
    """What the note's blocks hold that its Markdown, read back, does not (empty when nothing is lost)."""
    from . import api_endnotes, notebook_markdown, notebook_markdown_check as check

    again = notebook_markdown.markdown_to_blocks(markdown, names, cite_notes=True)
    try:
        api_endnotes.resolve(conn, again)
    except api_endnotes.CiteError as exc:
        return [f"citation: {exc}"]
    expected = check.comparable(blocks)
    unsupported = sorted({b[1] for b in expected if b[0] == "unsupported"})
    return [f"blocks Markdown cannot hold: {', '.join(unsupported)}"] if unsupported else check.differences(expected, check.comparable(again))


def markdown_only(conn: sqlite3.Connection) -> None:
    """Notes: Markdown is written again from the blocks, with their references; blocks Markdown would lose are archived;
    the content_json column is dropped. Versions: the same. Safe to run twice: it does nothing once the columns are gone."""
    from . import notebook_markdown_names, search_index
    from .db.notebook import _markdown_and_refs, _save_note_refs

    conn.execute("CREATE TABLE IF NOT EXISTS note_refs (note_uid TEXT NOT NULL, kind TEXT NOT NULL, name TEXT NOT NULL, "
                 "target TEXT NOT NULL, PRIMARY KEY (note_uid, kind, name))")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_note_refs_target ON note_refs(kind, target)")
    if "content_json" in _columns(conn, "notebook_documents"):
        if "content_md" not in _columns(conn, "notebook_documents"):
            conn.execute("ALTER TABLE notebook_documents ADD COLUMN content_md TEXT NOT NULL DEFAULT ''")
        conn.execute(ARCHIVE_SQL)
        names = notebook_markdown_names.from_db(conn)
        now = datetime.now(timezone.utc).isoformat()
        kept = 0
        for uid, title, content_json, old_md in conn.execute("SELECT uid, title, content_json, content_md FROM notebook_documents").fetchall():
            blocks = _blocks(content_json)
            if blocks is None:  # unreadable blocks: the Markdown written before stays, the blocks are kept aside
                problems, markdown, refs = ["the blocks could not be read"], old_md or "", []
            else:
                markdown, refs = _markdown_and_refs(conn, {"blocks": blocks})
                problems = lost_in_markdown(conn, blocks, markdown, names.with_pins(refs))
            conn.execute("UPDATE notebook_documents SET content_md = ? WHERE uid = ?", (markdown, uid))
            _save_note_refs(conn, uid, refs)
            if problems:
                kept += 1
                conn.execute("INSERT OR REPLACE INTO notebook_json_archive (uid, title, content_json, reason, archived_at) VALUES (?, ?, ?, ?, ?)",
                             (uid, title or "", content_json or "", "; ".join(problems)[:2000], now))
                logger.warning("Note %s (%s): its Markdown does not hold everything; its blocks are kept in notebook_json_archive: %s",
                               uid, title, "; ".join(problems)[:300])
        conn.execute("DROP TRIGGER IF EXISTS notes_fts_update")
        conn.execute("ALTER TABLE notebook_documents DROP COLUMN content_json")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'notes_fts_pending'").fetchone():
            conn.execute(search_index.NOTES_UPDATE_TRIGGER.format(body="content_md", queue=search_index.NOTES_QUEUE))
            conn.execute("INSERT OR IGNORE INTO notes_fts_pending(uid) SELECT uid FROM notebook_documents")
        logger.info("Notes are Markdown only; %d note(s) keep their old blocks in notebook_json_archive", kept)
    _versions(conn)


def _versions(conn: sqlite3.Connection) -> None:
    """Kept versions of notes: Markdown and references from their blocks, then the block column goes."""
    from . import notebook_markdown, notebook_markdown_names

    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'note_versions'").fetchone():
        return
    columns = _columns(conn, "note_versions")
    if "content_json" not in columns:
        return
    if "content_md" not in columns:
        conn.execute("ALTER TABLE note_versions ADD COLUMN content_md TEXT NOT NULL DEFAULT ''")
    if "refs" not in columns:
        conn.execute("ALTER TABLE note_versions ADD COLUMN refs TEXT NOT NULL DEFAULT '[]'")
    for uid, content_json in conn.execute("SELECT uid, content_json FROM note_versions WHERE content_md = ''").fetchall():
        blocks = _blocks(content_json) or []
        names = notebook_markdown_names.for_content(conn, {"blocks": blocks})
        names.used = []
        markdown = notebook_markdown.blocks_to_markdown(blocks, names)
        conn.execute("UPDATE note_versions SET content_md = ?, refs = ? WHERE uid = ?",
                     (markdown, json.dumps([list(r) for r in sorted(set(names.used))], ensure_ascii=False), uid))
    conn.execute("ALTER TABLE note_versions DROP COLUMN content_json")
