"""Finding sources: the note editor's citation picker (sources, then owned Plack books not cited yet), the dropdown options of a
note's bibliography, and Find details, which fills a source's empty details from its Plack book or from the book and article
sources Plack asks (Open Library, Google Books, Crossref). Nothing already written is changed.
canon: 6.4 Sources
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import db, sources
from .log import get_logger

logger = get_logger(__name__)
_FILLABLE = ("subtitle", "year", "publisher", "isbn", "doi", "container_title", "volume", "issue", "pages", "url")


def _item(rec: dict[str, Any], owned_only: bool = False) -> dict[str, Any]:
    return {"uid": rec["ref"], "handle": rec.get("handle") or "", "title": rec["title"], "type": rec["type"], "year": rec.get("year") or "",
            "authors": rec.get("authors") or [], "display": db.format_citation_display(rec), "in_plack": owned_only}


def _plack_matches(conn: sqlite3.Connection, q: str, limit: int) -> list[dict[str, Any]]:
    try:
        found = db.search_citations(conn, q, limit) if q.strip() else []
    except sqlite3.OperationalError:  # Plack's tables are gone (after 6.0's split)
        return []
    return [c for c in found if c.get("uid")]


def picker(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict[str, Any]]:
    """Sources matching `q` (an exact handle first), then the owned books that are no source yet."""
    out = [_item(r) for r in sources.listing(conn, q, limit)]
    named = sources.by_handle(conn, q.strip()) if q.strip() else None
    if named and not any(i["uid"] == named["ref"] for i in out):
        out.insert(0, _item(named))
    linked = {r[0] for r in conn.execute("SELECT plack_uid FROM sources WHERE plack_uid != ''")} | {i["uid"] for i in out}
    for c in _plack_matches(conn, q, limit):
        if len(out) >= limit:
            break
        if c["uid"] not in linked:
            rec = {**c, "ref": c["uid"], "handle": ""}
            out.append(_item(rec, owned_only=True))
    return out[:limit]


def options(conn: sqlite3.Connection, selected: list[str], q: str = "", limit: int = 30) -> list[dict[str, str]]:
    """A server-searched dropdown's options: the selected sources first, then the best matches (owned books too)."""
    items, seen = [], set()
    for ref in selected:
        rec = sources.lookup(conn, ref)
        if rec:
            items.append({"uid": ref, "name": sources.label(rec)})
            seen.add(ref)
    for item in picker(conn, q, limit):
        if item["uid"] not in seen:
            items.append({"uid": item["uid"], "name": item["display"] + ("" if not item["in_plack"] else " (Plack)")})
            seen.add(item["uid"])
    return items


def readable(conn: sqlite3.Connection, entry: dict[str, Any]) -> bool:
    """Whether the owned Plack book has a file to read."""
    from .db.citation_library import without_file

    try:
        return entry["uid"] not in without_file(conn, [entry["uid"]])
    except sqlite3.OperationalError:
        return False


def _query(rec: dict[str, Any]) -> str:
    if rec.get("doi"):
        return rec["doi"]
    if rec.get("isbn"):
        return rec["isbn"]
    first = (rec.get("authors") or [{}])[0]
    return " ".join(x for x in (rec.get("title") or "", first.get("family") or "") if x)


def _close(rec: dict[str, Any], hit: dict[str, Any]) -> bool:
    """A found work is this one when its title matches (and its first author's family name, when both have one)."""
    from .book_find import score

    try:
        value, sure, _ = score(rec, hit)
    except Exception:  # an answer with odd fields is no answer
        return False
    return sure or value >= 0.85


def fill(conn: sqlite3.Connection, ref: str) -> list[str] | None:
    """Fills the source's empty details; returns the names filled, [] when everything was already there, None when nothing found."""
    from . import media_metadata

    rec = sources.get(conn, ref)
    if rec is None:
        return None
    found: dict[str, Any] | None = sources.plack_entry(conn, rec)
    if found is None:
        try:
            hits = media_metadata.search(rec["type"] if rec["type"] != "other" else "book", _query(rec), db.tmdb_key(conn), db.sources_off(conn))
        except media_metadata.LookupError_:
            logger.info("Find details: the sources could not be reached for %s", rec["handle"])
            return None
        except Exception:
            logger.exception("Find details failed for %s", rec["handle"])
            return None
        found = next((h for h in hits if _close(rec, h)), None)
    if not found:
        return None
    fields: dict[str, Any] = {name: str(found.get(name) or "") for name in _FILLABLE if not rec.get(name) and found.get(name)}
    if not rec.get("authors") and found.get("authors"):
        fields["authors"] = found["authors"]
    if fields:
        sources.update(conn, ref, fields)
    return sorted(fields)
