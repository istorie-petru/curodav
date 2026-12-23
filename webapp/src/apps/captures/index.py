"""Files that arrive in an account's folder without the app (Syncthing from a computer, a folder copied in) and the smaller copies.

`scan` keeps what is new, by content and by path, follows a file moved or renamed on disk (same content, new path: the item keeps
its albums, favourite and history), and puts an item whose file is gone from the disk in the bin. It never changes or removes a file. `rendition` makes a WebP copy of a picture
with every piece of metadata left out (no GPS, no camera) and keeps it outside the synced folder.
canon: 10. Captures (photos)
"""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

from ... import images
from ...log import get_logger
from . import meta as captures_meta, raw as captures_raw, store as captures
from .store import Owner

logger = get_logger(__name__)
LADDER = (160, 480, 960, 1600, 2400)


# A scan that finds more than this share of the items gone at once (an unmounted disk, a folder half synced) bins nothing.
GONE_LIMIT = 0.5


def scan(conn: sqlite3.Connection, who: Owner) -> dict[str, int]:
    """Brings the account's items in line with its folder: `{added, known, moved, gone, skipped}`."""
    root = who.root
    rows = {r["path"]: dict(r) for r in conn.execute("SELECT uid, hash, path, deleted_at FROM captures_items WHERE owner = ?", (who.id,))}
    by_hash = {r["hash"]: r for r in rows.values()}
    result = {"added": 0, "known": 0, "moved": 0, "gone": 0, "skipped": 0}
    seen: set[str] = set()
    for file in sorted(root.rglob("*")) if root.is_dir() else []:
        relative = file.relative_to(root)
        if not file.is_file() or any(part.startswith(".") for part in relative.parts) or file.suffix == ".part":
            continue
        kind = captures.kind_of(file.name)
        if not kind:
            result["skipped"] += 1
            continue
        rel = relative.as_posix()
        if rel in rows:
            seen.add(rel)
            result["known"] += 1
            continue
        digest = captures.sha256_of(file)
        old = by_hash.get(digest)
        if old is not None and old["path"] not in seen and not (root / old["path"]).is_file():
            # The same content under a new path while the old path is empty: the file was moved or renamed.
            conn.execute("UPDATE captures_items SET path = ?, deleted_at = '' WHERE uid = ? AND owner = ?", (rel, old["uid"], who.id))
            rows.pop(old["path"], None)
            old["path"], old["deleted_at"] = rel, ""
            rows[rel] = old
            seen.add(rel)
            result["moved"] += 1
            continue
        if old is not None:  # the same content under another name: kept once
            result["known"] += 1
            continue
        uid = captures.insert(conn, who, digest, rel, kind, file, captures_meta.read(file, kind), "sync")
        by_hash[digest] = {"uid": uid, "hash": digest, "path": rel, "deleted_at": ""}
        rows[rel] = by_hash[digest]
        seen.add(rel)
        result["added"] += 1
    missing = [r for path, r in rows.items() if path not in seen and not r["deleted_at"] and not (root / path).is_file()]
    live = sum(1 for r in rows.values() if not r["deleted_at"])
    if missing and (not seen or len(missing) > max(5, live * GONE_LIMIT)):
        logger.warning("%d of %d pictures and videos of account %s are missing from its folder; nothing was put in the bin", len(missing), live, who.id)
    elif missing:
        stamp = captures._now()
        conn.executemany("UPDATE captures_items SET deleted_at = ? WHERE uid = ? AND owner = ?", [(stamp, r["uid"], who.id) for r in missing])
        result["gone"] = len(missing)
    conn.commit()
    if result["added"] or result["moved"] or result["gone"]:
        logger.info("Account %s folder: %d new, %d moved, %d gone to the bin", who.id, result["added"], result["moved"], result["gone"])
    return result


def step(width: int) -> int:
    """The smallest step of the ladder that is at least `width`."""
    return next((s for s in LADDER if s >= width), LADDER[-1])


def _poster(video: Path, target: Path, duration: float) -> bool:
    at = "1" if duration >= 3 else "0"  # a frame after the first second, unless the clip is too short for that
    try:
        done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", at, "-i", str(video), "-frames:v", "1", str(target)], capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and target.exists()


def rendition(conn: sqlite3.Connection, who: Owner, uid: str, width: int = 480) -> Path:
    """The WebP copy of one of the account's pictures (or a video's poster frame) at a step of the ladder, made once."""
    size = step(width)
    item = captures.get(conn, who, uid, binned=True)  # first: a copy made for another account is never handed out
    target = captures.thumbs(who.data, str(size)) / f"{uid}.webp"
    if target.exists():
        return target
    source = captures.file_of(conn, who, uid, binned=True)
    if captures_raw.is_raw(source):
        frame = captures.thumbs(who.data, "frames") / f"{uid}.jpg"
        if not frame.exists():
            jpeg = captures_raw.preview(source)
            if not jpeg:
                raise KeyError(uid)
            frame.write_bytes(jpeg)
        source = frame
    elif item["kind"] == "video":
        frame = captures.thumbs(who.data, "frames") / f"{uid}.jpg"
        if not _poster(source, frame, item["duration"]):
            raise KeyError(uid)
        source = frame
    target.write_bytes(images.render(source, size, "webp", 82, draft=True))
    return target
