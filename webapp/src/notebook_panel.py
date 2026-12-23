"""The note page's right panel: the notes that link here, the works the note cites (with the pages it cites and a way to read
them) and the highlights made in those works.

Feature document: curodav-notes/documentation/features/note-editor-3.md
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from typing import Any

from . import book_annotations, citation_formats, db, sources

_FOOTNOTE_DATA_RE = re.compile(r'data-footnote-data=\\?"([^"\\]*)\\?"')
_FIRST_NUMBER = re.compile(r"\d+")


def cited_pages(content: dict[str, Any]) -> dict[str, list[str]]:
    """The pages each cited work is cited at, by work uid, in the order they first appear."""
    pages: dict[str, list[str]] = {}
    for m in _FOOTNOTE_DATA_RE.finditer(json.dumps(content)):
        try:
            data = json.loads(html.unescape(m.group(1)))
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        refs = [data.get("citation")]
        if isinstance(data.get("citations"), dict):
            refs = [data["citations"].get("original"), data["citations"].get("secondary")]
        page = str(data.get("page") or "").strip()
        for ref in refs:
            if isinstance(ref, dict) and ref.get("uid"):
                got = pages.setdefault(ref["uid"].partition("@")[0], [])
                if page and page not in got:
                    got.append(page)
    return pages


def _readable(conn: sqlite3.Connection, uid: str) -> bool:
    return any(e.get("calibre_formats") or e.get("file_name") for e in db.list_editions(conn, uid))


def sources(conn: sqlite3.Connection, uid: str) -> list[dict[str, Any]]:
    """Each cited work with its reference, the pages cited and, when it has a file, where to read it (at the first page cited)."""
    pages = cited_pages(db.get_notebook_document_content(conn, uid) or {})
    style = db.get_citation_format(conn)
    out = []
    for c in db.list_notebook_citations(conn, uid):
        work = c["uid"].partition("@")[0]
        cited = pages.get(work, [])
        book = c["plack_uid"] if "plack_uid" in c else work  # a source reads the owned Plack book it links to, if any
        read = f"/library/{book}/read" if book and _readable(conn, book) else ""
        out.append({
            "uid": work, "reference": citation_formats.bibliography(c, style), "pages": [
                {"label": p, "url": f"{read}?page={n.group(0)}" if read and (n := _FIRST_NUMBER.search(p)) else ""} for p in cited],
            "read_url": read + (f"?page={_FIRST_NUMBER.search(cited[0]).group(0)}" if read and cited and _FIRST_NUMBER.search(cited[0]) else ""),
        })
    return out


def highlights(conn: sqlite3.Connection, uid: str) -> list[dict[str, Any]]:
    """The highlights made in the works this note cites, with the citation a quote of them carries."""
    works = list(dict.fromkeys(c["uid"].partition("@")[0] for c in db.list_notebook_citations(conn, uid)))
    if not works:
        return []
    found = book_annotations.search(conn, "", works, None, False, limit=200)["items"]
    notes: dict[str, str] = {}
    for item in found:
        cuid = item["citation_uid"]
        if cuid not in notes:
            c = sources.lookup(conn, cuid)
            notes[cuid] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", citation_formats.footnote(c) if c else item.get("title") or "")).strip()
        item["citation"] = notes[cuid]
    return found


def note_uid_by_title(conn: sqlite3.Connection, title: str) -> str:
    """The note a wikilink names by its title, or "" when there is none."""
    wanted = title.strip()
    found = db.search_link_targets(conn, wanted.lower(), kinds="doc") if wanted else []
    return next((d["uid"] for d in found if (d.get("title") or "").casefold() == wanted.casefold()), "")
