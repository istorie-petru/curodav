"""Finding one book's details online: its opening pages are read for an ISBN or DOI and for the lines a title page holds,
the sources are asked, and an answer is checked against those pages. Answers wait for review, either at once in the review
window or in a list the Settings job fills (features/library-metadata.md).
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import db, library_edit, media_books, media_metadata, modules
from .log import get_logger

log = get_logger("media")

PAGES_KEY, PAGES, MOST_PAGES = "media_find_pages", 5, 5
FILL_KEY = "media_find_fill"
KEPT = 4
_NOT_A_TITLE = re.compile(r"isbn|copyright|©|www\.|http|@|rights reserved|first published|printed in|tipografia|toate drepturile", re.I)
_ISBN_TEXT = re.compile(r"(?:ISBN(?:[- ]?1[03])?\s*:?\s*|\b(?=97[89]))((?:\d[\- ]?){9,12}[\dXx])")
_DOI_TEXT = re.compile(r"\b10\.\d{4,9}/[^\s\"<>]+")


def valid_isbn(value: str) -> str:
    """The digits of a correct ISBN-10 or ISBN-13, or "" (the check digit rules out most numbers that only look like one)."""
    digits = re.sub(r"[^0-9Xx]", "", value or "").upper()
    if len(digits) == 13 and digits.isdigit() and digits.startswith(("978", "979")):
        return digits if sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits)) % 10 == 0 else ""
    if len(digits) == 10 and digits[:9].isdigit():
        total = sum((10 - i) * (10 if d == "X" else int(d)) for i, d in enumerate(digits))
        return digits if total % 11 == 0 else ""
    return ""


def isbn_in(text: str) -> str:
    for match in _ISBN_TEXT.finditer(text or ""):
        run = match[1]
        # A run can take in digits that follow the number; try the whole of it, then the two lengths from its start.
        digits = re.sub(r"[^0-9Xx]", "", run)
        for candidate in (digits, digits[:13], digits[:10]):
            if valid_isbn(candidate):
                return valid_isbn(candidate)
    return ""


def _file_pages(path: Path, pages: int) -> list[str]:
    """The text of a book's opening pages (for an EPUB, of its details file and first parts); [] when it cannot be read."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            tool = shutil.which("pdftotext")
            if not tool:
                return []
            run = subprocess.run([tool, "-enc", "UTF-8", "-l", str(pages), str(path), "-"], capture_output=True, timeout=30, check=False)
            return run.stdout.decode("utf-8", "replace")[:100_000].split("\f")[:pages]
        if suffix == ".epub":
            parts = []
            with zipfile.ZipFile(path) as book:
                names = sorted(n for n in book.namelist() if n.lower().endswith((".opf", ".xhtml", ".html", ".htm")))
                details = [n for n in names if n.lower().endswith(".opf")][:1]
                for name in details + [n for n in names if not n.lower().endswith(".opf")][:pages]:
                    with book.open(name) as part:
                        markup = part.read(200_000).decode("utf-8", "replace")
                    markup = re.sub(r"</(p|div|h\d|li|title|dc:\w+)>|<br\s*/?>", "\n", markup)
                    parts.append(re.sub(r"<[^>]+>", " ", markup))
            return parts
    except (OSError, subprocess.TimeoutExpired, zipfile.BadZipFile, KeyError, RuntimeError) as exc:
        log.info("No text read from %s: %s", path.name, exc)
    return []


def title_lines(pages: list[str]) -> list[str]:
    """The first lines of the first page with text that could name the book: short, mostly letters, not the small print."""
    for page in pages:
        lines = []
        for line in page.splitlines():
            line = " ".join(line.split())
            letters = sum(ch.isalpha() for ch in line)
            if 3 <= len(line) <= 90 and letters >= len(line) * 0.6 and len(line.split()) <= 12 and not _NOT_A_TITLE.search(line) and line not in lines:
                lines.append(line)
        if lines:
            return lines[:3]
    return []


def _book_file(conn: sqlite3.Connection, editions: list[dict[str, Any]]) -> Path | None:
    for e in editions:
        for fmt in ("PDF", "EPUB"):
            found = media_books.file_for(conn, e["uid"], fmt) if e.get("calibre_uuid") else None
            if found and found[0].suffix.lower() == "." + fmt.lower():
                return found[0]
        path = db.edition_file_path(conn, e["uid"])
        if path:
            return path
    return None


