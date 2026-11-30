"""Details the book library lacks: covers that arrived after their book did, and covers and authors looked up online.

`find_missing` is a job the user starts (Settings, Library). It only fills what is empty, only takes a result that is clearly
the same book (its ISBN, or the same title and a shared author name when the entry has one), and remembers what it asked about,
so a second run only asks about new entries and the ones a source could not answer.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from typing import Any

from . import db, media_books, media_metadata
from .log import get_logger

log = get_logger("media")

ASKED_KEY = "media_details_asked"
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


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", (text or "").casefold()))


def _families(authors: list[dict[str, str]]) -> set[str]:
    return {_plain(a.get("family") or a.get("given") or "") for a in authors or []} - {"", "unknown"}


def _same_book(entry: dict[str, Any], isbn: str, found: dict[str, Any]) -> bool:
    if isbn and found.get("isbn") == isbn:
        return True
    titles = {_plain(found.get("title", "")), _plain(f"{found.get('title', '')} {found.get('subtitle', '')}")}
    mine = {_plain(entry["title"]), _plain(f"{entry['title']} {entry.get('subtitle') or ''}")}
    if not titles & mine:
        return False
    ours = _families(entry.get("authors") or [])
    return not ours or bool(ours & _families(found.get("authors") or []))


def missing(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Book and manga entries without a cover or an author that have not been asked about yet."""
    asked = set(json.loads(db.get_app_meta(conn, ASKED_KEY) or "[]"))
    covered = {r[0] for r in conn.execute("SELECT uid FROM citations WHERE cover_custom != '' OR cover_fetched != ''")}
    kinds: dict[str, bool] = {}
    out = []
    for c in db.list_citations(conn):
        if c["uid"] in asked:
            continue
        if c["type"] not in kinds:
            kinds[c["type"]] = db.kind_of(conn, c["type"]).uploads
        if kinds[c["type"]] and (c["uid"] not in covered or not _families(c.get("authors") or [])):
            out.append(c)
    return out


def find_missing(conn: sqlite3.Connection, progress: Any = None) -> str:
    todo = missing(conn)
    asked = set(json.loads(db.get_app_meta(conn, ASKED_KEY) or "[]"))
    off, key = db.sources_off(conn), db.tmdb_key(conn)
    covers = authors = failures = 0
    for n, c in enumerate(todo, 1):
        if progress:
            progress(n, len(todo))
        kind = "manga" if c["type"] == "manga" else "book"
        editions = db.list_editions(conn, c["uid"])
        isbn = next((re.sub(r"[^0-9Xx]", "", e["isbn"]) for e in editions if e.get("isbn")), "") if kind == "book" else ""
        names = " ".join(_families(c.get("authors") or []))
        try:
            results = media_metadata.search(kind, isbn, key, off) if isbn else []
            if not any(_same_book(c, isbn, r) for r in results):
                if isbn:
                    time.sleep(PAUSE)
                results = media_metadata.search(kind, " ".join(filter(None, [c["title"], names if kind == "book" else ""])), key, off)
        except media_metadata.LookupError_:
            failures += 1
            if failures >= GIVE_UP:
                raise RuntimeError(f"The online source stopped answering after {covers} covers and {authors} authors. Run it again later") from None
            time.sleep(PAUSE * 5)
            continue
        failures = 0
        hit = next((r for r in results if _same_book(c, isbn, r)), None)
        changed = False
        if hit is not None:
            if hit.get("authors") and not _families(c.get("authors") or []):
                row = {k: c[k] for k in ("uid", "type", "title", "year", "container_title")}
                db.upsert_citation(conn, {**row, "authors": hit["authors"]})
                authors += 1
                changed = True
            if hit.get("cover_url") and db.cover_path(conn, c["uid"]) is None:
                data = media_metadata.download_cover(hit["cover_url"])
                if data:
                    db.set_cover(conn, c["uid"], data, "fetched")
                    covers += 1
                    changed = True
        if changed:
            media_books.push(conn, c["uid"])
        asked.add(c["uid"])
        db.set_app_meta(conn, ASKED_KEY, json.dumps(sorted(asked)))
        time.sleep(PAUSE)
    return f"{covers} covers and {authors} authors added, from {len(todo)} entries" if todo else "Nothing is missing"
