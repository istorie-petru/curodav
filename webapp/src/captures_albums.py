"""Captures albums: manual albums that list the items put in them, and auto albums that hold rules on what a picture says about itself
(when, where, with what camera, what kind) and show every item that matches, the way a Pineart saved-search board does.

An auto album is a query, never a copy: a picture that arrives later by upload or by the indexer is in it at once. Items taken out
of an auto album are kept in a short exclusion list. Deleting an album removes only the album; the pictures stay.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from . import captures_timeline

SHOWN = captures_timeline.SHOWN

KINDS = ("manual", "auto")
SORTS = ("newest", "oldest")
SEASONS = {"spring": (3, 4, 5), "summer": (6, 7, 8), "autumn": (9, 10, 11), "winter": (12, 1, 2)}
ORIENTATIONS = ("landscape", "portrait", "square", "wide", "skyscraper")
TEXT_RULES = ("place", "country", "camera", "path")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _text(value: object, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _number(value: object, name: str) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} is a number of seconds") from None
    if number < 0:
        raise ValueError(f"{name} cannot be below zero")
    return number


def clean_rules(raw: object) -> dict[str, Any]:
    """The rules as stored: only the ones that are set, each checked. Raises ValueError naming the rule that is wrong."""
    if not isinstance(raw, dict):
        raise ValueError("The rules are a set of named values")
    rules: dict[str, Any] = {"match": "any" if raw.get("match") == "any" else "all"}
    for key in ("date_from", "date_to"):
        day = _text(raw.get(key), 10)
        if day:
            if not _DAY.match(day):
                raise ValueError("A date is written as YYYY-MM-DD")
            rules[key] = day
    if rules.get("date_from") and rules.get("date_to") and rules["date_from"] > rules["date_to"]:
        raise ValueError("The first date comes after the last one")
    for key, low, high in (("year", 1800, 2200), ("month", 1, 12)):
        if raw.get(key) not in (None, "", 0):
            try:
                value = int(raw[key])
            except (TypeError, ValueError):
                raise ValueError(f"The {key} is a number") from None
            if not low <= value <= high:
                raise ValueError(f"No such {key}")
            rules[key] = value
    for key, allowed in (("season", tuple(SEASONS)), ("kind", ("photo", "video")), ("orientation", ORIENTATIONS), ("gps", ("yes", "no"))):
        value = _text(raw.get(key), 20)
        if value:
            if value not in allowed:
                raise ValueError(f"No such {key}: {value}")
            rules[key] = value
    for key in TEXT_RULES:
        value = _text(raw.get(key), 200)
        if value:
            rules[key] = value
    if raw.get("favourite") in (True, 1, "1", "true", "yes"):
        rules["favourite"] = True
    low, high = _number(raw.get("duration_min"), "The shortest length"), _number(raw.get("duration_max"), "The longest length")
    if low is not None and high is not None and low > high:
        raise ValueError("The shortest length is longer than the longest")
    if low is not None:
        rules["duration_min"] = low
    if high is not None:
        rules["duration_max"] = high
    return rules


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like(value: str) -> str:
    return "%" + _escape(value) + "%"


def rules_where(rules: dict[str, Any]) -> tuple[str, list[Any]]:
    """The rules as one SQL condition on captures_items. No rule matches nothing, so an empty auto album stays empty."""
    parts: list[tuple[str, list[Any]]] = []
    if rules.get("date_from"):
        parts.append(("taken_day >= ?", [rules["date_from"]]))
    if rules.get("date_to"):
        parts.append(("taken_day <= ?", [rules["date_to"]]))
    if rules.get("year"):
        parts.append(("substr(taken_day, 1, 4) = ?", [f"{rules['year']:04d}"]))
    if rules.get("month"):
        parts.append(("substr(taken_day, 6, 2) = ?", [f"{rules['month']:02d}"]))
    if rules.get("season"):
        months = [f"{m:02d}" for m in SEASONS[rules["season"]]]
        parts.append(("substr(taken_day, 6, 2) IN (?, ?, ?)", months))
    if rules.get("place"):
        parts.append(("place LIKE ? ESCAPE '\\'", [_like(rules["place"])]))
    if rules.get("country"):
        parts.append(("(place = ? COLLATE NOCASE OR place LIKE ? ESCAPE '\\')", [rules["country"], "%, " + _escape(rules["country"])]))
    if rules.get("camera"):
        parts.append(("camera LIKE ? ESCAPE '\\'", [_like(rules["camera"])]))
    if rules.get("path"):
        parts.append(("path LIKE ? ESCAPE '\\'", [_like(rules["path"])]))
    if rules.get("kind"):
        parts.append(("kind = ?", [rules["kind"]]))
    if rules.get("favourite"):
        parts.append(("favourite = 1", []))
    orientation = rules.get("orientation")
    if orientation == "landscape":
        parts.append(("width > height * 1.05", []))
    elif orientation == "portrait":
        parts.append(("height > width * 1.05", []))
    elif orientation == "square":
        parts.append(("width > 0 AND width <= height * 1.05 AND height <= width * 1.05", []))
    elif orientation == "wide":  # 20:9 or wider (Landscape takes these in too)
        parts.append(("height > 0 AND width * 9 >= height * 20", []))
    elif orientation == "skyscraper":  # 9:16 or taller (Portrait takes these in too)
        parts.append(("width > 0 AND height * 9 >= width * 16", []))
    if rules.get("gps") == "yes":
        parts.append(("lat IS NOT NULL", []))
    elif rules.get("gps") == "no":
        parts.append(("lat IS NULL", []))
    if rules.get("duration_min") is not None:
        parts.append(("(kind = 'video' AND duration >= ?)", [rules["duration_min"]]))
    if rules.get("duration_max") is not None:
        parts.append(("(kind = 'video' AND duration <= ?)", [rules["duration_max"]]))
    if not parts:
        return "0", []
    joiner = " OR " if rules.get("match") == "any" else " AND "
    return "(" + joiner.join(sql for sql, _ in parts) + ")", [a for _, args in parts for a in args]


def _row(conn: sqlite3.Connection, uid: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM captures_albums WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    return row


def scope(conn: sqlite3.Connection, uid: str) -> tuple[str, list[Any]]:
    """Which items an album shows, as a condition on captures_items (the shown filter is the caller's)."""
    row = _row(conn, uid)
    if row["kind"] == "manual":
        return "uid IN (SELECT item FROM captures_album_items WHERE album = ?)", [uid]
    where, args = rules_where(json.loads(row["rules"] or "{}"))
    return f"{where} AND uid NOT IN (SELECT item FROM captures_album_excluded WHERE album = ?)", [*args, uid]


def count_matching(conn: sqlite3.Connection, rules: dict[str, Any]) -> int:
    """How many shown items a set of rules matches: the live count while an auto album is being made."""
    where, args = rules_where(clean_rules(rules))
    return conn.execute(f"SELECT COUNT(*) FROM captures_items WHERE {SHOWN} AND {where}", args).fetchone()[0]  # noqa: S608


def _summary(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    where, args = scope(conn, row["uid"])
    order = "ASC" if row["sort"] == "oldest" else "DESC"
    stats = conn.execute(f"SELECT COUNT(*) AS count, MIN(taken_day) AS first, MAX(taken_day) AS last FROM captures_items WHERE {SHOWN} AND {where}", args).fetchone()  # noqa: S608
    cover = ""
    if row["cover"]:
        found = conn.execute(f"SELECT uid FROM captures_items WHERE {SHOWN} AND uid = ? AND {where}", [row["cover"], *args]).fetchone()  # noqa: S608
        cover = found["uid"] if found else ""
    if not cover:
        found = conn.execute(f"SELECT uid FROM captures_items WHERE {SHOWN} AND {where} ORDER BY taken_at {order}, uid {order} LIMIT 1", args).fetchone()  # noqa: S608
        cover = found["uid"] if found else ""
    return {"uid": row["uid"], "name": row["name"], "description": row["description"], "kind": row["kind"], "sort": row["sort"],
            "rules": json.loads(row["rules"] or "{}") if row["kind"] == "auto" else {}, "cover": cover, "cover_set": bool(row["cover"]),
            "count": stats["count"], "first": stats["first"] or "", "last": stats["last"] or "",
            "excluded": conn.execute("SELECT COUNT(*) FROM captures_album_excluded WHERE album = ?", (row["uid"],)).fetchone()[0],
            "created_at": row["created_at"], "pinned": bool(conn.execute("SELECT 1 FROM captures_album_pins WHERE album = ?", (row["uid"],)).fetchone())}


def list_albums(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM captures_albums ORDER BY position, name COLLATE NOCASE, uid").fetchall()
    return [_summary(conn, r) for r in rows]


def get(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    return _summary(conn, _row(conn, uid))


def save(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> str:
    """Makes an album (empty `uid`) or changes one: name, description, sort, cover and, for an auto album, its rules."""
    if not uid:
        kind = fields.get("kind", "manual")
        if kind not in KINDS:
            raise ValueError("An album is manual or auto")
        name = _text(fields.get("name"), 200)
        if not name:
            raise ValueError("An album needs a name")
        uid = str(uuid.uuid4())
        conn.execute("INSERT INTO captures_albums (uid, name, kind, position, created_at, updated_at) "
                     "VALUES (?, ?, ?, (SELECT COALESCE(MAX(position), 0) + 1 FROM captures_albums), ?, ?)", (uid, name, kind, _now(), _now()))
    row = _row(conn, uid)
    changes: dict[str, Any] = {}
    if "name" in fields:
        changes["name"] = _text(fields["name"], 200)
        if not changes["name"]:
            raise ValueError("An album needs a name")
    if "description" in fields:
        changes["description"] = _text(fields["description"], 2000)
    if "sort" in fields:
        if fields["sort"] not in SORTS:
            raise ValueError("An album is sorted newest or oldest first")
        changes["sort"] = fields["sort"]
    if "cover" in fields:
        changes["cover"] = _text(fields["cover"], 60)
    if "rules" in fields:
        if row["kind"] != "auto":
            raise ValueError("Only an auto album has rules")
        changes["rules"] = json.dumps(clean_rules(fields["rules"]), sort_keys=True)
    for column, value in changes.items():  # column names come from the fixed keys above
        conn.execute(f"UPDATE captures_albums SET {column} = ?, updated_at = ? WHERE uid = ?", (value, _now(), uid))  # noqa: S608
    conn.commit()
    return uid


def delete(conn: sqlite3.Connection, uid: str) -> None:
    """Removes the album and what it lists; never a picture or its file."""
    _row(conn, uid)
    for table, column in (("captures_album_items", "album"), ("captures_album_excluded", "album"), ("captures_album_pins", "album"), ("captures_albums", "uid")):
        conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (uid,))  # noqa: S608
    conn.commit()


def pin(conn: sqlite3.Connection, uid: str, pinned: bool = True) -> None:
    """Pins an album to the sidebar, or unpins it."""
    _row(conn, uid)
    if pinned:
        conn.execute("INSERT OR IGNORE INTO captures_album_pins (album, pinned_at) VALUES (?, ?)", (uid, _now()))
    else:
        conn.execute("DELETE FROM captures_album_pins WHERE album = ?", (uid,))
    conn.commit()


def sidebar(conn: sqlite3.Connection, newest: int = 5) -> list[dict[str, Any]]:
    """The albums the sidebar shows: the pinned ones, then the newest few that are not pinned."""
    albums = list_albums(conn)
    pinned = [a for a in albums if a["pinned"]]
    recent = sorted((a for a in albums if not a["pinned"]), key=lambda a: a["created_at"], reverse=True)[:newest]
    return [{k: a[k] for k in ("uid", "name", "kind", "count", "cover", "pinned")} for a in pinned + recent]


def change_items(conn: sqlite3.Connection, uid: str, add: list[str] | None = None, remove: list[str] | None = None) -> dict[str, int]:
    """Puts items in an album or takes them out. In an auto album, taking out excludes and adding back lifts the exclusion only."""
    row = _row(conn, uid)
    add, remove = [u for u in add or [] if isinstance(u, str)], [u for u in remove or [] if isinstance(u, str)]
    if len(add) + len(remove) > 5000:
        raise ValueError("Send up to 5000 items at a time")
    known = {r["uid"] for part in (add[i:i + 500] for i in range(0, len(add), 500))
             for r in conn.execute(f"SELECT uid FROM captures_items WHERE uid IN ({','.join('?' * len(part))})", part)}  # noqa: S608
    added = removed = 0
    if row["kind"] == "manual":
        for item in add:
            if item in known:
                added += conn.execute("INSERT OR IGNORE INTO captures_album_items (album, item, added_at) VALUES (?, ?, ?)", (uid, item, _now())).rowcount
        for item in remove:
            removed += conn.execute("DELETE FROM captures_album_items WHERE album = ? AND item = ?", (uid, item)).rowcount
    else:
        if any(item in known and not conn.execute("SELECT 1 FROM captures_album_excluded WHERE album = ? AND item = ?", (uid, item)).fetchone() for item in add):
            raise ValueError("An auto album fills itself from its rules")
        for item in add:
            added += conn.execute("DELETE FROM captures_album_excluded WHERE album = ? AND item = ?", (uid, item)).rowcount
        for item in remove:
            removed += conn.execute("INSERT OR IGNORE INTO captures_album_excluded (album, item) VALUES (?, ?)", (uid, item)).rowcount
    conn.execute("UPDATE captures_albums SET updated_at = ? WHERE uid = ?", (_now(), uid))
    conn.commit()
    return {"added": added, "removed": removed}


def restore_excluded(conn: sqlite3.Connection, uid: str) -> int:
    """Puts back everything taken out of an auto album."""
    _row(conn, uid)
    gone = conn.execute("DELETE FROM captures_album_excluded WHERE album = ?", (uid,)).rowcount
    conn.commit()
    return gone


def manual_albums_of(conn: sqlite3.Connection, item: str) -> list[str]:
    """The manual albums an item is in (the Add to album list ticks them)."""
    return [r["album"] for r in conn.execute("SELECT album FROM captures_album_items WHERE item = ?", (item,))]


def albums_of(conn: sqlite3.Connection, item: str) -> list[dict[str, str]]:
    """Every album an item shows in, manual or auto, by name: the phone's info sheet lists them."""
    found = []
    for row in conn.execute("SELECT * FROM captures_albums ORDER BY name COLLATE NOCASE"):
        where, args = scope(conn, row["uid"])
        if conn.execute(f"SELECT 1 FROM captures_items WHERE {SHOWN} AND uid = ? AND {where}", [item, *args]).fetchone():  # noqa: S608
            found.append({"uid": row["uid"], "name": row["name"], "kind": row["kind"]})
    return found


def choices(conn: sqlite3.Connection) -> dict[str, Any]:
    """What the rule builder offers to pick from: the years, countries, places and cameras the pictures have."""
    years = [r[0] for r in conn.execute(f"SELECT DISTINCT substr(taken_day, 1, 4) FROM captures_items WHERE {SHOWN} ORDER BY 1 DESC")]  # noqa: S608
    places = [r[0] for r in conn.execute(f"SELECT DISTINCT place FROM captures_items WHERE {SHOWN} AND place != '' ORDER BY place")]  # noqa: S608
    cameras = [r[0] for r in conn.execute(f"SELECT DISTINCT camera FROM captures_items WHERE {SHOWN} AND camera != '' ORDER BY camera COLLATE NOCASE")]  # noqa: S608
    countries = sorted({p.rsplit(", ", 1)[-1] for p in places})
    return {"years": [int(y) for y in years if y.isdigit()], "places": places, "countries": countries, "cameras": cameras}


def items(conn: sqlite3.Connection, uid: str, cursor: str = "", limit: int = 60) -> dict[str, Any]:
    """A page of an album, in the album's own order."""
    oldest = _row(conn, uid)["sort"] == "oldest"
    return captures_timeline.page(conn, cursor, limit, scope=scope(conn, uid), oldest_first=oldest)
