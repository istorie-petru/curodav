"""Where Atlas's engine is and how Curodav runs it.

The engine's code ships with Curodav (`atlas/` beside `webapp/`); `curodav-ctl atlas install` gives it a Python environment of its own
(CC_ATLAS_PYTHON) and a data folder (CC_ATLAS_DATA: data packs, the data library, the place database, the lock of downloaded packs).
Curodav runs it only as separate processes, from the Atlas worker: builds, blank maps and the map maker on 127.0.0.1 (CC_ATLAS_PORT).
"""

from __future__ import annotations
from .. import i18n

import os
import sqlite3
from pathlib import Path

from .. import config, files_tree

CODE = Path(__file__).resolve().parents[3] / "atlas"
MOUNT = "/atlas/maker/app"  # where Curodav shows the map maker; the engine puts it in front of its own links
MAPS = ("Collections", i18n.N_("Maps"))


def python() -> str:
    """The engine's interpreter, or "" when Atlas is not installed."""
    path = os.environ.get("CC_ATLAS_PYTHON", "").strip()
    return path if path and os.access(path, os.X_OK) else ""


def ready() -> bool:
    return bool(python()) and (CODE / "cartobench" / "cli.py").is_file()


def port() -> int:
    try:
        return int(os.environ.get("CC_ATLAS_PORT", "") or 8766)
    except ValueError:
        return 8766


def data_dir() -> Path:
    override = os.environ.get("CC_ATLAS_DATA", "").strip()
    return Path(override).expanduser() if override else config.load_settings().db_path.parent / "atlas"


def maps_dir(conn: sqlite3.Connection) -> Path | None:
    """C: > Maps on disk, made when missing; None when the file tree has no root."""
    root = files_tree.root_for(conn)
    if root is None:
        return None
    path = root.joinpath(*MAPS)
    path.mkdir(parents=True, exist_ok=True)
    return path


def env(maps: Path, language: str = "") -> dict[str, str]:
    """`language`: the words printed on maps (legend, scale, notes), from Settings > General > Language > Atlas maps."""
    data = data_dir()
    return {"CARTOBENCH_LANGUAGE": language, "PYTHONPATH": str(CODE), "XDG_DATA_HOME": str(data / "data"), "XDG_CONFIG_HOME": str(data / "config"),
            "XDG_CACHE_HOME": str(data / "cache"), "CARTOBENCH_LOCK": str(data / "sources.lock"), "CARTOBENCH_MAPS": str(maps),
            "CARTOBENCH_BASE": MOUNT, "HOME": str(data)}


def command(*args: str) -> list[str]:
    return [python(), "-m", "cartobench.cli", *args]
