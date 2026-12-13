"""A note per book made from its highlights.

The first highlight in a book makes the note "Highlights: <title>" (unless the book is opted out); every later highlight is added
at its end as a quote with the book's citation. The note is the reader's own: it is never rewritten, and deleting text in it leaves
the highlight in the book. Only `remove_with_quote` takes a highlight and its quote out together.

Feature document: curodav-notes/documentation/features/media.md
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from . import api_write, citation_handles, db

SOURCE = "highlights"


def _handle(conn: sqlite3.Connection, citation_uid: str) -> str:
    return citation_handles.handle_for(conn, citation_uid) or citation_handles.ensure(conn, citation_uid)


def note_uid(conn: sqlite3.Connection, citation_uid: str) -> str:
    """The book's highlight note, or "" when it has none or it was deleted."""
    row = conn.execute("SELECT notebook_uid FROM book_highlight_notes WHERE citation_uid = ?", (citation_uid,)).fetchone()
    if row and db.get_notebook_document(conn, row[0]) is not None:
        return row[0]
    return ""


def enabled(conn: sqlite3.Connection, citation_uid: str) -> bool:
    return conn.execute("SELECT 1 FROM book_highlight_optout WHERE citation_uid = ?", (citation_uid,)).fetchone() is None


def set_enabled(conn: sqlite3.Connection, citation_uid: str, on: bool) -> None:
    if on:
        conn.execute("DELETE FROM book_highlight_optout WHERE citation_uid = ?", (citation_uid,))
    else:
        conn.execute("INSERT OR IGNORE INTO book_highlight_optout (citation_uid) VALUES (?)", (citation_uid,))
    conn.commit()


def _markdown(conn: sqlite3.Connection, citation_uid: str, quote: str, note: str) -> str:
    text = " ".join(quote.split())
    body = f"> {text}[^1]\n\n[^1]: [@{_handle(conn, citation_uid)}]"
    return body + (f"\n\n{note.strip()}" if note.strip() else "")


def _ensure_note(conn: sqlite3.Connection, citation_uid: str) -> str:
    uid = note_uid(conn, citation_uid)
    if uid:
        return uid
    c = db.get_citation_raw(conn, citation_uid)
    made = api_write.create_note(conn, title=f"Highlights: {(c or {}).get('title') or 'Untitled'}", source=SOURCE)
    conn.execute("INSERT OR REPLACE INTO book_highlight_notes (citation_uid, notebook_uid) VALUES (?, ?)", (citation_uid, made["uid"]))
    conn.commit()
    return made["uid"]


def _body(conn: sqlite3.Connection, uid: str) -> str:
    from .note_edits import _body_end

    text = api_write.note_markdown(conn, db.get_notebook_document_content(conn, uid) or {})
    return text[:_body_end(text)].rstrip()


_MARKER = re.compile(r"\\\[\\\^[^\]\s]+\\\]")  # an escaped endnote marker in a re.escape()d text


def _pattern(added: str) -> re.Pattern:
    """The added Markdown as a pattern in which any endnote number matches: other edits renumber endnotes."""
    return re.compile(_MARKER.sub(lambda _m: r"\[\^[^\]\s]+\]", re.escape(added)))


def add_highlight(conn: sqlite3.Connection, citation_uid: str, annotation_uid: str, quote: str, note: str = "") -> str:
    """Adds a highlight to the book's note at its end and remembers the Markdown it added; returns the note's uid, "" when the book is opted out."""
    if not annotation_uid or not enabled(conn, citation_uid):
        return ""
    uid = _ensure_note(conn, citation_uid)
    doc = db.get_notebook_document(conn, uid)
    before = _body(conn, uid)
    api_write.edit_note(conn, uid, doc.get("updated_at") or "", [{"op": "append", "markdown": _markdown(conn, citation_uid, quote, note)}], source=SOURCE,
                        summary="Highlight added")
    after = _body(conn, uid)
    added = after[len(before):].strip("\n") if after.startswith(before) else ""
    conn.execute("INSERT OR REPLACE INTO book_highlight_blocks (annotation_uid, notebook_uid, block_ids) VALUES (?, ?, ?)",
                 (annotation_uid, uid, json.dumps({"markdown": added})))
    conn.commit()
    return uid


def remove_quote(conn: sqlite3.Connection, annotation_uid: str) -> bool:
    """Takes the highlight's quote out of the note, if it is still there as it was added. The highlight itself stays."""
    row = conn.execute("SELECT notebook_uid, block_ids FROM book_highlight_blocks WHERE annotation_uid = ?", (annotation_uid,)).fetchone()
    if not row:
        return False
    conn.execute("DELETE FROM book_highlight_blocks WHERE annotation_uid = ?", (annotation_uid,))
    conn.commit()
    try:
        added = json.loads(row[1]).get("markdown", "")
    except (ValueError, AttributeError):  # a highlight remembered by block ids, before notes were Markdown
        added = ""
    doc = db.get_notebook_document(conn, row[0])
    if not added or doc is None:
        return False
    found = _pattern(added).search(_body(conn, row[0]))
    if not found:
        return False
    try:
        api_write.edit_note(conn, row[0], doc.get("updated_at") or "", [{"op": "delete", "find": found.group(0)}], source=SOURCE,
                            summary="Highlight removed with its quote")
    except api_write.EditError:
        return False
    return True


def info(conn: sqlite3.Connection, citation_uid: str) -> dict[str, Any]:
    uid = note_uid(conn, citation_uid)
    return {"note_uid": uid, "enabled": enabled(conn, citation_uid)}
