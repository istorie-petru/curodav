"""What takes room on the disk: Curodav's data folder counted by part (database, backups, books, music, films, photos,
pictures, Syncthing's trash, thumbnails and caches...), with the disk's own size and free room, for Settings, Data &
Maintenance, Storage.

Counting walks every file once (a large library takes a while), so it runs in the background and its result is kept in
`<backup_dir>/storage.json`; the page shows the last count and starts a new one when that is older than STALE_HOURS. Links are
not followed: a folder linked in from elsewhere (a local build's music folder) is listed as linked, not counted. A file with
several hard links is counted once.

Feature document: curodav-notes/documentation/canon.md (21. Server, storage)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .log import get_logger

logger = get_logger(__name__)

STALE_HOURS = 6
RESULT = "storage.json"
# key, label, colour slot (1-8, the chart palette in a fixed order; 0 = grey, shown in the bar as Other), hint
PARTS = (
    ("database", "Database", 1, "Records, notes' text and versions, the index of your files"),
    ("backups", "Backups", 2, ""),
    ("books", "Books and articles", 3, ""),
    ("music", "Music", 4, ""),
    ("videos", "Films and videos", 5, ""),
    ("photos", "Photos", 6, ""),
    ("pictures", "Pictures and art", 7, "Pineart, banners and covers"),
    ("trash", "Syncthing trash and Bin", 8, "What a sync deleted or replaced is kept 30 days; the Bin until emptied"),
    ("notes", "Notes", 0, "The notes' Markdown files and their pictures"),
    ("maps", "Maps", 0, "Map files, and what Atlas left on the server until it is removed"),
    ("volumes", "Your own files", 0, "α, Templates and the folders devices share"),
    ("caches", "Thumbnails and caches", 0, "Made again when needed"),
    ("syncthing", "Sync index", 0, "Syncthing's own database"),
    ("logs", "Logs", 0, ""),
    ("other", "Other", 0, ""),
)
BACKUP_PARTS = (("copies", "database copies"), ("restic", "differences-only backups"), ("pictures", "picture copies"), ("updates", "update snapshots"),
                ("migrations", "migration copies"), ("json", "JSON backups"), ("other", "other"))
_UPDATE = re.compile(r"^(pre-update|before-revert|pre-preview|preview-data)-")
_COLLECTIONS = {"Notes": "notes", "Books": "books", "Articles": "books", "Library": "books", "Music": "music", "Videos": "videos",
                "Photos": "photos", "Pictures": "pictures", "Maps": "maps"}
_LIBRARIES = {"Music": "music", "Calibre": "books", "Art": "pictures", "Pineart": "pictures", "Photos": "photos", "Volumes": "volumes"}
_TOP = {"photo_cache": "caches", "browse_covers": "caches", "library_files": "books", "banners": "pictures", "syncthing": "syncthing",
        "services": "logs", "atlas": "maps"}  # "atlas": what Atlas left beside the database until `curodav-ctl atlas remove`
# The donut shows apps, not folders: key, label, colour slot, the counted parts inside it (the spheres: the hub, Curodemic and
# the media apps; backups apart because they are what grows; trash and caches are upkeep that can be let go).
GROUPS = (
    ("curodav", "Curodav", 1, ("database", "volumes", "syncthing", "logs", "other")),
    ("backups", "Backups", 2, ("backups",)),
    ("curodemic", "Curodemic", 3, ("notes", "maps")),
    ("plack", "Plack", 4, ("books",)),
    ("sound", "Sound", 5, ("music", "videos")),
    ("pineart", "Pineart", 6, ("pictures",)),
    ("captures", "Captures", 7, ("photos",)),
    ("upkeep", "Trash and caches", 8, ("trash", "caches")),
)
_lock = threading.Lock()


def classify(parts: tuple[str, ...], db_name: str) -> tuple[str, str]:
    """The part (and for backups the kind of backup) a file belongs to, from its path inside the data folder."""
    if ".stversions" in parts or parts[:3] == ("files", "System", "Bin"):
        return "trash", ""
    if ".thumbs" in parts or ".cache" in parts:
        return "caches", ""
    top, name = parts[0], parts[-1]
    if top == "backups":
        if len(parts) > 2 and parts[1] == "snapshots":
            return "backups", "copies"
        if len(parts) > 2 and parts[1] == "restic":
            return "backups", "restic"
        if len(parts) > 2 and parts[1] == "files":
            return "backups", "pictures"
        if _UPDATE.match(parts[1]):
            return "backups", "updates"
        if name.startswith("backup-") and name.endswith(".json"):
            return "backups", "json"
        return "backups", "other"
    if len(parts) == 1:
        if ".before-migration-" in name:
            return "backups", "migrations"
        if name.startswith(db_name) or name.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm")):
            return "database", ""
        if name.endswith(".log"):
            return "logs", ""
        return "other", ""
    if top == "files":
        if len(parts) > 3 and parts[1] == "Collections":
            return _COLLECTIONS.get(parts[2], "volumes"), ""
        return "volumes", ""
    if top == "libraries" and len(parts) > 2:
        return _LIBRARIES.get(parts[1], "other"), ""
    if top == "apps" and len(parts) > 2 and parts[1] == "captures":  # Captures' own folder (canon 23): its people's pictures and its database
        return {"files": "photos", "thumbs": "caches", "backups": "backups"}.get(parts[2], "photos"), ("other" if parts[2] == "backups" else "")
    return _TOP.get(top, "other"), ""


def _roots(db_path: Path, backup_dir: Path, photo_cache: Path) -> list[tuple[Path, tuple[str, ...]]]:
    """The folders to walk, each with the path it stands for inside the data folder."""
    base = Path(db_path).parent
    roots = [(base, ())]
    files = Path(os.environ.get("CC_FILES_DIR", "").strip() or base / "files").expanduser()
    for path, prefix in ((files, ("files",)), (Path(backup_dir), ("backups",)), (Path(photo_cache), ("photo_cache",))):
        try:
            inside = path.resolve().is_relative_to(base.resolve())
        except OSError:
            continue
        if not inside and path.is_dir():
            roots.append((path, prefix))
    return roots


def count(db_path: Path, backup_dir: Path, photo_cache: Path, second_disk: Path | None = None) -> dict[str, Any]:
    """Walks the data folder once and adds up every part."""
    started = time.monotonic()
    sizes = {key: 0 for key, *_ in PARTS}
    files = {key: 0 for key, *_ in PARTS}
    backups = {key: 0 for key, _ in BACKUP_PARTS}
    seen: set[tuple[int, int]] = set()
    linked: list[str] = []
    db_name = Path(db_path).name
    roots = _roots(db_path, backup_dir, photo_cache)
    skip = {str(p) for p, prefix in roots if prefix}  # walked as roots of their own
    for root, prefix in roots:
        stack: list[tuple[str, tuple[str, ...]]] = [(str(root), prefix)]
        while stack:
            folder, rel = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                parts = rel + (entry.name,)
                try:
                    if entry.is_symlink():
                        if entry.is_dir():
                            linked.append("/".join(parts))
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.path not in skip:
                            stack.append((entry.path, parts))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_nlink > 1:
                    key = (st.st_dev, st.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                size = getattr(st, "st_blocks", 0) * 512 or st.st_size
                part, sub = classify(parts, db_name)
                sizes[part] += size
                files[part] += 1
                if sub:
                    backups[sub] += size
    usage = shutil.disk_usage(Path(db_path).parent)
    result: dict[str, Any] = {
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "seconds": round(time.monotonic() - started, 1),
        "disk": {"total": usage.total, "used": usage.used, "free": usage.free},
        "parts": [{"key": key, "label": label, "slot": slot, "hint": hint, "bytes": sizes[key], "files": files[key]}
                  for key, label, slot, hint in PARTS],
        "backups": backups,
        "linked": sorted(linked)[:20],
    }
    if second_disk is not None and second_disk.is_dir():
        disk = shutil.disk_usage(second_disk)
        used = sum(getattr(p.stat(), "st_blocks", 0) * 512 for p in second_disk.rglob("*") if p.is_file() and not p.is_symlink())
        result["second_disk"] = {"path": str(second_disk), "bytes": used, "total": disk.total, "free": disk.free}
    return result


def read(backup_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads((Path(backup_dir) / RESULT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def running() -> bool:
    return _lock.locked()


def refresh(db_path: Path, backup_dir: Path, photo_cache: Path) -> dict[str, Any] | None:
    """Counts now and keeps the result; None when a count is already running."""
    from . import backup_watch

    if not _lock.acquire(blocking=False):
        return None
    try:
        if not Path(db_path).parent.is_dir():  # the data folder went away while waiting (a test's, or a moved one)
            return None
        result = count(db_path, backup_dir, photo_cache, backup_watch.disk_path(backup_dir))
        target = Path(backup_dir) / RESULT
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(RESULT + ".part")
        tmp.write_text(json.dumps(result, indent=1), encoding="utf-8")
        tmp.replace(target)
        logger.info("Counted the storage in %ss", result["seconds"])
        return result
    except Exception:
        logger.exception("Counting the storage failed")
        return None
    finally:
        _lock.release()


def refresh_in_background(db_path: Path, backup_dir: Path, photo_cache: Path) -> bool:
    if running():
        return False
    threading.Thread(target=refresh, args=(db_path, backup_dir, photo_cache), daemon=True, name="storage-count").start()
    return True


def stale(data: dict[str, Any]) -> bool:
    try:
        at = datetime.fromisoformat(data["at"])
    except (KeyError, ValueError):
        return True
    return (datetime.now().astimezone() - at).total_seconds() > STALE_HOURS * 3600


def view(data: dict[str, Any]) -> dict[str, Any]:
    """What the page draws: a donut for the whole disk (a slice per app of GROUPS in colour, other volumes hatched, free room
    light), one key per slice, and the detail each slice shows when pointed at (what is inside it). Slices are drawn between
    SLICE_MIN and SLICE_MAX of the circle, so a small part (or 1 GB free of 1 TB) can still be seen and pointed at."""
    if not data:
        return {}
    disk = data["disk"]
    parts = [p for p in data["parts"] if p["bytes"] > 0]
    ours = sum(p["bytes"] for p in parts)
    others = max(disk["used"] - ours, 0)
    total = disk["total"] or 1
    b = data.get("backups") or {}
    backup_bits = [(label, _size(b[key])) for key, label in BACKUP_PARTS if b.get(key)]
    by_key = {p["key"]: p for p in parts}
    slices = []
    for key, label, slot, inside in GROUPS:
        members = sorted((by_key[k] for k in inside if k in by_key), key=lambda p: -p["bytes"])
        size = sum(p["bytes"] for p in members)
        if not size:
            continue
        bits = backup_bits if key == "backups" else [(p["label"], _size(p["bytes"])) for p in members] if len(members) > 1 else []
        alone = members[0]["hint"] or members[0]["label"] if len(members) == 1 else ""
        slices.append({"key": key, "label": label, "bytes": size, "cls": f"storage-s{slot}", "dot": f"storage-dot-{slot}",
                       "hint": "" if bits else alone, "bits": bits})
    slices.sort(key=lambda piece: -piece["bytes"])  # biggest app first; colours stay with the app
    if others:
        slices.append({"key": "others", "label": "Other volumes", "bytes": others, "cls": "storage-sx", "dot": "storage-dot-x",
                       "hint": "Everything else on this disk: the system and other programs", "bits": []})
    if disk["free"]:
        slices.append({"key": "free", "label": "Free", "bytes": disk["free"], "cls": "storage-sf", "dot": "storage-dot-f", "hint": "", "bits": []})
    for piece in slices:
        piece["share"] = piece["bytes"] / total * 100
    start = 0.0
    for piece, size in zip(slices, _drawn([s["bytes"] for s in slices])):
        piece["path"] = _ring(start, start + size)
        start += size
    return {"slices": slices, "ours": ours, "others": others, "disk": disk, "used_share": disk["used"] / total * 100,
            "free_share": disk["free"] / total * 100, "others_share": others / total * 100,
            "second_disk": data.get("second_disk"), "linked": data.get("linked") or [], "at": data["at"]}


# Slices follow the square root of the size (bigger still looks bigger, a small part is not lost), then never under SLICE_MIN or
# over SLICE_MAX of the circle: every part stays visible, free room too, and no part swallows the rest.
SLICE_POWER, SLICE_MIN, SLICE_MAX = 0.5, 0.03, 0.6


def _drawn(sizes: list[int]) -> list[float]:
    """How much of the circle each slice takes: in proportion to the square root of its size, never under SLICE_MIN or over
    SLICE_MAX (the numbers shown stay the true ones). Slices pushed to a bound keep it; the others share what is left in
    proportion, until all fit."""
    sizes = [max(size, 0) ** SLICE_POWER for size in sizes]
    n = len(sizes)
    if not n:
        return []
    low, high = min(SLICE_MIN, 1 / n), max(SLICE_MAX, 1 / n)
    fixed: dict[int, float] = {}
    while True:
        free = [i for i in range(n) if i not in fixed]
        room = 1 - sum(fixed.values())
        weight = sum(sizes[i] for i in free) or 1
        share = {i: (sizes[i] / weight * room if weight else room / len(free)) for i in free}
        over = [i for i in free if share[i] > high]
        under = [i for i in free if share[i] < low]
        if not over and not under:
            fixed.update(share)
            break
        for i in over or under:
            fixed[i] = high if over else low
        if len(fixed) == n:
            break
    total = sum(fixed.values()) or 1
    return [fixed[i] / total for i in range(n)]


def _ring(a: float, z: float, outer: float = 100, inner: float = 64) -> str:
    """An SVG path for the part of the ring from fraction a to z of the circle, starting at the top and going clockwise."""
    import math

    z = min(z, a + 0.99995)
    large = 1 if z - a > 0.5 else 0

    def point(r: float, f: float) -> str:
        t = 2 * math.pi * f - math.pi / 2
        return f"{100 + r * math.cos(t):.2f} {100 + r * math.sin(t):.2f}"

    return (f"M{point(outer, a)} A{outer} {outer} 0 {large} 1 {point(outer, z)} L{point(inner, z)} "
            f"A{inner} {inner} 0 {large} 0 {point(inner, a)}Z")


def _size(n: int) -> str:
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "kB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} TB"
