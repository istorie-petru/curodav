"""Captures search: one box that finds places, albums, folders, file names, dates and cameras, and the filters a chosen suggestion
or a filter chip becomes (photos or videos, a date range, a place, a camera, an album, a folder, favourites, a shape, free text).

Filters are combined with AND into one condition on captures_items, so the timeline pages, counts and the viewer stay the same.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

import re
import sqlite3
from calendar import monthrange
from typing import Any
from urllib.parse import quote, urlencode

from . import captures_albums, captures_timeline

SHOWN = captures_timeline.SHOWN
SHAPES = captures_albums.ORIENTATIONS
KEYS = ("q", "kind", "place", "camera", "album", "folder", "name", "favourites", "shape", "from", "to")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like(value: str) -> str:
    return "%" + escape(value) + "%"


def clean(raw: dict[str, Any]) -> dict[str, Any]:
    """The filters that are set, each checked. Raises ValueError naming the one that is wrong."""
    out: dict[str, Any] = {}
    for key in ("q", "place", "camera", "album", "folder", "name"):
        value = str(raw.get(key) or "").strip()[:200]
        if value:
            out[key] = value
    if raw.get("kind"):
        if raw["kind"] not in ("photo", "video"):
            raise ValueError("Show photos or videos")
        out["kind"] = raw["kind"]
    if raw.get("shape"):
        if raw["shape"] not in SHAPES:
            raise ValueError("A shape is landscape, portrait, square, wide or skyscraper")
        out["shape"] = raw["shape"]
    if raw.get("favourites") in (True, 1, "1", "true", "yes"):
        out["favourites"] = True
    for key in ("from", "to"):
        day = str(raw.get(key) or "").strip()
        if day:
            if not _DAY.match(day):
                raise ValueError("A date is written as YYYY-MM-DD")
            out[key] = day
    if out.get("from") and out.get("to") and out["from"] > out["to"]:
        raise ValueError("The first date comes after the last one")
    if "folder" in out:
        out["folder"] = folder_path(out["folder"])
    return out


def folder_path(text: str) -> str:
    """A folder inside Photos as `a/b`, with no way out of it."""
    parts = [p for p in text.replace("\\", "/").split("/") if p and p != "."]
    if any(p == ".." or p.startswith(".") for p in parts):
        raise ValueError("No such folder")
    return "/".join(parts)


def where(conn: sqlite3.Connection, filters: dict[str, Any]) -> tuple[str, list[Any]] | None:
    """The filters as one condition, or None when there are none."""
    parts: list[tuple[str, list[Any]]] = []
    if filters.get("q"):
        text = _like(filters["q"])
        parts.append(("(path LIKE ? ESCAPE '\\' OR place LIKE ? ESCAPE '\\' OR camera LIKE ? ESCAPE '\\')", [text, text, text]))
    if filters.get("kind"):
        parts.append(("kind = ?", [filters["kind"]]))
    if filters.get("place"):
        parts.append(("place = ?", [filters["place"]]))
    if filters.get("camera"):
        parts.append(("camera = ?", [filters["camera"]]))
    if filters.get("album"):
        parts.append(captures_albums.scope(conn, filters["album"]))
    if filters.get("folder"):
        parts.append(("path LIKE ? ESCAPE '\\'", [escape(filters["folder"]) + "/%"]))
    if filters.get("name"):
        parts.append(("(path = ? OR path LIKE ? ESCAPE '\\')", [filters["name"], "%/" + escape(filters["name"])]))
    if filters.get("favourites"):
        parts.append(("favourite = 1", []))
    if filters.get("shape"):
        sql, args = captures_albums.rules_where({"orientation": filters["shape"]})
        parts.append((sql, args))
    if filters.get("from"):
        parts.append(("taken_day >= ?", [filters["from"]]))
    if filters.get("to"):
        parts.append(("taken_day <= ?", [filters["to"]]))
    if not parts:
        return None
    return "(" + " AND ".join(sql for sql, _ in parts) + ")", [a for _, args in parts for a in args]


def count(conn: sqlite3.Connection, scope: tuple[str, list[Any]]) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM captures_items WHERE {SHOWN} AND {scope[0]}", scope[1]).fetchone()[0]  # noqa: S608


def dates(text: str) -> list[dict[str, str]]:
    """What a date typed in words means: "march 2025", "mar 2025", "2025-03", "2025", or a month alone (this and the last years
    are left to the caller). Each is `{label, from, to}`."""
    words = text.lower().replace(",", " ").split()
    month = year = None
    for word in words:
        if re.fullmatch(r"\d{4}", word):
            year = int(word)
        elif m := re.fullmatch(r"(\d{4})-(\d{1,2})", word):
            year, month = int(m.group(1)), int(m.group(2))
        elif len(word) >= 3:
            month = next((i + 1 for i, name in enumerate(MONTHS) if name.startswith(word)), month)
    if year is None or not 1800 <= year <= 2200 or (month is not None and not 1 <= month <= 12):
        return []
    if month is None:
        return [{"label": str(year), "from": f"{year}-01-01", "to": f"{year}-12-31"}]
    last = monthrange(year, month)[1]
    return [{"label": f"{MONTHS[month - 1].title()} {year}", "from": f"{year}-{month:02d}-01", "to": f"{year}-{month:02d}-{last:02d}"}]


def _month_alone(conn: sqlite3.Connection, text: str) -> list[dict[str, str]]:
    """A month name with no year: that month in each year that has pictures in it, newest first."""
    word = text.strip().lower()
    if len(word) < 3 or not word.isalpha():
        return []
    month = next((i + 1 for i, name in enumerate(MONTHS) if name.startswith(word)), None)
    if month is None:
        return []
    years = [r[0] for r in conn.execute(f"SELECT DISTINCT substr(taken_day, 1, 4) FROM captures_items WHERE {SHOWN} AND substr(taken_day, 6, 2) = ? ORDER BY 1 DESC LIMIT 4",  # noqa: S608
                                        (f"{month:02d}",))]
    return [d for y in years if y.isdigit() for d in dates(f"{MONTHS[month - 1]} {y}")]


def suggest(conn: sqlite3.Connection, text: str, limit: int = 5) -> list[dict[str, Any]]:
    """Suggestions for what is typed, grouped by kind; each entry carries the filter it becomes."""
    text = text.strip()[:100]
    if not text:
        return []
    like = _like(text)
    groups: list[dict[str, Any]] = []

    def add(kind: str, title: str, entries: list[dict[str, Any]]) -> None:
        if entries:
            groups.append({"kind": kind, "title": title, "entries": entries[:limit]})

    found = dates(text) or _month_alone(conn, text)
    add("date", "Dates", [{"label": d["label"], "filter": {"from": d["from"], "to": d["to"]}, "count": count(conn, ("taken_day BETWEEN ? AND ?", [d["from"], d["to"]]))}
                         for d in found])
    rows = conn.execute(f"SELECT place, COUNT(*) AS n FROM captures_items WHERE {SHOWN} AND place LIKE ? ESCAPE '\\' GROUP BY place ORDER BY n DESC, place LIMIT ?",  # noqa: S608
                        (like, limit)).fetchall()
    add("place", "Places", [{"label": r["place"], "filter": {"place": r["place"]}, "count": r["n"]} for r in rows])
    albums = [a for a in captures_albums.list_albums(conn) if text.lower() in a["name"].lower()]
    add("album", "Albums", [{"label": a["name"], "filter": {"album": a["uid"]}, "count": a["count"], "auto": a["kind"] == "auto", "cover": a["cover"]} for a in albums])
    folders: dict[str, int] = {}
    for r in conn.execute(f"SELECT path FROM captures_items WHERE {SHOWN} AND path LIKE ? ESCAPE '\\'", (like,)):  # noqa: S608
        parts = r["path"].split("/")[:-1]
        for i in range(len(parts)):
            if text.lower() in parts[i].lower():
                key = "/".join(parts[: i + 1])
                folders[key] = folders.get(key, 0) + 1
    add("folder", "Folders", [{"label": path, "filter": {"folder": path}, "count": n} for path, n in sorted(folders.items(), key=lambda f: (-f[1], f[0]))])
    rows = conn.execute(f"SELECT uid, path FROM captures_items WHERE {SHOWN} AND path LIKE ? ESCAPE '\\' ORDER BY taken_at DESC LIMIT 200", (like,)).fetchall()  # noqa: S608
    names = [r for r in rows if text.lower() in r["path"].rsplit("/", 1)[-1].lower()][:limit]
    add("file", "File names", [{"label": r["path"].rsplit("/", 1)[-1], "filter": {"name": r["path"].rsplit("/", 1)[-1]}, "uid": r["uid"]} for r in names])
    rows = conn.execute(f"SELECT camera, COUNT(*) AS n FROM captures_items WHERE {SHOWN} AND camera LIKE ? ESCAPE '\\' GROUP BY camera ORDER BY n DESC LIMIT ?",  # noqa: S608
                        (like, limit)).fetchall()
    add("camera", "Cameras", [{"label": r["camera"], "filter": {"camera": r["camera"]}, "count": r["n"]} for r in rows])
    kinds = [(k, label) for k, label in (("photo", "Photos"), ("video", "Videos")) if label.lower().startswith(text.lower())]
    add("kind", "Type", [{"label": label, "filter": {"kind": k}} for k, label in kinds])
    return groups


def choices(conn: sqlite3.Connection) -> dict[str, Any]:
    """What the filter chips offer: the albums' choices plus the albums themselves."""
    return {**captures_albums.choices(conn), "albums": [{"uid": a["uid"], "name": a["name"], "auto": a["kind"] == "auto"} for a in captures_albums.list_albums(conn)]}


def hits(conn: sqlite3.Connection, text: str, limit: int = 5) -> list[dict[str, str]]:
    """The main app's search (Ctrl-K, the API and MCP): the suggestions as links into Captures, each opening the timeline with that
    filter, an album or a folder."""
    out = []
    for group in suggest(conn, text, limit):
        if group["kind"] == "kind":
            continue
        for e in group["entries"]:
            if group["kind"] == "album":
                url = "/captures#/album/" + quote(e["filter"]["album"])
            elif group["kind"] == "folder":
                url = "/captures#/folders/" + "/".join(quote(p) for p in e["filter"]["folder"].split("/"))
            else:
                url = "/captures#/?" + urlencode(e["filter"])
            count = f" · {e['count']} item{'s' if e.get('count') != 1 else ''}" if "count" in e else ""
            out.append({"title": e["label"], "url": url, "subtitle": "Captures · " + group["title"].rstrip("s").replace("File name", "File") + count,
                        "kind": group["kind"], "uid": e.get("uid", "")})
    return out[:limit * 2]
