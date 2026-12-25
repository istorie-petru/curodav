"""Plack's collections (István 2026-12-17), in the sidebar where Series were, like Calibre's shelves and Sound's playlists.

A collection is hand-picked (its entries in the order they were put there) or smart: rules pick from the library each time
it is shown, so it never needs looking after. An entry can be in many collections; deleting a collection leaves its entries.
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from typing import Any

from . import db

MOST = 5000
VIEWS = {"books": lambda t: t not in ("manga", "comic", "film", "tv", "anime", "game"), "comics": lambda t: t in ("manga", "comic"),
         "shows": lambda t: t in ("film", "tv", "anime")}
STATUSES = ("planned", "current", "finished", "paused", "dropped", "none")
ORDERS = ("added", "title", "year", "rating", "recent")
RULES = ("view", "genre", "status", "author", "year_from", "year_to", "order", "limit")


def _rules(value: Any) -> str:
    """Rules as stored: only known keys with sensible values; "" when nothing is left (then the collection is hand-picked)."""
    if not value:
        return ""
    if not isinstance(value, dict):
        raise ValueError("Rules are a set of named values")
    out: dict[str, Any] = {}
    for key, v in value.items():
        if key not in RULES:
            raise ValueError(f"Unknown rule {key}")
        if v in (None, "", 0):
            continue
        if key == "view" and v not in VIEWS:
            raise ValueError("Pick Books, Comics or Shows")
        if key == "status" and v not in STATUSES:
            raise ValueError("Unknown status")
        if key == "order" and v not in ORDERS:
            raise ValueError("Unknown order")
        if key in ("year_from", "year_to", "limit"):
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ValueError(f"{key} must be a number") from None
            if v < 0:
                raise ValueError(f"{key} must be a number")
        else:
            v = " ".join(str(v).split())[:200]
        out[key] = v
    return json.dumps(out, ensure_ascii=False, sort_keys=True) if out else ""


def _year(item: dict[str, Any]) -> int:
    text = str(item.get("year") or "")[:4]
    return int(text) if text.isdigit() else 0


def matching(items: list[dict[str, Any]], rules: dict[str, Any]) -> list[str]:
    """The uids a smart collection's rules pick from the library items (plack_web.library), in its order."""
    fold = str.casefold
    found = []
    for i in items:
        if rules.get("view") and not VIEWS[rules["view"]](i.get("type") or ""):
            continue
        if rules.get("genre") and fold(rules["genre"]) not in {fold(g) for g in i.get("genres") or []}:
            continue
        status = i.get("status") or "none"
        if rules.get("status") and status != rules["status"]:
            continue
        if rules.get("author") and not any(fold(rules["author"]) in fold(a) for a in i.get("authors") or []):
            continue
        year = _year(i)
        if (rules.get("year_from") and year < rules["year_from"]) or (rules.get("year_to") and (not year or year > rules["year_to"])):
            continue
        found.append(i)
    order = rules.get("order") or "added"
    keys = {"added": lambda i: i.get("added_at") or "", "title": lambda i: fold(i.get("title") or ""), "year": _year,
            "rating": lambda i: i.get("score") or 0, "recent": lambda i: i.get("read_at") or i.get("updated_at") or ""}
    found.sort(key=keys[order], reverse=order in ("added", "rating", "recent"))
    limit = rules.get("limit") or MOST
    return [i["uid"] for i in found[:limit]]


