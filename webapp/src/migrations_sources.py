"""Migration 186: the Library's cited works become Notebook Sources (István 2026-12-22, 5.9.0).

Every work a note, an entry or a handle cites gets a source with the same uid (and edition), its details and its handle, so every
note keeps pointing at it. A work with no file behind it that nobody tracks (no status, score, progress, rating, collection or
Academic reading) lived in the Library only to be cited: it becomes a source and leaves Plack. Everything else stays in Plack,
and its source links to it. sources.bib is written by the first pass of the Notes files after the start (sources.sync_file), not
here, so a dry run on a copy writes no file.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def _cited_refs(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """(uid, edition, handle) of every cited work, handles first so they keep theirs."""
    out: dict[tuple[str, str], str] = {}
    if _has(conn, "citation_handles"):
        for handle, uid, edition in conn.execute("SELECT handle, citation_uid, edition_uid FROM citation_handles ORDER BY created_at"):
            out.setdefault((uid, edition or ""), handle)
    for uid, edition in conn.execute("SELECT citation_uid, coalesce(edition_uid, '') FROM notebook_citations"):
        out.setdefault((uid, edition), "")
    for (uid,) in conn.execute("SELECT ref_uid FROM glossary_term_references WHERE ref_type = 'citation'"):
        out.setdefault((uid, ""), "")
    if _has(conn, "glossary_section_refs"):
        for (uid,) in conn.execute("SELECT citation_uid FROM glossary_section_refs WHERE citation_uid != ''"):
            out.setdefault((uid, ""), "")
    return [(uid, edition, handle) for (uid, edition), handle in out.items()]


def _untracked_without_file(conn: sqlite3.Connection) -> set[str]:
    """Works with no file and no tracking: kept only to be cited."""
    sql = ("SELECT c.uid FROM citations c WHERE NOT EXISTS (SELECT 1 FROM citation_editions e WHERE e.citation_uid = c.uid "
           "AND (e.file_name != '' OR coalesce(e.calibre_formats, '') != '')) AND coalesce(c.status, '') = '' AND c.score IS NULL "
           "AND coalesce(c.progress, 0) = 0 AND NOT EXISTS (SELECT 1 FROM citation_ratings r WHERE r.citation_uid = c.uid)")
    uids = {r[0] for r in conn.execute(sql)}
    for table, column in (("plack_collection_entries", "citation_uid"), ("university_readings", "citation_id"), ("book_annotations", "citation_uid"),
                          ("book_reading_state", "citation_uid"), ("media_progress_log", "citation_uid")):
        if _has(conn, table) and column in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            uids -= {r[0] for r in conn.execute(f"SELECT DISTINCT {column} FROM {table}") if r[0]}
    return uids


def library_to_sources(conn: sqlite3.Connection) -> None:
    from . import db, sources

    sources.schema(conn)
    if not _has(conn, "citations"):
        return
    leaving = _untracked_without_file(conn)
    refs = _cited_refs(conn)
    cited = {uid for uid, _, _ in refs}
    refs += [(uid, "", "") for uid in sorted(leaving - cited)]
    taken = {r[0].lower() for r in conn.execute("SELECT handle FROM sources")}
    now = datetime.now(timezone.utc).isoformat()
    for uid, edition, handle in refs:
        if conn.execute("SELECT 1 FROM sources WHERE uid = ? AND edition = ?", (uid, edition)).fetchone():
            continue
        c = db.with_edition(conn, db.get_citation(conn, uid), edition)
        if c is None:
            continue
        edition = c.get("edition_uid") or ""
        rec = {name: c.get(name) or "" for name in sources.TEXT_FIELDS}
        rec.update(uid=uid, edition_uid=edition, type=c.get("type") or "book", authors=c.get("authors") or [], keywords=c.get("keywords") or [],
                   edition_label=c.get("edition_display") or "", plack_uid="" if uid in leaving else uid,
                   plack_edition="" if uid in leaving else edition, created_at=c.get("created_at") or now)
        if not rec["title"].strip():
            rec["title"] = "Untitled"
        if not handle or handle.lower() in taken:
            handle = sources.propose_handle(conn, rec)
        rec["handle"] = handle
        taken.add(handle.lower())
        sources._store(conn, rec)
    for uid in leaving:  # its source holds the details now; the Library row goes (a cover file of it stays on the disk)
        conn.execute("DELETE FROM citation_editions WHERE citation_uid = ?", (uid,))
        conn.execute("DELETE FROM citations WHERE uid = ?", (uid,))
