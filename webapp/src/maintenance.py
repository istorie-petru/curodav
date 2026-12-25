"""The nightly care that lets a server run for a year without anyone looking after it.

A thread wakes every minute: it keeps the helper processes alive (module_workers.supervise_all) and, once a day from NIGHT_HOUR on
the server's clock, it
- tops up the recurring events (otherwise only done when a page is opened),
- lets SQLite refresh its query plans (`PRAGMA optimize`) and empties the write-ahead log into the database,
- gives back the room deleted rows left (VACUUM) once a month, only when a fifth of the file is empty and the disk has room for a
  second copy,
- removes stray upload files older than a day, and keeps the book conversions cache under CONVERSIONS_MAX_BYTES (the oldest go first;
  a book is converted again when it is opened).
Every step is on its own: one that fails is logged and the others still run. The app workers (Captures...) give their own database
the same care with `start_database_care`.
"""

from __future__ import annotations

import shutil
import sqlite3
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from . import clock, heartbeat, outside
from .log import get_logger

logger = get_logger(__name__)

NIGHT_HOUR = 4
TICK_SECONDS = 60
VACUUM_EVERY_DAYS = 30
VACUUM_EMPTY_SHARE = 0.2
VACUUM_EMPTY_MIN_BYTES = 8 * 1024 * 1024
UPLOAD_LEFTOVER_SECONDS = 24 * 3600
CONVERSIONS_MAX_BYTES = 5 * 1024 ** 3
LAST_NIGHT_KEY = "maintenance_last_night"
LAST_VACUUM_KEY = "maintenance_last_vacuum"


def due(last: str, today: date, hour: int) -> bool:
    """Tonight's care is due: not done today, and it is NIGHT_HOUR or later (or the last run is more than a day old, for a server
    that is switched off at night)."""
    if last == today.isoformat():
        return False
    stale = not last or last < (today - timedelta(days=1)).isoformat()
    return hour >= NIGHT_HOUR or stale


def care_database(conn: sqlite3.Connection, path: Path, *, vacuum_due: bool) -> dict[str, object]:
    """PRAGMA optimize, the write-ahead log folded back in, and VACUUM when due and worth it. Returns what was done."""
    done: dict[str, object] = {}
    conn.execute("PRAGMA optimize")
    done["optimize"] = True
    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    pages = conn.execute("PRAGMA page_count").fetchone()[0]
    empty = conn.execute("PRAGMA freelist_count").fetchone()[0]
    done["empty_bytes"] = empty * page_size
    if vacuum_due and pages and empty / pages >= VACUUM_EMPTY_SHARE and empty * page_size >= VACUUM_EMPTY_MIN_BYTES:
        size = path.stat().st_size if path.exists() else pages * page_size
        if shutil.disk_usage(path.parent).free > 2 * size:
            conn.commit()
            conn.execute("VACUUM")
            done["vacuum"] = True
        else:
            logger.warning("Not enough free disk to compact %s (needs twice its %d bytes)", path, size)
    conn.commit()
    row = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()  # last: VACUUM itself goes through the write-ahead log
    done["checkpoint_busy"] = bool(row and row[0])
    return done


def sweep_uploads(folder: Path, now: float | None = None) -> int:
    """Upload leftovers older than a day (a cut-off upload, a temporary file of a request that died); returns how many went."""
    now = time.time() if now is None else now
    gone = 0
    for item in folder.iterdir() if folder.is_dir() else []:
        try:
            if item.is_file() and now - item.stat().st_mtime > UPLOAD_LEFTOVER_SECONDS:
                item.unlink()
                gone += 1
        except OSError:
            continue
    return gone


def trim_cache(folder: Path, most: int = CONVERSIONS_MAX_BYTES) -> int:
    """Removes the least recently used files until the folder holds at most `most` bytes; returns the bytes freed."""
    if not folder.is_dir():
        return 0
    files = []
    for item in folder.iterdir():
        try:
            if item.is_file():
                stat = item.stat()
                files.append((max(stat.st_atime, stat.st_mtime), stat.st_size, item))
        except OSError:
            continue
    total = sum(size for _, size, _ in files)
    freed = 0
    for _, size, item in sorted(files, key=lambda f: f[0]):
        if total - freed <= most:
            break
        try:
            item.unlink()
            freed += size
        except OSError:
            continue
    return freed


