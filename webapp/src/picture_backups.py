"""Picture files in the backups. The database copy holds no pictures, so the folders that do (Art, banners and covers) are
mirrored next to it, in `<backup_dir>/files`. Their files are named by content, so a file is copied once and never
changes; the mirror only grows, which keeps a purged picture recoverable until the mirror is cleared by hand."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from .log import get_logger

logger = get_logger(__name__)


def sources(db_path: Path) -> dict[str, Path]:
    base = Path(db_path).parent
    return {"Art": base / "libraries" / "Art", "banners": base / "banners", "covers": base / "library_files" / "covers"}


def mirror(db_path: Path, backup_dir: Path) -> int:
    """Copies the picture files that are not in the mirror yet; returns how many were copied. Thumbnails are left out (they are remade)."""
    copied = 0
    for name, source in sources(db_path).items():
        if not source.is_dir():
            continue
        for path in source.rglob("*"):
            relative = path.relative_to(source)
            if ".thumbs" in relative.parts or path.suffix == ".part" or not path.is_file():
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


SETTING = "picture_backups"  # app_meta: "mirror" (the default) or "off"; the levelled backup settings will own this


def enabled(db_path: Path) -> bool:
    try:
        with sqlite3.connect(db_path) as conn:
            row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (SETTING,)).fetchone()
    except sqlite3.Error:
        return True
    return not row or row[0] != "off"


def safely(db_path: Path, backup_dir: Path) -> None:
    try:
        if enabled(db_path):
            mirror(db_path, backup_dir)
    except Exception:
        logger.exception("Backing up picture files failed")
