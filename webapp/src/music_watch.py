"""Keeps the songs library in step with the music folder: a few seconds after the last change in it (an upload, a move, a delete, from the
web or the phone) the folder is scanned, so a song put there is in Library > Music, on the phone and out of sync with nothing."""

from __future__ import annotations

import threading
from pathlib import Path

from .log import get_logger

DELAY = 6.0
logger = get_logger(__name__)
_lock = threading.Lock()
_timer: threading.Timer | None = None


def _run(db_path: str) -> None:
    from . import db, music

    root, read = music.folder(), music.reader()
    if root is None or read is None or not root.is_dir():
        return
    try:
        with db.connect(Path(db_path)) as conn:
            music.scan(conn, root, read)
    except Exception:
        logger.exception("Music scan after a change failed")


def notify(conn) -> None:
    """Something in the music folder changed: scan once things have been quiet for DELAY seconds."""
    global _timer
    row = conn.execute("PRAGMA database_list").fetchone()
    if not (row and row[2]):
        return
    with _lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(DELAY, _run, args=(row[2],))
        _timer.daemon = True
        _timer.start()
