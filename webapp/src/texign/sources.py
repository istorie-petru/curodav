"""What goes into a document: notes, Markdown files in Files, and every note with a tag, as one ordered list of {title, blocks, date}.

A source is written `note:<uid or title>`, `tag:<name>`, `space:<name>` or `file:<path in Files>`; a bare value is a note's uid.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import PurePosixPath

from .. import api_files, db, explorer_files, notebook_markdown, notebook_markdown_names
from ..api_write import EditError
from ..db import notebook as db_notebook

MARKDOWN = (".md", ".markdown")
FILE_ROOT = "Collections/Notes"  # α (volumes.ROOT); a source written as Home/... still finds its file (explorer_files.alias)
MAX_BYTES = 2_000_000


class SourceError(ValueError):
    """A source that cannot be used, with a message for the user."""


def _note(conn: sqlite3.Connection, uid: str) -> dict | None:
    doc = db.get_notebook_document(conn, uid)
    if doc is None:
        return None
    content = db.inline_content_images(conn, db.get_notebook_document_content(conn, uid) or {})
    return {"uid": uid, "doc": doc, "title": doc["title"] or "Untitled", "blocks": content.get("blocks", []), "date": (doc.get("updated_at") or "")[:10]}


def _file(conn: sqlite3.Connection, rel: str) -> dict:
    if not rel.lower().endswith(MARKDOWN):
        raise SourceError(f"{rel} is not a Markdown file")
    path = None
    for candidate in (explorer_files.alias(rel), f"{FILE_ROOT}/{rel}", f"{FILE_ROOT}/Documents/{rel}"):
        try:
            path = api_files.file_path(conn, candidate)
            break
        except EditError:
            continue
    if path is None:
        raise SourceError(f"There is no file {rel}")
    if path.stat().st_size > MAX_BYTES:
        raise SourceError(f"{rel} is too large")
    front, body = notebook_markdown.split_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
    title = str(front.get("title") or PurePosixPath(rel).stem)
    blocks = notebook_markdown.markdown_to_blocks(body, notebook_markdown_names.from_db(conn), cite_notes=True)
    date = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
    return {"uid": "", "doc": {"title": title}, "title": title, "blocks": blocks, "date": date}


def resolve(conn: sqlite3.Connection, sources: list[str]) -> list[dict]:
    """The notes of a document in the order asked, each once. A tag's notes come sorted by title."""
    rows = db_notebook.notebook_rows(conn)
    out: list[dict] = []
    seen: set[str] = set()

    def add(uid: str) -> bool:
        if uid in seen:
            return True
        note = _note(conn, uid)
        if note is None:
            return False
        seen.add(uid)
        out.append(note)
        return True

    for source in sources:
        kind, colon, value = source.partition(":")
        if not colon or kind not in ("note", "tag", "file", "space"):
            add(source)
        elif kind == "file":
            if source not in seen:
                seen.add(source)
                out.append(_file(conn, value))
        elif kind in ("tag", "space"):
            tagged = sorted((r for r in rows if (value in r["tags"] if kind == "tag" else r["space"] == value)), key=lambda r: (r["title"] or "").casefold())
            if not tagged:
                raise SourceError(f"No note has the {kind} {value}")
            for r in tagged:
                add(r["uid"])
        elif not add(value):
            uid = next((r["uid"] for r in rows if (r["title"] or "").casefold() == value.casefold()), "")
            if not uid or not add(uid):
                raise SourceError(f"There is no note {value}")
    return out


def markdown_files(conn: sqlite3.Connection, limit: int = 500) -> list[str]:
    """The Markdown files in α, as Files paths."""
    root = explorer_files.resolve(conn, FILE_ROOT)
    if root is None or not root.is_dir():
        return []
    found = sorted(f"{FILE_ROOT}/{p.relative_to(root).as_posix()}" for p in root.rglob("*")
                   if p.suffix.lower() in MARKDOWN and p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts))
    return found[:limit]


def choices(conn: sqlite3.Connection, selected: list[str]) -> list[dict[str, str]]:
    """Every source a document can be made of, the selected ones first in their order."""
    rows = sorted(db_notebook.notebook_rows(conn), key=lambda r: (r["title"] or "").casefold())
    every = [{"uid": f"note:{r['uid']}", "name": r["title"] or "Untitled"} for r in rows]
    every += [{"uid": f"tag:{t}", "name": f"Tag: {t}"} for t in sorted({t for r in rows for t in r["tags"]}, key=str.casefold)]
    every += [{"uid": f"file:{p}", "name": p} for p in markdown_files(conn)]
    by_uid = {c["uid"]: c for c in every}
    first = [by_uid[s] for s in selected if s in by_uid]
    return first + [c for c in every if c not in first]