def _step(name: str, fn) -> None:
    try:
        fn()
    except Exception:
        logger.exception("Nightly care: %s failed", name)


def night(db_path: Path, today: date | None = None) -> None:
    """Tonight's care of the hub. Each step on its own."""
    from . import db, event_series, uploads

    today = today or clock.today()
    with db.connect(db_path, reuse_schema=True) as conn:
        last_vacuum = db.get_app_meta(conn, LAST_VACUUM_KEY) or ""
        vacuum_due = not last_vacuum or last_vacuum <= (today - timedelta(days=VACUUM_EVERY_DAYS)).isoformat()

        def series() -> None:
            event_series.ensure_horizon(conn, today)
            conn.commit()

        def database() -> None:
            done = care_database(conn, Path(db_path), vacuum_due=vacuum_due)
            if vacuum_due:
                db.set_app_meta(conn, LAST_VACUUM_KEY, today.isoformat())
                conn.commit()
            logger.info("Nightly care of the database: %s", done)

        _step("recurring events", series)
        _step("database", database)
        _step("upload leftovers", lambda: sweep_uploads(uploads.temp_dir()))
        _step("book conversions", lambda: trim_cache(Path(db_path).parent / "book_conversions"))
        _step("outside services", lambda: outside.tell(conn))
        db.set_app_meta(conn, LAST_NIGHT_KEY, today.isoformat())
        conn.commit()


def tick(db_path: Path) -> None:
    from . import db, module_workers

    _step("helper processes", lambda: module_workers.supervise_all(db_path))
    with db.connect(db_path, reuse_schema=True) as conn:
        last = db.get_app_meta(conn, LAST_NIGHT_KEY) or ""
    if due(last, clock.today(), clock.local_hour()):
        night(db_path)


def start_scheduler(db_path: Path) -> threading.Event:
    stop = threading.Event()

    def loop() -> None:
        if stop.wait(30):
            return
        while True:
            heartbeat.beat("nightly care", TICK_SECONDS)
            try:
                tick(db_path)
            except Exception:
                logger.exception("Nightly care tick failed; trying again in a minute")
            if stop.wait(TICK_SECONDS):
                heartbeat.forget("nightly care")
                return

    threading.Thread(target=loop, daemon=True, name="nightly-care").start()
    return stop


def start_database_care(db_path: Path, connect) -> threading.Event:
    """The same nightly database care for an app worker's own database (`connect` is that app's store.connect; its app_meta table
    keeps the dates). The first run waits for the night after the worker started."""
    stop = threading.Event()
    started = clock.today().isoformat()

    def meta(conn: sqlite3.Connection, key: str) -> str:
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else ""

    def loop() -> None:
        while not stop.wait(TICK_SECONDS * 5):
            today = clock.today()
            try:
                conn = connect(db_path)
                try:
                    last = meta(conn, LAST_NIGHT_KEY) or started
                    if not due(last, today, clock.local_hour()):
                        continue
                    last_vacuum = meta(conn, LAST_VACUUM_KEY)
                    vacuum_due = not last_vacuum or last_vacuum <= (today - timedelta(days=VACUUM_EVERY_DAYS)).isoformat()
                    care_database(conn, Path(db_path), vacuum_due=vacuum_due)
                    keys = [LAST_NIGHT_KEY] + ([LAST_VACUUM_KEY] if vacuum_due else [])
                    conn.executemany("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                                     [(k, today.isoformat()) for k in keys])
                    conn.commit()
                finally:
                    conn.close()
            except Exception:
                logger.exception("Nightly care of %s failed", db_path)

    threading.Thread(target=loop, daemon=True, name="database-care").start()
    return stop
