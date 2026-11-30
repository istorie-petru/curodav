"""Lyrics of a track: from files beside it, then from its tags, then, only when the user switched it on, from LRCLIB.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

The online source receives the artist, title, album and length of the track and nothing else. What is found (or that
nothing was) is kept, so a track is asked about once. Music files are never changed.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from . import db, media_metadata

SETTING = "music_lyrics_online"
SERVICE = "https://lrclib.net/api/get"
AGENT = {"User-Agent": "Curodav (self-hosted music library)"}
MAX_BYTES = 512 * 1024
SYNCED = re.compile(r"^\s*\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]", re.M)


def online(conn: sqlite3.Connection) -> bool:
    return db.get_app_meta(conn, SETTING) == "1"


def set_online(conn: sqlite3.Connection, on: bool) -> None:
    db.set_app_meta(conn, SETTING, "1" if on else "")


def _split(text: str) -> tuple[str, str]:
    text = (text or "").strip()
    return (text, "") if SYNCED.search(text) else ("", text)


def _beside(path: Path) -> tuple[str, str] | None:
    for suffix in (".ttml", ".lrc", ".txt"):
        file = path.with_suffix(suffix)
        if file.is_file() and not file.is_symlink() and file.stat().st_size <= MAX_BYTES:
            text = file.read_text(encoding="utf-8-sig", errors="replace").strip()
            if text:
                return (text, "") if suffix == ".ttml" else _split(text)
    return None


def _tags(path: Path) -> tuple[str, str] | None:
    try:
        from . import music_tags

        synced, plain = music_tags.AudioFile(path).get_lyrics()
    except Exception:
        return None
    if synced and not SYNCED.search(synced):
        synced, plain = "", plain or synced
    return (synced, plain) if synced or plain else None


def _ask(track: dict[str, Any]) -> tuple[str, str] | None:
    """LRCLIB's answer; ("", "") when it has none, None when it could not be reached."""
    query = urlencode({"artist_name": track["artist"], "track_name": track["title"], "album_name": track["album"], "duration": int(round(track["duration"] or 0))})
    try:
        found = media_metadata._json(f"{SERVICE}?{query}", headers=AGENT)
    except media_metadata.LookupError_ as exc:
        return ("", "") if "404" in str(exc) else None
    if not isinstance(found, dict):
        return None
    return str(found.get("syncedLyrics") or "")[:MAX_BYTES], str(found.get("plainLyrics") or "")[:MAX_BYTES]


def find(conn: sqlite3.Connection, rel: str, path: Path, track: dict[str, Any], again: bool = False) -> dict[str, str]:
    local = _beside(path)
    if local:
        return {"synced": local[0], "plain": local[1], "source": "file"}
    tagged = _tags(path)
    if tagged:
        return {"synced": tagged[0], "plain": tagged[1], "source": "tags"}
    kept = conn.execute("SELECT synced, plain, source FROM music_lyrics WHERE path = ?", (rel,)).fetchone()
    if kept and not (again and not (kept["synced"] or kept["plain"])):
        return dict(kept)
    if not online(conn) or not (track["artist"] and track["title"]):
        return {"synced": "", "plain": "", "source": ""}
    answer = _ask(track)
    if answer is None:
        return {"synced": "", "plain": "", "source": ""}
    result = {"synced": answer[0], "plain": answer[1], "source": "LRCLIB" if any(answer) else ""}
    conn.execute("INSERT OR REPLACE INTO music_lyrics (path, synced, plain, source, at) VALUES (?, ?, ?, ?, ?)",
                 (rel, result["synced"], result["plain"], result["source"], datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()
    return result
