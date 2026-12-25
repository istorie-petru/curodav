"""Automatic backups: a complete copy of the database at 10:00 and 18:00 and at every server start, kept in tiers (all of the
last two days, then one a day for two weeks, one a week for two months, one a month for a year), and the ways back from one:
the whole database, or only one note or one discipline.

Feature document: curodav-notes/documentation/canon.md (21. Server, backups)

An automatic copy whose data is the same as the newest backup's is not kept: the day's slot counts as made ("unchanged").
The data is compared by a fingerprint of every table but the derived and passing ones (search indexes, sessions, the bell,
timings). When backups grow past SPACE_SHARE of the disk or the disk has less than SPACE_FREE left, the oldest are thinned
first (never the last two days) and the bell says so.

A copy is made with SQLite's online backup API and stored gzipped in `<backup_dir>/snapshots`, named
`curodav-<YYYYMMDD-HHMM>-<kind>.sqlite.gz` in the user's time. A daily copy that was missed because the server was off is
made when the scheduler first runs after its time. The JSON backups of Settings, Data stay for moving data elsewhere.
A whole restore keeps a "before restoring" copy first; restoring one thing records an API change, so it has its own Undo.
"""

from __future__ import annotations

import atexit
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import zlib
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from . import backup_watch, clock, picture_backups
from .log import get_logger

logger = get_logger(__name__)

DAILY = {"morning": "10:00", "evening": "18:00"}
KINDS = {"morning": "Morning", "evening": "Evening", "start": "Server start", "restore": "Before restoring", "manual": "Made by hand"}
KEEP_DAYS = 7  # what the Settings timeline and the second disk's "all of the last week" mean by recent
KEEP_START = 5
# (age limit, one per period): everything younger than the first; then the newest of each period up to its age limit
TIERS = ((timedelta(days=2), ""), (timedelta(days=14), "day"), (timedelta(days=61), "week"), (timedelta(days=365), "month"))
SPACE_SHARE = 0.10
SPACE_FREE = 5 * 1024 ** 3
FINGERPRINTS = "fingerprints.json"
UNCHANGED = "unchanged.json"
VOLATILE = ("perf_daily", "notifications", "processes", "login_sessions", "api_activity", "module_activity",
            "file_tree", "note_files")  # passing, or an index of files on disk that is made again
_PASSING_META = re.compile(r"(_last|_signature|_checked|_checked_at|_seen|_run_at)$")  # app_meta keys that only note when a job ran
_NAME = re.compile(r"^curodav-(\d{8})-(\d{4})-(morning|evening|start|restore|manual)\.sqlite\.gz$")
_lock = threading.Lock()


class BackupError(RuntimeError):
    pass


class Unchanged(Exception):
    """Nothing changed since the newest backup, which stands for this one: args[0] is its path."""


def fingerprint(conn: sqlite3.Connection) -> str:
    """The data, row by row, of every table but the derived (search indexes) and passing ones (VOLATILE)."""
    digest = hashlib.sha256()
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    for table in tables:
        if table.startswith("sqlite_") or "_fts" in table or table in VOLATILE:
            continue
        digest.update(table.encode())
        for row in conn.execute(f'SELECT * FROM "{table}"'):
            if table == "app_meta" and _PASSING_META.search(str(row[0])):
                continue
            digest.update(repr(row).encode())
    return digest.hexdigest()


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: dict[str, Any]) -> None:
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def folder(backup_dir: Path) -> Path:
    return Path(backup_dir) / "snapshots"


def _local_now() -> datetime:
    return clock.now().astimezone()


