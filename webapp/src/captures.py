"""Curodav Captures, the server side of the pictures and videos you take: the module, its tables and the file store.

The files are ordinary files in `libraries/Photos/YYYY/MM/` next to the database (Syncthing can fill it, the Explorer shows it as
Collections > Photos). The rows only say what is in them: when it was taken, with what, where, and whether it is a favourite or
archived. Smaller copies, which carry no metadata, are made on first use outside the synced folder.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import captures_heic, captures_meta, captures_places, captures_raw, modules
from .log import get_logger

logger = get_logger(__name__)
HEIC = captures_heic.AVAILABLE  # whether HEIC pictures can be read (pillow-heif is installed)
MODULE = "captures"
PHOTO_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "avif"} | captures_raw.EXTENSIONS
VIDEO_EXTENSIONS = {"mp4", "mov", "m4v", "webm", "mkv", "3gp"}
MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif", "heic": "image/heic", "heif": "image/heif",
        "avif": "image/avif", **captures_raw.MIME, "mp4": "video/mp4", "mov": "video/quicktime", "m4v": "video/mp4", "webm": "video/webm", "mkv": "video/x-matroska", "3gp": "video/3gpp"}

modules.register(modules.Module(MODULE, "Curodav Captures", "/settings/web-apps/captures", icon="camera",
                                description="The pictures and videos you take: a timeline, places and albums, filled from your phone or a synced folder."))


def _schema(conn: sqlite3.Connection) -> None:
    for sql in (
        """CREATE TABLE IF NOT EXISTS captures_items (uid TEXT PRIMARY KEY, hash TEXT NOT NULL UNIQUE, path TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
           mime TEXT NOT NULL DEFAULT '', filesize INTEGER NOT NULL DEFAULT 0, width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
           duration REAL NOT NULL DEFAULT 0, taken_at TEXT NOT NULL, taken_day TEXT NOT NULL, added_at TEXT NOT NULL, camera TEXT NOT NULL DEFAULT '',
           lat REAL, lon REAL, place TEXT NOT NULL DEFAULT '', favourite INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
           deleted_at TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'upload')""",
        """CREATE TABLE IF NOT EXISTS captures_uploads (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
           received INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    ):
        conn.execute(sql)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_captures_day ON captures_items(taken_day)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_captures_taken ON captures_items(taken_at, uid)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_captures_place ON captures_items(place)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_captures_upload ON captures_uploads(sha256, size)")


def _albums_schema(conn: sqlite3.Connection) -> None:
    """Albums hold no copies: a manual album lists its items, an auto album keeps only its rules and the items taken out of it."""
    for sql in (
        """CREATE TABLE IF NOT EXISTS captures_albums (uid TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
           kind TEXT NOT NULL DEFAULT 'manual', rules TEXT NOT NULL DEFAULT '{}', cover TEXT NOT NULL DEFAULT '', sort TEXT NOT NULL DEFAULT 'newest',
           position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS captures_album_items (album TEXT NOT NULL, item TEXT NOT NULL, added_at TEXT NOT NULL,
           PRIMARY KEY (album, item))""",
        """CREATE TABLE IF NOT EXISTS captures_album_excluded (album TEXT NOT NULL, item TEXT NOT NULL, PRIMARY KEY (album, item))""",
    ):
        conn.execute(sql)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_captures_album_item ON captures_album_items(item)")


def _pins_schema(conn: sqlite3.Connection) -> None:
    """Albums pinned to the sidebar."""
    conn.execute("CREATE TABLE IF NOT EXISTS captures_album_pins (album TEXT PRIMARY KEY, pinned_at TEXT NOT NULL)")


def _similar_schema(conn: sqlite3.Connection) -> None:
    """Each photo's look (a difference hash, captures_similar.py) and the items kept out of the similar-pictures review."""
    conn.execute("CREATE TABLE IF NOT EXISTS captures_looks (uid TEXT PRIMARY KEY, look TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS captures_similar_kept (uid TEXT PRIMARY KEY)")


# New tables only: the migrations change nothing that exists, so they take no copy of the database.
modules.migration(MODULE, "001_captures", _schema)
modules.migration(MODULE, "002_albums", _albums_schema)
modules.migration(MODULE, "003_album_pins", _pins_schema)
modules.migration(MODULE, "004_similar", _similar_schema)


