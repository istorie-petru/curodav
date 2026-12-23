"""Playable copies of videos a browser or a phone cannot play smoothly (HEVC, 4K, 10-bit, odd containers): an option, off by default.

When the admin turns it on, a quiet thread looks at each video once with ffprobe. One that plays as it is is noted as such; for the
others ffmpeg makes a 1080p H.264/AAC MP4 in `thumbs/playable/<uid>.mp4`, outside every account's folder, so nothing syncs it and
the original is never touched. A graphics card's encoder is used when one works (VAAPI, Quick Sync, NVENC), else the processor
(libx264) at a low priority. How hard it works and when follow the same Intensity as the AI (ai/work.INTENSITY). One video at a time.
canon: 10. Captures (photos)
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ...log import get_logger
from ..kit import accounts, store as kit_store
from . import store as captures
from .ai import work as ai_work
from .store import Owner, owner_of

logger = get_logger(__name__)
REST = 60  # seconds between looks when there is nothing to do or it may not work now
LONG_SIDE = 1920
PLAYS = {"h264", "vp8", "vp9", "av1"}
PIXELS = {"yuv420p", "yuvj420p"}
SOUNDS = {"aac", "mp3", "opus", "vorbis"}
CONTAINERS = {"mp4", "m4v", "mov", "webm"}
RENDER = "/dev/dri/renderD128"
ENCODERS = {  # name: (what Settings calls it, the ffmpeg arguments around the scaled picture)
    "h264_vaapi": ("Graphics card (VAAPI)", ["-vaapi_device", RENDER], "format=nv12,hwupload", ["-c:v", "h264_vaapi", "-qp", "23"]),
    "h264_qsv": ("Intel Quick Sync", [], "format=nv12", ["-c:v", "h264_qsv", "-global_quality", "23"]),
    "h264_nvenc": ("NVIDIA NVENC", [], "format=yuv420p", ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"]),
    "libx264": ("Processor (libx264)", [], "format=yuv420p", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]),
}
SCALE = f"scale='if(gte(iw,ih),trunc(min(iw,{LONG_SIDE})/2)*2,-2)':'if(gte(iw,ih),-2,trunc(min(ih,{LONG_SIDE})/2)*2)'"
_found: dict[str, str] = {}
_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def tools() -> bool:
    """Whether ffmpeg and ffprobe are installed."""
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def settings(conn: sqlite3.Connection) -> dict[str, Any]:
    return {"on": kit_store.get_meta(conn, "video_playable", "0") == "1", "intensity": ai_work.settings(conn)["intensity"]}


def save_settings(conn: sqlite3.Connection, on: bool, intensity: str | None = None) -> dict[str, Any]:
    """The admin's switch; the intensity is the AI's own (one setting for both)."""
    if intensity is not None:
        if intensity not in ai_work.INTENSITY:
            raise ValueError("Choose how hard the pictures are looked at")
        kit_store.set_meta(conn, "ai_intensity", intensity)
    kit_store.set_meta(conn, "video_playable", "1" if on else "0")
    conn.commit()
    return settings(conn)


def _works(name: str) -> bool:
    """A real one-frame encode, because an encoder ffmpeg lists may still have no device behind it."""
    _label, before, fmt, codec = ENCODERS[name]
    if name == "h264_vaapi" and not Path(RENDER).exists():
        return False
    command = ["ffmpeg", "-v", "error", "-hide_banner", *before, "-f", "lavfi", "-i", "testsrc=size=256x144:rate=5:duration=0.4",
               "-vf", fmt, *codec, "-f", "null", "-"]
    try:
        return subprocess.run(command, capture_output=True, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def encoder() -> str:
    """The encoder to use: the first graphics card one that works, else libx264; "" without ffmpeg (or without libx264). Found once."""
    with _lock:
        if "name" not in _found:
            _found["name"] = ""
            if tools():
                for name in ENCODERS:
                    if _works(name):
                        _found["name"] = name
                        break
            logger.info("Playable copies of videos would use %s", _found["name"] or "nothing (no working encoder)")
        return _found["name"]


def label(name: str) -> str:
    return ENCODERS[name][0] if name in ENCODERS else ""


def probe(path: Path) -> dict[str, Any]:
    """What ffprobe tells of a video's first picture and sound streams."""
    done = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", str(path)], capture_output=True, timeout=60, check=False)
    if done.returncode != 0:
        raise ValueError("ffprobe could not read this video")
    streams = json.loads(done.stdout or b"{}").get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    sound = next((s for s in streams if s.get("codec_type") == "audio"), {})
    return {"codec": video.get("codec_name", ""), "pixels": video.get("pix_fmt", ""), "width": int(video.get("width") or 0),
            "height": int(video.get("height") or 0), "sound": sound.get("codec_name", "")}


def needs_copy(found: dict[str, Any], extension: str) -> str:
    """Why a video needs a playable copy ("" when it plays as it is)."""
    if found["codec"] not in PLAYS:
        return f"{found['codec'] or 'unknown'} video"
    if found["pixels"] and found["pixels"] not in PIXELS:
        return f"{found['pixels']} pixels"
    if max(found["width"], found["height"]) > LONG_SIDE:
        return f"{found['width']}×{found['height']}"
    if found["sound"] and found["sound"] not in SOUNDS:
        return f"{found['sound']} sound"
    if extension not in CONTAINERS:
        return f".{extension} file"
    return ""


def copy_path(data: Path, uid: str) -> Path:
    return captures.thumbs(data, "playable") / f"{uid}.mp4"


