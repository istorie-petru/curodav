"""Adding one song to the music from Sound's Add a song window. The file waits outside the music folder while its
details are checked; Add writes them into the file and moves it to its place (Library care's folder and file name
patterns), so a half-sent or abandoned song never shows in the music or reaches a Syncthing peer.

Feature document: curodav-notes/documentation/features/web-sound.md
"""

from __future__ import annotations

import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from . import music, music_care, music_fill, music_listening, uploads
from .log import get_logger

logger = get_logger(__name__)
_TOKEN = re.compile(r"^[0-9a-f]{32}$")
KEEP_HOURS = 24  # a song read but never added is dropped after this


def waiting_room() -> Path:
    """Beside the music folder, as the bin is, so nothing scans or syncs a song before it is added."""
    path = music.place().parent / "MusicIncoming"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sweep(folder: Path) -> None:
    for old in folder.iterdir():
        try:
            if time.time() - old.stat().st_mtime > KEEP_HOURS * 3600:
                old.unlink()
        except OSError:
            pass


def _waiting(token: str) -> Path:
    if not _TOKEN.match(token or ""):
        raise KeyError(token)
    found = [p for p in waiting_room().glob(token + ".*") if p.suffix.lower() in music.EXTENSIONS]
    if not found:
        raise KeyError(token)
    return found[0]


def _read(path: Path) -> tuple[dict[str, str], list[str], bool, float]:
    """The file's own details; a format Curodav cannot tag (WAV) reads as empty."""
    from . import music_tags

    try:
        audio = music_tags.AudioFile(path)
    except music_tags.UnsupportedFormatError:
        return {}, [], False, 0.0
    except Exception:
        raise ValueError("That file could not be read as a song") from None
    have = audio.get_tags()
    return {k: str(have.get(k, "") or "") for k in music.EDITABLE}, audio.get_artists(), bool(audio.get_cover()), audio.duration


def _same(conn, title: str, artist: str, duration: float) -> dict[str, Any] | None:
    """A song already in the music with the same title and artist and about the same length."""
    if not title:
        return None
    for r in conn.execute("SELECT id, title, artist, duration FROM music_tracks WHERE title = ? COLLATE NOCASE", (title,)):
        if (not artist or r["artist"].casefold() == artist.casefold()) and (not duration or abs(r["duration"] - duration) <= 2):
            return {"id": r["id"], "title": r["title"], "artist": r["artist"]}
    return None


def receive(conn, name: str, source: bytes | BinaryIO) -> dict[str, Any]:
    """Keeps a sent song aside and returns what its file says about it."""
    suffix = Path(name or "").suffix.lower()
    if suffix not in music.EXTENSIONS:
        raise ValueError("Sound takes " + ", ".join(e.lstrip(".").upper() for e in music.EXTENSIONS) + " files")
    if uploads.size_of(source) > uploads.max_bytes():
        raise ValueError(uploads.too_large())
    room = waiting_room()
    _sweep(room)
    token = uuid.uuid4().hex
    path = room / (token + suffix)
    uploads.save(source, path)
    try:
        tags, artists, cover, duration = _read(path)
    except ValueError:
        path.unlink(missing_ok=True)
        raise
    if not tags.get("title"):
        tags["title"] = Path(name).stem.strip()
    if not artists and tags.get("artist"):
        artists = [tags["artist"]]
    return {"token": token, "name": Path(name).name, "tags": tags, "artists": artists, "cover": cover, "duration": duration,
            "taggable": bool(duration) or suffix != ".wav", "same": _same(conn, tags.get("title", ""), tags.get("artist", ""), duration),
            "genres": music.genres(conn)}


def _free(path: Path) -> Path:
    """The path, or the first "name (2)", "name (3)"... not taken."""
    n, out = 2, path
    while out.exists():
        out = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return out


def drop(token: str) -> None:
    try:
        _waiting(token).unlink()
    except (KeyError, OSError):
        pass


def add(conn, token: str, changes: dict[str, Any], artists: list[str] | None = None, cover: bytes | None = None,
        playlist: str = "") -> dict[str, Any]:
    """Writes the details into the waiting file, moves it into the music and indexes it; then puts it in a playlist."""
    from . import music_tags

    path = _waiting(token)
    clean = {k: str(v or "").strip()[:300] for k, v in changes.items() if k in music.EDITABLE}
    names = list(dict.fromkeys(n for n in (str(a).strip()[:300] for a in (artists or [])) if n))
    if names:
        clean["artist"] = music_care.credit(names)
    # Nothing is required when adding (István, 2026-12-20): a missing title becomes "Untitled" (the window sends the
    # file name first), an unclear track number is left out, and the genres are the file's or the window's, off the list
    # too, at most three.
    if not clean.get("title"):
        clean["title"] = "Untitled"
    for key in ("tracknumber", "discnumber"):
        digits = re.match(r"\s*(\d+)", clean.get(key, ""))
        clean[key] = digits.group(1) if digits else ""
    clean["genre"] = music.join_genres(music.split_genres(clean.get("genre", ""))[:music.MAX_GENRES])
    art = music_care.picture(cover) if cover else None
    try:
        audio = music_tags.AudioFile(path)
    except music_tags.UnsupportedFormatError:
        audio = None
    if audio is not None:
        audio.set_tags(clean)
        if names:
            audio.set_artists(names)
        if art:
            audio.set_cover(art)
        audio.save()
    root = music.folder()
    if root is None:
        raise ValueError("The music folder is not ready")
    row = {**clean, "tracknumber": int(clean.get("tracknumber") or 0), "discnumber": int(clean.get("discnumber") or 0)}
    rel = music_care.place_for(conn, row, path.suffix.lower())
    target = _free(root / rel)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("That place is outside the music folder")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(target))
    music_care.rescan(conn)
    found = conn.execute("SELECT id FROM music_tracks WHERE path = ?", (str(target),)).fetchone()
    if found and clean.get("releasecountry"):  # the country picked is the artist's (music_fill.py)
        music_fill.set_country_of(conn, [found["id"]], clean["releasecountry"])
    added = target.relative_to(root).as_posix()
    if playlist:
        have = [r["path"] for r in conn.execute("SELECT path FROM music_playlist_tracks WHERE playlist_uid = ? ORDER BY position", (playlist,))]
        music_listening.save_playlist(conn, {"tracks": [*have, added]}, playlist)
    logger.info("Song added: %s", added)
    return {"id": found["id"] if found else None, "path": added}
