"""The library over /api/v1 for the phone Media app: the catalogue of every kind, book files and covers, and what a reader
keeps (place, highlights, bookmarks, reading time, status and rating).

Feature document: curodav-notes/documentation/features/api-and-mcp.md

The same records as the web reader, so both see each other's changes. Writes from a phone carry the time they happened:
an older reading place never replaces a newer one, and a highlight sent twice makes one highlight.
"""

from __future__ import annotations

import html
import io
import re
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from . import api_library, citation_formats, book_annotations, book_bookmarks, book_convert, book_reader, book_search, book_stats, clock, db, media, media_books
from .api_write import EditError

BOOK_TYPES = ("book", "manga")


def _files(conn: sqlite3.Connection, edition: dict[str, Any], books: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The edition's files that are on the server now. The stored format list can fall behind the files (a synced library's
    files arrive late, a book moved out of Calibre or was moved by hand), so it is read from the book and written back."""
    formats: list[str] = []
    calibre = edition.get("calibre_uuid") or ""
    if calibre:
        if books is None:
            lib = media_books.library(conn)
            book = lib.book(calibre) if lib is not None else None
        else:
            book = books.get(calibre)
        if book is not None:
            formats = [f["format"] for f in book["formats"] if f["path"].is_file()]
            if ",".join(formats) != (edition.get("calibre_formats") or ""):
                db.set_edition_calibre(conn, edition["uid"], calibre, ",".join(formats))
    own = db.edition_file_format(edition)
    if own and own not in formats and db.edition_file_path(conn, edition["uid"]) is not None:
        formats.append(own)
    return [{"edition": edition["uid"], "format": f} for f in formats]


def catalogue(conn: sqlite3.Connection) -> dict[str, Any]:
    """Every library entry of every kind, small enough for the phone to keep whole."""
    lib = media_books.library(conn)
    books = {b["uuid"]: b for b in lib.books()} if lib is not None else {}
    files: dict[str, list[dict[str, Any]]] = {}
    for row in conn.execute("SELECT uid, citation_uid, file_name, calibre_uuid, calibre_formats FROM citation_editions ORDER BY year, created_at, uid").fetchall():
        files.setdefault(row["citation_uid"], []).extend(_files(conn, dict(row), books))
    places = {r["citation_uid"]: dict(r) for r in conn.execute("SELECT citation_uid, fraction, updated_at FROM book_reading_state")}
    custom = db.media_kinds_by_uid(conn)
    items = []
    for c in db.list_citations(conn):
        kind = media.kind_for(c["type"], custom)
        place = places.get(c["uid"])
        cover = c.get("cover_custom") or c.get("cover_fetched") or ""
        items.append({
            "uid": c["uid"], "type": c["type"], "kind_name": kind.name, "verb": kind.verb, "unit": kind.unit, "title": c["title"],
            "authors": [" ".join(x for x in (a.get("given", ""), a.get("family", "")) if x) for a in c["authors"]],
            "year": c.get("year") or "", "series": c.get("series") or "", "volume": c.get("volume") or "", "tags": c["keywords"], "genres": c.get("genres") or [],
            "status": media.normal_status(c.get("status") or "") or "", "progress": c.get("progress") or 0,
            "progress_total": c.get("progress_total") or 0, "score": c.get("score"), "cover": cover,
            "added_at": c.get("created_at") or "", "updated_at": c.get("updated_at") or "",
            "started_on": c.get("started_on") or "", "finished_on": c.get("finished_on") or "",
            "files": files.get(c["uid"], []),
            "read_fraction": place["fraction"] if place else None, "read_at": place["updated_at"] if place else None,
        })
    return {"items": items}


def _entry(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    c = db.get_citation_raw(conn, uid)
    if c is None:
        raise EditError("not_found", f"No library entry with uid {uid}")
    return c


def cover_file(conn: sqlite3.Connection, uid: str) -> Path:
    _entry(conn, uid)
    path = db.cover_path(conn, uid)
    if path is None:
        raise EditError("not_found", "This entry has no cover")
    return path


def cover_image(conn: sqlite3.Connection, uid: str, size: int = 0) -> bytes | Path:
    """The cover as stored, or with `size` a JPEG no larger than that on its longer side."""
    path = cover_file(conn, uid)
    if not size:
        return path
    size = max(64, min(size, 1024))
    try:
        with Image.open(path) as img:
            img.draft("RGB", (size, size))
            img = ImageOps.exif_transpose(img)
            img.thumbnail((size, size))
            out = io.BytesIO()
            img.convert("RGB").save(out, format="JPEG", quality=82)
            return out.getvalue()
    except Exception:
        return path


def _plain(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def citation(conn: sqlite3.Connection, uid: str, edition: str = "") -> dict[str, Any]:
    """The reference and the footnote forms of an entry (or one edition) in the user's style, so a phone can copy a
    citation offline: it puts the page in `page_template`, or "<chapter_prefix> <chapter>" in `chapter_template`.
    Both templates come as plain text and as HTML (titles in italics)."""
    c = db.get_citation(conn, uid)
    if c is None:
        raise EditError("not_found", f"No library entry with uid {uid}")
    if edition:
        e = next((e for e in db.list_editions(conn, uid) if e["uid"] == edition), None)
        if e is None:
            raise EditError("not_found", "That entry has no such edition")
        c = {**c, **{k: e[k] for k in ("year", "publisher", "place", "edition", "isbn", "doi", "url") if e.get(k)}}
    style = db.get_citation_format(conn)
    page = citation_formats.footnote(c, style, "{page}")
    locator = citation_formats.footnote(c, style, "{locator}").replace("p. {locator}", "{locator}")
    footnote = citation_formats.footnote({**c, "pages": ""}, style)
    reference = citation_formats.bibliography(c, style)
    return {"style": style, "reference": _plain(reference), "reference_html": reference, "footnote": _plain(footnote),
            "footnote_html": footnote, "page_template": _plain(page), "page_template_html": page,
            "chapter_template": _plain(locator), "chapter_template_html": locator,
            "chapter_prefix": "cap." if style == "romanian" else "chap."}


def new_note(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """A new note about the entry: titled after it, in its space when that is a tag, with the entry in its bibliography.
    Answers the note's uid and the address it opens at."""
    from . import api_write, notes_files, tags

    c = db.get_citation_raw(conn, uid)
    if c is None:
        raise EditError("not_found", f"No library entry with uid {uid}")
    space = c.get("space") or ""
    made = api_write.create_note(conn, title=f"Notes on {c['title']}", tag=space if space and tags.get_tag(conn, space) else "", source="web")
    db.attach_notebook_citation(conn, made["uid"], uid)
    conn.commit()
    if notes_files.ACTIVE:  # the note opens in its own file, so the file is written now rather than after the usual pause
        notes_files.sync_if_changed(conn)
    return {"uid": made["uid"], "url": f"/explorer/note/{made['uid']}"}


