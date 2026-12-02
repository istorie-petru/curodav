"""Editing the details of many books: the fields the explorer's table, information pane and bulk bar change, what is
missing from an entry, and reading details out of a title that is really a file name (features/library-metadata.md).

Every change returns the values it replaced in the same shape it takes, so applying that answer undoes it.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from . import book_speech, db, media, media_books, media_metadata

TEXT = ("title", "subtitle", "series", "volume")
EDITION = ("publisher", "isbn", "doi")
FIELDS = (*TEXT, *EDITION, "author", "year", "language", "keywords", "type", "status", "space", "cover")
MISSING = (("author", "No author"), ("year", "No year"), ("publisher", "No publisher"), ("cover", "No cover"), ("filename", "Title is a file name"))
MOST = 5000


def author_text(authors: list[dict[str, str]]) -> str:
    return " & ".join(n for n in (" ".join(filter(None, [a.get("given", ""), a.get("family", "")])).strip() for a in authors or []) if n)


def parse_authors(text: str) -> list[dict[str, str]]:
    """Names separated by "&" or ";", each "Given Family" or "Family, Given"."""
    return [media_metadata.split_name(n) for n in re.split(r"\s*(?:&|;)\s*", text or "") if n.strip()]


def _known_authors(c: dict[str, Any]) -> list[dict[str, str]]:
    return [a for a in c.get("authors") or [] if (a.get("family") or a.get("given") or "").strip().casefold() not in ("", "unknown")]


def first_editions(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """The first edition of every entry, in one query (the one the table and the entry's view show)."""
    out: dict[str, dict[str, Any]] = {}
    for r in conn.execute("SELECT * FROM citation_editions ORDER BY year, created_at, uid"):
        out.setdefault(r["citation_uid"], dict(r))
    return out


def missing_of(c: dict[str, Any], e: dict[str, Any]) -> list[str]:
    gaps = []
    if not _known_authors(c):
        gaps.append("author")
    if not (c.get("year") or e.get("year")):
        gaps.append("year")
    if not e.get("publisher"):
        gaps.append("publisher")
    if not (c.get("cover_custom") or c.get("cover_fetched")):
        gaps.append("cover")
    if looks_like_filename(c.get("title") or ""):
        gaps.append("filename")
    return gaps


def row(c: dict[str, Any], e: dict[str, Any]) -> dict[str, str]:
    """What the table and the information pane show for one entry."""
    return {"title": c.get("title") or "", "subtitle": c.get("subtitle") or "", "author": author_text(_known_authors(c)), "year": c.get("year") or e.get("year") or "",
            "publisher": e.get("publisher") or "", "series": c.get("series") or "", "volume": c.get("volume") or "", "isbn": e.get("isbn") or "",
            "doi": e.get("doi") or "", "language": e.get("language") or "", "keywords": ", ".join(c.get("keywords") or []), "type": c.get("type") or "book",
            "status": c.get("status") or "", "space": c.get("space") or "", "cover": db.cover_url(c),
            "container_title": c.get("container_title") or "", "institution": c.get("institution") or "", "degree": c.get("degree") or "", "issue": c.get("issue") or "",
            "pages": c.get("pages") or "", "editors": c.get("editors") or "", "url": c.get("url") or "", "accessed": c.get("accessed") or ""}


def space_names(conn: sqlite3.Connection) -> list[str]:
    return [r["name"] for r in conn.execute("SELECT name FROM label_groups ORDER BY name COLLATE NOCASE")]


def row_of(conn: sqlite3.Connection, uid: str) -> dict[str, str] | None:
    c = db.get_citation_raw(conn, uid)
    if c is None:
        return None
    editions = db.list_editions(conn, uid)
    return row(c, editions[0] if editions else {})


# Changing

_UPDATES = {column: f"UPDATE citations SET {column} = ?, updated_at = ? WHERE uid = ?" for column in (*TEXT, "authors_json", "year", "keywords_json", "type")}  # noqa: S608


def _set_column(conn: sqlite3.Connection, uid: str, column: str, value: Any) -> None:
    conn.execute(_UPDATES[column], (value, datetime.now(timezone.utc).isoformat(), uid))


def _text(value: Any, most: int = 300) -> str:
    if not isinstance(value, str):
        raise ValueError("That value is not text")
    return " ".join(value.split())[:most]


def _edition(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    editions = db.list_editions(conn, uid)
    return editions[0] if editions else db.get_edition(conn, db.save_edition(conn, uid, {}))


def _save_edition(conn: sqlite3.Connection, uid: str, field: str, value: str) -> None:
    e = _edition(conn, uid)
    db.save_edition(conn, uid, {**{k: e.get(k) or "" for k in db.citation_library.EDITION_FIELDS}, field: value}, e["uid"])


def _change(conn: sqlite3.Connection, uid: str, field: str, value: Any) -> tuple[Any, bool]:
    """One field of one entry. Returns (what undoes it, whether anything changed)."""
    c = db.get_citation_raw(conn, uid)
    editions = db.list_editions(conn, uid)
    e = editions[0] if editions else {}
    if field in TEXT:
        new = _text(value)
        if field == "title" and not new:
            raise ValueError("The title cannot be empty")
        old = c.get(field) or ""
        if new != old:
            _set_column(conn, uid, field, new)
        return old, new != old
    if field in EDITION:
        new = _text(value)
        old = e.get(field) or ""
        if new != old:
            _save_edition(conn, uid, field, new)
        return old, new != old
    if field == "author":
        old = c.get("authors") or []
        # A list is an earlier value being put back as it was.
        new = [{"family": str(a.get("family", "")), "given": str(a.get("given", ""))} for a in value] if isinstance(value, list) else parse_authors(_text(value, 600))
        changed = author_text(new) != author_text(old)
        if changed:
            _set_column(conn, uid, "authors_json", json.dumps(new))
        return old, changed
    if field == "year":
        old = {"work": c.get("year") or "", "edition": e.get("year") or ""}
        if isinstance(value, dict):
            new = {"work": _text(value.get("work", ""), 10), "edition": _text(value.get("edition", ""), 10)}
        else:
            year = _text(value, 10)
            # The edition's year follows only where it said the same as the book's, so a reprint keeps its own.
            new = {"work": year, "edition": year if old["edition"] in ("", old["work"]) else old["edition"]}
        if new != old:
            _set_column(conn, uid, "year", new["work"])
            if new["edition"] != old["edition"]:
                _save_edition(conn, uid, "year", new["edition"])
        return old, new != old
    if field == "language":
        new = book_speech.language_code(_text(value, 40))
        if _text(value, 40) and not new:
            raise ValueError(f"{value} is not a language Curodav knows")
        old = e.get("language") or ""
        if new != old:
            db.set_edition_language(conn, _edition(conn, uid)["uid"], new)
        return old, new != old
    if field == "keywords":
        old = list(c.get("keywords") or [])
        if isinstance(value, dict):
            new = old + [k for k in (_text(v, 80) for v in value.get("add", [])) if k and k.casefold() not in {o.casefold() for o in old}]
        else:
            items = value if isinstance(value, list) else str(value).split(",")
            new = list(dict.fromkeys(k for k in (_text(str(v), 80) for v in items) if k))
        if new != old:
            _set_column(conn, uid, "keywords_json", json.dumps(new))
        return old, new != old
    if field == "type":
        new = _text(value, 80)
        if new not in {k for k, _ in db.type_options(conn, db.CITATION_TYPES)}:
            raise ValueError("There is no such type")
        old = c.get("type") or "book"
        if new != old:
            _set_column(conn, uid, "type", new)
        return old, new != old
    if field == "status":
        new = media.normal_status(_text(value, 20))
        old = c.get("status") or ""
        if new != old:
            db.set_tracking(conn, uid, {"status": new})
        return old, new != old
    if field == "space":
        new = _text(value, 120)
        old = c.get("space") or ""
        if new != old:
            db.set_citation_space(conn, uid, new)
        return old, new != old
    if field == "cover":
        # Only a fetched cover is added or taken away here; a cover the user chose is never touched.
        had = bool(c.get("cover_custom") or c.get("cover_fetched"))
        if isinstance(value, bytes):
            if had:
                return "", False
            db.set_cover(conn, uid, value, "fetched")
            return "", True
        if value == "" and c.get("cover_fetched"):
            db.clear_cover(conn, uid, "fetched")
        return None, False
    raise ValueError(f"{field} cannot be edited here")


def apply(conn: sqlite3.Connection, changes: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Writes {entry: {field: value}} and returns the same shape holding what was there. Entries that no longer exist are
    left out; each changed book is then written to the Calibre library once."""
    if len(changes) > MOST:
        raise ValueError("Too many books at once")
    undo: dict[str, dict[str, Any]] = {}
    try:
        for uid, fields in changes.items():
            if db.get_citation_raw(conn, uid) is None:
                continue
            for field, value in fields.items():
                old, changed = _change(conn, uid, field, value)
                if changed:
                    undo.setdefault(uid, {})[field] = old
    finally:
        conn.commit()
        for uid in undo:
            media_books.push(conn, uid)
    return undo


# Titles that are file names

_EXTENSION = re.compile(r"\.(pdf|epub|mobi|azw3?|djvu|docx?|odt|rtf|txt|fb2|cbz|cbr|qxd|indd|lit|prc)$", re.I)
_YEAR = r"(1[5-9]\d\d|20\d\d)"


def looks_like_filename(title: str) -> bool:
    t = (title or "").strip()
    if not t:
        return False
    if _EXTENSION.search(t) or "_" in t or "---" in t:
        return True
    if " " not in t and (t.count("-") >= 3 or re.fullmatch(r"[\d\-]{9,}[\dXx]", t)):
        return True
    words = t.split()
    return len(words) >= 3 and t == t.lower() and any(ch.isalpha() for ch in t)


def tidy(title: str) -> dict[str, str]:
    """The title, author and year a file-name title seems to hold. Only what could be read is in the answer."""
    text = _EXTENSION.sub("", (title or "").strip())
    text = re.sub(r"\s*\(?\b(eds?|editor|editors|trans)\b\.?\)?", " ", text, flags=re.I) if "_" in text or "---" in text or "-(" in text else text
    text = text.replace("_", " ").replace("---", " - ")
    if text.count(" ") < text.count("-") or text.count(" ") < text.count("."):
        text = re.sub(r"(?<! )[-.](?! )", " ", text)
    text = " ".join(text.split()).strip(" -.")
    out: dict[str, str] = {}
    author = ""
    middle = re.match(rf"^([^\d()\[\]]{{2,40}}?)[ \-,]+[\(\[]?{_YEAR}[\)\]]?[ \-,:]+(.{{4,}})$", text)
    ending = re.match(rf"^(.{{4,}}?)\s*[\(\[]{_YEAR}[\)\]]$", text)
    if middle and len(middle[1].split()) <= 3:
        author, out["year"], text = middle[1].strip(" -,"), middle[2], middle[3]
    elif ending:
        text, out["year"] = ending[1], ending[2]
    if not author:
        left, dash, right = text.partition(" - ")
        if dash and right and 1 < len(left.split()) <= 4 and not re.search(r"\d", left):
            author, text = left.strip(), right.strip()
    text = text.strip(" -.,:")
    if text and text == text.lower():
        text = text[0].upper() + text[1:]
    if text and text != title and not re.fullmatch(r"[\d \-Xx]+", text):
        out["title"] = text
    if author:
        out["author"] = author.title() if author == author.lower() else author
    return out


def tidy_changes(conn: sqlite3.Connection, uids: list[str]) -> dict[str, dict[str, str]]:
    """What tidying would change: the title, and an author or year only where the entry has none."""
    changes: dict[str, dict[str, str]] = {}
    for uid in uids:
        current = row_of(conn, uid)
        if current is None or not looks_like_filename(current["title"]):
            continue
        found = tidy(current["title"])
        picked = {k: v for k, v in found.items() if k == "title" or not current[k]}
        if picked:
            changes[uid] = picked
    return changes


def swap_changes(conn: sqlite3.Connection, uids: list[str]) -> dict[str, dict[str, str]]:
    changes: dict[str, dict[str, str]] = {}
    for uid in uids:
        current = row_of(conn, uid)
        if current and current["author"] and current["title"]:
            changes[uid] = {"title": current["author"], "author": current["title"]}
    return changes