def make(db_path: Path, backup_dir: Path, kind: str, skip_unchanged: bool = False) -> Path:
    """Copies the live database into a new compressed backup and prunes old ones. With `skip_unchanged` (the scheduler's
    copies), raises Unchanged instead when the data is the same as the newest backup's."""
    target_dir = folder(backup_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    with _lock, tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "copy.sqlite"
        source, copy = sqlite3.connect(db_path), sqlite3.connect(raw)
        try:
            source.backup(copy)
            check = [r[0] for r in copy.execute("PRAGMA quick_check").fetchall()]
            mark = fingerprint(copy) if check == ["ok"] else ""
        finally:
            copy.close()
            source.close()
        if check != ["ok"]:  # a damaged copy is never kept as a backup: the failure reaches the bell instead
            raise BackupError("The copy failed its check: " + "; ".join(check[:3]))
        marks = _read(target_dir / FINGERPRINTS)
        newest = next((e for e in list_backups(backup_dir)), None)
        if skip_unchanged and newest is not None and marks.get(newest["name"]) == mark:
            day = _local_now().date().isoformat()
            made = _read(target_dir / UNCHANGED)
            made = {d: v for d, v in made.items() if d >= (_local_now().date() - timedelta(days=KEEP_DAYS)).isoformat()}
            made.setdefault(day, {})[kind] = newest["name"]
            _write(target_dir / UNCHANGED, made)
            raise Unchanged(target_dir / newest["name"])
        path = _new_path(target_dir, kind)
        marks[path.name] = mark
        _write(target_dir / FINGERPRINTS, marks)
        partial = path.with_suffix(".gz.part")
        with open(raw, "rb") as fin, gzip.open(partial, "wb", compresslevel=6) as fout:
            shutil.copyfileobj(fin, fout)
        partial.chmod(0o600)
        partial.replace(path)
    prune(backup_dir)
    picture_backups.safely(db_path, backup_dir)
    _warm_size(backup_dir)
    return path


def _new_path(target_dir: Path, kind: str) -> Path:
    """The name for a backup made now. One made in the same minute keeps its own: this one takes the next free minute, so a
    second restore never writes over the copy the first one kept."""
    at = _local_now()
    while (path := target_dir / f"curodav-{at:%Y%m%d-%H%M}-{kind}.sqlite.gz").exists():
        at += timedelta(minutes=1)
    return path


def _warm_size(backup_dir: Path) -> None:
    """Adds up the backups folder now, in the backup's own thread, so Settings > Data & Maintenance finds it counted."""
    from . import data_health

    try:
        data_health._dir_size_bytes(Path(backup_dir))
    except Exception:
        logger.exception("Counting the backups folder failed")


def _entry(path: Path) -> dict[str, Any] | None:
    match = _NAME.match(path.name)
    if not match:
        return None
    at = datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M")
    return {"name": path.name, "kind": match.group(3), "label": KINDS[match.group(3)], "at": at, "day": at.date().isoformat(),
            "time": at.strftime("%H:%M"), "size": path.stat().st_size, "size_label": f"{path.stat().st_size / 1_000_000:.1f} MB"}


def list_backups(backup_dir: Path) -> list[dict[str, Any]]:
    """Every automatic backup, newest first."""
    target = folder(backup_dir)
    if not target.exists():
        return []
    found = [e for e in (_entry(p) for p in target.glob("curodav-*.sqlite.gz")) if e]
    return sorted(found, key=lambda e: (e["at"], e["name"]), reverse=True)


def timeline(backup_dir: Path) -> list[dict[str, Any]]:
    """The last KEEP_DAYS days, newest first, each with its backups in time order."""
    today = _local_now().date()
    days = [(today - timedelta(days=i)).isoformat() for i in range(KEEP_DAYS)]
    by_day: dict[str, list[dict[str, Any]]] = {d: [] for d in days}
    for e in list_backups(backup_dir):
        if e["day"] in by_day:
            by_day[e["day"]].append(e)
    return [{"day": d, "backups": sorted(by_day[d], key=lambda e: e["at"])} for d in days]


def keep(entries: list[dict[str, Any]], now: datetime, tiers=TIERS) -> set[str]:
    """The names the tiers keep: everything younger than the first tier's age, then the newest of each day, week or month up
    to that tier's age. Start backups beyond the newest KEEP_START among the recent ones are not kept."""
    kept: set[str] = set()
    taken: set[tuple[str, str]] = set()
    starts = 0
    for e in sorted(entries, key=lambda e: (e["at"], e["name"]), reverse=True):
        age = now - e["at"]
        if age < tiers[0][0]:
            if e["kind"] == "start":
                starts += 1
                if starts > KEEP_START:
                    continue
            kept.add(e["name"])
            continue
        for limit, period in tiers[1:]:
            if age >= limit:
                continue
            key = (period, _period(e["at"], period))
            if key not in taken:
                taken.add(key)
                kept.add(e["name"])
            break
    return kept


def _period(at: datetime, period: str) -> str:
    if period == "day":
        return at.date().isoformat()
    if period == "week":
        year, week, _ = at.isocalendar()
        return f"{year}-W{week:02d}"
    return at.strftime("%Y-%m")


def prune(backup_dir: Path) -> int:
    """Removes the backups the tiers no longer keep, then thins the oldest while backups take too much of the disk."""
    entries = list_backups(backup_dir)
    kept = keep(entries, _local_now().replace(tzinfo=None))
    removed = 0
    for e in entries:
        if e["name"] not in kept:
            (folder(backup_dir) / e["name"]).unlink(missing_ok=True)
            removed += 1
    removed += len(thin_for_space(backup_dir))
    marks_path = folder(backup_dir) / FINGERPRINTS
    marks = _read(marks_path)
    names = {e["name"] for e in list_backups(backup_dir)}
    if marks and set(marks) - names:
        _write(marks_path, {k: v for k, v in marks.items() if k in names})
    return removed


def space(backup_dir: Path) -> dict[str, int]:
    """The disk the backups are on, and what the database copies take of it."""
    target = folder(backup_dir)
    usage = shutil.disk_usage(target if target.exists() else Path(backup_dir).parent)
    used = sum(e["size"] for e in list_backups(backup_dir))
    return {"total": usage.total, "free": usage.free, "backups": used}


def too_big(room: dict[str, int]) -> bool:
    return room["backups"] > room["total"] * SPACE_SHARE or room["free"] < SPACE_FREE


def thin_for_space(backup_dir: Path) -> list[str]:
    """While backups take too much room, the oldest go, one at a time; the last two days always stay. When only the disk's
    free room is short and the old backups together are smaller than what is missing, none go (the bell still warns)."""
    removed: list[str] = []
    recent = _local_now().replace(tzinfo=None) - TIERS[0][0]
    while True:
        room = space(backup_dir)
        if not too_big(room):
            return removed
        old = [e for e in list_backups(backup_dir) if e["at"] < recent]
        if not old:
            return removed
        if room["backups"] <= room["total"] * SPACE_SHARE and sum(e["size"] for e in old) < SPACE_FREE - room["free"]:
            return removed  # the disk is full of other things: removing every old backup would not give the room back
        oldest = old[-1]
        (folder(backup_dir) / oldest["name"]).unlink(missing_ok=True)
        removed.append(oldest["name"])
        logger.warning("Backups take too much room: removed the oldest, %s", oldest["name"])
        backup_watch.note_thinned(backup_dir, oldest["name"])


def due(backup_dir: Path) -> list[str]:
    """The daily backups whose time has come today and that are not made yet."""
    now = _local_now()
    today = now.date().isoformat()
    made = {e["kind"] for e in list_backups(backup_dir) if e["day"] == today} | set(_read(folder(backup_dir) / UNCHANGED).get(today, {}))
    return [kind for kind, at in DAILY.items() if now.strftime("%H:%M") >= at and kind not in made]


def run_due(db_path: Path, backup_dir: Path) -> list[Path]:
    from . import db, notifications

    out = []
    for kind in due(backup_dir):
        title = f"{kind.capitalize()} backup"
        try:
            with db.connect(db_path, reuse_schema=True) as conn:
                notifications.report(conn, "backup:" + kind, title, kind="backup", url="/settings/backups")
            try:
                out.append(make(db_path, backup_dir, kind, skip_unchanged=True))
                unpack_ahead(out[-1])
                message = "Saved"
            except Unchanged as same:
                message = f"Nothing changed since the backup of {_entry(same.args[0])['time']}, so it stands for this one"
            with db.connect(db_path, reuse_schema=True) as conn:
                notifications.report(conn, "backup:" + kind, title, "done", message=message)
            backup_watch.after_backup(db_path, backup_dir, kind)
        except Exception as exc:
            logger.exception("Automatic %s backup failed", kind)
            try:
                with db.connect(db_path, reuse_schema=True) as conn:
                    notifications.report(conn, "backup:" + kind, title, "failed", message=str(exc))
                    notifications.problem(conn, f"The {kind} backup failed", str(exc), "/settings/backups",
                                          key=f"backup:{kind}:{_local_now().date().isoformat()}")
            except Exception:  # noqa: BLE001  the log line above is the record
                pass
    return out


def _problem(db_path: Path, title: str, body: str, kind: str) -> None:
    from . import db, notifications

    try:
        with db.connect(db_path, reuse_schema=True) as conn:
            notifications.problem(conn, title, body, "/settings/backups", key=f"backup:{kind}:{_local_now().date().isoformat()}")
    except Exception:  # noqa: BLE001  the log line is the record
        pass


def start_scheduler(db_path: Path, backup_dir: Path) -> threading.Event:
    """Makes the server-start backup, then checks once a minute for a daily one that is due."""
    stop = threading.Event()

    def loop() -> None:
        try:
            try:
                make(db_path, backup_dir, "start", skip_unchanged=True)
            except Unchanged:
                pass
            backup_watch.after_backup(db_path, backup_dir, "start")
        except Exception as exc:
            logger.exception("Server start backup failed")
            _problem(db_path, "The server start backup failed", str(exc), "start")
        from . import heartbeat

        while not stop.is_set():
            heartbeat.beat("backups", 60)
            try:  # one bad pass (a folder that cannot be read, a full disk) must not end the automatic backups for good
                run_due(db_path, backup_dir)
                backup_watch.tick(db_path, backup_dir)
            except Exception:
                logger.exception("Automatic backup pass failed; trying again in a minute")
            stop.wait(60)
        heartbeat.forget("backups")

    threading.Thread(target=loop, daemon=True, name="auto-backups").start()
    return stop


def _path(backup_dir: Path, name: str) -> Path:
    if not _NAME.match(name or ""):
        raise FileNotFoundError(name)
    path = folder(backup_dir) / name
    if not path.exists():
        raise FileNotFoundError(name)
    return path


@contextmanager
def opened(backup_dir: Path, name: str) -> Iterator[sqlite3.Connection]:
    """A read-only connection to a backup, unpacked to a temporary file."""
    raw = _unpacked(_path(backup_dir, name))
    conn = sqlite3.connect(f"file:{raw}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


# Backups opened stay unpacked: unpacking took about a second each time a backup's window opened (3-5 s on the server with
# the comparison, 2026-12-22), and opening one is usually followed by restoring something from it. A backup never changes
# once made (a new one gets a new name), so a copy keyed by its name, size and time stays right. The copies are kept read-only
# in a private folder beside the backups, not in /tmp (memory on Debian 13), at most OPENED_KEEP of them and OPENED_ROOM bytes,
# the least recently opened going first; the folder goes when the server stops, and one a stopped server left goes at the
# next open. The newest backup the scheduler makes is unpacked ahead, on a low-priority thread, as it is the one most opened.
OPENED_KEEP, OPENED_ROOM = 3, 1 << 30
_unpack_lock = threading.Lock()
_unpack_dirs: dict[Path, Path] = {}


def _opened_dir(backup_dir: Path) -> Path:
    """This server's folder of unpacked backups (called under the lock)."""
    backup_dir = Path(backup_dir)
    found = _unpack_dirs.get(backup_dir)
    if found is not None and found.is_dir():
        return found
    for old in backup_dir.glob(".opened-*"):  # left by a server that stopped without cleaning up
        pid = old.name.rsplit("-", 1)[1]
        if not (pid.isdigit() and (int(pid) == os.getpid() or _running(int(pid)))):
            _remove_opened(old)
    found = backup_dir / f".opened-{os.getpid()}"
    found.mkdir(mode=0o700, parents=True, exist_ok=True)
    _unpack_dirs[backup_dir] = found
    atexit.register(_remove_opened, found)
    return found


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _remove_opened(where: Path) -> None:
    for f in where.glob("*"):
        try:
            f.chmod(0o600)
        except OSError:
            pass
    shutil.rmtree(where, True)


def _unpacked(path: Path) -> Path:
    with _unpack_lock:
        here = _opened_dir(path.parent.parent)
        stat = path.stat()
        raw = here / f"{path.name}-{stat.st_size}-{stat.st_mtime_ns}.sqlite"
        if raw.is_file():
            os.utime(raw)  # the most recently opened, kept longest
            return raw
        part = raw.with_suffix(".part")
        with gzip.open(path, "rb") as fin, open(part, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
        part.chmod(0o400)  # read only: it is opened read-only and must stay the backup as it was
        part.replace(raw)
        kept = sorted(here.glob("*.sqlite"), key=lambda f: f.stat().st_mtime, reverse=True)
        room = 0
        for i, f in enumerate(kept):
            room += f.stat().st_size
            if f != raw and (i >= OPENED_KEEP or room > OPENED_ROOM):
                f.chmod(0o600)
                f.unlink(missing_ok=True)
        return raw


def unpack_ahead(path: Path) -> threading.Thread:
    """Unpacks a new backup on a low-priority thread, so opening it the first time reads a ready copy."""
    def run() -> None:
        try:
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)
            except (OSError, AttributeError):
                pass
            _unpacked(path)
        except Exception:  # noqa: BLE001  opening it unpacks it then
            logger.exception("A backup could not be unpacked ahead")

    thread = threading.Thread(target=run, name="backup-unpack-ahead", daemon=True)
    thread.start()
    return thread


_AREAS = {
    "Notes": "SELECT count(*), max(updated_at) FROM notebook_documents WHERE is_template = 0",
    "Tasks": "SELECT count(*), max(updated_at) FROM tasks",
    "Events": "SELECT count(*), max(updated_at) FROM events",
    "Contacts": "SELECT count(*), max(updated_at) FROM contacts",
    "Library": "SELECT count(*), max(updated_at) FROM citations",
}


def _counts(conn: sqlite3.Connection) -> dict[str, tuple[int, str]]:
    out = {}
    for area, sql in _AREAS.items():
        try:
            n, latest = conn.execute(sql).fetchone()
        except sqlite3.Error:
            n, latest = 0, None
        out[area] = (n or 0, (latest or "")[:16].replace("T", " "))
    return out


def _disciplines(conn: sqlite3.Connection) -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    for table in ("university_sheet", "university_slots", "university_milestones", "university_topics", "university_readings", "university_lessons"):
        try:
            keys |= {(r[0], r[1]) for r in conn.execute(f"SELECT DISTINCT semester_uid, discipline_tag FROM {table}")}
        except sqlite3.Error:
            pass
    return keys


@contextmanager
def opened_file(raw: Path) -> Iterator[sqlite3.Connection]:
    """A read-only connection to a database file that is already unpacked, such as one from a differences-only snapshot."""
    conn = sqlite3.connect(f"file:{raw}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def compare(live: sqlite3.Connection, backup_dir: Path, name: str) -> dict[str, Any]:
    """What differs between a backup and now: counts per area, and the notes and disciplines that are not the same."""
    with opened(backup_dir, name) as old:
        return compare_with(live, old)


def compare_with(live: sqlite3.Connection, old: sqlite3.Connection) -> dict[str, Any]:
    """compare, with the backup's database already open."""
    from . import api_history

    before, now = _counts(old), _counts(live)
    areas = [{"area": a, "then": before[a][0], "now": now[a][0], "then_latest": before[a][1], "now_latest": now[a][1]} for a in _AREAS]
    then_notes = {r["uid"]: (r["title"], r["updated_at"]) for r in old.execute("SELECT uid, title, updated_at FROM notebook_documents WHERE is_template = 0")}
    now_notes = {r["uid"]: (r["title"], r["updated_at"]) for r in live.execute("SELECT uid, title, updated_at FROM notebook_documents WHERE is_template = 0")}
    notes = [{"uid": uid, "title": then[0] or "Untitled", "state": "deleted since" if uid not in now_notes else "changed since"}
             for uid, then in then_notes.items() if now_notes.get(uid) != then]
    semesters = {r["uid"]: r["name"] for r in old.execute("SELECT uid, name FROM university_semesters")} if _has(old, "university_semesters") else {}
    disciplines = []
    keys = sorted(_disciplines(old))
    then_d, now_d = api_history.disciplines(old, keys), api_history.disciplines(live, keys)  # each side read at once, not per discipline
    for sem, tag in keys:
        if not _same(then_d[(sem, tag)], now_d[(sem, tag)]):
            disciplines.append({"semester_uid": sem, "semester": semesters.get(sem, ""), "name": tag})
    notes.sort(key=lambda n: n["title"].lower())
    return {"areas": areas, "notes": notes, "disciplines": disciplines}


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def unpack(path: Path, raw: Path) -> None:
    """Unpacks a backup into `raw`; raises BackupError when the file is damaged, or holds no Curodav database."""
    try:
        with gzip.open(path, "rb") as fin, open(raw, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
    except (OSError, EOFError, zlib.error) as exc:
        raise BackupError(f"The backup could not be unpacked: {exc}") from exc
    conn = sqlite3.connect(f"file:{raw}?mode=ro", uri=True)
    try:
        found = _has(conn, "tasks")
    except sqlite3.DatabaseError as exc:
        raise BackupError(f"The copy is damaged: {exc}") from exc
    finally:
        conn.close()
    if not found:
        raise BackupError("The copy holds no Curodav data")


def _keep_access(db_path: Path, raw: Path) -> None:
    """Who may get in stays as it is now: the live sign-ins, API tokens and app connections go into the unpacked backup. A browser
    signed in or a phone paired since keeps working; one signed out or a token revoked since stays out."""
    from . import access_tokens

    live, copy = sqlite3.connect(db_path), sqlite3.connect(raw)
    try:
        copy.execute("CREATE TABLE IF NOT EXISTS login_sessions (sid TEXT PRIMARY KEY, created_at TEXT NOT NULL)")
        access_tokens.ensure_schema(copy)
        for table in ("login_sessions", *access_tokens.ACCESS_TABLES):
            there = {r[1] for r in copy.execute(f"PRAGMA table_info({table})")}  # an older backup may lack a newer column
            columns = ", ".join(r[1] for r in live.execute(f"PRAGMA table_info({table})") if r[1] in there)
            copy.execute(f"DELETE FROM {table}")
            copy.executemany(f"INSERT INTO {table} ({columns}) VALUES ({', '.join('?' * len(columns.split(', ')))})",
                             live.execute(f"SELECT {columns} FROM {table}").fetchall())
        copy.commit()
    finally:
        copy.close()
        live.close()


def _check(raw: Path) -> None:
    conn = sqlite3.connect(f"file:{raw}?mode=ro", uri=True)
    try:
        problems = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
    except sqlite3.DatabaseError as exc:
        problems = [str(exc)]
    finally:
        conn.close()
    if problems != ["ok"]:
        raise BackupError("The copy is damaged: " + "; ".join(problems[:3]))


def restore_all(db_path: Path, backup_dir: Path, name: str) -> Path:
    """Replaces the whole database with a backup, keeping the current one as a "before restoring" backup first. The
    pages are copied into the live file, so open connections see the restored data; migrations then bring an older
    backup up to date. The notes' files then take the restored notes (left alone, the newer files would win and write
    today's text back over them, and a note deleted since would be deleted again); a note made since stays, as a note.
    A damaged backup raises BackupError before anything is replaced. Who is signed in, and the
    API tokens and paired phones, stay as they are now."""
    path = _path(backup_dir, name)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "restore.sqlite"
        unpack(path, raw)
        return restore_file(db_path, backup_dir, raw)


def restore_file(db_path: Path, backup_dir: Path, raw: Path) -> Path:
    """restore_all from a database file of our own (it is changed: today's access is written into it)."""
    _check(raw)
    safety = make(db_path, backup_dir, "restore")
    _put_back(db_path, raw)
    return safety


def _put_back(db_path: Path, raw: Path) -> None:
    from . import db, notes_files

    with notes_files._lock, _lock:
        _keep_access(db_path, raw)
        source, live = sqlite3.connect(raw), sqlite3.connect(db_path)
        try:
            source.backup(live)
        finally:
            source.close()
            live.close()
        with db.connect(db_path) as conn:
            notes_files.sync(conn, restored=True)


def restore_one(live: sqlite3.Connection, backup_dir: Path, name: str, kind: str, key: Any) -> str:
    """Brings back one note or one discipline as it was in the backup; returns the change uid, whose Undo reverses it."""
    with opened(backup_dir, name) as old:
        return restore_one_from(live, old, f"the {name[8:21]} backup", kind, key)


def restore_one_from(live: sqlite3.Connection, old: sqlite3.Connection, source: str, kind: str, key: Any) -> str:
    """restore_one, with the backup's database already open; `source` names it in the change ("the 2026-12-22 backup")."""
    from . import api_history

    if kind not in ("note", "discipline"):
        raise ValueError(kind)
    then = api_history.take(old, kind, key)
    then = json.loads(json.dumps(then, default=str))
    now = api_history.take(live, kind, key)
    label = (then or {}).get("doc", {}).get("title") if kind == "note" else (key[1] if then else "")
    api_history.RESTORES[kind](live, key, then)
    return api_history.record(live, tool="restore_from_backup", summary=f"Restored {label or 'an item'} from {source}",
                              kind=kind, key=key, before=now, after=api_history.take(live, kind, key), source="backup")
