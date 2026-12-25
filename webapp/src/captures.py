"""The hub's side of Curodav Captures, which runs as an app of its own (src/apps/captures/): its module switch, the worker the hub
starts and forwards /captures and /api/v1/captures to, the admin's folder for the Explorer and Syncthing, and the global search.

Until `curodav-ctl apps split captures` has moved a server's pictures out of the hub, the hub keeps them (its captures_* tables and
libraries/Photos) and answers Captures' paths with a note to run the split; a server that never had pictures starts in the new place.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import apps, modules
from .log import get_logger

logger = get_logger(__name__)
MODULE = "captures"
NAME = "captures"
WAIT_NOTE = "Captures moved into an app of its own. Its pictures are still in Curodav: run sudo curodav-ctl apps split captures on the server."
_known: dict[str, tuple[float, str]] = {}
_lock = threading.Lock()

modules.register(modules.Module(MODULE, "Curodav Captures", "/settings/web-apps/captures", icon="camera",
                                description="The pictures and videos you take: a timeline, places and albums, filled from your phone or a synced folder."))


def data_dir(db_path: Path | str) -> Path:
    return apps.data_dir(db_path, NAME)


def marker(db_path: Path | str) -> Path:
    """split.json, written by the split: {"state": "done", ...} once the pictures live in the app's folder."""
    return data_dir(db_path) / "split.json"


def _split_done(db_path: Path | str) -> bool:
    try:
        return json.loads(marker(db_path).read_text()).get("state") == "done"
    except (OSError, ValueError, AttributeError):
        return False


def _hub_has_items(db_path: Path | str) -> bool:
    try:
        conn = sqlite3.connect(f"file:{Path(db_path)}?mode=ro", uri=True)
    except sqlite3.Error:
        return False
    try:
        return conn.execute("SELECT 1 FROM captures_items LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def state(db_path: Path | str) -> str:
    """'waiting' (the pictures are still in the hub), else 'app'. Looked at again after a minute."""
    key = str(db_path)
    with _lock:
        seen = _known.get(key)
        if seen and time.monotonic() - seen[0] < 60:
            return seen[1]
    found = "app" if _split_done(db_path) or not _hub_has_items(db_path) else "waiting"
    with _lock:
        _known[key] = (time.monotonic(), found)
    return found


def forget() -> None:
    with _lock:
        _known.clear()


def _waiting(db_path: Path | str | None) -> str:
    return WAIT_NOTE if db_path and state(db_path) == "waiting" else ""


def folder(db_path: Path | str) -> Path:
    """The admin's pictures: the folder Collections > Photos and Syncthing's "photos" show. Made on first use."""
    path = Path(db_path).parent / "libraries" / "Photos" if state(db_path) == "waiting" else data_dir(db_path) / "files" / "admin"
    path.mkdir(parents=True, exist_ok=True)
    return path


apps.register(apps.App(NAME, MODULE, ("/captures", "/api/v1/captures"), "src.apps.captures.server", waiting=_waiting))


def search(conn: sqlite3.Connection, q: str, limit: int) -> list[dict[str, Any]] | None:
    """The admin's matches for the global search, from the worker; None when it does not answer."""
    answer = apps.call(NAME, "GET", "/captures/internal/search", params={"q": q, "limit": limit}, timeout=2.0)
    if answer is None:
        return None
    try:
        return list(answer.json().get("hits") or [])
    except ValueError:
        return None


def stats() -> dict[str, Any] | None:
    answer = apps.call(NAME, "GET", "/captures/internal/stats")
    try:
        return answer.json() if answer is not None else None
    except ValueError:
        return None


_timer: threading.Timer | None = None


def changed(delay: float = 6.0) -> None:
    """Something in the admin's folder changed (an upload in the Explorer, Syncthing): the worker looks once things are quiet."""
    global _timer
    with _lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(delay, lambda: apps.call(NAME, "POST", "/captures/internal/scan", timeout=600.0))
        _timer.daemon = True
        _timer.start()
