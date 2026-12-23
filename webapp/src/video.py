"""Films and series for Curodav Sound: an index of the videos in the file tree's Collections/Videos folder, where reading
stopped, and the one-time repackaging that lets a browser open a file without converting its picture.
Feature document: curodav-notes/documentation/features/web-sound.md
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import files_tree, modules, stable_ids
from .log import get_logger

logger = get_logger(__name__)

EXTENSIONS = (".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi")
BROWSER_CONTAINERS = (".mp4", ".m4v", ".webm")
BROWSER_VIDEO = ("h264", "av1", "vp8", "vp9")
BROWSER_AUDIO = ("", "aac", "mp3", "opus", "vorbis", "flac")
COPYABLE_VIDEO = ("h264", "av1", "vp9", "hevc")  # fits in an MP4 as it is
TEXT_SUBTITLES = ("subrip", "ass", "ssa", "webvtt", "mov_text")
CACHE_LIMIT = 20 * 1024**3
WATCHED = 0.9
_ONLY_FILES = ("-protocol_whitelist", "file,pipe")  # a file dressed as a playlist must not make ffmpeg fetch anything


def _schema(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS video_files (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, size INTEGER NOT NULL,
        mtime INTEGER NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, show TEXT NOT NULL DEFAULT '', season INTEGER NOT NULL DEFAULT 0,
        episode INTEGER NOT NULL DEFAULT 0, year TEXT NOT NULL DEFAULT '', probe TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS video_places (path TEXT PRIMARY KEY, position REAL NOT NULL, duration REAL NOT NULL,
        watched INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)""")


modules.migration("video", "001_files", _schema)
modules.migration("video", "002_uids", lambda conn: stable_ids.give(conn, "video_files"))


def folder(conn: sqlite3.Connection) -> Path | None:
    root = files_tree.root_for(conn)
    return root / "Collections" / "Videos" if root else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- names

_EPISODE = (re.compile(r"^(?P<show>.*?)[\s._-]*\bS(?P<season>\d{1,2})[\s._-]*E(?P<episode>\d{1,3})\b(?P<rest>.*)$", re.I),
            re.compile(r"^(?P<show>.*?)[\s._-]*\b(?P<season>\d{1,2})x(?P<episode>\d{2,3})\b(?P<rest>.*)$", re.I))
_SEASON_FOLDER = re.compile(r"^(?:season|series|sezonul|s)[\s._-]*(\d{1,2})$", re.I)
_NOISE = re.compile(r"\b(?:2160p|1080p|720p|480p|4k|uhd|hdr|bluray|blu-ray|brrip|bdrip|web-?dl|webrip|web|hdtv|dvdrip|remux|x26[45]|h\.?26[45]|hevc|aac|ac3|dts)\b.*$", re.I)


def _clean(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]|\{[^}]*\}", " ", text.replace(".", " ").replace("_", " "))
    return " ".join(_NOISE.sub("", text).split()).strip(" -–()")


def describe(relative: str) -> dict[str, Any]:
    """What a video is, told from its path inside the folder: an episode of a show, or a film with its year."""
    parts = Path(relative).parts
    stem = Path(parts[-1]).stem
    for pattern in _EPISODE:
        m = pattern.match(stem)
        if m:
            show = _clean(m["show"])
            if not show:  # "S01E02 - Title" inside Show/Season 1
                folders = [p for p in parts[:-1] if not _SEASON_FOLDER.match(p)]
                show = _clean(folders[-1]) if folders else "Unknown show"
            return {"kind": "episode", "show": show, "season": int(m["season"]), "episode": int(m["episode"]), "title": _clean(m["rest"]), "year": ""}
    if len(parts) >= 3 and (season := _SEASON_FOLDER.match(parts[-2])) and (number := re.match(r"^(\d{1,3})(?:[\s._-]+(.*))?$", stem)):
        return {"kind": "episode", "show": _clean(parts[-3]), "season": int(season[1]), "episode": int(number[1]), "title": _clean(number[2] or ""), "year": ""}
    year = ""
    found = list(re.finditer(r"[\s._(\[]((?:19|20)\d\d)(?=$|[\s._)\]])", stem))
    if found:
        year, stem = found[-1][1], stem[: found[-1].start()]
    return {"kind": "film", "show": "", "season": 0, "episode": 0, "title": _clean(stem) or Path(parts[-1]).stem, "year": year}


