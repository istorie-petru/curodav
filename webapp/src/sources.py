"""Notebook Sources: the works notes cite, with every detail a citation needs (István 2026-12-22, 5.9.0).

Sources live in one file, `sources.bib` in the Notes folder, which LaTeX, Zotero or a text editor can read and edit; the `sources`
table is its index, written back to the file on every change and read again from it when it changed outside Curodav. A source
may point at the Plack entry of a book that is owned (`plack_uid`), so it opens in the reader; citing never adds anything to
Plack, and deleting a Plack entry only unlinks the source.

A source is named by `uid` plus `edition`, the same pair the Library used (`uid@edition`), so notes written before 5.9.0 keep
pointing at the same sources. Its handle is its BibLaTeX key. A source's record has the shape a Library citation had (title,
authors, year, container_title...), so the citation formats, endnotes and Texign read it unchanged.
canon: 6.4 Sources
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import sources_bib
from .log import get_logger

logger = get_logger(__name__)
FILE = "Collections/Notes/sources.bib"
TEXT_FIELDS = ("title", "subtitle", "editors", "year", "container_title", "edition", "series", "volume", "issue", "pages", "publisher",
               "place", "isbn", "issn", "doi", "url", "accessed", "institution", "degree", "note", "language")
VALID_HANDLE = re.compile(r"^[A-Za-z][A-Za-z0-9_:.-]{0,63}$")
_DIGEST_KEY = "sources_bib_digest"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sources (
    uid TEXT NOT NULL,
    edition TEXT NOT NULL DEFAULT '',
    handle TEXT NOT NULL COLLATE NOCASE,
    type TEXT NOT NULL DEFAULT 'book',
    title TEXT NOT NULL DEFAULT '',
    data_json TEXT NOT NULL DEFAULT '{}',
    plack_uid TEXT NOT NULL DEFAULT '',
    plack_edition TEXT NOT NULL DEFAULT '',
    created_at TEXT,
    updated_at TEXT,
    PRIMARY KEY (uid, edition)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sources_handle ON sources(handle COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_sources_plack ON sources(plack_uid);
"""


class SourceError(ValueError):
    """A change that cannot be made, with a message for the person."""


def schema(conn: sqlite3.Connection) -> None:
    """The table and its indexes, one statement at a time so a migration's transaction stays open."""
    for statement in SCHEMA_SQL.split(";"):
        if statement.strip():
            conn.execute(statement)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def split_ref(ref: str) -> tuple[str, str]:
    uid, _, edition = (ref or "").partition("@")
    return uid, edition


def ref_of(uid: str, edition: str = "") -> str:
    return uid + (f"@{edition}" if edition else "")


# ---- reading

def _record(row: sqlite3.Row | tuple) -> dict[str, Any]:
    uid, edition, handle, kind, title, data_json, plack_uid, plack_edition, created_at, updated_at = tuple(row)
    data = json.loads(data_json or "{}")
    rec: dict[str, Any] = {name: data.get(name, "") or "" for name in TEXT_FIELDS}
    rec.update(uid=uid, edition_uid=edition, ref=ref_of(uid, edition), handle=handle, type=kind or "other", title=title or "",
               authors=data.get("authors") or [], keywords=data.get("keywords") or [], extra=data.get("extra") or {},
               plack_uid=plack_uid or "", plack_edition=plack_edition or "", created_at=created_at, updated_at=updated_at,
               edition_display=data.get("edition_label") or "")
    return rec


_COLUMNS = "uid, edition, handle, type, title, data_json, plack_uid, plack_edition, created_at, updated_at"


def get(conn: sqlite3.Connection, ref: str) -> dict[str, Any] | None:
    """The source a ref names (`uid` or `uid@edition`); a ref naming an edition with no source of its own falls back to the work's."""
    uid, edition = split_ref(ref)
    row = conn.execute(f"SELECT {_COLUMNS} FROM sources WHERE uid = ? AND edition = ?", (uid, edition)).fetchone()
    if row is None and edition:
        row = conn.execute(f"SELECT {_COLUMNS} FROM sources WHERE uid = ? AND edition = ''", (uid,)).fetchone()
    return _record(row) if row else None


def lookup(conn: sqlite3.Connection, ref: str) -> dict[str, Any] | None:
    """The record to cite a ref by: its source, or, for a Plack entry nobody cited yet, Plack's details (nothing is made)."""
    rec = get(conn, ref)
    if rec is not None and (rec["ref"] == ref or not split_ref(ref)[1]):
        return rec
    return _plack(conn, ref) or rec


