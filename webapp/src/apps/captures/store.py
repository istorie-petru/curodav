"""Curodav Captures' store: whose pictures and videos these are, where their files are, and keeping, marking and binning them.

Every row belongs to one account (`owner`), and every function here takes the account it works for (`Owner`) and never reaches past
it. An account's files are ordinary files in `files/<folder>/YYYY/MM/` of the app's data folder (Syncthing can fill the admin's).
Smaller copies, which carry no metadata, are made on first use in `thumbs/`, and unfinished uploads wait in `files/.parts/`, so
nothing synced ever holds them.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import heic, meta, places, raw
from ...log import get_logger

logger = get_logger(__name__)
HEIC = heic.AVAILABLE  # whether HEIC pictures can be read (pillow-heif is installed)
PHOTO_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "avif"} | raw.EXTENSIONS
VIDEO_EXTENSIONS = {"mp4", "mov", "m4v", "webm", "mkv", "3gp"}
MIME = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif", "heic": "image/heic", "heif": "image/heif",
        "avif": "image/avif", **raw.MIME, "mp4": "video/mp4", "mov": "video/quicktime", "m4v": "video/mp4", "webm": "video/webm", "mkv": "video/x-matroska", "3gp": "video/3gpp"}
EDITS = ".edits"  # inside the account's folder, so the originals of edited pictures are synced and backed up, and hidden from the timeline


@dataclass(frozen=True)
class Owner:
    """The account a call works for: its id (the `owner` of its rows), the app's data folder and its own files folder."""
    id: int
    data: Path
    folder: str
    limit: int = 0  # bytes it may keep, 0 for no limit

    @property
    def root(self) -> Path:
        path = self.data / "files" / self.folder
        path.mkdir(parents=True, exist_ok=True)
        return path


def owner_of(data: Path, account: dict[str, Any]) -> Owner:
    return Owner(account["id"], Path(data), account["folder"], account.get("storage_limit") or 0)