# ---------------------------------------------------------------- the index

_scanning = threading.Lock()
_probing = threading.Lock()


def scan(conn: sqlite3.Connection) -> None:
    """Brings the index in line with the folder. Only names and sizes are read here; probe_pending reads inside the files.
    A file renamed or moved inside the folder keeps its number and where watching stopped."""
    root = folder(conn)
    if root is None or not root.is_dir():
        return
    with _scanning:
        known = {r["path"]: (r["size"], r["mtime"]) for r in conn.execute("SELECT path, size, mtime FROM video_files")}
        seen, fresh = set(), []
        for base, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith(".") or not name.lower().endswith(EXTENSIONS):
                    continue
                path = Path(base) / name
                try:
                    st = path.stat()
                except OSError:  # moved by a sync since the folder was listed
                    continue
                rel = path.relative_to(root).as_posix()
                seen.add(rel)
                stamp = (st.st_size, int(st.st_mtime))
                if known.get(rel) == stamp:
                    continue
                if rel in known:
                    d = describe(rel)
                    conn.execute("UPDATE video_files SET size=?, mtime=?, kind=?, title=?, show=?, season=?, episode=?, year=?, probe='' WHERE path=?",
                                 (*stamp, d["kind"], d["title"], d["show"], d["season"], d["episode"], d["year"], rel))
                else:
                    fresh.append((rel, stamp))
        gone = {p: known[p][0] for p in known if p not in seen}
        for rel, stamp in fresh:
            d = describe(rel)
            values = (*stamp, d["kind"], d["title"], d["show"], d["season"], d["episode"], d["year"])
            old = _moved_from(gone, rel, stamp[0])
            if old:
                del gone[old]
                conn.execute("UPDATE video_files SET size=?, mtime=?, kind=?, title=?, show=?, season=?, episode=?, year=?, path=? WHERE path=?", (*values, rel, old))
                conn.execute("DELETE FROM video_places WHERE path = ?", (rel,))
                conn.execute("UPDATE video_places SET path = ? WHERE path = ?", (rel, old))
                continue
            conn.execute("INSERT INTO video_files (size, mtime, kind, title, show, season, episode, year, path, added_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (*values, rel, _now()))
        conn.executemany("DELETE FROM video_files WHERE path = ?", [(p,) for p in gone])
        conn.commit()


def _moved_from(gone: dict[str, int], rel: str, size: int) -> str:
    """The vanished video a new file is: the same size and kind of file; with two alike, the one with the same file name."""
    alike = [p for p, s in gone.items() if s == size and size > 0 and Path(p).suffix.lower() == Path(rel).suffix.lower()]
    named = [p for p in alike if Path(p).name == Path(rel).name]
    return (named or alike or [""])[0]


def probe(path: Path) -> dict[str, Any]:
    """Length, codecs and subtitle tracks, from ffprobe; {} without it or when the file cannot be read."""
    tool = shutil.which("ffprobe")
    if not tool:
        return {}
    try:
        run = subprocess.run([tool, "-v", "error", *_ONLY_FILES, "-show_entries", "format=duration:stream=index,codec_type,codec_name:stream_tags=language,title",
                              "-of", "json", str(path)], capture_output=True, timeout=60, check=True, text=True)
        found = json.loads(run.stdout)
    except (subprocess.SubprocessError, OSError, ValueError):
        return {}
    streams = found.get("streams") or []
    first = lambda kind: next((s.get("codec_name") or "" for s in streams if s.get("codec_type") == kind), "")  # noqa: E731
    subtitles = [s for s in streams if s.get("codec_type") == "subtitle"]
    return {"duration": float((found.get("format") or {}).get("duration") or 0), "video": first("video"), "audio": first("audio"),
            "subtitles": [{"n": n, "label": (s.get("tags") or {}).get("title") or (s.get("tags") or {}).get("language") or f"Track {n + 1}"}
                          for n, s in enumerate(subtitles) if s.get("codec_name") in TEXT_SUBTITLES]}


def probe_pending(db_path: Path) -> None:
    """Reads inside the files not read yet; one run at a time, in the background."""
    from . import db

    if not _probing.acquire(blocking=False):
        return
    try:
        with db.connect(db_path) as conn:
            root = folder(conn)
            for row in conn.execute("SELECT id, path FROM video_files WHERE probe = ''").fetchall():
                found = probe(root / row["path"])
                conn.execute("UPDATE video_files SET probe = ? WHERE id = ?", (json.dumps(found or {"unread": True}), row["id"]))
                conn.commit()
    except Exception:
        logger.exception("Reading the videos failed")
    finally:
        _probing.release()


def playable(path: str, found: dict[str, Any]) -> str:
    """"direct" when a browser opens the file as it is, "repack" when it only needs another container or another sound
    track, "unsupported" when the picture itself would have to be converted, which this server does not do."""
    suffix = Path(path).suffix.lower()
    codec = found.get("video")
    if not codec:
        return "direct" if suffix in BROWSER_CONTAINERS else "repack"
    if suffix in BROWSER_CONTAINERS and codec in BROWSER_VIDEO and found.get("audio", "") in BROWSER_AUDIO:
        return "direct"
    return "repack" if codec in COPYABLE_VIDEO else "unsupported"


def file_of(conn: sqlite3.Connection, video_id: int) -> tuple[sqlite3.Row, Path]:
    row = conn.execute("SELECT * FROM video_files WHERE id = ?", (video_id,)).fetchone()
    root = folder(conn)
    if row is None or root is None:
        raise KeyError(video_id)
    path = (root / row["path"]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise KeyError(video_id)
    return row, path


def sidecars(path: Path) -> list[Path]:
    """Subtitle files beside a video that carry its name: "Film.srt", "Film.en.vtt"."""
    try:
        return sorted(p for p in path.parent.iterdir() if p.suffix.lower() in (".srt", ".vtt") and (p.stem == path.stem or p.stem.startswith(path.stem + ".")))
    except OSError:
        return []


def read_now(conn: sqlite3.Connection, video_id: int) -> dict[str, Any]:
    """The listing entry of one video about to be played, reading inside the file first if that has not happened yet."""
    row, path = file_of(conn, video_id)
    if not row["probe"]:
        conn.execute("UPDATE video_files SET probe = ? WHERE id = ?", (json.dumps(probe(path) or {"unread": True}), video_id))
        conn.commit()
    return next(v for v in listing(conn) if v["id"] == video_id)


def listing(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    places = {r["path"]: r for r in conn.execute("SELECT * FROM video_places")}
    root = folder(conn)
    out = []
    for r in conn.execute("SELECT * FROM video_files ORDER BY kind, show COLLATE NOCASE, season, episode, title COLLATE NOCASE"):
        found = json.loads(r["probe"]) if r["probe"] else {}
        path = root / r["path"]
        place = places.get(r["path"])
        beside = [{"id": f"file-{i}", "label": p.stem[len(path.stem):].strip(".") or "Subtitles"} for i, p in enumerate(sidecars(path))]
        out.append({"id": r["id"], "uid": r["uid"], "kind": r["kind"], "title": r["title"], "show": r["show"], "season": r["season"], "episode": r["episode"], "year": r["year"],
                    "path": r["path"], "added_at": r["added_at"], "version": r["mtime"], "duration": found.get("duration") or (place["duration"] if place else 0),
                    "play": playable(r["path"], found), "hevc": found.get("video") == "hevc", "reading": not r["probe"],
                    "subtitles": beside + [{"id": f"track-{s['n']}", "label": s["label"]} for s in found.get("subtitles", [])],
                    "position": place["position"] if place else 0, "watched": bool(place and place["watched"]), "played_at": place["updated_at"] if place else ""})
    return out


def save_place(conn: sqlite3.Connection, video_id: int, position: float, duration: float) -> None:
    row = file_of(conn, video_id)[0]
    position, duration = max(0.0, float(position)), max(0.0, float(duration))
    watched = bool(duration) and position >= duration * WATCHED
    conn.execute("INSERT INTO video_places (path, position, duration, watched, updated_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(path) DO UPDATE SET "
                 "position=excluded.position, duration=excluded.duration, watched=MAX(watched, excluded.watched), updated_at=excluded.updated_at",
                 (row["path"], 0.0 if watched else position, duration, int(watched), _now()))
    conn.commit()


def set_watched(conn: sqlite3.Connection, video_id: int, watched: bool) -> None:
    row = file_of(conn, video_id)[0]
    conn.execute("INSERT INTO video_places (path, position, duration, watched, updated_at) VALUES (?, 0, 0, ?, ?) ON CONFLICT(path) DO UPDATE SET "
                 "position=0, watched=excluded.watched, updated_at=excluded.updated_at", (row["path"], int(watched), _now()))
    conn.commit()


def forget_place(conn: sqlite3.Connection, video_id: int) -> None:
    """Where an unwatched video stopped is forgotten, so it leaves Continue watching; watched ones stay watched."""
    row = file_of(conn, video_id)[0]
    conn.execute("UPDATE video_places SET position = 0, updated_at = '' WHERE path = ? AND watched = 0", (row["path"],))
    conn.commit()


# ---------------------------------------------------------------- the cache: repackaged films, subtitles, posters

_jobs: dict[str, str] = {}  # cache name -> "running" or why it failed
_one_at_a_time = threading.Lock()


def cache_folder(conn: sqlite3.Connection) -> Path:
    row = conn.execute("PRAGMA database_list").fetchone()
    path = Path(row[2]).parent / "video-cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _key(row: sqlite3.Row) -> str:
    return hashlib.sha1(f"{row['path']}|{row['size']}|{row['mtime']}".encode()).hexdigest()  # noqa: S324  a cache name, nothing secret


def prepared(conn: sqlite3.Connection, video_id: int) -> tuple[Path, str]:
    """(the file to play, "ready" | "running" | "none" | why it failed)."""
    row, path = file_of(conn, video_id)
    if playable(row["path"], json.loads(row["probe"]) if row["probe"] else {}) == "direct":
        return path, "ready"
    target = cache_folder(conn) / f"{_key(row)}.mp4"
    if target.is_file():
        os.utime(target)  # the longest unplayed goes first when the cache is full
        return target, "ready"
    return target, _jobs.get(target.name, "none")


def repack_command(tool: str, source: Path, target: Path, found: dict[str, Any]) -> list[str]:
    """The picture is copied as it is; sound the browser cannot play becomes AAC, which costs little."""
    audio = ["-c:a", "copy"] if found.get("audio") in ("aac", "mp3") else ["-c:a", "aac", "-b:a", "192k"]
    tag = ["-tag:v", "hvc1"] if found.get("video") == "hevc" else []
    return [tool, "-nostdin", "-v", "error", "-y", *_ONLY_FILES, "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn",
            "-c:v", "copy", *tag, *audio, "-movflags", "+faststart", "-f", "mp4", str(target)]


def _prune(folder_: Path, keep: Path) -> None:
    files = sorted((p for p in folder_.glob("*.mp4") if p != keep), key=lambda p: p.stat().st_mtime, reverse=True)
    total = keep.stat().st_size if keep.is_file() else 0
    for p in files:
        total += p.stat().st_size
        if total > CACHE_LIMIT:
            p.unlink(missing_ok=True)


def prepare(conn: sqlite3.Connection, video_id: int) -> str:
    """Starts the repackaging in the background; returns the state."""
    target, state = prepared(conn, video_id)
    if state in ("ready", "running"):
        return state
    row, source = file_of(conn, video_id)
    found = json.loads(row["probe"]) if row["probe"] else probe(source)
    if playable(row["path"], found) == "unsupported":
        raise ValueError("A browser cannot play this picture format, and this server does not convert pictures")
    tool = shutil.which("ffmpeg")
    if not tool:
        raise ValueError("ffmpeg is not installed on the server")
    if shutil.disk_usage(target.parent).free < row["size"] + 1024**3:
        raise ValueError("The server's disk is too full to prepare this video")
    _jobs[target.name] = "running"
    db_file = (conn.execute("PRAGMA database_list").fetchone() or [None, None, ""])[2]

    def tell(state: str, message: str = "") -> None:
        if not db_file:
            return
        from . import db, notifications

        with db.connect(Path(db_file), reuse_schema=True) as c:
            notifications.report(c, "video:" + target.name, f"Preparing {source.name}", state, message=message, kind="video")

    def work() -> None:
        part = target.with_suffix(".part")
        tell("running")
        from . import notifications

        with _one_at_a_time, notifications.stoppable("video:" + target.name):
            try:  # the bell's Stop kills ffmpeg
                notifications.run("video:" + target.name, repack_command(tool, source, part, found), timeout=3600, check_exit=True)
                part.replace(target)
                _jobs.pop(target.name, None)
                _prune(target.parent, target)
                tell("done", "Ready to play")
            except notifications.Stopped:
                part.unlink(missing_ok=True)
                _jobs.pop(target.name, None)
                tell("stopped", "Stopped")
            except (subprocess.SubprocessError, OSError) as exc:
                logger.warning("Could not repackage %s: %s", source.name, getattr(exc, "stderr", exc))
                part.unlink(missing_ok=True)
                _jobs[target.name] = "ffmpeg could not repackage this file"
                tell("failed", "ffmpeg could not repackage this file")

    threading.Thread(target=work, daemon=True).start()
    return "running"


def _srt_to_vtt(text: str) -> str:
    return "WEBVTT\n\n" + re.sub(r"(\d\d:\d\d:\d\d),(\d{3})", r"\1.\2", text.replace("\r\n", "\n"))


def subtitles(conn: sqlite3.Connection, video_id: int, which: str) -> str:
    """One subtitle track as WebVTT: a file beside the video (`file-N`) or a text track inside it (`track-N`)."""
    row, path = file_of(conn, video_id)
    kind, _, number = which.partition("-")
    n = int(number)
    if kind == "file":
        found = sidecars(path)
        if not 0 <= n < len(found):
            raise KeyError(which)
        raw = found[n].read_bytes()[: 5 * 1024 * 1024]
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1250", "replace")  # the usual older encoding of Romanian and central European files
        return _srt_to_vtt(text) if found[n].suffix.lower() == ".srt" else text
    target = cache_folder(conn) / f"{_key(row)}-{n}.vtt"
    if not target.is_file():
        tool = shutil.which("ffmpeg")
        if kind != "track" or not tool or not 0 <= n < 50:
            raise KeyError(which)
        try:
            subprocess.run([tool, "-nostdin", "-v", "error", "-y", *_ONLY_FILES, "-i", str(path), "-map", f"0:s:{n}", "-f", "webvtt", str(target)],
                           capture_output=True, timeout=600, check=True)
        except (subprocess.SubprocessError, OSError):
            target.unlink(missing_ok=True)
            raise KeyError(which) from None
    return target.read_text(encoding="utf-8", errors="replace")


def poster(conn: sqlite3.Connection, video_id: int) -> Path:
    """The picture kept beside the video (or its show), else one frame taken from it."""
    row, path = file_of(conn, video_id)
    root = folder(conn).resolve()
    places = [path.parent]
    if row["kind"] == "episode" and _SEASON_FOLDER.match(path.parent.name):
        places.insert(0, path.parent.parent)
    names = ["poster", "folder", "cover"] if len(path.parent.relative_to(root).parts) else []
    for place in places:
        for name in [path.stem, *names]:
            for suffix in (".jpg", ".jpeg", ".png", ".webp"):
                candidate = place / (name + suffix)
                if candidate.is_file() and candidate.resolve().is_relative_to(root):
                    return candidate
    target = cache_folder(conn) / f"{_key(row)}.jpg"
    if not target.is_file():
        tool = shutil.which("ffmpeg")
        found = json.loads(row["probe"]) if row["probe"] else {}
        if not tool:
            raise KeyError(video_id)
        try:
            subprocess.run([tool, "-nostdin", "-v", "error", "-y", *_ONLY_FILES, "-ss", str(int((found.get("duration") or 100) * 0.15)), "-i", str(path),
                            "-frames:v", "1", "-vf", "scale=640:-2", str(target)], capture_output=True, timeout=60, check=True)
        except (subprocess.SubprocessError, OSError):
            raise KeyError(video_id) from None
    if not target.is_file():
        raise KeyError(video_id)
    return target
