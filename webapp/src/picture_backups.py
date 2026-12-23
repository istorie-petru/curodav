"""Picture files in the backups. The database copy holds no pictures, so the folders that do (Art, banners and covers, and at the
highest level Captures' Photos) are mirrored next to it, in `<backup_dir>/files`. The level is chosen in Settings, Data &
Maintenance, Backups: the database only, with pictures, or with pictures and photos (the default). Their files are named by content, so a file is copied once and never
changes. The copy of a deleted picture stays as long as a database backup that names it is kept, then goes (`tidy`)."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from .log import get_logger

logger = get_logger(__name__)


LEVELS = (("off", "Database only"), ("mirror", "With pictures"), ("all", "With pictures and photos"))
SKIPPED = {".thumbs", ".stfolder", ".stversions"}  # remade thumbnails and Syncthing's own folders


def sources(db_path: Path, level: str = "mirror") -> dict[str, Path]:
    base = Path(db_path).parent
    found = {"Art": base / "libraries" / "Art", "banners": base / "banners", "covers": base / "library_files" / "covers"}
    if level == "all":
        from . import captures

        # every Captures account's pictures once the split moved them into the app's folder (canon 23), before that the hub's Photos
        found["Photos"] = base / "libraries" / "Photos" if captures.state(db_path) == "waiting" else captures.data_dir(db_path) / "files"
    return found


def mirror(db_path: Path, backup_dir: Path, level: str = "mirror") -> int:
    """Copies the picture files that are not in the mirror yet; returns how many were copied. Thumbnails are left out (they are remade)."""
    copied = 0
    for name, source in sources(db_path, level).items():
        if not source.is_dir():
            continue
        for path in source.rglob("*"):
            relative = path.relative_to(source)
            if SKIPPED & set(relative.parts) or path.suffix == ".part" or not path.is_file():
                continue
            target = Path(backup_dir) / "files" / name / relative
            if target.is_file() and target.stat().st_size == path.stat().st_size:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_suffix(target.suffix + ".part")
            shutil.copyfile(path, part)
            part.replace(target)
            copied += 1
    return copied


GONE = "files-gone.json"  # beside the mirror: {"<name>/<path>": the day its picture was first found gone}


def tidy(db_path: Path, backup_dir: Path, level: str, oldest_day: str) -> int:
    """Drops the copy of a picture deleted before the oldest database backup: no backup kept can name it any more, so nothing
    could restore it. A source folder that is missing, or has lost more than half its files at once (a disk not mounted, a sync
    gone wrong), is left alone. Returns how many copies went."""
    import json

    root = Path(backup_dir) / "files"
    record_path = Path(backup_dir) / GONE
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    from . import clock

    today = clock.now().astimezone().date().isoformat()
    still: dict[str, str] = {}
    removed = 0
    for name, source in sources(db_path, level).items():
        copies = root / name
        if not source.is_dir() or not copies.is_dir():
            still.update({k: v for k, v in record.items() if k.startswith(name + "/")})
            continue
        files = [p for p in copies.rglob("*") if p.is_file() and p.suffix != ".part"]
        gone = [p for p in files if not (source / p.relative_to(copies)).is_file()]
        if len(gone) * 2 > len(files) and len(gone) > 5:
            still.update({k: v for k, v in record.items() if k.startswith(name + "/")})
            continue
        for path in gone:
            key = f"{name}/{path.relative_to(copies).as_posix()}"
            since = record.get(key, today)
            if oldest_day and since < oldest_day:
                path.unlink(missing_ok=True)
                removed += 1
            else:
                still[key] = since
    tmp = record_path.with_name(GONE + ".part")
    tmp.write_text(json.dumps(still, indent=1), encoding="utf-8")
    tmp.replace(record_path)
    return removed


SETTING = "picture_backups"  # app_meta: one of LEVELS' keys
DEFAULT = "all"  # István, 2026-12-09: photos are backed up too unless the user chooses less


def level(db_path: Path) -> str:
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (SETTING,)).fetchone()
    except sqlite3.Error:
        return DEFAULT
    return row[0] if row and row[0] in dict(LEVELS) else DEFAULT


def enabled(db_path: Path) -> bool:
    return level(db_path) != "off"


def safely(db_path: Path, backup_dir: Path) -> None:
    try:
        chosen = level(db_path)
        if chosen != "off":
            mirror(db_path, backup_dir, chosen)
            from . import auto_backups

            kept = auto_backups.list_backups(backup_dir)
            if kept:
                tidy(db_path, backup_dir, chosen, kept[-1]["day"])
    except Exception:
        logger.exception("Backing up picture files failed")