def by_handle(conn: sqlite3.Connection, handle: str) -> dict[str, Any] | None:
    row = conn.execute(f"SELECT {_COLUMNS} FROM sources WHERE handle = ? COLLATE NOCASE", ((handle or "").lstrip("@"),)).fetchone()
    return _record(row) if row else None


def listing(conn: sqlite3.Connection, q: str = "", limit: int = 0) -> list[dict[str, Any]]:
    """Every source by title, or those whose handle, title, authors or other details hold every word of `q`."""
    sql, args = f"SELECT {_COLUMNS} FROM sources", []
    words = [w for w in re.findall(r"\w+", q or "")]
    if words:
        sql += " WHERE " + " AND ".join("(handle LIKE ? OR title LIKE ? OR data_json LIKE ?)" for _ in words)
        for w in words:
            args += [f"%{w}%"] * 3
    sql += " ORDER BY title COLLATE NOCASE, handle COLLATE NOCASE"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return [_record(r) for r in conn.execute(sql, args)]


def handles(conn: sqlite3.Connection) -> dict[str, str]:
    """ref -> handle of every source."""
    return {ref_of(r[0], r[1]): r[2] for r in conn.execute("SELECT uid, edition, handle FROM sources")}


def label(rec: dict[str, Any]) -> str:
    """One line naming a source: authors (year) Title."""
    from .db.notebook import format_citation_display

    return format_citation_display(rec) + (f" [{rec['edition_display']}]" if rec.get("edition_display") else "")


def usage(conn: sqlite3.Connection, ref: str) -> dict[str, int]:
    uid, edition = split_ref(ref)
    notes = conn.execute("SELECT COUNT(*) FROM notebook_citations WHERE citation_uid = ? AND edition_uid = ?", (uid, edition)).fetchone()[0]
    terms = conn.execute("SELECT COUNT(*) FROM glossary_term_references WHERE ref_type = 'citation' AND ref_uid = ?", (uid,)).fetchone()[0]
    return {"notes": notes, "terms": terms}


# ---- handles

