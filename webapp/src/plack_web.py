"""Curodav Plack in the browser: what its one page reads, put together from the phone's catalogue, the films and episodes on
the server, the status words of each kind and the rating scale.

Tracking is never finer than what the server holds (István 2026-12-13): a book shows how far it was read in the reader, a film
or series shows the episodes played from the server, and everything else shows its status only. So the web edits status and
rating, never typed page, episode or season counts.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import api_media, api_service, book_convert, book_reader, citation_formats, db, media, video, video_library

EDITABLE = ("status", "rating", "criteria")  # the only tracking the web changes


def _videos(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    if video.folder(conn) is None:
        return []
    video.scan(conn)
    return video_library.listing(conn)


def library(conn: sqlite3.Connection) -> dict[str, Any]:
    """Every entry with what the page shows on a cover or a row: `readable`, the `screen` summary of its server videos
    (count, watched, the next one to play and where it stopped) and the status words of its kind."""
    items = api_media.catalogue(conn)["items"]
    # What the reader opens (paged_source): its own formats, and what Calibre converts when the server has it.
    readable = set(book_reader.PAGED_FORMATS) | (set(book_convert.CONVERTIBLE) if book_convert.tools_available() else set())
    by_entry: dict[str, list[dict[str, Any]]] = {}
    for v in _videos(conn):
        if v["entry"]:
            by_entry.setdefault(v["entry"], []).append(v)
    for item in items:
        item["readable"] = any(f["format"].lower() in readable for f in item["files"])
        found = by_entry.get(item["uid"], [])
        if found:
            nxt = next((v for v in found if not v["watched"]), None)
            last = max((v["played_at"] for v in found if v["played_at"]), default="")
            item["screen"] = {"count": len(found), "watched": sum(1 for v in found if v["watched"]), "played_at": last,
                              "next": {"id": nxt["id"], "season": nxt["season"], "episode": nxt["episode"], "position": nxt["position"],
                                       "duration": nxt["duration"]} if nxt else None}
        else:
            item["screen"] = None
        # Counts typed by hand (or filled in by a lookup) stay out: they are not what the server holds.
        for name in ("progress", "progress_total"):
            item.pop(name, None)
    scale = db.rating_scale(conn)
    label, top, step = media.SCALES.get(scale, media.SCALES[media.DEFAULT_SCALE])
    words = {verb: dict(media.status_options(verb)) for verb in media.VERBS}
    return {"items": items, "words": words, "scale": {"key": scale, "label": label, "top": top, "step": step}}


def item(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """One entry for the right panel: its summary and details, the rating with its criteria, its videos and the reference."""
    c = db.get_citation_raw(conn, uid)
    if c is None:
        raise KeyError(uid)
    videos = [v for v in _videos(conn) if v["entry"] == uid]
    return {"uid": uid, "summary": c.get("summary") or c.get("abstract") or "", "publisher": c.get("publisher") or "",
            "url": c.get("url") or "", "started_on": c.get("started_on") or "", "finished_on": c.get("finished_on") or "",
            "rating": api_media.rating(conn, uid), "videos": videos, "reference": citation_formats.bibliography(c)}


def track(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Status, rating and criteria only; anything else is refused."""
    unknown = [k for k in body if k not in EDITABLE]
    if unknown:
        raise ValueError(f"Plack changes only status and rating, not {', '.join(unknown)}")
    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    api_media.track(conn, uid, body)
    return {"uid": uid, "rating": api_media.rating(conn, uid)}


def year(conn: sqlite3.Connection) -> dict[str, Any]:
    """This year's reading for the quiet line on Home: time read and books finished."""
    found = api_service.reading_stats(conn, "year")
    finished = found.get("finished") or {}
    return {"seconds": int(found.get("seconds") or 0), "finished": int(finished.get("total") if isinstance(finished, dict) else finished or 0)}