def thumbs(data: Path, *parts: str) -> Path:
    """Smaller copies and video frames, by uid: outside every account's folder, so nothing syncs them."""
    path = Path(data).joinpath("thumbs", *parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def parts(data: Path) -> Path:
    """Unfinished uploads, on the same disk as the files so a finished one is a rename."""
    path = Path(data) / "files" / ".parts"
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


def used(conn: sqlite3.Connection, who: Owner) -> int:
    """The bytes an account keeps, the bin included (its files are still on the disk)."""
    return conn.execute("SELECT COALESCE(SUM(filesize), 0) FROM captures_items WHERE owner = ?", (who.id,)).fetchone()[0]


def check_room(conn: sqlite3.Connection, who: Owner, size: int) -> None:
    if who.limit and used(conn, who) + size > who.limit:
        raise ValueError("There is no room left in this account; ask the admin for more")


def known(conn: sqlite3.Connection, who: Owner, hashes: list[str]) -> dict[str, str]:
    """Which of these content hashes the account already keeps (not in the bin): {hash: uid}. A phone asks before it sends."""
    found: dict[str, str] = {}
    wanted = [h.lower() for h in hashes if isinstance(h, str) and re.fullmatch(r"[0-9a-fA-F]{64}", h)]
    for i in range(0, len(wanted), 500):
        part = wanted[i:i + 500]
        for row in conn.execute(f"SELECT hash, uid FROM captures_items WHERE owner = ? AND deleted_at = '' AND hash IN ({','.join('?' * len(part))})", [who.id, *part]):  # noqa: S608
            found[row["hash"]] = row["uid"]
    return found


def get(conn: sqlite3.Connection, who: Owner, uid: str, binned: bool = False) -> dict[str, Any]:
    """One of the account's items; one in the bin only when `binned` allows it. Another account's item is not there."""
    row = conn.execute("SELECT * FROM captures_items WHERE uid = ? AND owner = ?", (uid, who.id)).fetchone()
    if row is None or (row["deleted_at"] and not binned):
        raise KeyError(uid)
    return dict(row)


def file_of(conn: sqlite3.Connection, who: Owner, uid: str, binned: bool = False) -> Path:
    path = who.root / get(conn, who, uid, binned)["path"]
    if not path.is_file():
        raise KeyError(uid)
    return path


def mark(conn: sqlite3.Connection, who: Owner, uid: str, favourite: bool | None = None, archived: bool | None = None) -> None:
    get(conn, who, uid)
    if favourite is not None:
        conn.execute("UPDATE captures_items SET favourite = ? WHERE uid = ? AND owner = ?", (int(bool(favourite)), uid, who.id))
    if archived is not None:
        conn.execute("UPDATE captures_items SET archived = ? WHERE uid = ? AND owner = ?", (int(bool(archived)), uid, who.id))
    conn.commit()


def mark_many(conn: sqlite3.Connection, who: Owner, uids: list[str], favourite: bool | None = None, archived: bool | None = None) -> int:
    """`mark` for a selection: how many were changed. Unknown, binned or other accounts' items are passed over."""
    changed = 0
    for uid in _uids(uids):
        try:
            mark(conn, who, uid, favourite, archived)
            changed += 1
        except KeyError:
            continue
    return changed


def bin_many(conn: sqlite3.Connection, who: Owner, uids: list[str], restore: bool = False) -> int:
    changed = 0
    for uid in _uids(uids):
        try:
            bin_item(conn, who, uid, restore)
            changed += 1
        except KeyError:
            continue
    return changed


def _uids(uids: object) -> list[str]:
    if not isinstance(uids, list) or len(uids) > 5000:
        raise ValueError("Send a list of up to 5000 items")
    return list(dict.fromkeys(u for u in uids if isinstance(u, str) and u))


def bin_item(conn: sqlite3.Connection, who: Owner, uid: str, restore: bool = False) -> None:
    """Moves an item to the bin or back. The file stays where it is: nothing is removed from the folder."""
    get(conn, who, uid, binned=True)
    conn.execute("UPDATE captures_items SET deleted_at = ? WHERE uid = ? AND owner = ?", ("" if restore else _now(), uid, who.id))
    conn.commit()


def _destination(root: Path, taken_day: str, name: str, digest: str) -> Path:
    year, month = taken_day[:4], taken_day[5:7]
    target = root / year / month / name
    if target.exists():  # another picture with the same name: this one keeps its own
        target = target.with_name(f"{target.stem}-{digest[:8]}{target.suffix}")
    return target


def add(conn: sqlite3.Connection, who: Owner, source: Path, name: str, move: bool = True, source_kind: str = "upload") -> tuple[str, bool]:
    """Keeps a file for the account: `(uid, new)`. One it already keeps (same content) is not stored again, and the extra file is
    removed when `move`. The same picture in another account is that account's own copy."""
    kind = kind_of(name)
    if not kind:
        raise ValueError("Only pictures and videos can be kept here")
    digest = sha256_of(source)
    row = conn.execute("SELECT uid, deleted_at FROM captures_items WHERE owner = ? AND hash = ?", (who.id, digest)).fetchone()
    if row:
        if row["deleted_at"]:
            conn.execute("UPDATE captures_items SET deleted_at = '' WHERE uid = ?", (row["uid"],))
            conn.commit()
        if move and source.exists():
            source.unlink()
        return row["uid"], False
    check_room(conn, who, source.stat().st_size)
    found = meta.read(source, kind, name)
    target = _destination(who.root, found["taken_at"][:10], clean_name(name), digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    if move:
        source.replace(part)
    else:
        part.write_bytes(source.read_bytes())
    part.replace(target)
    return insert(conn, who, digest, target.relative_to(who.root).as_posix(), kind, target, found, source_kind), True


def replace(conn: sqlite3.Connection, who: Owner, uid: str, source: Path, name: str) -> str:
    """An edited picture takes the place of the item it was made from: the same uid, date, place, albums and favourite, the new
    file and its size. The file it replaces is moved to `.edits/` with the time of the edit in its name, never removed."""
    item = get(conn, who, uid)
    kind = kind_of(name)
    if kind != item["kind"]:
        raise ValueError("An edited picture replaces a picture, and an edited video a video")
    digest = sha256_of(source)
    other = conn.execute("SELECT uid FROM captures_items WHERE owner = ? AND hash = ?", (who.id, digest)).fetchone()
    if other:
        if other["uid"] == uid:
            source.unlink(missing_ok=True)
            return uid  # nothing changed
        raise ValueError("This picture is already kept as another item")
    root = who.root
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
    found = meta.read(target, kind)
    conn.execute("UPDATE captures_items SET hash = ?, path = ?, mime = ?, filesize = ?, width = ?, height = ?, duration = ? WHERE uid = ? AND owner = ?",
                 (digest, target.relative_to(root).as_posix(), MIME.get(target.suffix.lstrip(".").lower(), ""), target.stat().st_size,
                  found["width"], found["height"], found["duration"], uid, who.id))
    conn.execute("DELETE FROM captures_looks WHERE uid = ? AND owner = ?", (uid, who.id))
    for table in ("captures_vectors", "captures_faces", "captures_ai_done", "captures_ai_failed", "captures_playable", "captures_sha1"):  # worked out again
        conn.execute(f"DELETE FROM {table} WHERE uid = ? AND owner = ?", (uid, who.id))  # noqa: S608  a fixed table name
    conn.commit()
    for copy in thumbs(who.data).rglob(f"{uid}.*"):  # the smaller copies and the poster were made from the old file
        copy.unlink(missing_ok=True)
    return uid


def insert(conn: sqlite3.Connection, who: Owner, digest: str, rel: str, kind: str, target: Path, found: dict[str, Any], source_kind: str) -> str:
    uid = str(uuid.uuid4())
    place = places.nearest(found["lat"], found["lon"])
    ext = target.suffix.lstrip(".").lower()
    conn.execute("INSERT INTO captures_items (owner, uid, hash, path, kind, mime, filesize, width, height, duration, taken_at, taken_day, added_at, camera, lat, lon, place, source) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (who.id, uid, digest, rel, kind, MIME.get(ext, ""), target.stat().st_size, found["width"], found["height"], found["duration"], found["taken_at"],
                  found["taken_at"][:10], _now(), found["camera"], found["lat"], found["lon"], place, source_kind))
    conn.commit()
    logger.info("Kept a %s from %s for account %s", kind, source_kind, who.id)
    return uid