def base(db_path: Path | str) -> Path:
    return Path(db_path).parent / "libraries"


def folder(db_path: Path | str) -> Path:
    """The Photos folder, made on first use."""
    path = base(db_path) / "Photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache(db_path: Path | str, *parts: str) -> Path:
    """Smaller copies and unfinished uploads: beside the Photos folder, never inside it, so nothing syncs them."""
    path = base(db_path).joinpath("PhotosCache", *parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def kind_of(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return "photo" if ext in PHOTO_EXTENSIONS else "video" if ext in VIDEO_EXTENSIONS else ""


def clean_name(name: str) -> str:
    stem = re.sub(r"[^\w.\- ]+", "_", Path(name or "").name).strip(" .") or "capture"
    return stem[:120]


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def known(conn: sqlite3.Connection, hashes: list[str]) -> dict[str, str]:
    """Which of these content hashes are already kept (not in the bin): {hash: uid}. A phone asks before it sends."""
    found: dict[str, str] = {}
    wanted = [h.lower() for h in hashes if isinstance(h, str) and re.fullmatch(r"[0-9a-fA-F]{64}", h)]
    for i in range(0, len(wanted), 500):
        part = wanted[i:i + 500]
        for row in conn.execute(f"SELECT hash, uid FROM captures_items WHERE deleted_at = '' AND hash IN ({','.join('?' * len(part))})", part):  # noqa: S608
            found[row["hash"]] = row["uid"]
    return found


def get(conn: sqlite3.Connection, uid: str, binned: bool = False) -> dict[str, Any]:
    """One item; one in the bin only when `binned` allows it."""
    row = conn.execute("SELECT * FROM captures_items WHERE uid = ?", (uid,)).fetchone()
    if row is None or (row["deleted_at"] and not binned):
        raise KeyError(uid)
    return dict(row)


def file_of(conn: sqlite3.Connection, db_path: Path | str, uid: str, binned: bool = False) -> Path:
    path = folder(db_path) / get(conn, uid, binned)["path"]
    if not path.is_file():
        raise KeyError(uid)
    return path


def mark(conn: sqlite3.Connection, uid: str, favourite: bool | None = None, archived: bool | None = None) -> None:
    get(conn, uid)
    if favourite is not None:
        conn.execute("UPDATE captures_items SET favourite = ? WHERE uid = ?", (int(bool(favourite)), uid))
    if archived is not None:
        conn.execute("UPDATE captures_items SET archived = ? WHERE uid = ?", (int(bool(archived)), uid))
    conn.commit()


def mark_many(conn: sqlite3.Connection, uids: list[str], favourite: bool | None = None, archived: bool | None = None) -> int:
    """`mark` for a selection: how many were changed. Unknown or binned items are passed over."""
    changed = 0
    for uid in _uids(uids):
        try:
            mark(conn, uid, favourite, archived)
            changed += 1
        except KeyError:
            continue
    return changed


def bin_many(conn: sqlite3.Connection, uids: list[str], restore: bool = False) -> int:
    changed = 0
    for uid in _uids(uids):
        try:
            bin_item(conn, uid, restore)
            changed += 1
        except KeyError:
            continue
    return changed


def _uids(uids: object) -> list[str]:
    if not isinstance(uids, list) or len(uids) > 5000:
        raise ValueError("Send a list of up to 5000 items")
    return list(dict.fromkeys(u for u in uids if isinstance(u, str) and u))


def bin_item(conn: sqlite3.Connection, uid: str, restore: bool = False) -> None:
    """Moves an item to the bin or back. The file stays where it is: nothing is removed from the folder."""
    get(conn, uid, binned=True)
    conn.execute("UPDATE captures_items SET deleted_at = ? WHERE uid = ?", ("" if restore else _now(), uid))
    conn.commit()


def _destination(root: Path, taken_day: str, name: str, digest: str) -> Path:
    year, month = taken_day[:4], taken_day[5:7]
    target = root / year / month / name
    if target.exists():  # another picture with the same name: this one keeps its own
        target = target.with_name(f"{target.stem}-{digest[:8]}{target.suffix}")
    return target


def add(conn: sqlite3.Connection, db_path: Path | str, source: Path, name: str, move: bool = True, source_kind: str = "upload") -> tuple[str, bool]:
    """Keeps a file: `(uid, new)`. One already kept (same content) is not stored again, and the extra file is removed when `move`."""
    kind = kind_of(name)
    if not kind:
        raise ValueError("Only pictures and videos can be kept here")
    digest = sha256_of(source)
    row = conn.execute("SELECT uid, deleted_at FROM captures_items WHERE hash = ?", (digest,)).fetchone()
    if row:
        if row["deleted_at"]:
            conn.execute("UPDATE captures_items SET deleted_at = '' WHERE uid = ?", (row["uid"],))
            conn.commit()
        if move and source.exists():
            source.unlink()
        return row["uid"], False
    meta = captures_meta.read(source, kind, name)
    taken = meta["taken_at"]
    root = folder(db_path)
    target = _destination(root, taken[:10], clean_name(name), digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    if move:
        source.replace(part)
    else:
        part.write_bytes(source.read_bytes())
    part.replace(target)
    return insert(conn, db_path, digest, target.relative_to(root).as_posix(), kind, target, meta, source_kind), True


EDITS = ".edits"  # inside the Photos folder, so the originals of edited pictures are synced and backed up, and hidden from the timeline


def replace(conn: sqlite3.Connection, db_path: Path | str, uid: str, source: Path, name: str) -> str:
    """An edited picture takes the place of the item it was made from: the same uid, date, place, albums and favourite, the new
    file and its size. The file it replaces is moved to `Photos/.edits/` with the time of the edit in its name, never removed."""
    item = get(conn, uid)
    kind = kind_of(name)
    if kind != item["kind"]:
        raise ValueError("An edited picture replaces a picture, and an edited video a video")
    digest = sha256_of(source)
    other = conn.execute("SELECT uid FROM captures_items WHERE hash = ?", (digest,)).fetchone()
    if other:
        if other["uid"] == uid:
            source.unlink(missing_ok=True)
            return uid  # nothing changed
        raise ValueError("This picture is already kept as another item")
    root = folder(db_path)
    old = root / item["path"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    if old.is_file():
        kept = root / EDITS / Path(item["path"]).parent / f"{old.stem}.{stamp}{old.suffix}"
        kept.parent.mkdir(parents=True, exist_ok=True)
        old.replace(kept)
        logger.info("Kept the original of an edited picture as %s", kept.relative_to(root).as_posix())
    target = old.with_name(clean_name(name))
    if target.exists():
        target = target.with_name(f"{target.stem}-{digest[:8]}{target.suffix}")
    target.parent.mkdir(parents=True, exist_ok=True)
    source.replace(target)
    meta = captures_meta.read(target, kind)
    conn.execute("UPDATE captures_items SET hash = ?, path = ?, mime = ?, filesize = ?, width = ?, height = ?, duration = ? WHERE uid = ?",
                 (digest, target.relative_to(root).as_posix(), MIME.get(target.suffix.lstrip(".").lower(), ""), target.stat().st_size,
                  meta["width"], meta["height"], meta["duration"], uid))
    conn.execute("DELETE FROM captures_looks WHERE uid = ?", (uid,))
    conn.commit()
    for copy in cache(db_path).rglob(f"{uid}.*"):  # the smaller copies and the poster were made from the old file
        copy.unlink(missing_ok=True)
    return uid


def insert(conn: sqlite3.Connection, db_path: Path | str, digest: str, rel: str, kind: str, target: Path, meta: dict[str, Any], source_kind: str) -> str:
    uid = str(uuid.uuid4())
    place = captures_places.nearest(meta["lat"], meta["lon"], Path(db_path).parent)
    ext = target.suffix.lstrip(".").lower()
    conn.execute("INSERT INTO captures_items (uid, hash, path, kind, mime, filesize, width, height, duration, taken_at, taken_day, added_at, camera, lat, lon, place, source) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (uid, digest, rel, kind, MIME.get(ext, ""), target.stat().st_size, meta["width"], meta["height"], meta["duration"], meta["taken_at"],
                  meta["taken_at"][:10], _now(), meta["camera"], meta["lat"], meta["lon"], place, source_kind))
    conn.commit()
    logger.info("Kept a %s from %s (%s)", kind, source_kind, rel)
    return uid
