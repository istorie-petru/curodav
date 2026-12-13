"""Details the book library lacks: covers that arrived after their book did, and covers and authors looked up online.

`find_missing` is a job the user starts (Settings, Library). It looks up every book with something missing (book_find.py),
fills the empty cover and author from sure answers when that is switched on, and leaves the rest waiting for review. It
remembers what it looked up, so a second run only asks about new books and the ones a source could not answer.
"""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from . import book_find, db, library_edit, media_books, media_metadata
from .log import get_logger

log = get_logger("media")

PAUSE = 1.0  # seconds between requests: Open Library and AniList ask for about one a second
GIVE_UP = 5  # failures in a row before the job stops, so a source that is down is not asked 2,000 times


def catch_up(conn: sqlite3.Connection) -> int:
    """A synced library's files and covers can arrive after its database: takes the covers still missing and the format lists."""
    lib = media_books.library(conn)
    if lib is None:
        return 0
    books = {b["uuid"]: b for b in lib.books()}
    covered = {r[0] for r in conn.execute("SELECT uid FROM citations WHERE cover_custom != '' OR cover_fetched != ''")}
    changed = 0
    for e in db.editions_in_calibre(conn):
        book = books.get(e["calibre_uuid"])
        if book is None:
            continue
        formats = ",".join(f["format"] for f in book["formats"] if f["path"].is_file())
        if formats != (e.get("calibre_formats") or ""):
            db.set_edition_calibre(conn, e["uid"], book["uuid"], formats)
            changed += 1
        if e["citation_uid"] not in covered and book["cover"] and book["cover"].is_file():
            webp = media_metadata.to_webp(book["cover"].read_bytes())
            if webp:
                db.set_cover(conn, e["citation_uid"], webp, "fetched")
                covered.add(e["citation_uid"])
                changed += 1
    return changed


def missing(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Books and manga with something missing (an author, a cover, a publisher, a year, a real title) not looked up yet."""
    done = book_find.looked_at(conn)
    editions = library_edit.first_editions(conn)
    kinds: dict[str, bool] = {}
    out = []
    for c in db.list_citations(conn):
        if c["uid"] in done:
            continue
        if c["type"] not in kinds:
            kinds[c["type"]] = db.kind_of(conn, c["type"]).uploads
        if kinds[c["type"]] and library_edit.missing_of(c, editions.get(c["uid"], {})):
            out.append(c)
    return out


# What Settings > Web apps > Plack lists under "Needs a look" (István 2026-12-13): the gaps worth a person's eye, worst first.
NEEDS = {"filename": "Title is a file name", "author": "No author", "cover": "No cover", "year": "No year"}


def needs_a_look(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    """Books and manga with each gap in NEEDS, looked up already or not, as rows for a list: uid, title, author, what is missing."""
    editions = library_edit.first_editions(conn)
    kinds: dict[str, bool] = {}
    out: dict[str, list[dict[str, Any]]] = {gap: [] for gap in NEEDS}
    for c in db.list_citations(conn):
        if c["type"] not in kinds:
            kinds[c["type"]] = db.kind_of(conn, c["type"]).uploads
        if not kinds[c["type"]]:
            continue
        gaps = [g for g in library_edit.missing_of(c, editions.get(c["uid"], {})) if g in NEEDS]
        row = {"uid": c["uid"], "title": c.get("title") or "", "author": library_edit.author_text(c.get("authors") or []),
               "missing": [NEEDS[g] for g in gaps]}
        for gap in gaps:
            out[gap].append(row)
    return out


def fill_sure(conn: sqlite3.Connection) -> bool:
    return db.get_app_meta(conn, book_find.FILL_KEY) != "0"


def _fill(conn: sqlite3.Connection, found: dict[str, Any]) -> tuple[int, int]:
    """From a sure answer, the cover and the author the entry lacks; returns how many of each were added."""
    best = next(iter(book_find.proposals(found)), None)
    if best is None or not best["sure"]:
        return 0, 0
    wanted = {r["field"]: r["new"] for r in best["rows"] if r["ticked"] and r["field"] in ("cover", "author") and (r["field"] == "cover" or not r["old"])}
    if not wanted:
        return 0, 0
    done = library_edit.apply(conn, book_find.changes_for({found["uid"]: wanted})).get(found["uid"], {})
    return int("cover" in done), int("author" in done)


def find_missing(conn: sqlite3.Connection, progress: Any = None) -> str:
    todo = missing(conn)
    fill = fill_sure(conn)
    covers = authors = waiting = failures = 0
    for n, c in enumerate(todo, 1):
        if progress:
            progress(n, len(todo))
        found = book_find.find(conn, c["uid"])
        if found is None:
            continue
        if found["error"]:
            failures += 1
            if failures >= GIVE_UP:
                raise RuntimeError(f"The online source stopped answering after {n - failures} books. Run it again later")
            time.sleep(PAUSE * 5)
            continue
        failures = 0
        if fill:
            got_covers, got_authors = _fill(conn, found)
            covers += got_covers
            authors += got_authors
            found["current"] = library_edit.row_of(conn, c["uid"])
        waiting += book_find.keep(conn, c["uid"], found)
        time.sleep(PAUSE)
    if not todo:
        return "Nothing is missing"
    return f"{covers} covers and {authors} authors added, {waiting} books waiting for review, from {len(todo)} looked up"