def _ascii_word(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", plain.lower())


def propose_handle(conn: sqlite3.Connection, rec: dict[str, Any]) -> str:
    """First author's family name without diacritics plus the year; with no author, the title's first word. The next free letter
    is added when the name is taken: `giurescu1966`, `giurescu1966b`."""
    authors = rec.get("authors") or []
    family = next((_ascii_word(a.get("family") or a.get("given") or "") for a in authors if a.get("family") or a.get("given")), "")
    word = family or next((w for w in (_ascii_word(x) for x in (rec.get("title") or "").split()) if w), "") or "source"
    if word[0].isdigit():
        word = "s" + word
    year = re.sub(r"[^0-9]", "", str(rec.get("year") or ""))[:4]
    base = word[:40] + year
    candidate, n = base, 1
    while conn.execute("SELECT 1 FROM sources WHERE handle = ? COLLATE NOCASE", (candidate,)).fetchone():
        n += 1
        candidate = base + (chr(ord("a") + n - 1) if n <= 26 else str(n))
    return candidate


def _check_handle(conn: sqlite3.Connection, handle: str, ref: str) -> str:
    handle = (handle or "").strip().lstrip("@")
    if not VALID_HANDLE.match(handle):
        raise SourceError("A handle starts with a letter and holds only letters, digits, - _ : and . (at most 64)")
    owner = conn.execute("SELECT uid, edition FROM sources WHERE handle = ? COLLATE NOCASE", (handle,)).fetchone()
    if owner is not None and ref_of(owner[0], owner[1]) != ref:
        raise SourceError(f"The handle {handle} is already used by another source")
    return handle


# ---- writing

def _data(rec: dict[str, Any]) -> str:
    data = {name: (rec.get(name) or "").strip() for name in TEXT_FIELDS if name != "title" and (rec.get(name) or "").strip()}
    authors = [{"family": (a.get("family") or "").strip(), "given": (a.get("given") or "").strip()} for a in rec.get("authors") or []]
    data["authors"] = [a for a in authors if a["family"] or a["given"]]
    data["keywords"] = [k.strip() for k in rec.get("keywords") or [] if k.strip()]
    for key in ("extra", "edition_label"):
        if rec.get(key):
            data[key] = rec[key]
    return json.dumps(data, ensure_ascii=False)


def _store(conn: sqlite3.Connection, rec: dict[str, Any]) -> None:
    now = _now()
    conn.execute(
        "INSERT INTO sources (uid, edition, handle, type, title, data_json, plack_uid, plack_edition, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(uid, edition) DO UPDATE SET handle = excluded.handle, type = excluded.type, "
        "title = excluded.title, data_json = excluded.data_json, plack_uid = excluded.plack_uid, plack_edition = excluded.plack_edition, "
        "updated_at = excluded.updated_at",
        (rec["uid"], rec.get("edition_uid") or "", rec["handle"], rec.get("type") or "book", (rec.get("title") or "").strip(), _data(rec),
         rec.get("plack_uid") or "", rec.get("plack_edition") or "", rec.get("created_at") or now, now))


def create(conn: sqlite3.Connection, fields: dict[str, Any], uid: str = "", edition: str = "", write: bool = True) -> str:
    """A new source from these details (a handle is proposed unless one is given); returns its ref."""
    rec = {name: fields.get(name, "") for name in TEXT_FIELDS}
    rec.update(uid=uid or str(uuid.uuid4()), edition_uid=edition, type=fields.get("type") or "book", authors=fields.get("authors") or [],
               keywords=fields.get("keywords") or [], plack_uid=fields.get("plack_uid") or "", plack_edition=fields.get("plack_edition") or "",
               extra=fields.get("extra") or {}, edition_label=fields.get("edition_label") or "")
    ref = ref_of(rec["uid"], edition)
    rec["handle"] = _check_handle(conn, fields["handle"], ref) if fields.get("handle") else propose_handle(conn, rec)
    if not (rec.get("title") or "").strip():
        rec["title"] = "Untitled"
    _store(conn, rec)
    conn.commit()
    if write:
        write_file(conn)
    return ref


def update(conn: sqlite3.Connection, ref: str, fields: dict[str, Any], write: bool = True) -> dict[str, Any]:
    """Changes the details given (a missing one keeps its value); a new handle is checked first. Returns the record."""
    rec = get(conn, ref)
    if rec is None or rec["ref"] != ref and split_ref(ref)[1]:
        raise SourceError("That source is not in Sources")
    if "handle" in fields and (fields["handle"] or "").strip().lstrip("@") != rec["handle"]:
        rec["handle"] = _check_handle(conn, fields["handle"], rec["ref"])
    for name in (*TEXT_FIELDS, "type", "authors", "keywords", "plack_uid", "plack_edition", "extra"):
        if name in fields and fields[name] is not None:
            rec[name] = fields[name]
    if not (rec.get("title") or "").strip():
        raise SourceError("A source needs a title")
    _store(conn, rec)
    conn.commit()
    if write:
        write_file(conn)
    return get(conn, rec["ref"]) or rec


def delete(conn: sqlite3.Connection, ref: str, write: bool = True) -> None:
    """Removes a source; the notes that cited it keep their text, their bibliography loses it."""
    uid, edition = split_ref(ref)
    conn.execute("DELETE FROM sources WHERE uid = ? AND edition = ?", (uid, edition))
    conn.execute("DELETE FROM notebook_citations WHERE citation_uid = ? AND edition_uid = ?", (uid, edition))
    if not edition:
        conn.execute("DELETE FROM glossary_term_references WHERE ref_type = 'citation' AND ref_uid = ?", (uid,))
        conn.execute("DELETE FROM glossary_section_refs WHERE citation_uid = ?", (uid,))
    conn.commit()
    if write:
        write_file(conn)


def unlink_plack(conn: sqlite3.Connection, plack_uid: str) -> None:
    """A Plack entry is gone: its sources stay, without the link."""
    if conn.execute("UPDATE sources SET plack_uid = '', plack_edition = '' WHERE plack_uid = ?", (plack_uid,)).rowcount:
        conn.commit()
        write_file(conn)


# ---- Plack, the owned books

def _plack(conn: sqlite3.Connection, ref: str) -> dict[str, Any] | None:
    """A Plack entry as the Library would have cited it, or None."""
    from . import db

    uid, edition = split_ref(ref)
    try:
        return db.with_edition(conn, db.get_citation(conn, uid), edition)
    except sqlite3.OperationalError:  # Plack's tables are gone (after 6.0's split): nothing to read here
        return None


def plack_entry(conn: sqlite3.Connection, rec: dict[str, Any]) -> dict[str, Any] | None:
    """The owned book a source points at, while it is still in Plack."""
    return _plack(conn, ref_of(rec["plack_uid"], rec.get("plack_edition") or "")) if rec.get("plack_uid") else None


def from_plack(conn: sqlite3.Connection, ref: str) -> str | None:
    """Cites a Plack entry: the source that already points at it, or a new source holding its details and linking back. None when
    Plack has no such entry. The source keeps Plack's ids so notes citing the entry by uid find it."""
    existing = get(conn, ref)
    if existing is not None and existing["ref"] == ref:
        return ref
    uid, edition = split_ref(ref)
    row = conn.execute("SELECT uid, edition FROM sources WHERE plack_uid = ? AND plack_edition = ?", (uid, edition)).fetchone()
    if row:
        return ref_of(row[0], row[1])
    c = _plack(conn, ref)
    if c is None:
        return existing["ref"] if existing else None
    fields = {name: c.get(name) or "" for name in TEXT_FIELDS}
    fields.update(type=c.get("type") or "book", authors=c.get("authors") or [], keywords=c.get("keywords") or [],
                  plack_uid=uid, plack_edition=c.get("edition_uid") or "", edition_label=c.get("edition_display") or "")
    return create(conn, fields, uid=uid, edition=c.get("edition_uid") or "")


def ensure(conn: sqlite3.Connection, ref: str) -> str:
    """The handle of a cited source; citing a Plack entry for the first time makes its source. Empty when nothing is known."""
    rec = get(conn, ref)
    if rec is None or rec["ref"] != ref:
        made = from_plack(conn, ref)
        rec = get(conn, made) if made else rec
    return rec["handle"] if rec else ""


# ---- the file

def path(conn: sqlite3.Connection) -> Path | None:
    from . import files_tree

    root = files_tree.root_for(conn)
    return root / FILE if root else None


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def render(conn: sqlite3.Connection) -> str:
    return sources_bib.render(sorted(((r["handle"], r) for r in listing(conn)), key=lambda kr: kr[0].lower()))  # by key: a calm diff


def write_file(conn: sqlite3.Connection) -> None:
    """Writes every source to sources.bib (atomically) and remembers what was written, so an outside edit can be told apart."""
    from .db.core import set_app_meta

    target = path(conn)
    if target is None:
        return
    try:
        text = render(conn)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(".sources.bib.tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(target)
        set_app_meta(conn, _DIGEST_KEY, _digest(text))
    except OSError:
        logger.exception("sources.bib could not be written")


def sync_file(conn: sqlite3.Connection) -> dict[str, int]:
    """Reads sources.bib again when it changed outside Curodav: new entries become sources, changed ones are updated (found by
    curodavid, else by key), and an entry taken out is deleted unless a note still cites it. A file that cannot be read is left
    alone and logged; with no file yet, it is written. Never raises."""
    from .db.core import get_app_meta

    counts = {"new": 0, "changed": 0, "removed": 0}
    target = path(conn)
    if target is None:
        return counts
    try:
        schema(conn)
        if not target.exists():
            if conn.execute("SELECT 1 FROM sources LIMIT 1").fetchone():
                write_file(conn)
            return counts
        text = target.read_text(encoding="utf-8")
        if _digest(text) == get_app_meta(conn, _DIGEST_KEY):
            return counts
        items = [sources_bib.to_source(i) for i in sources_bib.parse(text)]
    except (OSError, UnicodeDecodeError, sources_bib.BibError) as exc:
        logger.warning("sources.bib could not be read, so it was left as it is: %s", exc)
        return counts
    seen: set[str] = set()
    for item in items:
        rec = (get(conn, ref_of(item["uid"], item["edition_uid"])) if item.get("uid") else None) or by_handle(conn, item["handle"])
        fields = {k: v for k, v in item.items() if k not in ("uid", "edition_uid")}
        try:
            if rec is None:
                made = create(conn, fields, uid=item.get("uid") or "", edition=item.get("edition_uid") or "", write=False)
                seen.add(made)
                counts["new"] += 1
            else:
                before = (rec["handle"], rec["title"], json.dumps({k: rec.get(k) for k in fields}, sort_keys=True, default=str))
                after = update(conn, rec["ref"], fields, write=False)
                seen.add(rec["ref"])
                if before != (after["handle"], after["title"], json.dumps({k: after.get(k) for k in fields}, sort_keys=True, default=str)):
                    counts["changed"] += 1
        except SourceError as exc:
            logger.warning("sources.bib: the entry %s was skipped: %s", item.get("handle"), exc)
            if rec is not None:
                seen.add(rec["ref"])
    gone = [r for r in listing(conn) if r["ref"] not in seen]
    if len(gone) > 5 and len(gone) > len(seen):  # more than half the file missing: a half-synced copy, not a person's edit
        logger.warning("sources.bib lacks %d of its sources, so none were deleted", len(gone))
        gone = []
    for r in gone:
        if not any(usage(conn, r["ref"]).values()):
            delete(conn, r["ref"], write=False)
            counts["removed"] += 1
    write_file(conn)
    if any(counts.values()):
        logger.info("sources.bib read again: %s", counts)
    return counts
