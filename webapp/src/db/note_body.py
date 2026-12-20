"""A note's body as it is stored: Markdown that names what it links to, and note_refs, which keeps what each name pointed at
when it was written, so a rename elsewhere neither breaks the link nor sends it to a namesake."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def note_names(conn: sqlite3.Connection, uid: str, names=None):
    """The names a note's Markdown is read with: every name, with the note's own references first."""
    from .. import notebook_markdown_names

    base = names if names is not None else notebook_markdown_names.from_db(conn)
    try:
        refs = conn.execute("SELECT kind, name, target FROM note_refs WHERE note_uid = ?", (uid,)).fetchall()
    except sqlite3.OperationalError:  # before the table exists (a migration reading notes)
        refs = []
    return base.with_pins([tuple(r) for r in refs]) if refs else base


def markdown_blocks(conn: sqlite3.Connection, markdown: str, names) -> list[dict[str, Any]]:
    """Blocks from a note's Markdown, each citation note generated from the library; if one cannot be, citations stay as written."""
    from .. import api_endnotes, notebook_markdown

    blocks = notebook_markdown.markdown_to_blocks(markdown, names, cite_notes=True)
    try:
        api_endnotes.resolve(conn, blocks)
    except api_endnotes.CiteError:
        blocks = notebook_markdown.markdown_to_blocks(markdown, names)
    return blocks


def _markdown_and_refs(conn: sqlite3.Connection, content: dict[str, Any]) -> tuple[str, list[tuple[str, str, str]]]:
    """The note body as Markdown, and every name it wrote with what that name stands for (kind, name, id)."""
    from .. import notebook_markdown, notebook_markdown_names

    blocks = (content or {}).get("blocks") or []
    dropped = sorted({str(b.get("type")) for b in blocks if isinstance(b, dict) and b.get("type") not in _MARKDOWN_BLOCKS})
    if dropped:  # the editor writes none of these: something sent blocks of an older or foreign shape
        from ..log import get_logger

        get_logger(__name__).warning("Blocks Markdown cannot hold were left out of a note: %s", ", ".join(dropped))
    names = notebook_markdown_names.for_content(conn, content)
    names.used = []
    text = notebook_markdown.blocks_to_markdown(blocks, names)
    return text, sorted(set(names.used))


_MARKDOWN_BLOCKS = {"paragraph", "header", "list", "checklist", "quote", "callout", "code", "delimiter", "table", "timeline", "image"}


def restore_note_body(conn: sqlite3.Connection, uid: str, markdown: str, refs: list[tuple[str, str, str]]) -> None:
    """A note's Markdown and references as a backup holds them, written as they are (no rewrite, the note's time kept), with the
    links it makes worked out again."""
    conn.execute("UPDATE notebook_documents SET content_md = ? WHERE uid = ?", (markdown, uid))
    _save_note_refs(conn, uid, refs)
    from .notebook import _rebuild_notebook_image_refs, _rebuild_notebook_links, get_notebook_document_content

    content = get_notebook_document_content(conn, uid)
    if content is not None:
        _rebuild_notebook_links(conn, uid, content)
        _rebuild_notebook_image_refs(conn, uid, content)
    conn.commit()


def _has_json_column(conn: sqlite3.Connection) -> bool:
    """True in a database migration 182 has not reached yet: until then the block column is still what that migration reads, so
    a note saved before it runs (by an earlier migration) is written there too."""
    return any(row[1] == "content_json" for row in conn.execute("PRAGMA table_info(notebook_documents)"))


def _store_body(conn: sqlite3.Connection, uid: str, content: dict[str, Any], updated_at: str | None = None) -> int:
    """Writes a note's Markdown (and its block column while one exists) and its references; returns the rows changed."""
    text, refs = _markdown_and_refs(conn, content)
    cur = conn.execute("UPDATE notebook_documents SET content_md = ?, updated_at = coalesce(?, updated_at) WHERE uid = ?",
                       (text, updated_at, uid))
    if cur.rowcount > 0 and _has_json_column(conn):
        conn.execute("UPDATE notebook_documents SET content_json = ? WHERE uid = ?", (json.dumps(content), uid))
    if cur.rowcount > 0:
        _save_note_refs(conn, uid, refs)
    return cur.rowcount


def _save_note_refs(conn: sqlite3.Connection, uid: str, refs: list[tuple[str, str, str]]) -> None:
    conn.execute("DELETE FROM note_refs WHERE note_uid = ?", (uid,))
    conn.executemany("INSERT OR REPLACE INTO note_refs (note_uid, kind, name, target) VALUES (?, ?, ?, ?)",
                     [(uid, kind, name, target) for kind, name, target in refs if name and target])


# What each kind of reference is called now, for finding notes whose Markdown still writes an old name.
_RENAMED_SQL = {
    "note": "SELECT r.note_uid FROM note_refs r JOIN notebook_documents t ON t.uid = r.target WHERE r.kind = 'note' AND t.title != r.name",
    "entry": "SELECT r.note_uid FROM note_refs r JOIN glossary_terms t ON t.uid = r.target WHERE r.kind = 'entry' AND t.term != r.name",
    "contact": "SELECT r.note_uid FROM note_refs r JOIN contacts t ON t.uid = r.target WHERE r.kind = 'contact' AND t.deleted_at IS NULL "
               "AND r.name != t.full_name AND r.name != t.full_name || ', ' || coalesce(t.org, '')",
    "task": "SELECT r.note_uid FROM note_refs r JOIN tasks t ON t.uid = r.target WHERE r.kind = 'task' AND t.title != r.name",
    "event": "SELECT r.note_uid FROM note_refs r JOIN events t ON t.uid = r.target WHERE r.kind = 'event' "
             "AND r.name != t.title AND r.name != t.title || ', ' || substr(coalesce(t.start_at, ''), 1, 10)",
    "handle": "SELECT r.note_uid FROM note_refs r JOIN citation_handles t ON r.target = t.citation_uid || "
              "CASE WHEN t.edition_uid != '' THEN '@' || t.edition_uid ELSE '' END WHERE r.kind = 'handle' AND t.handle != r.name",
}


def refresh_renamed_references(conn: sqlite3.Connection) -> int:
    """Writes again the Markdown of every note that names something by a name it no longer has (a note, a contact, a task, an
    event, an entry or a source renamed since), so the text and the file show the new name. The note's own time is kept."""
    from .. import notebook_markdown_names
    from .notebook import get_notebook_document_content

    stale: set[str] = set()
    for sql in _RENAMED_SQL.values():
        try:
            stale.update(r[0] for r in conn.execute(sql))
        except sqlite3.OperationalError:  # a module whose table is not there
            continue
    if not stale:
        return 0
    names = notebook_markdown_names.from_db(conn)
    for uid in sorted(stale):
        content = get_notebook_document_content(conn, uid, names)
        if content is None:
            continue
        _store_body(conn, uid, content)
    conn.commit()
    return len(stale)
