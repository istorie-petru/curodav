"""Notebook Sources through /api/v1 and MCP (5.9.0): list, read, add and change the works notes cite. A source is named by its
ref (`uid`, or `uid@edition` for an edition cited on its own) or its handle. Nothing here deletes a source (no deleting
through the API or MCP, ever). The data is src/sources.py's.
canon: 6.4 Sources
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import db, sources
from .api_service import NotFound
from .note_edits import EditError

_TEXT = sources.TEXT_FIELDS
MAX_LIMIT = 200


def _out(conn: sqlite3.Connection, rec: dict[str, Any]) -> dict[str, Any]:
    owned = sources.plack_entry(conn, rec)
    return {"ref": rec["ref"], "handle": rec["handle"], "type": rec["type"], "authors": rec["authors"], "keywords": rec["keywords"],
            **{name: rec.get(name) or "" for name in _TEXT}, "display": db.format_citation_display(rec),
            "plack_uid": rec["plack_uid"] if owned else "", "url_in_app": f"/notebook/sources?open={rec['ref']}"}


def _find(conn: sqlite3.Connection, ref_or_handle: str) -> dict[str, Any]:
    rec = sources.get(conn, ref_or_handle) or sources.by_handle(conn, ref_or_handle)
    if rec is None:
        made = sources.from_plack(conn, ref_or_handle)  # an owned Plack book, cited now
        rec = sources.get(conn, made) if made else None
    if rec is None:
        raise NotFound(ref_or_handle)
    return rec


def list_sources(conn: sqlite3.Connection, *, q: str = "", limit: int | None = None) -> dict[str, Any]:
    items = sources.listing(conn, q)
    shown = items[: max(1, min(limit or 50, MAX_LIMIT))]
    return {"items": [_out(conn, r) for r in shown], "total": len(items)}


def get_source(conn: sqlite3.Connection, ref: str) -> dict[str, Any]:
    rec = _find(conn, ref)
    out = _out(conn, rec)
    out["notes"] = [{"uid": n["uid"], "title": n["title"]} for n in db.list_notes_citing(conn, rec["uid"])]
    return out


def _fields(values: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name in (*_TEXT, "type", "handle"):
        if values.get(name) is not None:
            if not isinstance(values[name], str):
                raise EditError("invalid", f"{name} must be text")
            fields[name] = values[name].strip()
    if values.get("authors") is not None:
        authors = values["authors"]
        if not isinstance(authors, list) or not all(isinstance(a, dict) for a in authors):
            raise EditError("invalid", "authors must be a list of {family, given}")
        fields["authors"] = [{"family": str(a.get("family") or ""), "given": str(a.get("given") or "")} for a in authors]
    if values.get("keywords") is not None:
        if not isinstance(values["keywords"], list):
            raise EditError("invalid", "keywords must be a list of words")
        fields["keywords"] = [str(k) for k in values["keywords"]]
    if fields.get("type") and fields["type"] not in dict(db.CITATION_TYPES):
        raise EditError("invalid", f"type must be one of {', '.join(dict(db.CITATION_TYPES))}")
    return fields


def save_source(conn: sqlite3.Connection, values: dict[str, Any], ref: str = "") -> dict[str, Any]:
    """Adds a source (with no ref) or changes the details given of one (by ref or handle); a detail left out keeps its value."""
    fields = _fields(values)
    try:
        if ref:
            rec = sources.update(conn, _find(conn, ref)["ref"], fields)
        else:
            if not fields.get("title"):
                raise EditError("invalid", "A source needs a title")
            rec = sources.get(conn, sources.create(conn, fields))
    except sources.SourceError as exc:
        raise EditError("invalid", str(exc)) from None
    return _out(conn, rec)
