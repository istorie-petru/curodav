"""The explorer's book folder: one row per book with the details being edited, narrowed by what is missing."""

from __future__ import annotations
from . import i18n

import sqlite3
from typing import Any

from . import db, library_edit, media
from .explorer import STATUS_COLORS

PAGE = 200
SORTS = (("", "Added"), ("title", i18n.N_("Name")), ("author", "Author"), ("year", "Year"))
PREFIX = "library:type:"
ALL = "*"


def table_type(folder: str, kind: str) -> str:
    """The entry type a folder shows as the editable table with the bulk bar: every Library type folder (books, films, series, web pages ...)."""
    if folder == "library":
        return ALL  # the Library itself: every entry, whatever its type
    if folder.startswith(PREFIX):
        return folder[len(PREFIX):]
    return kind if not folder else ""


def readable(conn: sqlite3.Connection) -> dict[str, str]:
    """{entry: edition} for every entry that has a file to open."""
    out: dict[str, str] = {}
    for r in conn.execute("SELECT citation_uid, uid FROM citation_editions WHERE file_name != '' OR calibre_formats != '' ORDER BY year, created_at, uid"):
        out.setdefault(r[0], r[1])
    return out


def read_url(files: dict[str, str], uid: str) -> str:
    return f"/library/{uid}/read?edition={files[uid]}" if uid in files else ""


def listing(conn: sqlite3.Connection, entry_type: str, space: str, query: str, sort: str, statuses: list[str], missing: list[str], limit: int, types: list[str] | None = None) -> dict[str, Any]:
    """{items, total, counts}: the entries of the type, and how many of them lack each thing (before that filter)."""
    editions = library_edit.first_editions(conn)
    files = readable(conn)
    needle = query.strip().lower()
    found = []
    for c in db.list_citations(conn):
        if (entry_type != ALL and c["type"] != entry_type) or (types and c["type"] not in types) or (space and (c.get("space") or "").lower() != ("" if space == "~" else space.lower())):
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
    mixed = len({f[0]["type"] for f in found}) > 1
    items = []
    for c, row, _ in found[:limit]:
        kind = db.kind_of(conn, c["type"])
        fields = media.fields_of(c["type"])
        detail = media.DETAIL.get(c["type"], "")
        items.append({"type": "entry", "uid": c["uid"], "title": row["title"] or "Untitled", "row": row, "cover": row["cover"], "icon": kind.icon, "color": "teal",
                      "sub": " · ".join(x for x in (row["author"], row["year"]) if x), "tags": list(c.get("keywords") or []), "updated": c.get("updated_at") or "", "open_url": f"/plack?open={c['uid']}",
                      "read": read_url(files, c["uid"]), "progress": media.status_label(row["status"], kind.verb) if row["status"] in media.STATUS_KEYS else "",
                      "fields": fields, "kind_name": kind.name, "author_label": media.author_label(c["type"]), "detail": detail, "detail_value": row.get(detail, "") if detail else "",
                      "status_label": media.status_label(row["status"], kind.verb) if row["status"] in media.STATUS_KEYS else "", "status_color": STATUS_COLORS.get(row["status"] or "", "gray")})
    one = next(iter({f[0]["type"] for f in found}), "")
    columns = {"mixed": mixed, "author": "By" if mixed else media.author_label(one), "detail": "Details" if mixed else media.DETAIL_LABELS.get(media.DETAIL.get(one, ""), "")}
    return {"items": items, "total": len(found), "counts": counts, "columns": columns, "types_present": sorted({f[0]["type"] for f in found})}
