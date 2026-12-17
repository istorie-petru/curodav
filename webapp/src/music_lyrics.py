"""Lyrics of a track: from files beside it, then from its tags, then, only when the user switched it on, from LRCLIB.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

The online source receives the artist, title, album and length of the track and nothing else. What is found (or that
nothing was) is kept, so a track is asked about once. Music files are never changed.
"""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from . import db, media_metadata, music, music_brainz
from .log import get_logger

log = get_logger("media")

SETTING = "music_lyrics_online"
SERVICE = "https://lrclib.net/api"
AGENT = {"User-Agent": "Curodav (self-hosted music library)"}
MAX_BYTES = 512 * 1024
SYNCED = re.compile(r"^\s*\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]", re.M)
STAMP = re.compile(r"^\s*\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\] ?", re.M)
EXTRAS = re.compile(r"\s*(?:[(\[][^)\]]*(?:remaster|live|version|edit|feat|mono|stereo|bonus)[^)\]]*[)\]]|-\s[^-]*(?:remaster|live|version|edit|mono|stereo)[^-]*$)", re.I)
TIMED_WITHIN = 8  # seconds
TIMEOUT = 15  # a search can be slow
PATIENCE = 20  # seconds spent asking again before a request counts as unanswered
GAP = 0.3  # between two requests
_lock = threading.Lock()
_last = [0.0]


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


def _call(path: str, query: dict[str, Any]) -> Any:
    """LRCLIB's answer; [] when it has none or refuses the question, None when it could not be reached."""
    def ask() -> Any:
        with _lock:
            time.sleep(max(0.0, GAP - (time.monotonic() - _last[0])))
            _last[0] = time.monotonic()
        return media_metadata._json(f"{SERVICE}/{path}?{urlencode(query)}", headers=AGENT, timeout=TIMEOUT)

    try:
        return media_metadata.patiently(ask, PATIENCE, pause=2)
    except media_metadata.LookupError_ as exc:
        if exc.status in (400, 404):
            return []
        log.warning("LRCLIB did not answer: %s", exc)
        return None


def _texts(found: dict[str, Any]) -> tuple[str, str]:
    return str(found.get("syncedLyrics") or "")[:MAX_BYTES], str(found.get("plainLyrics") or "")[:MAX_BYTES]


def _plain_title(title: str) -> str:
    """The title without what a release added to it ("(Remastered 2011)", "- Live", "[feat. ...]")."""
    return EXTRAS.sub("", title).strip() or title


class _Silent(Exception):
    pass


def search(artist: str, title: str) -> tuple[list[dict[str, Any]] | None, tuple[str, ...] | None]:
    """LRCLIB's results that hold words, asked again without marks when there are none. None when it could not be reached;
    the second value is the stripped artist and title when they were asked."""
    def ask(who: str, what: str) -> list[dict[str, Any]]:
        found = _call("search", {"artist_name": who, "track_name": what})
        if found is None:
            raise _Silent
        return [r for r in found if isinstance(r, dict) and any(_texts(r))] if isinstance(found, list) else []

    try:
        return music_brainz.retried(ask, artist, _plain_title(title))
    except _Silent:
        return None, None


def _ask(track: dict[str, Any]) -> tuple[str, str] | None:
    """LRCLIB's lyrics; ("", "") when it has none, None when it could not be reached. The exact record is asked first; it needs
    the same album and length, so otherwise the song is searched by artist and title."""
    length = int(round(track["duration"] or 0))
    exact = {"artist_name": track["artist"], "track_name": track["title"], "album_name": track["album"], "duration": length}
    found = _call("get", exact) if 1 <= length <= 3600 else []  # LRCLIB refuses other lengths
    if found is None:
        return None
    if isinstance(found, dict) and any(_texts(found)):
        return _texts(found)
    usable, _ = search(track["artist"], track["title"])
    if usable is None:
        return None
    if not usable:
        return "", ""

    def distance(r: dict[str, Any]) -> float:
        return abs(float(r.get("duration") or 0) - length) if length else 0.0

    # Timed lines only fit a recording of about the same length; the words fit any.
    timed = [r for r in usable if _texts(r)[0] and distance(r) <= TIMED_WITHIN]
    if timed:
        return _texts(min(timed, key=distance))
    synced, plain = _texts(min(usable, key=distance))
    return "", plain or STAMP.sub("", synced).strip()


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
    keep(conn, rel, result["synced"], result["plain"])
    return result


def keep(conn: sqlite3.Connection, rel: str, synced: str, plain: str) -> None:
    """Remembers an answer; two empty texts mean the service had nothing."""
    conn.execute("INSERT OR REPLACE INTO music_lyrics (path, synced, plain, source, at) VALUES (?, ?, ?, ?, ?)",
                 (rel, synced, plain, "LRCLIB" if synced or plain else "", datetime.now(timezone.utc).isoformat(timespec="seconds")))
    if synced or plain:  # new words may tell the song's language
        root = music.folder() or music.place()
        conn.execute("UPDATE music_tracks SET filled_mtime = 0 WHERE path = ?", (str(root / rel),))
    conn.commit()
