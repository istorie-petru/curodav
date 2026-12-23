"""Citation handles: the short name a note cites a source by (`giurescu1966`), unique among Notebook Sources and used as the
BibLaTeX key. Since 5.9.0 a handle is a source's own (src/sources.py); citing a Plack entry for the first time makes its source.
One work can have `giurescu1966` and `giurescu1975`, one source per edition cited.
canon: 6.4 Sources
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import sources

VALID = sources.VALID_HANDLE


class HandleError(ValueError):
    """A handle that cannot be used, with a message for the user."""


def split_ref(ref: str) -> tuple[str, str]:
    """A cited source is the work's uid, or `uid@edition` when an edition is cited."""
    return sources.split_ref(ref)


def propose(conn: sqlite3.Connection, citation_uid: str, edition_uid: str = "") -> str:
    ref = sources.ref_of(citation_uid, edition_uid)
    return sources.propose_handle(conn, sources.get(conn, ref) or sources._plack(conn, ref) or {})


def handle_for(conn: sqlite3.Connection, ref: str) -> str:
    uid, edition = split_ref(ref)
    row = conn.execute("SELECT handle FROM sources WHERE uid = ? AND edition = ?", (uid, edition)).fetchone()
    return row[0] if row else ""


def ensure(conn: sqlite3.Connection, ref: str) -> str:
    """The handle of a cited source, its source made now when a Plack entry is cited for the first time."""
    return sources.ensure(conn, ref)


def resolve(conn: sqlite3.Connection, handle: str) -> tuple[str, str] | None:
    """(source uid, edition) for a handle, whatever its letter case."""
    row = conn.execute("SELECT uid, edition FROM sources WHERE handle = ? COLLATE NOCASE", (handle or "",)).fetchone()
    return (row[0], row[1]) if row else None


def resolve_ref(conn: sqlite3.Connection, text: str) -> str | None:
    """A cited source written by handle or by uid, as a ref (`uid` or `uid@edition`); None when neither Sources nor Plack knows it."""
    found = resolve(conn, text)
    if found:
        return sources.ref_of(*found)
    if sources.get(conn, text) is not None or sources._plack(conn, text) is not None:
        return text
    return None


def set_handle(conn: sqlite3.Connection, ref: str, handle: str) -> str:
    """Changes the handle of a source (made from Plack first when it is not one yet)."""
    if sources.get(conn, ref) is None:
        ref = sources.from_plack(conn, ref) or ref
    try:
        return sources.update(conn, ref, {"handle": handle})["handle"]
    except sources.SourceError as exc:
        raise HandleError(str(exc)) from exc


def handles_of(conn: sqlite3.Connection, citation_uid: str) -> list[dict[str, Any]]:
    """Every handle of one work, the work's own first, then its editions'."""
    rows = conn.execute("SELECT handle, edition FROM sources WHERE uid = ? ORDER BY edition != '', created_at", (citation_uid,)).fetchall()
    return [{"handle": r[0], "edition_uid": r[1], "ref": sources.ref_of(citation_uid, r[1])} for r in rows]


def handle_map(conn: sqlite3.Connection, citation_uids: list[str]) -> dict[str, str]:
    """The work-level (or first) handle of each of these works, for lists."""
    if not citation_uids:
        return {}
    marks = ",".join("?" for _ in citation_uids)
    out: dict[str, str] = {}
    for uid, handle in conn.execute(f"SELECT uid, handle FROM sources WHERE uid IN ({marks}) ORDER BY edition != '', created_at", citation_uids):
        out.setdefault(uid, handle)
    return out


def all_cited(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """(handle, ref) of every source, by handle."""
    return [(r[0], sources.ref_of(r[1], r[2])) for r in conn.execute("SELECT handle, uid, edition FROM sources ORDER BY handle COLLATE NOCASE")]


def note_refs(conn: sqlite3.Connection, notebook_uid: str) -> list[str]:
    """The sources one note cites, in the note's own order, as refs."""
    return [sources.ref_of(r[0], r[1]) for r in conn.execute(
        "SELECT citation_uid, edition_uid FROM notebook_citations WHERE notebook_uid = ? ORDER BY position", (notebook_uid,))]


def forget(conn: sqlite3.Connection, citation_uid: str) -> None:
    """A Plack entry is deleted: the sources made from it stay in Sources, unlinked."""
    sources.unlink_plack(conn, citation_uid)
