"""How loud each song is, so Sound can play them all at one level (István, 2026-12-22).

The server measures every song once, in the background, a few songs at a time, and picks up where it stopped: the
song's integrated loudness (LUFS, EBU R 128) and its true peak, kept in the database for the file's present time
(migration 010). A file that carries ReplayGain tags is not decoded: its tags say the same. Without ffmpeg nothing is
measured and the phones measure the songs they keep themselves. Music files are never changed.

The players aim at TARGET, the level streaming services use: loud songs are turned down, quiet ones up, but a song is
lifted only as far as its own loudest moment allows (HEADROOM below full scale), so nothing distorts.
"""

from __future__ import annotations

import re
import shutil
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from . import modules
from .log import get_logger

log = get_logger("media")

TARGET = -14.0  # LUFS
REPLAYGAIN_REFERENCE = -18.0  # the level ReplayGain 2 gains are counted from
HEADROOM = 1.0  # dB kept below full scale when a song is lifted
BATCH = 10  # songs measured before the next look at the list
REST = 2.0  # seconds between batches, so the server stays quick for everything else
AUTO = True  # tests turn the background runs off
_lock = threading.Lock()
_state = {"running": False, "again": False}


def _schema(conn) -> None:
    have = {r[1] for r in conn.execute("PRAGMA table_info(music_tracks)")}
    for name, kind in (("loudness", "REAL"), ("loudness_peak", "REAL"), ("loudness_mtime", "INTEGER NOT NULL DEFAULT 0")):
        if name not in have:
            conn.execute(f"ALTER TABLE music_tracks ADD COLUMN {name} {kind}")


modules.migration("music", "010_loudness", _schema)


def gain(loudness: float | None, peak: float | None) -> float | None:
    """The decibels that bring a song to TARGET, lifted no further than its peak allows; None when it was not measured."""
    if loudness is None:
        return None
    wanted = TARGET - loudness
    if wanted > 0:
        wanted = min(wanted, max(0.0, -(peak if peak is not None else 0.0) - HEADROOM))
    return round(wanted, 2)


def of(row: Any) -> float | None:
    """A music_tracks row's gain, when it was measured for the file as it is now."""
    keys = row.keys() if hasattr(row, "keys") else row
    if "loudness" not in keys or row["loudness_mtime"] != row["mtime"]:
        return None
    return gain(row["loudness"], row["loudness_peak"])


def of_track(conn: sqlite3.Connection, track_id: int) -> float | None:
    """The gain kept for one song (by its music_tracks id), when it was measured for the file as it is now."""
    row = conn.execute("SELECT * FROM music_tracks WHERE id = ?", (track_id,)).fetchone()
    return of(row) if row is not None else None


# ---------------------------------------------------------------- measuring

def _tags(path: Path) -> tuple[float, float | None] | None:
    """ReplayGain tags, as loudness and peak in dBFS, when the file has them."""
    try:
        from mutagen import File

        found: dict[str, float] = {}
        for key, value in (File(path).tags or {}).items():
            name = str(key).lower()
            for wanted in ("replaygain_track_gain", "replaygain_track_peak"):
                if wanted in name:
                    value = getattr(value, "text", value)
                    value = value[0] if isinstance(value, (list, tuple)) else value
                    value = bytes(value).decode() if isinstance(value, bytes) else str(value)
                    found[wanted] = float(value.strip().lower().removesuffix("db").strip())
        if "replaygain_track_gain" not in found:
            return None
        peak = found.get("replaygain_track_peak")
        from math import log10

        return REPLAYGAIN_REFERENCE - found["replaygain_track_gain"], (20 * log10(peak) if peak and peak > 0 else None)
    except Exception:
        return None


_SUMMARY = re.compile(r"I:\s+(-?[\d.]+|-inf)\s+LUFS.*?Peak:\s+(-?[\d.]+|-inf)\s+dBFS", re.S)


def _ffmpeg(path: Path, ffmpeg: str) -> tuple[float, float | None] | None:
    """ffmpeg's EBU R 128 meter, at the lowest priority: integrated loudness and true peak."""
    try:
        done = subprocess.run(["nice", "-n", "19", ffmpeg, "-hide_banner", "-nostats", "-nostdin", "-i", str(path), "-vn",
                               "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = _SUMMARY.search(done.stderr[done.stderr.rfind("Summary:"):] if "Summary:" in done.stderr else "")
    if not found or found.group(1) == "-inf":
        return None  # silence, or not a sound ffmpeg can read
    return float(found.group(1)), (None if found.group(2) == "-inf" else float(found.group(2)))


def measure(path: Path, ffmpeg: str | None) -> tuple[float, float | None] | None:
    return _tags(path) or (_ffmpeg(path, ffmpeg) if ffmpeg else None)


def run(conn: sqlite3.Connection) -> int:
    """Measures every song not yet measured for its present file, a batch at a time; returns how many were measured."""
    from . import music

    root = music.folder()
    ffmpeg = shutil.which("ffmpeg")
    if root is None:
        return 0
    done, tried = 0, set()
    while True:
        rows = [r for r in conn.execute("SELECT id, path, mtime FROM music_tracks WHERE loudness_mtime != mtime ORDER BY id").fetchall()
                if r["id"] not in tried][:BATCH]
        if not rows:
            return done
        measured = []
        for r in rows:
            tried.add(r["id"])
            path = Path(r["path"]) if Path(r["path"]).is_absolute() else root / r["path"]
            found = measure(path, ffmpeg) if path.is_file() else None
            if found is not None:  # else tried again on the next run, or measured by the phone that keeps it
                measured.append((found[0], found[1], r["mtime"], r["id"], r["mtime"]))
        # Written only after the batch is measured: an UPDATE opens a write transaction, and held across ffmpeg's minutes it
        # left every other save in the app (and its workers) waiting until "database is locked" (5.9.0-rc.1 on the server).
        if measured:
            conn.executemany("UPDATE music_tracks SET loudness = ?, loudness_peak = ?, loudness_mtime = ? WHERE id = ? AND mtime = ?",
                             measured)
            conn.commit()
            done += len(measured)
        time.sleep(REST)


def _loop(db_path: str) -> None:
    from . import db

    while True:
        try:
            with db.connect(Path(db_path)) as conn:
                measured = run(conn)
                if measured:
                    log.info("Measured the loudness of %s songs", measured)
        except Exception:
            log.exception("Measuring loudness failed")
        with _lock:
            if not _state["again"]:
                _state["running"] = False
                return
            _state["again"] = False


def nudge(conn: sqlite3.Connection) -> None:
    """Starts a background run, one at a time; asked during a run, it looks once more after."""
    if not AUTO:
        return
    row = conn.execute("PRAGMA database_list").fetchone()
    if not (row and row[2]):
        return
    with _lock:
        if _state["running"]:
            _state["again"] = True
            return
        _state["running"] = True
    threading.Thread(target=_loop, args=(row[2],), name="music-loudness", daemon=True).start()
