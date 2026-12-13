"""The citation library at scale: FTS5 search, keyset-paged listing, duplicate checks, usage counts and stored PDFs.

Feature document: curodav-notes/documentation/features/bibliography.md
"""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

from .. import config, uploads
from .notebook import _attach_citation_authors

PAGE_SIZE = 100
# The files an entry keeps in Curodav's own store (no Calibre, or not a book): extension -> (name, media type).
FILE_FORMATS = {
    "pdf": ("PDF", "application/pdf"), "epub": ("EPUB", "application/epub+zip"), "mobi": ("MOBI", "application/x-mobipocket-ebook"),
    "azw3": ("AZW3", "application/vnd.amazon.ebook"), "azw": ("AZW", "application/vnd.amazon.ebook"), "fb2": ("FB2", "application/x-fictionbook+xml"),
    "djvu": ("DJVU", "image/vnd.djvu"), "cbz": ("CBZ", "application/vnd.comicbook+zip"), "cbr": ("CBR", "application/vnd.comicbook-rar"),
    "cb7": ("CB7", "application/x-cb7"), "docx": ("DOCX", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "doc": ("DOC", "application/msword"), "odt": ("ODT", "application/vnd.oasis.opendocument.text"), "rtf": ("RTF", "application/rtf"),
    "txt": ("TXT", "text/plain"), "md": ("MD", "text/markdown"), "html": ("HTML", "text/html"), "htm": ("HTML", "text/html"),
    "png": ("PNG", "image/png"), "jpg": ("JPEG", "image/jpeg"), "jpeg": ("JPEG", "image/jpeg"), "webp": ("WEBP", "image/webp"),
    "gif": ("GIF", "image/gif"), "tif": ("TIFF", "image/tiff"), "tiff": ("TIFF", "image/tiff"),
}
UPLOAD_ACCEPT = ",".join(f".{ext}" for ext in FILE_FORMATS)

_YEAR = "CASE WHEN trim(year) != '' AND trim(year) NOT GLOB '*[^0-9-]*' THEN CAST(year AS INTEGER) END"
_FIRST_FAMILY = "json_extract(authors_json, '$[0].family')"
_AUTHOR_KEY = ("CASE WHEN trim(coalesce(json_extract(value, '$.family'), '')) != '' AND trim(coalesce(json_extract(value, '$.given'), '')) != '' "
               "THEN trim(json_extract(value, '$.family')) || ', ' || trim(json_extract(value, '$.given')) "
               "ELSE trim(coalesce(json_extract(value, '$.family'), '') || coalesce(json_extract(value, '$.given'), '')) END")
SORT_EXPRESSIONS = {
    "status": "CASE WHEN status = 'current' THEN 0 ELSE 1 END",
    "title": "title COLLATE NOCASE",
    "type": "type",
    "year": f"coalesce(-({_YEAR}), 99999999)",
    "rating": "coalesce(-score, 1)",
    "author": f"CASE WHEN {_FIRST_FAMILY} IS NULL THEN char(1114111) ELSE lower({_FIRST_FAMILY}) END",
}


def fts_query(text: str) -> str:
    """Every word becomes a quoted prefix term, so user punctuation can never be FTS syntax."""
    words = re.findall(r"\w+", text or "")
    return " ".join(f'"{w}"*' for w in words)


def encode_cursor(values: list[Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(values).encode()).decode()


def decode_cursor(cursor: str) -> list[Any] | None:
    try:
        values = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except (ValueError, TypeError):
        return None
    return values if isinstance(values, list) else None


# An entry with no file behind it (no stored file, no book format on the disk) is a cited work (István 2026-12-12): its Kind reads
# "Cited work" while its type stays what it is cited as, so citations keep their book, article or film shape. It follows the files:
# adding one makes it its type again, so nothing is stored that could go stale.
CITED_WORK = "cited-work"
CITED_WORK_LABEL = "Cited work"
HAS_FILE = ("EXISTS (SELECT 1 FROM citation_editions e WHERE e.citation_uid = citations.uid"
            " AND (e.file_name != '' OR e.calibre_formats != ''))")


def without_file(conn: sqlite3.Connection, uids: list[str]) -> set[str]:
    """Of these entries, the ones that are cited works (no file behind them)."""
    if not uids:
        return set()
    marks = ",".join("?" for _ in uids)
    return {r[0] for r in conn.execute(f"SELECT uid FROM citations WHERE uid IN ({marks}) AND NOT {HAS_FILE}", list(uids))}


def page_citations(conn: sqlite3.Connection, *, q: str = "", types: list[str] | None = None, authors: list[str] | None = None,
                   year_lo: int | None = None, year_hi: int | None = None, sources: list[str] | None = None, statuses: list[str] | None = None,
                   spaces: list[str] | None = None,
                   sort: str = "title", sort2: str = "title",
                   after: str = "", limit: int = PAGE_SIZE, offset: int = 0, by_kind: bool = False) -> dict[str, Any]:
    """One page of rows ordered by (sort, sort2, title, uid), the cursor of the next page or "", and the match count. Pages follow
    each other by keyset (`after`); `offset` is for a page picked by number (the Library's pager), used only without `after`.
    `types` may name CITED_WORK (entries with no file). With `by_kind` (the Library, which shows that Kind) a plain type matches
    only entries that have a file; without it (the API) a type matches whatever is cited as it."""
    where, args = ["1 = 1"], []
    match = fts_query(q)
    if match:
        where.append("rowid IN (SELECT rowid FROM citations_fts WHERE citations_fts MATCH ?)")
        args.append(match)
    if types:
        plain = [t for t in types if t != CITED_WORK]
        parts = []
        if plain:
            parts.append(f"(type IN ({','.join('?' for _ in plain)})" + (f" AND {HAS_FILE})" if by_kind else ")"))
            args += plain
        if CITED_WORK in types:
            parts.append(f"NOT {HAS_FILE}")
        where.append("(" + " OR ".join(parts) + ")")
    if authors:
        where.append(f"EXISTS (SELECT 1 FROM json_each(authors_json) WHERE ({_AUTHOR_KEY}) IN ({','.join('?' for _ in authors)}))")
        args += authors
    if spaces:
        where.append(f"lower(citations.space) IN ({','.join('?' for _ in spaces)})")
        args += [x.lower() for x in spaces]
    if statuses:
        where.append(f"status IN ({','.join('?' for _ in statuses)})")
        args += ["" if s == "none" else s for s in statuses]
    if year_lo is not None:
        where.append(f"({_YEAR}) >= ?")
        args.append(year_lo)
    if year_hi is not None:
        where.append(f"({_YEAR}) <= ?")
        args.append(year_hi)
    if sources:
        has_file = HAS_FILE
        clauses = {"file": has_file, "url": "url != ''", "none": f"url = '' AND NOT {has_file}"}
        where.append("(" + " OR ".join(f"({clauses[k]})" for k in sources if k in clauses) + ")") if any(k in clauses for k in sources) else None
    total = conn.execute(f"SELECT count(*) FROM citations WHERE {' AND '.join(where)}", args).fetchone()[0]

    keys = [SORT_EXPRESSIONS.get(sort, SORT_EXPRESSIONS["title"]), SORT_EXPRESSIONS.get(sort2, SORT_EXPRESSIONS["title"]), SORT_EXPRESSIONS["title"], "uid"]
    cursor = decode_cursor(after) if after else None
    if cursor and len(cursor) == len(keys):
        where.append(f"({', '.join(keys)}) > ({', '.join('?' for _ in keys)})")
        args += cursor
    select_keys = ", ".join(f"{k} AS _k{i}" for i, k in enumerate(keys))
    rows = conn.execute(f"SELECT *, {select_keys} FROM citations WHERE {' AND '.join(where)} ORDER BY {', '.join(keys)} LIMIT ? OFFSET ?",
                        [*args, limit + 1, 0 if cursor else max(0, int(offset))]).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = encode_cursor([rows[-1][f"_k{i}"] for i in range(len(keys))]) if more and rows else ""
    items = []
    for row in rows:
        d = dict(row)
        for i in range(len(keys)):
            d.pop(f"_k{i}")
        items.append(_attach_citation_authors(d))
    return {"items": items, "next": next_cursor, "total": total}


def search_citations(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict[str, Any]]:
    return page_citations(conn, q=q, limit=limit)["items"]


def _normal_isbn(value: str) -> str:
    return re.sub(r"[\s-]", "", value or "").lower()


def find_duplicate(conn: sqlite3.Connection, row: dict[str, Any], exclude_uid: str = "") -> dict[str, Any] | None:
    """An existing book with the same DOI or ISBN (on the book or any edition), or the same title, year and first author."""
    doi = (row.get("doi") or "").strip().lower()
    if doi:
        hit = conn.execute("SELECT uid, title FROM citations c WHERE uid != ? AND (lower(doi) = ? OR EXISTS "
                           "(SELECT 1 FROM citation_editions e WHERE e.citation_uid = c.uid AND lower(e.doi) = ?)) LIMIT 1", (exclude_uid, doi, doi)).fetchone()
        if hit:
            return dict(hit)
    isbn = _normal_isbn(row.get("isbn", ""))
    if isbn:
        clean = "replace(replace(lower({}), '-', ''), ' ', '')"
        hit = conn.execute(f"SELECT uid, title FROM citations c WHERE uid != ? AND (({clean.format('isbn')}) = ? OR EXISTS "
                           f"(SELECT 1 FROM citation_editions e WHERE e.citation_uid = c.uid AND e.isbn != '' AND ({clean.format('e.isbn')}) = ?)) LIMIT 1",
                           (exclude_uid, isbn, isbn)).fetchone()
        if hit:
            return dict(hit)
    title = (row.get("title") or "").strip().lower()
    if not title:
        return None
    authors = row.get("authors") or []
    family = ((authors[0].get("family") if authors else "") or "").strip().lower()
    hit = conn.execute(f"SELECT uid, title FROM citations WHERE lower(title) = ? AND trim(year) = ? AND coalesce(lower({_FIRST_FAMILY}), '') = ? AND uid != ? LIMIT 1",
                       (title, (row.get("year") or "").strip(), family, exclude_uid)).fetchone()
    return dict(hit) if hit else None


def citation_usage(conn: sqlite3.Connection, uid: str) -> dict[str, int]:
    """How many notes, university readings and glossary terms use this entry."""
    one = lambda sql: conn.execute(sql, (uid,)).fetchone()[0]
    return {
        "notes": one("SELECT count(*) FROM notebook_citations WHERE citation_uid = ?"),
        "readings": one("SELECT count(*) FROM university_readings WHERE citation_id = ?"),
        "terms": one("SELECT count(*) FROM glossary_term_references WHERE ref_type = 'citation' AND ref_uid = ?"),
    }


def files_dir(conn: sqlite3.Connection) -> Path:
    row = conn.execute("PRAGMA database_list").fetchone()
    base = Path(row[2]).parent if row and row[2] else config.default_db_path().parent
    return base / "library_files"


EDITION_FIELDS = ("edition", "year", "publisher", "place", "isbn", "doi", "url")


def list_editions(conn: sqlite3.Connection, citation_uid: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM citation_editions WHERE citation_uid = ? ORDER BY year, created_at, uid", (citation_uid,)).fetchall()
    return [_edition_state(conn, dict(r)) for r in rows]


def get_edition(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM citation_editions WHERE uid = ?", (uid,)).fetchone()
    return _edition_state(conn, dict(row)) if row else None


def _edition_state(conn: sqlite3.Connection, e: dict[str, Any]) -> dict[str, Any]:
    """Adds `file_state` (none, ok, or missing: recorded but gone from the disk), `source` (none, link or local) and `display`."""
    e["file_state"] = ("ok" if (files_dir(conn) / e["file_name"]).is_file() else "missing") if e["file_name"] else "none"
    if e.get("calibre_formats"):
        e["file_state"], e["file_label"] = "ok", e["calibre_formats"].replace(",", ", ")
    e["source"] = "local" if (e["file_name"] or e.get("calibre_formats")) else ("link" if e["url"] else "none")
    e["display"] = " · ".join(x for x in (f"{e['edition']} ed." if e["edition"] else "", e["publisher"], e["year"]) if x) or "Edition"
    return e


def save_edition(conn: sqlite3.Connection, citation_uid: str, fields: dict[str, str], uid: str = "") -> str:
    values = {k: (fields.get(k) or "").strip() for k in EDITION_FIELDS}
    if uid:
        conn.execute(f"UPDATE citation_editions SET {', '.join(f'{k} = ?' for k in values)} WHERE uid = ?", [*values.values(), uid])
    else:
        uid = str(uuid.uuid4())
        conn.execute(f"INSERT INTO citation_editions (uid, citation_uid, created_at, {', '.join(values)}) VALUES (?, ?, ?, {', '.join('?' for _ in values)})",
                     [uid, citation_uid, datetime.now(timezone.utc).isoformat(), *values.values()])
    conn.commit()
    return uid


def set_edition_language(conn: sqlite3.Connection, uid: str, language: str) -> None:
    """The language of an edition's file ("" for the book's own); reading aloud follows it."""
    from .. import book_speech

    conn.execute("UPDATE citation_editions SET language = ? WHERE uid = ?", (book_speech.language_code(language), uid))
    conn.commit()


def delete_edition(conn: sqlite3.Connection, uid: str) -> None:
    clear_edition_file(conn, uid)
    conn.execute("DELETE FROM citation_editions WHERE uid = ?", (uid,))
    conn.commit()


def delete_citation_editions(conn: sqlite3.Connection, citation_uid: str) -> None:
    for row in conn.execute("SELECT uid FROM citation_editions WHERE citation_uid = ?", (citation_uid,)).fetchall():
        delete_edition(conn, row[0])


def file_extension(name: str) -> str:
    return Path(name or "").suffix.lstrip(".").lower()


def set_edition_file(conn: sqlite3.Connection, uid: str, data: bytes | BinaryIO, label: str) -> str | None:
    """Stores a file for the edition in Curodav's own store (any of FILE_FORMATS); returns an error message, or None when saved."""
    ext = file_extension(label) or ("pdf" if uploads.head(data).startswith(b"%PDF") else "")
    if ext not in FILE_FORMATS:
        return "That kind of file can't be attached. Use PDF, EPUB, DjVu, an e-book, a comic, Word, OpenDocument, RTF, text, HTML or an image"
    if uploads.size_of(data) > uploads.max_bytes():
        return uploads.too_large()
    if ext == "pdf" and not uploads.head(data).startswith(b"%PDF"):
        return "That file is not a PDF"
    folder = files_dir(conn)
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uid}-{uuid.uuid4().hex[:8]}.{ext}"
    uploads.save(data, folder / name)
    clear_edition_file(conn, uid)
    conn.execute("UPDATE citation_editions SET file_name = ?, file_label = ? WHERE uid = ?", (name, (label or f"document.{ext}")[:200], uid))
    conn.commit()
    return None


def clear_edition_file(conn: sqlite3.Connection, uid: str) -> None:
    row = conn.execute("SELECT file_name FROM citation_editions WHERE uid = ?", (uid,)).fetchone()
    if row and row["file_name"]:
        (files_dir(conn) / row["file_name"]).unlink(missing_ok=True)
    conn.execute("UPDATE citation_editions SET file_name = '', file_label = '' WHERE uid = ?", (uid,))
    conn.commit()


def edition_file_format(e: dict[str, Any]) -> str:
    """The format name (PDF, EPUB, DOCX...) of the edition's file in Curodav's own store; files from before 5.1.3 are PDFs."""
    return FILE_FORMATS.get(file_extension(e.get("file_name") or ""), ("PDF", ""))[0] if e.get("file_name") else ""


def edition_file_path(conn: sqlite3.Connection, uid: str) -> Path | None:
    row = conn.execute("SELECT file_name FROM citation_editions WHERE uid = ?", (uid,)).fetchone()
    if not row or not row["file_name"]:
        return None
    path = files_dir(conn) / row["file_name"]
    return path if path.is_file() else None


def sources_for(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """One query for a page: per entry the edition count, files held and files missing, and whether it has a URL."""
    uids = [c["uid"] for c in items]
    stats = {u: {"editions": 0, "files": 0, "missing": 0} for u in uids}
    if uids:
        rows = conn.execute(f"SELECT citation_uid, file_name, calibre_formats FROM citation_editions WHERE citation_uid IN ({','.join('?' for _ in uids)})", uids).fetchall()
        folder = files_dir(conn)
        for row in rows:
            st = stats[row["citation_uid"]]
            st["editions"] += 1
            if row["calibre_formats"]:
                st["files"] += 1
            elif row["file_name"]:
                st["files"] += 1
                st["missing"] += 0 if (folder / row["file_name"]).is_file() else 1
    return {c["uid"]: {**stats[c["uid"]], "url": bool(c.get("url"))} for c in items}


def with_edition(conn: sqlite3.Connection, c: dict[str, Any] | None, edition_uid: str) -> dict[str, Any] | None:
    """The work as cited through one of its editions: that edition's year, publisher, place, edition, ISBN, DOI and link
    replace the work's. `ref` is the work's uid, or `uid@edition` when an edition is cited."""
    if c is None:
        return None
    c = dict(c)
    e = get_edition(conn, edition_uid) if edition_uid else None
    if e and e["citation_uid"] == c["uid"]:
        for field in ("year", "publisher", "place", "edition", "isbn", "doi", "url"):
            if e[field]:
                c[field] = e[field]
        c["edition_uid"], c["edition_display"], c["ref"] = e["uid"], e["display"], f"{c['uid']}@{e['uid']}"
    else:
        c["edition_uid"], c["edition_display"], c["ref"] = "", "", c["uid"]
    return c


def picker_items(conn: sqlite3.Connection, selected: list[str], q: str = "", limit: int = 30, editions: bool = False) -> list[dict[str, str]]:
    """Options for a server-searched dropdown: the selected entries first, then the best matches, never the whole library.
    With `editions`, a work with several editions also offers each one (`uid@edition`)."""
    from .notebook import format_citation_display, get_citation

    def label(c: dict[str, Any]) -> str:
        return format_citation_display(c) + (f" [{c['edition_display']}]" if c.get("edition_display") else "")

    items = []
    for ref in selected:
        uid, _, edition = ref.partition("@")
        c = with_edition(conn, get_citation(conn, uid), edition)
        if c:
            items.append({"uid": c["ref"], "name": label(c)})
    taken = {i["uid"] for i in items}
    for c in page_citations(conn, q=q, limit=limit)["items"]:
        refs = [with_edition(conn, c, "")]
        if editions:
            eds = list_editions(conn, c["uid"])
            if len(eds) > 1:
                refs += [with_edition(conn, c, e["uid"]) for e in eds]
        for r in refs:
            if r["ref"] not in taken:
                items.append({"uid": r["ref"], "name": label(r)})
    return items


def author_options(conn: sqlite3.Connection, q: str = "", selected: list[str] | None = None, limit: int = 30) -> list[dict[str, str]]:
    """Distinct author names ("Family, Given") matching `q`, the selected ones first; a few at a time, never every author."""
    items = [{"uid": a, "name": a} for a in (selected or [])]
    taken = set(selected or [])
    needle = f"%{q.strip().lower()}%"
    rows = conn.execute(f"SELECT DISTINCT {_AUTHOR_KEY} AS k FROM citations, json_each(citations.authors_json) "
                        "WHERE k != '' AND lower(k) LIKE ? ORDER BY lower(k) LIMIT ?", (needle, limit + len(taken))).fetchall()
    items += [{"uid": r[0], "name": r[0]} for r in rows if r[0] not in taken][:limit]
    return items


def keyword_options(conn: sqlite3.Connection, limit: int = 400) -> list[str]:
    """Every keyword used in the library, most used first, for the Keywords dropdown."""
    rows = conn.execute("SELECT value AS k, COUNT(*) AS n FROM citations, json_each(citations.keywords_json) WHERE value != '' "
                        "GROUP BY lower(value) ORDER BY n DESC, lower(value) LIMIT ?", (limit,)).fetchall()
    return [r[0] for r in rows]


BOOK_TYPES = frozenset({"book", "chapter", "thesis", "report"})


def book_noun(c: dict[str, Any] | None) -> str:
    """"Book" for books, chapters, theses and reports, "Media" for everything else; the word the library's windows use for an entry."""
    return "Book" if c and c.get("type") in BOOK_TYPES else "Media"