def listing(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every collection with its entries' uids, worked out now for smart ones; uids no longer in the library left out."""
    known = {i["uid"] for i in items}
    out = []
    for c in db.plack_collections(conn):
        rules = json.loads(c["rules_json"]) if c["rules_json"] else None
        entries = matching(items, rules) if rules else [u for u in c["entries"] if u in known]
        out.append({"uid": c["uid"], "name": c["name"], "description": c["description"], "icon": c.get("icon") or "", "rules": rules, "entries": entries,
                    "created_at": c.get("created_at") or "",  # the sidebar shows the five newest
                    "picture": f"/api/v1/media/collections/{c['uid']}/picture?v={c['picture_at']}" if c["has_picture"] else ""})
    return out


def _live(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    c = db.plack_collection(conn, uid)
    if c is None:
        raise KeyError(uid)
    return c


def save(conn: sqlite3.Connection, body: dict[str, Any], uid: str = "") -> dict[str, Any]:
    """Makes a collection (no uid) or changes the fields given: name, description, rules ({} or null: hand-picked again),
    entries (a hand-picked one's whole list, in order)."""
    unknown = [k for k in body if k not in ("name", "description", "icon", "rules", "entries")]
    if unknown:
        raise ValueError(f"A collection has no {', '.join(unknown)}")
    smart_now = bool(_live(conn, uid)["rules_json"]) if uid else False
    fields: dict[str, Any] = {}
    if "name" in body or not uid:
        name = " ".join(str(body.get("name") or "").split())[:200]
        if not name:
            raise ValueError("A collection needs a name")
        fields["name"] = name
    if "description" in body:
        fields["description"] = str(body["description"] or "").strip()[:2000]
    if "icon" in body:
        icon = str(body["icon"] or "").strip()
        if icon and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", icon[:60]):
            raise ValueError("Pick an icon from the list")
        fields["icon"] = icon[:60]
    if "rules" in body:
        fields["rules_json"] = _rules(body["rules"])
    entries = None
    if "entries" in body:  # checked before anything is written, so a refused list leaves no half-made collection
        if (fields["rules_json"] if "rules" in body else smart_now):
            raise ValueError("A collection that fills itself takes no entries by hand")
        entries = _entries(conn, body["entries"])
    uid = uid or str(uuid.uuid4())
    db.save_plack_collection(conn, uid, fields)
    if entries is not None:
        db.set_plack_collection_entries(conn, uid, entries)
    return {"uid": uid}


def _entries(conn: sqlite3.Connection, uids: Any) -> list[str]:
    out = list(dict.fromkeys(str(u) for u in uids or []))[:MOST]
    for u in out:
        if db.get_citation_raw(conn, u) is None:
            raise KeyError(u)
    return out


def add(conn: sqlite3.Connection, uid: str, entries: list[str]) -> dict[str, Any]:
    """Puts entries at the end of a hand-picked collection; ones already there stay where they are."""
    c = _live(conn, uid)
    if c["rules_json"]:
        raise ValueError("A collection that fills itself takes no entries by hand")
    new = [e for e in _entries(conn, entries) if e not in c["entries"]]
    db.set_plack_collection_entries(conn, uid, (c["entries"] + new)[:MOST])
    return {"uid": uid, "added": len(new)}


def remove(conn: sqlite3.Connection, uid: str, entries: list[str]) -> dict[str, Any]:
    c = _live(conn, uid)
    gone = set(entries or [])
    db.set_plack_collection_entries(conn, uid, [e for e in c["entries"] if e not in gone])
    return {"uid": uid}


def delete(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """The collection goes; its entries stay in the library."""
    _live(conn, uid)
    db.delete_plack_collection(conn, uid)
    return {"uid": uid}


def set_picture(conn: sqlite3.Connection, uid: str, data: bytes | None) -> dict[str, Any]:
    """A picture of the user's (square, from the crop editor), or none: then the page shows its first covers."""
    from . import uploads

    _live(conn, uid)
    if data and len(data) > 10 * 1024 * 1024:
        raise ValueError(uploads.too_large())
    if data and picture_type(data) is None:
        raise ValueError("The cover must be a PNG, JPEG, WebP or GIF picture")
    db.set_plack_collection_picture(conn, uid, data or None)
    return {"uid": uid}


def picture(conn: sqlite3.Connection, uid: str) -> bytes:
    data = db.plack_collection_picture(conn, uid)
    if not data:
        raise KeyError(uid)
    return data


def picture_type(data: bytes) -> str | None:
    """The picture's type by its first bytes; None for anything else (it is never served as a picture then)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None
