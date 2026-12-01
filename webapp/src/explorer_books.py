"""The explorer's book folder: one row per book with the details being edited, narrowed by what is missing."""

from __future__ import annotations

import sqlite3
from typing import Any

from . import db, library_edit, media

PAGE = 200
SORTS = (("", "Added"), ("title", "Name"), ("author", "Author"), ("year", "Year"))
FOLDER = "library:type:book"


def is_book_folder(folder: str, kind: str) -> bool:
    return folder == FOLDER or (not folder and kind == "book")


def readable(conn: sqlite3.Connection) -> dict[str, str]:
    """{entry: edition} for every entry that has a file to open."""
    out: dict[str, str] = {}
    for r in conn.execute("SELECT citation_uid, uid FROM citation_editions WHERE file_name != '' OR calibre_formats != '' ORDER BY year, created_at, uid"):
        out.setdefault(r[0], r[1])
    return out


def read_url(files: dict[str, str], uid: str) -> str:
    return f"/library/{uid}/read?edition={files[uid]}" if uid in files else ""


def listing(conn: sqlite3.Connection, space: str, query: str, sort: str, statuses: list[str], missing: list[str], limit: int) -> dict[str, Any]:
    """{items, total, counts}: the books of the folder, and how many of them lack each thing (before that filter)."""
    editions = library_edit.first_editions(conn)
    files = readable(conn)
    needle = query.strip().lower()
    found = []
    for c in db.list_citations(conn):
        if c["type"] != "book" or (space and (c.get("space") or "").lower() != ("" if space == "~" else space.lower())):
            continue
        e = editions.get(c["uid"], {})
        row = library_edit.row(c, e)
        if needle and not all(w in " ".join((row["title"], row["author"], row["year"], row["publisher"], row["series"], row["isbn"])).lower() for w in needle.split()):
            continue
        if statuses and (row["status"] or "none") not in statuses:
            continue
        found.append((c, row, library_edit.missing_of(c, e)))
    counts = {key: sum(1 for f in found if key in f[2]) for key, _ in library_edit.MISSING}
    if missing:
        found = [f for f in found if set(missing) <= set(f[2])]
    if sort in ("title", "author", "year"):
        found.sort(key=lambda f: (not f[1][sort], f[1][sort].casefold(), f[1]["title"].casefold()))
    else:
        found.sort(key=lambda f: f[0].get("created_at") or "", reverse=True)
    items = []
    for c, row, _ in found[:limit]:
        items.append({"type": "entry", "uid": c["uid"], "title": row["title"] or "Untitled", "row": row, "cover": row["cover"], "icon": "book-open", "color": "teal",
                      "sub": " · ".join(x for x in (row["author"], row["year"]) if x), "tags": [], "updated": c.get("updated_at") or "", "open_url": f"/library/{c['uid']}",
                      "read": read_url(files, c["uid"]), "progress": media.status_label(row["status"], "read") if row["status"] in media.STATUS_KEYS else ""})
    return {"items": items, "total": len(found), "counts": counts}
