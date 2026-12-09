"""Playlists in and out as M3U (taken from Forgesmith's playlist_export.py), so a playlist is not locked inside Curodav.

Export writes the extended form (#EXTM3U, #EXTINF with length and "Artist - Title") with each song's path relative to the
music folder, so the file works in any player when it sits in the music folder's top (synced folders included). Import
reads M3U and M3U8 from any player: a line is matched to a song by its path (absolute, relative, Windows or file://), by
the end of its path, then by the #EXTINF "Artist - Title"; what matches nothing is counted and listed, not kept.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from typing import Any
from urllib.parse import unquote

from . import music_listening

MAX_BYTES = 2 * 1024 * 1024


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").casefold()
    return " ".join("".join(c for c in text if c.isalnum() or c.isspace()).split())


def export(conn: sqlite3.Connection, uid: str) -> tuple[str, str]:
    """The playlist as (file name, M3U text)."""
    found = next((p for p in music_listening.playlists(conn) if p["uid"] == uid), None)
    if found is None:
        raise KeyError(uid)
    known = {t["path"]: t for t in music_listening.tracks(conn)}
    lines = ["#EXTM3U", f"#PLAYLIST:{found['name']}"]
    for path in found["tracks"]:
        t = known.get(path)
        if t is None:
            continue
        title = t["title"] or path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        lines += [f"#EXTINF:{int(t['duration'] or 0)},{t['artist'] + ' - ' if t['artist'] else ''}{title}", path]
    name = re.sub(r'[\\/:*?"<>|]+', " ", found["name"]).strip() or "Playlist"
    return f"{name}.m3u", "\n".join(lines) + "\n"


def parse(text: str) -> tuple[str, list[tuple[str, str]]]:
    """The playlist's own name (#PLAYLIST) and its entries as (path, "Artist - Title" or "")."""
    name, info, out = "", "", []
    for raw in text.lstrip("﻿").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.upper().startswith("#EXTINF:"):
                info = line.split(",", 1)[1].strip() if "," in line else ""
            elif line.upper().startswith("#PLAYLIST:"):
                name = line.split(":", 1)[1].strip()
            continue
        path = unquote(line[7:]) if line.lower().startswith("file://") else line
        out.append((path.replace("\\", "/"), info))
        info = ""
    return name, out


def match(entries: list[tuple[str, str]], tracks: list[dict[str, Any]]) -> list[str | None]:
    """The library path for each entry, or None."""
    by_path = {t["path"]: t["path"] for t in tracks}
    by_end: dict[tuple[str, ...], list[str]] = {}
    for t in tracks:
        parts = tuple(t["path"].casefold().split("/"))
        for n in range(1, len(parts) + 1):
            by_end.setdefault(parts[-n:], []).append(t["path"])
    by_name: dict[str, list[str]] = {}
    for t in tracks:
        if t["title"]:
            by_name.setdefault(_fold(f"{t['artist']} - {t['title']}"), []).append(t["path"])
            by_name.setdefault(_fold(t["title"]), []).append(t["path"])
    out: list[str | None] = []
    for path, info in entries:
        clean = path.lstrip("./") if path.startswith("./") else path
        hit = by_path.get(clean)
        if hit is None:
            parts = tuple(p for p in clean.casefold().split("/") if p)
            for n in range(len(parts), 0, -1):
                options = by_end.get(parts[-n:]) or []
                if len(options) == 1:
                    hit = options[0]
                    break
                if len(options) > 1 and n < len(parts):
                    break
        if hit is None and info:
            options = by_name.get(_fold(info)) or []
            hit = options[0] if len(options) == 1 else None
        out.append(hit)
    return out


def import_(conn: sqlite3.Connection, file_name: str, data: bytes) -> dict[str, Any]:
    """A new playlist from an M3U file: its uid, how many songs were found and the ones that were not."""
    if len(data) > MAX_BYTES:
        raise ValueError("The playlist file is over 2 MB")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    own, entries = parse(text)
    if not entries:
        raise ValueError("No songs in this playlist file")
    paths = match(entries, music_listening.tracks(conn))
    kept = list(dict.fromkeys(p for p in paths if p))
    if not kept:
        raise ValueError("None of the playlist's songs are in your music")
    name = own or re.sub(r"\.m3u8?$", "", file_name.rsplit("/", 1)[-1], flags=re.I).strip() or "Imported playlist"
    uid = music_listening.save_playlist(conn, {"name": name, "tracks": kept})
    missing = [info or path.rsplit("/", 1)[-1] for (path, info), p in zip(entries, paths) if not p]
    return {"uid": uid, "name": name, "found": len(kept), "missing": missing[:50], "missing_count": len(missing)}
