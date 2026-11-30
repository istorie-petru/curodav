"""Citation handles: the short name a note cites a library source by (`giurescu1966`), unique in the library and used as the
BibLaTeX key. A handle is made the first time a source is cited and belongs to the edition that was cited, so one work can have
`giurescu1966` and `giurescu1975`. Plan: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/5-build-plan.md, step 1.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from typing import Any

from . import db

VALID = re.compile(r"^[A-Za-z][A-Za-z0-9_:.-]{0,63}$")


class HandleError(ValueError):
    """A handle that cannot be used, with a message for the user."""


def split_ref(ref: str) -> tuple[str, str]:
    """A cited source is the work's uid, or `uid@edition` when an edition is cited."""
    uid, _, edition = (ref or "").partition("@")
    return uid, edition


def _ascii_word(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", plain.lower())


def propose(conn: sqlite3.Connection, citation_uid: str, edition_uid: str = "") -> str:
    """First author's family name without diacritics, plus the year; with no author, the title's first word. The next free
    letter is added when the name is taken: `giurescu1966`, `giurescu1966b`."""
    c = db.with_edition(conn, db.get_citation(conn, citation_uid), edition_uid) or {}
    authors = c.get("authors") or []
    family = next((_ascii_word(a.get("family") or a.get("given") or "") for a in authors if a.get("family") or a.get("given")), "")
    word = family or next((w for w in (_ascii_word(x) for x in (c.get("title") or "").split()) if w), "") or "source"
    if word[0].isdigit():
        word = "s" + word
    year = re.sub(r"[^0-9]", "", str(c.get("year") or ""))[:4]
    base = word[:40] + year
    candidate, n = base, 1
    while resolve(conn, candidate) is not None:
        n += 1
        candidate = base + (chr(ord("a") + n - 1) if n <= 26 else str(n))
    return candidate


def handle_for(conn: sqlite3.Connection, ref: str) -> str:
    uid, edition = split_ref(ref)
    row = conn.execute("SELECT handle FROM citation_handles WHERE citation_uid = ? AND edition_uid = ?", (uid, edition)).fetchone()
    return row[0] if row else ""


def ensure(conn: sqlite3.Connection, ref: str) -> str:
    """The handle of a cited source, made now when it is cited for the first time."""
    uid, edition = split_ref(ref)
    existing = handle_for(conn, ref)
    if existing or db.get_citation(conn, uid) is None:
        return existing
    handle = propose(conn, uid, edition)
    conn.execute("INSERT INTO citation_handles (handle, citation_uid, edition_uid, created_at) VALUES (?, ?, ?, ?)",
                 (handle, uid, edition, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    return handle


def resolve(conn: sqlite3.Connection, handle: str) -> tuple[str, str] | None:
    """(citation uid, edition uid) for a handle, whatever its letter case."""
    row = conn.execute("SELECT citation_uid, edition_uid FROM citation_handles WHERE handle = ? COLLATE NOCASE", (handle or "",)).fetchone()
    return (row[0], row[1]) if row else None


def resolve_ref(conn: sqlite3.Connection, text: str) -> str | None:
    """A cited source written by handle or by uid, as a ref (`uid` or `uid@edition`); None when neither is known."""
    found = resolve(conn, text)
    if found:
        return found[0] + (f"@{found[1]}" if found[1] else "")
    uid, edition = split_ref(text)
    return text if db.get_citation(conn, uid) is not None else None


def set_handle(conn: sqlite3.Connection, ref: str, handle: str) -> str:
    """Changes the handle of a cited source. Notes point at the source's uid until they are stored as Markdown, so nothing
    else needs rewriting yet."""
    handle = (handle or "").strip()
    if not VALID.match(handle):
        raise HandleError("A handle starts with a letter and holds only letters, digits, - _ : and . (at most 64)")
    owner = resolve(conn, handle)
    uid, edition = split_ref(ref)
    if owner is not None and owner != (uid, edition):
        raise HandleError(f"The handle {handle} is already used by another source")
    if not handle_for(conn, ref):
        conn.execute("INSERT INTO citation_handles (handle, citation_uid, edition_uid, created_at) VALUES (?, ?, ?, ?)",
                     (handle, uid, edition, datetime.now(timezone.utc).isoformat()))
    else:
        conn.execute("UPDATE citation_handles SET handle = ? WHERE citation_uid = ? AND edition_uid = ?", (handle, uid, edition))
    conn.commit()
    return handle


def handles_of(conn: sqlite3.Connection, citation_uid: str) -> list[dict[str, Any]]:
    """Every handle of one work, the work's own first, then its editions'."""
    rows = conn.execute("SELECT handle, edition_uid FROM citation_handles WHERE citation_uid = ? ORDER BY edition_uid != '', created_at",
                        (citation_uid,)).fetchall()
    return [{"handle": r[0], "edition_uid": r[1], "ref": citation_uid + (f"@{r[1]}" if r[1] else "")} for r in rows]


def handle_map(conn: sqlite3.Connection, citation_uids: list[str]) -> dict[str, str]:
    """The work-level (or first) handle of each of these works, for lists."""
    if not citation_uids:
        return {}
    marks = ",".join("?" for _ in citation_uids)
    out: dict[str, str] = {}
    for uid, handle in conn.execute(f"SELECT citation_uid, handle FROM citation_handles WHERE citation_uid IN ({marks}) "
                                    "ORDER BY edition_uid != '', created_at", citation_uids):
        out.setdefault(uid, handle)
    return out


def all_cited(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """(handle, ref) of every source that has been cited, by handle."""
    return [(r[0], r[1] + (f"@{r[2]}" if r[2] else "")) for r in
            conn.execute("SELECT handle, citation_uid, edition_uid FROM citation_handles ORDER BY handle COLLATE NOCASE")]


def note_refs(conn: sqlite3.Connection, notebook_uid: str) -> list[str]:
    """The sources one note cites, in the note's own order, as refs."""
    return [r[0] + (f"@{r[1]}" if r[1] else "") for r in conn.execute(
        "SELECT citation_uid, edition_uid FROM notebook_citations WHERE notebook_uid = ? ORDER BY position", (notebook_uid,))]


def forget(conn: sqlite3.Connection, citation_uid: str) -> None:
    conn.execute("DELETE FROM citation_handles WHERE citation_uid = ?", (citation_uid,))
