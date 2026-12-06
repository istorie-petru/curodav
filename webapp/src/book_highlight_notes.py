"""A note per book made from its highlights.

The first highlight in a book makes the note "Highlights: <title>" (unless the book is opted out); every later highlight is added
at its end as a quote with the book's citation. The note is the reader's own: it is never rewritten, and deleting text in it leaves
the highlight in the book. Only `remove_with_quote` takes a highlight and its quote out together.

Feature document: curodav-notes/documentation/features/media.md
"""

from __future__ import annotations

import json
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


def add_highlight(conn: sqlite3.Connection, citation_uid: str, annotation_uid: str, quote: str, note: str = "") -> str:
    """Adds a highlight to the book's note at its end and remembers which blocks hold it; returns the note's uid, "" when the book is opted out."""
    if not annotation_uid or not enabled(conn, citation_uid):
        return ""
    uid = _ensure_note(conn, citation_uid)
    doc = db.get_notebook_document(conn, uid)
    before = {b.get("id") for b in (db.get_notebook_document_content(conn, uid) or {}).get("blocks", [])}
    api_write.edit_note(conn, uid, doc.get("updated_at") or "", [{"op": "append", "markdown": _markdown(conn, citation_uid, quote, note)}], source=SOURCE,
                        summary="Highlight added")
    after = (db.get_notebook_document_content(conn, uid) or {}).get("blocks", [])
    ids = [b["id"] for b in after if b.get("id") not in before]
    conn.execute("INSERT OR REPLACE INTO book_highlight_blocks (annotation_uid, notebook_uid, block_ids) VALUES (?, ?, ?)", (annotation_uid, uid, json.dumps(ids)))
    conn.commit()
    return uid


def remove_quote(conn: sqlite3.Connection, annotation_uid: str) -> bool:
    """Takes the highlight's quote out of the note, if it is still there. The highlight itself stays."""
    row = conn.execute("SELECT notebook_uid, block_ids FROM book_highlight_blocks WHERE annotation_uid = ?", (annotation_uid,)).fetchone()
    if not row:
        return False
    conn.execute("DELETE FROM book_highlight_blocks WHERE annotation_uid = ?", (annotation_uid,))
    conn.commit()
    content = db.get_notebook_document_content(conn, row[0])
    if content is None:
        return False
    ids = set(json.loads(row[1]))
    blocks = [b for b in content.get("blocks", []) if b.get("id") not in ids]
    if len(blocks) == len(content.get("blocks", [])):
        return False
    from . import note_versions

    note_versions.save(conn, row[0], source=SOURCE, summary="Highlight removed with its quote")
    db.set_notebook_document_content(conn, row[0], {**content, "blocks": blocks})
    return True


def info(conn: sqlite3.Connection, citation_uid: str) -> dict[str, Any]:
    uid = note_uid(conn, citation_uid)
    return {"note_uid": uid, "enabled": enabled(conn, citation_uid)}