def book_file(conn: sqlite3.Connection, uid: str, edition: str, fmt: str) -> tuple[Path, str]:
    """(file, format) of one of the entry's files. A CBR or CB7 comic comes as the CBZ the server already makes for its own reader."""
    _entry(conn, uid)
    e = next((e for e in db.list_editions(conn, uid) if e["uid"] == edition), None)
    if e is None:
        raise EditError("not_found", "That entry has no such edition")
    fmt = fmt.upper()
    if fmt not in {f["format"] for f in _files(conn, e)}:
        raise EditError("not_found", f"That edition has no {fmt} file")
    found = media_books.file_for(conn, edition, fmt)
    path = found[0] if found and found[0].suffix.lstrip(".").upper() == fmt else None
    if path is None and fmt == db.edition_file_format(e):
        path = db.edition_file_path(conn, edition)
    if path is None:
        raise EditError("not_found", "The file is missing on the server")
    if fmt in ("CBR", "CB7"):
        if not book_convert.tools_available():
            raise EditError("invalid", "This server cannot open CBR comics: Calibre is not installed")
        try:
            return book_convert.to_epub(conn, path), "CBZ"
        except book_search.BookError as exc:
            raise EditError("invalid", str(exc)) from None
    return path, fmt


def reading(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    _entry(conn, uid)
    row = conn.execute("SELECT cfi, fraction, updated_at FROM book_reading_state WHERE citation_uid = ?", (uid,)).fetchone()
    return {"position": dict(row) if row else None,
            "highlights": [{k: a[k] for k in ("uid", "section", "cfi", "quote", "note", "color", "created_at")} for a in book_annotations.listing(conn, uid)],
            "bookmarks": [{k: b[k] for k in ("uid", "section", "cfi", "label", "fraction", "created_at")} for b in book_bookmarks.listing(conn, uid)]}


def _moment(value: Any) -> datetime:
    """The time a phone says something happened, never later than now."""
    now = datetime.now(timezone.utc)
    if not value:
        return now
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise EditError("invalid", "at must be an ISO time") from None
    if moment.tzinfo is None:
        raise EditError("invalid", "at must carry a time zone")
    return min(moment.astimezone(timezone.utc), now)


def _number(value: Any, name: str, kind: type = float) -> Any:
    try:
        return kind(value or 0)
    except (TypeError, ValueError):
        raise EditError("invalid", f"{name} must be a number") from None


def save_position(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Keeps the place read at `at` unless a newer one is stored; answers with the stored one and whether this one was kept."""
    _entry(conn, uid)
    at = _moment(body.get("at"))
    cfi = str(body.get("cfi") or "")
    fraction = max(0.0, min(1.0, _number(body.get("fraction"), "fraction")))
    current = conn.execute("SELECT updated_at FROM book_reading_state WHERE citation_uid = ?", (uid,)).fetchone()
    kept = current is None or datetime.fromisoformat(current["updated_at"]) <= at
    if kept:
        book_reader.save_position(conn, uid, cfi, fraction)
        conn.execute("UPDATE book_reading_state SET updated_at = ? WHERE citation_uid = ?", (at.isoformat(), uid))
        conn.commit()
    row = conn.execute("SELECT cfi, fraction, updated_at FROM book_reading_state WHERE citation_uid = ?", (uid,)).fetchone()
    return {"saved": kept, "position": dict(row)}


def add_highlight(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    _entry(conn, uid)
    made = book_annotations.add(conn, uid, _number(body.get("section"), "section", int), str(body.get("quote") or ""), str(body.get("note") or ""),
                                str(body.get("cfi") or ""), str(body.get("color") or "yellow"), uid=str(body.get("uid") or ""))
    if made is None:
        raise EditError("invalid", "A highlight needs the quoted text")
    return {"uid": made}


def _highlight(conn: sqlite3.Connection, uid: str, highlight: str) -> None:
    if conn.execute("SELECT 1 FROM book_annotations WHERE uid = ? AND citation_uid = ?", (highlight, uid)).fetchone() is None:
        raise EditError("not_found", "No such highlight")


def change_highlight(conn: sqlite3.Connection, uid: str, highlight: str, body: dict[str, Any]) -> dict[str, Any]:
    _highlight(conn, uid, highlight)
    note = body.get("note")
    book_annotations.update(conn, uid, highlight, None if note is None else str(note), body.get("color"))
    return {"uid": highlight}


def remove_highlight(conn: sqlite3.Connection, uid: str, highlight: str) -> None:
    _entry(conn, uid)
    book_annotations.remove(conn, uid, highlight)  # removing twice is fine: the phone may send it again


def add_bookmark(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    _entry(conn, uid)
    made = book_bookmarks.add(conn, uid, _number(body.get("section"), "section", int), str(body.get("cfi") or ""), str(body.get("label") or ""),
                              _number(body.get("fraction"), "fraction"), uid=str(body.get("uid") or ""))
    return {"uid": made}


def remove_bookmark(conn: sqlite3.Connection, uid: str, bookmark: str) -> None:
    _entry(conn, uid)
    book_bookmarks.remove(conn, uid, bookmark)


def add_reading_time(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    _entry(conn, uid)
    try:
        day = date.fromisoformat(str(body.get("day") or clock.today().isoformat()))
    except ValueError:
        raise EditError("invalid", "day must be a date") from None
    return {"day": day.isoformat(), "seconds": book_stats.add_time(conn, uid, day.isoformat(), _number(body.get("seconds"), "seconds", int))}


def rating(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """One entry's rating in the user's scale: the one set by hand, the criteria that apply to its kind and what they add up to."""
    entry = _entry(conn, uid)
    scale = db.rating_scale(conn)
    label, top, step = media.SCALES[scale]
    criteria = media.criteria_for(db.list_rating_criteria(conn), entry.get("type") or "")
    values = db.citation_ratings(conn, uid)
    return {"scale": {"key": scale, "label": label, "top": top, "step": step},
            "rating": media.to_scale(entry.get("score"), scale), "overall": media.to_scale(media.overall(entry.get("score"), criteria, values), scale),
            "criteria": [{"name": c["name"], "value": media.to_scale(values.get(c["uid"]), scale)} for c in criteria]}


def lookups(conn: sqlite3.Connection) -> dict[str, Any]:
    """Where a selected word can be looked up: the sources switched on in the reader settings; `%s` takes the word."""
    return {"items": [{"name": x["name"], "url": x["url"]} for x in book_reader.lookups(conn) if x["on"]]}


def track(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Status, progress, dates and rating, by the same rules as the library window."""
    allowed = ("status", "progress", "progress_total", "season", "started_on", "finished_on", "rating", "criteria")
    unknown = [k for k in body if k not in allowed]
    if unknown:
        raise EditError("invalid", f"unknown fields: {', '.join(unknown)}")
    api_library.set_tracking(conn, uid=uid, **body)
    return {"uid": uid}