def _words(text: str) -> list[str]:
    """Words without case or accents, so "Mioriței" on a page matches "Mioritei" in an answer."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", (text or "").casefold()) if not unicodedata.combining(ch))
    return re.findall(r"\w+", plain)


def _families(authors: list[dict[str, str]]) -> set[str]:
    return {w for a in authors for w in _words(a.get("family") or a.get("given") or "")} - {"unknown"}


def on_pages(pages: list[str], found: dict[str, Any]) -> tuple[bool, bool]:
    """Whether an answer's title stands on the book's first two pages with text, and whether its author is named on any
    of the pages read. Only the first pages count for the title: later ones list the author's other books."""
    texts = [p for p in pages if p.strip()]
    title = _words(found.get("title", ""))
    if not title or not texts:
        return False, False
    front = " " + " ".join(_words(" ".join(texts[:2]))) + " "
    whole_line = any(_words(line) == title for page in texts[:2] for line in page.splitlines())
    named = whole_line or (len(title) >= 2 and f" {' '.join(title)} " in front)
    everything = set(_words(" ".join(texts)))
    return named, any(len(f) >= 3 and f in everything for f in _families(found.get("authors") or []))


def score(mine: dict[str, Any], found: dict[str, Any], pages: list[str] | None = None) -> tuple[float, bool, str]:
    """(how close, whether it is surely the same book, why) for one answer against what is known of the book."""
    if mine["isbn"] and valid_isbn(found.get("isbn", "")) == mine["isbn"]:
        return 5.0, True, "Same ISBN"
    titled, authored = on_pages(pages or [], found)
    if titled and authored:
        return 3.5 + len(_words(found.get("title", ""))) / 100, True, "Title and author are on its first pages"
    a, b, full = _words(mine["title"]), _words(found.get("title", "")), _words(f"{found.get('title', '')} {found.get('subtitle', '')}")
    if not a or not b:
        return 0.0, False, ""
    overlap = len(set(a) & set(full)) / len(set(a) | set(full))
    same_title = a == b or a == full or (len(a) >= 3 and full[: len(a)] == a) or (len(b) >= 3 and a[: len(b)] == b)
    ours = {w for w in _words(mine["author"])}
    author = bool(ours & _families(found.get("authors") or []))
    year = bool(mine["year"]) and found.get("year") == mine["year"]
    total = overlap + (1.0 if same_title else 0) + (0.8 if author else 0) + (0.3 if year else 0)
    # A filename title can still hold the author's name among its words.
    named = not ours and bool(_families(found.get("authors") or []) & set(a)) and set(b) <= set(a)
    if same_title and (author or year):
        return total, True, "Same title and " + ("author" if author else "year")
    if named:
        return total + 1.0, False, "Title and author are both in the name"
    if titled:
        return total + 1.0, False, "Title is on its first pages"
    return total, False, "Same title" if same_title else "Similar"


def pages_to_read(conn: sqlite3.Connection) -> int:
    value = db.get_app_meta(conn, PAGES_KEY) or ""
    return int(value) if value.isdigit() and 1 <= int(value) <= MOST_PAGES else PAGES


