"""Films and episodes in the Videos folder, joined to the Library entries that track them, for phone apps (Plack).

A film file belongs to the film entry with the same title (and the same year when both have one); an episode belongs to the
series or anime entry named like its show. Finishing a film marks its entry finished; finishing an episode moves the
series' progress on to that episode, without ever moving it back.

Feature document: curodav-notes/documentation/features/media.md
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import api_library, video

SCREEN = ("film", "tv", "anime")


def _key(text: str) -> str:
    return " ".join("".join(ch if ch.isalnum() else " " for ch in (text or "").casefold()).split())


def _entries(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT uid, type, title, year, status, progress, progress_total, season FROM citations "
                                          "WHERE type IN (?, ?, ?)", SCREEN)]


def entry_for(item: dict[str, Any], entries: list[dict[str, Any]]) -> str:
    """The uid of the Library entry a video belongs to, or ""."""
    if item.get("kind") == "episode":
        name = _key(item.get("show") or "")
        found = [e for e in entries if e["type"] in ("tv", "anime") and _key(e["title"]) == name]
    else:
        name = _key(item.get("title") or "")
        found = [e for e in entries if e["type"] == "film" and _key(e["title"]) == name]
        year = str(item.get("year") or "")[:4]
        if year and len(found) > 1:
            found = [e for e in found if str(e.get("year") or "")[:4] == year] or found
    return found[0]["uid"] if len(found) == 1 else ""


def listing(conn: sqlite3.Connection, entry: str = "") -> list[dict[str, Any]]:
    """Every video with the uid of its entry; only those of one entry when `entry` is given."""
    entries = _entries(conn)
    out = []
    for item in video.listing(conn):
        item = {**item, "entry": entry_for(item, entries)}
        if not entry or item["entry"] == entry:
            out.append(item)
    return out


def one(conn: sqlite3.Connection, video_id: int) -> dict[str, Any]:
    item = next((v for v in listing(conn) if v["id"] == video_id), None)
    if item is None:
        raise KeyError(video_id)
    return item


def _mark_entry(conn: sqlite3.Connection, item: dict[str, Any]) -> None:
    uid = item.get("entry")
    if not uid:
        return
    entry = next((e for e in _entries(conn) if e["uid"] == uid), None)
    if entry is None:
        return
    if item["kind"] != "episode":
        if entry.get("status") != "finished":
            api_library.set_tracking(conn, uid=uid, status="finished")
        return
    season, episode = int(item.get("season") or 0), int(item.get("episode") or 0)
    current = int(entry.get("season") or 0)
    if season < current or (season == current and episode <= int(entry.get("progress") or 0)):
        return  # never moves back
    total = int(entry.get("progress_total") or 0)
    status = "finished" if total and episode >= total else "current"
    api_library.set_tracking(conn, uid=uid, season=season or None, progress=episode,
                             status=None if status == entry.get("status") else status)


def save_place(conn: sqlite3.Connection, video_id: int, position: float, duration: float) -> dict[str, Any]:
    """Keeps where playback stopped; a video played to its end counts as watched and moves its entry on."""
    before = one(conn, video_id)
    video.save_place(conn, video_id, position, duration)
    after = one(conn, video_id)
    if after["watched"] and not before["watched"]:
        _mark_entry(conn, after)
    return one(conn, video_id)


def set_watched(conn: sqlite3.Connection, video_id: int, watched: bool) -> dict[str, Any]:
    video.set_watched(conn, video_id, watched)
    after = one(conn, video_id)
    if watched:
        _mark_entry(conn, after)
    return after
