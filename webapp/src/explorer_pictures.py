"""The Library's Pictures folder: the collection brought over from Pineart, as pictures with a title and keywords.
Boards and the keyword graph stay out of the web page (features/library-metadata.md)."""

from __future__ import annotations

import sqlite3
from typing import Any

from . import art, art_edit

FOLDER = "pictures"
PAGE = 120


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM art_items WHERE deleted_at = '' AND version_of = '' AND crop_target = ''").fetchone()[0]


def _item(p: dict[str, Any]) -> dict[str, Any]:
    src = f"/explorer/pictures/{p['uid']}/image?v={p['version']}"
    return {"type": "picture", "uid": p["uid"], "title": p["title"] or "Untitled", "sub": ", ".join(p["tags"]), "tags": p["tags"], "icon": "image", "color": "teal",
            "cover": src + "&size=480", "large": src + "&size=1600", "full": src, "updated": p["added_at"], "open_url": f"/explorer/pictures/{p['uid']}/view",
            "width": p["width"], "height": p["height"], "progress": ""}


def listing(conn: sqlite3.Connection, query: str, sensitive: bool, limit: int) -> tuple[list[dict[str, Any]], int]:
    """Newest first; every word of the search has to be in the title or a keyword."""
    words = query.strip().lower().split()
    found = [p for p in art.items(conn, sensitive) if all(w in " ".join([p["title"], *p["tags"]]).lower() for w in words)]
    return [_item(p) for p in found[:limit]], len(found)


def info(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    p = next((p for p in art.items(conn, True) if p["uid"] == uid), None)
    if p is None:
        return None
    return {**_item(p), "keywords": ", ".join(p["tags"]), "source": p["source_url"], "size": f"{p['width']} × {p['height']}", "added": p["added_at"][:10]}


def update_field(conn: sqlite3.Connection, uid: str, field: str, value: Any) -> None:
    if not isinstance(value, str):
        raise ValueError("That value is not text")
    if field == "title":
        art_edit.change_item(conn, uid, {"title": value})
    elif field == "keywords":
        art_edit.change_item(conn, uid, {"tags": [v.strip() for v in value.split(",") if v.strip()]})
    elif field == "source":
        if value.strip() and not value.strip().lower().startswith(("http://", "https://")):
            raise ValueError("A source is a web address")
        art_edit.change_item(conn, uid, {"source_url": value})
    else:
        raise ValueError(f"{field} cannot be edited here")