def playable(conn: sqlite3.Connection, who: Owner, uid: str) -> Path | None:
    """The playable copy of an item, when one was made and is still there."""
    row = conn.execute("SELECT state FROM captures_playable WHERE uid = ? AND owner = ?", (uid, who.id)).fetchone()
    path = copy_path(who.data, uid)
    return path if row and row["state"] == "made" and path.is_file() else None


def make(source: Path, target: Path, name: str, threads: int, nice: int, timeout: float) -> None:
    """Makes the copy into `target` (through a .part file, so a half-made one is never served)."""
    _label, before, fmt, codec = ENCODERS[name]
    part = target.with_name(target.name + ".part")
    command = ["ffmpeg", "-v", "error", "-hide_banner", "-y", *before, "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?",
               "-vf", f"{SCALE},{fmt}", *codec, "-threads", str(threads), "-c:a", "aac", "-b:a", "160k", "-ac", "2",
               "-movflags", "+faststart", "-f", "mp4", str(part)]
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, check=False, preexec_fn=lambda: os.nice(nice))  # noqa: PLW1509
    except subprocess.TimeoutExpired:
        part.unlink(missing_ok=True)
        raise ValueError("ffmpeg took too long") from None
    if done.returncode != 0 or not part.is_file() or not part.stat().st_size:
        part.unlink(missing_ok=True)
        raise ValueError((done.stderr or b"").decode("utf-8", "replace").strip()[-300:] or "ffmpeg failed")
    part.replace(target)


TRIES = 3  # a copy that fails is tried again on later rounds, then shown as failed in Settings
_LEFT = f"(NOT EXISTS (SELECT 1 FROM captures_playable p WHERE p.uid = i.uid) OR EXISTS (SELECT 1 FROM captures_playable p WHERE p.uid = i.uid AND p.state = 'failed' AND p.tries < {TRIES}))"


def _next(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """The next video no one has looked at (or one that failed fewer than TRIES times, after those), the oldest added first."""
    return conn.execute("SELECT i.owner, i.uid, i.path, i.duration FROM captures_items i JOIN accounts a ON a.id = i.owner "  # noqa: S608  _LEFT is fixed
                        f"WHERE i.kind = 'video' AND i.deleted_at = '' AND a.disabled = 0 AND {_LEFT} "
                        "ORDER BY EXISTS (SELECT 1 FROM captures_playable p WHERE p.uid = i.uid), i.added_at, i.uid LIMIT 1").fetchone()


def _note(conn: sqlite3.Connection, owner: int, uid: str, state: str, name: str = "", note: str = "") -> None:
    tries = conn.execute("SELECT tries FROM captures_playable WHERE uid = ? AND state = 'failed'", (uid,)).fetchone()
    conn.execute("INSERT OR REPLACE INTO captures_playable (owner, uid, state, encoder, made_at, note, tries) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (owner, uid, state, name, _now(), note[:300], (tries[0] + 1 if tries else 1) if state == "failed" else 1))
    conn.commit()


def one(conn: sqlite3.Connection, data: Path) -> bool:
    """Looks at the next video and makes its copy when it needs one. False when there was none to look at."""
    row = _next(conn)
    if row is None:
        return False
    who = owner_of(data, accounts.get(conn, row["owner"]))
    source = who.root / row["path"]
    if not source.is_file():
        _note(conn, who.id, row["uid"], "failed", note="The file is missing")
        return True
    try:
        why = needs_copy(probe(source), source.suffix.lstrip(".").lower())
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        _note(conn, who.id, row["uid"], "failed", note=str(exc))
        return True
    if not why:
        _note(conn, who.id, row["uid"], "plays")
        return True
    name = encoder()
    if not name:
        return False  # nothing can make copies here; it waits
    level = ai_work.INTENSITY[ai_work.settings(conn)["intensity"]]
    try:
        make(source, copy_path(data, row["uid"]), name, level["threads"], level["nice"], max(600.0, float(row["duration"] or 0) * 20))
    except (ValueError, OSError) as exc:
        logger.warning("No playable copy of a video of account %s (%s): %s", who.id, why, exc)
        _note(conn, who.id, row["uid"], "failed", name, str(exc))
        return True
    logger.info("Made a playable copy of a video of account %s (%s) with %s", who.id, why, name)
    _note(conn, who.id, row["uid"], "made", name, why)
    return True


def progress(conn: sqlite3.Connection) -> dict[str, int]:
    """What the Settings page tells: copies made, videos that play as they are, failed ones and the ones still waiting."""
    counts = {r["state"]: r["n"] for r in conn.execute("SELECT state, COUNT(*) AS n FROM captures_playable WHERE state != 'failed' OR tries >= ? GROUP BY state", (TRIES,))}
    waiting = conn.execute(f"SELECT COUNT(*) FROM captures_items i WHERE i.kind = 'video' AND i.deleted_at = '' AND {_LEFT}").fetchone()[0]  # noqa: S608
    return {"made": counts.get("made", 0), "plays": counts.get("plays", 0), "failed": counts.get("failed", 0), "waiting": waiting}


def loop(data: Path, db_path: Path, stop: threading.Event | None = None) -> None:
    """The quiet thread: while the switch is on and the intensity's schedule allows, one video after another."""
    stop = stop or threading.Event()
    while not stop.is_set():
        did = False
        try:
            conn = kit_store.connect(db_path)
            try:
                chosen = settings(conn)
                if chosen["on"] and tools() and ai_work.allowed(ai_work.INTENSITY[chosen["intensity"]]["when"]):
                    did = one(conn, data)
            finally:
                conn.close()
        except Exception:
            logger.exception("The playable copies round failed")
        if not did:
            stop.wait(REST)