def find(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    """{uid, current, results: [{fields, cover_url, source, sure, why}], error} for one entry."""
    current = library_edit.row_of(conn, uid)
    if current is None:
        return None
    kind = "manga" if current["type"] == "manga" else current["type"]
    pages: list[str] = []
    if kind != "manga":
        path = _book_file(conn, db.list_editions(conn, uid))
        if path:
            pages = _file_pages(path, pages_to_read(conn))
    text = "\n".join(pages)
    isbn, doi, from_file = valid_isbn(current["isbn"]), current["doi"], False
    if not isbn:
        isbn = isbn_in(text)
        from_file = bool(isbn)
    if not doi and kind in ("article-journal", "conference-paper", "report"):
        match = _DOI_TEXT.search(text)
        doi = match[0].rstrip(".,;)") if match else ""
    guess = library_edit.tidy(current["title"]) if library_edit.looks_like_filename(current["title"]) else {}
    mine = {"isbn": isbn, "title": guess.get("title") or current["title"], "author": current["author"] or guess.get("author", ""), "year": current["year"] or guess.get("year", "")}
    off, key, google = db.sources_off(conn), db.tmdb_key(conn), db.google_books_key(conn)
    lines = title_lines(pages)
    # The ISBN or DOI first, then what the entry says, then what the title page says; a sure answer ends the asking.
    queries = [doi or isbn, f"{mine['title']} {mine['author']}".strip(), " ".join(lines[:2]), mine["title"] if mine["author"] else "", lines[0] if lines else ""]
    scored: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
    error, asked = "", set()
    for query in queries:
        if not query or query.casefold() in asked or len(asked) >= 4:
            continue
        asked.add(query.casefold())
        try:
            results = media_metadata.search(kind, query, key, off, google)
        except media_metadata.LookupError_:
            error = "The online sources could not be reached. Try again in a moment."
            break
        for found in results:
            total, sure, why = score(mine, found, pages)
            if from_file and why == "Same ISBN":
                why = "ISBN found in the file"
            fields = {"title": found.get("title", ""), "subtitle": found.get("subtitle", ""), "author": library_edit.author_text(found.get("authors") or []),
                      "year": found.get("year", ""), "publisher": found.get("publisher", ""), "isbn": found.get("isbn", "")}
            name = (fields["title"].casefold(), fields["author"].casefold())
            if name not in scored or total > scored[name][0]:
                scored[name] = (total, {"fields": {k: v for k, v in fields.items() if v}, "cover_url": found.get("cover_url", ""),
                                        "source": media_metadata.PROVIDERS.get(found.get("provider", ""), ""), "sure": sure, "why": why})
        if any(result["sure"] for _, result in scored.values()):
            break
    best = sorted(scored.values(), key=lambda s: -s[0])
    return {"uid": uid, "current": current, "results": [s[1] for s in best[:KEPT]], "error": "" if best else error}


def proposals(found: dict[str, Any]) -> list[dict[str, Any]]:
    """For each answer, the rows the review shows: field, what the book has, what was found, and whether it starts ticked
    (a sure answer ticks what is empty, and a title that is a file name)."""
    current = found["current"]
    out = []
    for result in found["results"]:
        rows = []
        for field, value in result["fields"].items():
            old = current.get(field, "")
            if value.casefold() == old.casefold():
                continue
            # A lone surname, as read from a file name, is filled out to the full name.
            surname = field == "author" and len(old.split()) == 1 and old.casefold() in value.casefold().split()
            empty = not old or surname or (field == "title" and library_edit.looks_like_filename(old))
            if field == "subtitle" and old:
                empty = False
            rows.append({"field": field, "old": old, "new": value, "ticked": result["sure"] and empty})
        if result["cover_url"] and not current["cover"] and media_metadata.cover_allowed(result["cover_url"]):
            rows.append({"field": "cover", "old": "", "new": result["cover_url"], "ticked": result["sure"]})
        out.append({**result, "rows": rows})
    return out


def changes_for(picks: dict[str, dict[str, str]]) -> dict[str, dict[str, Any]]:
    """Ticked rows as changes to write, each ticked cover fetched."""
    changes: dict[str, dict[str, Any]] = {}
    for uid, fields in picks.items():
        wanted: dict[str, Any] = {k: v for k, v in fields.items() if k in ("title", "subtitle", "author", "year", "publisher", "isbn") and v}
        url = fields.get("cover")
        if url:
            data = media_metadata.download_cover(url)
            if data:
                wanted["cover"] = data
        if wanted:
            changes[uid] = wanted
    return changes


def apply(conn: sqlite3.Connection, picks: dict[str, dict[str, str]]) -> dict[str, dict[str, Any]]:
    """Writes the ticked rows {entry: {field: value}}; returns what undoes it."""
    undo = library_edit.apply(conn, changes_for(picks))
    settle(conn, list(picks))
    return undo


# The list of answers waiting for review, filled by the Settings job. A row with no data is a book already looked at.

def _schema(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS book_found (uid TEXT PRIMARY KEY, data TEXT NOT NULL DEFAULT '', sure INTEGER NOT NULL DEFAULT 0, found_at TEXT NOT NULL)")


modules.migration("library", "001_book_found", _schema)


def keep(conn: sqlite3.Connection, uid: str, found: dict[str, Any] | None) -> bool:
    """Remembers that a book was looked up, with the answers when any of them offers something; returns whether one does."""
    offers = proposals(found) if found else []
    waiting_ = any(result["rows"] for result in offers)
    conn.execute("INSERT OR REPLACE INTO book_found (uid, data, sure, found_at) VALUES (?, ?, ?, ?)",
                 (uid, json.dumps(found) if waiting_ else "", int(waiting_ and offers[0]["sure"]), datetime.now(timezone.utc).isoformat()))
    conn.commit()
    return waiting_


def looked_at(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT uid FROM book_found")}


def waiting_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM book_found b JOIN citations c ON c.uid = b.uid WHERE b.data != ''").fetchone()[0]


def waiting(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    """The first books waiting for review, sure answers first, each compared with the entry as it is now."""
    out = []
    for r in conn.execute("SELECT uid, data FROM book_found WHERE data != '' ORDER BY sure DESC, found_at, uid").fetchall():
        current = library_edit.row_of(conn, r["uid"])
        found = {**json.loads(r["data"]), "current": current}
        if current is None or not any(result["rows"] for result in proposals(found)):
            settle(conn, [r["uid"]])  # deleted, or it holds all that was found by now
            continue
        out.append(found)
        if len(out) == limit:
            break
    return out


def settle(conn: sqlite3.Connection, uids: list[str]) -> None:
    conn.executemany("UPDATE book_found SET data = '', sure = 0 WHERE uid = ?", [(u,) for u in uids])
    conn.commit()


def forget(conn: sqlite3.Connection) -> None:
    """Every book counts as not looked at again."""
    conn.execute("DELETE FROM book_found")
    conn.commit()
