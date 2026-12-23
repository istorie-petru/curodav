"""Backups that are known to restore, watched, and copied to a second disk (roadmap SV-1).

- Rehearsal: once a week, after a daily backup, the newest backup is unpacked into a throw-away folder, checked whole
  (`PRAGMA integrity_check`), brought up to this version by the same start-up path the app uses (`migrations.dry_run`, which
  leaves the real files alone) and counted against the live data. "Rehearse now" in Settings, Data & Maintenance, Backups and
  `curodav-ctl backup rehearse` run the same thing at once.
- Watch: once an hour the scheduler looks for a newest backup older than OLD_HOURS, a second-disk copy older than COPY_DAYS
  and a rehearsal that failed or is older than REHEARSE_DAYS + 1; each is a problem in the bell, at most once a day.
  Differences-only backups (restic_backup) are rehearsed and watched the same way.
- Second disk: a folder on another disk, set up on the server with `curodav-ctl backup disk <mount point>`, which writes
  `second-disk.json` beside the backups and a marker file into the folder. After every backup the new database copies and the
  picture files go there too. Nothing is written when the marker is missing (the disk is not mounted, so the folder would land
  on the system disk) or when the folder is on the data's own disk. The copies there are kept longer (COPY_TIERS): all of the last week, one a day for
  a month, one a week for two months, one a month for two years.

What was found is kept in `watch.json` beside the backups, not in the database, so restoring a backup does not undo it.

Feature document: curodav-notes/documentation/canon.md (Backups)
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import auto_backups
from .log import get_logger

logger = get_logger(__name__)

OLD_HOURS = 26  # two backups a day: one missed is fine, a whole day is not
COPY_DAYS = 2
REHEARSE_DAYS = 7
COPY_TIERS = ((timedelta(days=7), ""), (timedelta(days=30), "day"), (timedelta(days=61), "week"), (timedelta(days=730), "month"))
MARKER = ".curodav-backup-disk"
STATE = "watch.json"
DISK = "second-disk.json"
_lock = threading.Lock()
_running = threading.Lock()


def _now() -> datetime:
    return auto_backups._local_now().replace(tzinfo=None)


def _stamp(at: datetime) -> str:
    return at.isoformat(timespec="minutes")


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def state(backup_dir: Path) -> dict[str, Any]:
    return _read_json(Path(backup_dir) / STATE)


def _save(backup_dir: Path, part: str, value: dict[str, Any]) -> None:
    with _lock:
        path = Path(backup_dir) / STATE
        data = _read_json(path)
        data[part] = value
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(path)


# Rehearsal

def rehearse(db_path: Path, backup_dir: Path) -> dict[str, Any]:
    """Restores the newest backup, and the newest differences-only snapshots, into throw-away copies and checks them; stores and
    returns what was found."""
    backups = [e for e in auto_backups.list_backups(backup_dir) if e["kind"] != "restore"]
    at = _stamp(_now())
    if not backups:
        result = {"at": at, "ok": False, "backup": "", "detail": "There is no backup to rehearse yet"}
        _save(backup_dir, "rehearsal", result)
        return result
    newest = backups[0]
    result: dict[str, Any] = {"at": at, "backup": newest["name"], "backup_at": _stamp(newest["at"]), "ok": False}
    with tempfile.TemporaryDirectory(prefix="curodav-rehearsal-") as tmp:
        raw = Path(tmp) / "curodav.sqlite"
        try:
            auto_backups.unpack(auto_backups.folder(backup_dir) / newest["name"], raw)
            result.update(_try_copy(raw, db_path))
        except auto_backups.BackupError as exc:
            result["detail"] = str(exc)
    snapshots = _rehearse_snapshots(db_path, backup_dir)
    if snapshots:
        result["snapshots"] = snapshots
        broken = [s for s in snapshots if not s["ok"]]
        if broken:
            result["detail"] = " ".join(([result["detail"] + "."] if not result["ok"] else []) + [f"{s['name']}: {s['detail']}" for s in broken])
            result["ok"] = False
        else:
            result["detail"] += "; so does the newest differences-only backup"
    if result["ok"]:
        result["pictures_missing"] = _pictures_missing(db_path, backup_dir)
    _save(backup_dir, "rehearsal", result)
    return result


def _try_copy(raw: Path, db_path: Path) -> dict[str, Any]:
    """Whether an unpacked database is whole, starts on this version and holds what is there now."""
    from . import migrations

    found: dict[str, Any] = {"ok": False}
    conn = sqlite3.connect(f"file:{raw}?mode=ro", uri=True)
    try:
        problems = [r[0] for r in conn.execute("PRAGMA integrity_check").fetchall()]
        then = auto_backups._counts(conn)
    except sqlite3.DatabaseError as exc:
        problems, then = [str(exc)], {}
    finally:
        conn.close()
    if problems != ["ok"]:
        return {**found, "detail": "The copy is damaged: " + "; ".join(problems[:3])}
    try:
        found["migrations"] = migrations.dry_run(raw)
    except migrations.MigrationError as exc:
        return {**found, "detail": f"The copy does not start on this version: {exc}"}
    live = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        now = auto_backups._counts(live)
    finally:
        live.close()
    found["counts"] = {area: {"then": then[area][0], "now": now[area][0]} for area in auto_backups._AREAS}
    if all(c["then"] == 0 for c in found["counts"].values()) and all(c["now"] > 0 for c in found["counts"].values()):
        return {**found, "detail": "The copy restores, but holds nothing of what is there now"}
    counted = ", ".join(f"{c['then']} {'library entries' if area == 'Library' else area.lower()}" for area, c in found["counts"].items())
    return {**found, "ok": True, "detail": "Restores and starts; " + counted}


def _rehearse_snapshots(db_path: Path, backup_dir: Path) -> list[dict[str, Any]]:
    """The same check on the newest differences-only snapshot of each repository that can be read now. A repository with no
    snapshot yet is left out; so are all while a run is going (a first one can take hours), the watch says when they get old."""
    from . import restic_backup

    if not restic_backup.ready(db_path):
        return []
    out = []
    with restic_backup.held(backup_dir, wait=60) as free:
        for where in restic_backup.usable(backup_dir) if free else []:
            one: dict[str, Any] = {"where": where, "name": f"The differences-only backup {restic_backup.NAMES[where]}", "ok": False}
            try:
                rows = restic_backup.snapshots(db_path, backup_dir, where)
                if not rows:
                    continue
                one["snapshot"] = rows[0]["short"]
                with tempfile.TemporaryDirectory(prefix="curodav-rehearsal-") as tmp:
                    raw = Path(tmp) / "curodav.sqlite"
                    restic_backup.dump_database(db_path, backup_dir, where, rows[0]["id"], raw)
                    one.update(_try_copy(raw, db_path))
            except (restic_backup.ResticError, OSError) as exc:
                one["detail"] = str(exc)
            out.append(one)
    return out


def _pictures_missing(db_path: Path, backup_dir: Path) -> int:
    """The picture files the chosen backup level covers that have no copy among the backups' files yet."""
    from . import picture_backups

    chosen = picture_backups.level(db_path)
    if chosen == "off":
        return 0
    missing = 0
    for name, source in picture_backups.sources(db_path, chosen).items():
        if not source.is_dir():
            continue
        for path in source.rglob("*"):
            relative = path.relative_to(source)
            if picture_backups.SKIPPED & set(relative.parts) or path.suffix == ".part" or not path.is_file():
                continue
            if not (Path(backup_dir) / "files" / name / relative).is_file():
                missing += 1
    return missing


def rehearse_safely(db_path: Path, backup_dir: Path) -> dict[str, Any] | None:
    """One rehearsal at a time, never raising; a failed one is a problem in the bell. None when one is already running."""
    from . import db, notifications

    if not _running.acquire(blocking=False):
        return None
    try:
        with db.connect(db_path, reuse_schema=True) as conn:
            notifications.report(conn, "backup:rehearsal", "Rehearsing a restore", kind="backup", url="/settings/backups")
        try:
            result = rehearse(db_path, backup_dir)
        except Exception as exc:  # noqa: BLE001  stored and shown, never lost in a thread
            logger.exception("Rehearsing a restore failed")
            result = {"at": _stamp(_now()), "ok": False, "backup": "", "detail": f"The rehearsal stopped: {exc}"}
            _save(backup_dir, "rehearsal", result)
        with db.connect(db_path, reuse_schema=True) as conn:
            notifications.report(conn, "backup:rehearsal", "Rehearsing a restore", "done" if result["ok"] else "failed",
                                 message=result["detail"])
            if not result["ok"]:
                notifications.problem(conn, "A backup did not restore", result["detail"], "/settings/backups",
                                      key="backup-watch:rehearsal:" + result["at"])
        return result
    finally:
        _running.release()


def rehearsal_due(backup_dir: Path) -> bool:
    """A week after the last rehearsal, or after a failed one, once a newer backup exists."""
    last = state(backup_dir).get("rehearsal") or {}
    newest = next((e for e in auto_backups.list_backups(backup_dir) if e["kind"] != "restore"), None)
    if newest is None:
        return False
    if not last.get("at"):
        return True
    if newest["name"] == last.get("backup"):
        return False
    return not last.get("ok") or _now() - datetime.fromisoformat(last["at"]) >= timedelta(days=REHEARSE_DAYS)


# Second disk

def disk_path(backup_dir: Path) -> Path | None:
    path = _read_json(Path(backup_dir) / DISK).get("path")
    return Path(path) if path else None


def set_disk(backup_dir: Path, path: Path | None) -> None:
    """Remembers the second-disk folder (None forgets it). The folder must already hold the marker: see disk_problem."""
    target = Path(backup_dir) / DISK
    if path is None:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"path": str(path)}), encoding="utf-8")


def _same_disk(a: Path, b: Path) -> bool:
    return os.stat(a).st_dev == os.stat(b).st_dev


def disk_problem(backup_dir: Path, path: Path) -> str:
    """Why the folder cannot take copies now, or "" when it can."""
    if not (path / MARKER).is_file():
        return f"The second disk is not there ({path} has no {MARKER}): is it mounted?"
    if not os.access(path, os.W_OK):
        return f"Curodav may not write to {path}"
    try:
        same = _same_disk(path, Path(backup_dir))
    except OSError as exc:
        return str(exc)
    if same:
        return f"{path} is on the same disk as the data, so it is no second copy"
    return ""


def copy_to_disk(db_path: Path, backup_dir: Path) -> dict[str, Any] | None:
    """Copies the backups the second disk does not have yet, and the picture files, then prunes it. None when none is set up."""
    path = disk_path(backup_dir)
    if path is None:
        return None
    at = _stamp(_now())
    previous = state(backup_dir).get("copy") or {}
    problem = disk_problem(backup_dir, path)
    if problem:
        result = {**previous, "ok": False, "checked": at, "detail": problem}
        _save(backup_dir, "copy", result)
        return result
    copied = 0
    try:
        target = path / "snapshots"
        target.mkdir(exist_ok=True)
        main = auto_backups.list_backups(backup_dir)
        there = [e for e in (auto_backups._entry(p) for p in target.glob("curodav-*.sqlite.gz")) if e]
        wanted = auto_backups.keep(main + [e for e in there if e["name"] not in {m["name"] for m in main}], _now(), COPY_TIERS)
        for e in main:
            if e["name"] not in wanted:  # one the second disk would only prune again
                continue
            dest = target / e["name"]
            if dest.is_file() and dest.stat().st_size == e["size"]:
                continue
            part = dest.with_suffix(".gz.part")
            shutil.copyfile(auto_backups.folder(backup_dir) / e["name"], part)
            part.replace(dest)
            copied += 1
        files = _copy_tree(Path(backup_dir) / "files", path / "files")
        _prune_disk(target)
    except OSError as exc:
        logger.exception("Copying the backups to the second disk failed")
        result = {**previous, "ok": False, "checked": at, "detail": f"Copying to {path} failed: {exc}"}
        _save(backup_dir, "copy", result)
        return result
    kept = sorted(p.name for p in target.glob("curodav-*.sqlite.gz"))
    result = {"ok": True, "at": at, "checked": at, "copied": copied, "files": files, "kept": len(kept),
              "oldest": kept[0][8:21] if kept else "", "detail": f"{len(kept)} backups kept on {path}"}
    _save(backup_dir, "copy", result)
    return result


def _copy_tree(source: Path, target: Path) -> int:
    """The backups' picture files: named by content, so a file of the same size is already there."""
    copied = 0
    if not source.is_dir():
        return 0
    for item in source.rglob("*"):
        if not item.is_file() or item.suffix == ".part":
            continue
        dest = target / item.relative_to(source)
        if dest.is_file() and dest.stat().st_size == item.stat().st_size:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(dest.suffix + ".part")
        shutil.copyfile(item, part)
        part.replace(dest)
        copied += 1
    return copied


def _prune_disk(target: Path) -> int:
    """The second disk keeps more than the data's disk: all of the last week, then one a day for a month, one a week for two
    months and one a month for two years (COPY_TIERS)."""
    entries = [e for e in (auto_backups._entry(p) for p in target.glob("curodav-*.sqlite.gz")) if e]
    kept = auto_backups.keep(entries, _now(), COPY_TIERS)
    removed = 0
    for e in entries:
        if e["name"] not in kept:
            (target / e["name"]).unlink(missing_ok=True)
            removed += 1
    return removed


def note_thinned(backup_dir: Path, name: str) -> None:
    """A backup removed for room, before its tier let it go: the bell says so that day."""
    _save(backup_dir, "thinned", {"at": _stamp(_now()), "name": name})


# Watch

def warnings(backup_dir: Path) -> list[dict[str, str]]:
    """What is wrong with the backups now, each with a key for the bell and words for the user."""
    now = _now()
    found: list[dict[str, str]] = []
    newest = next((e for e in auto_backups.list_backups(backup_dir) if e["kind"] != "restore"), None)
    if newest is None:
        found.append({"key": "none", "title": "There is no backup yet", "body": "Back up now in Settings, Data & Maintenance"})
    elif now - newest["at"] > timedelta(hours=OLD_HOURS):
        found.append({"key": "old", "title": "The newest backup is old",
                      "body": f"The last one was made {newest['day']} {newest['time']}; automatic backups may have stopped"})
    path = disk_path(backup_dir)
    copy = state(backup_dir).get("copy") or {}
    if path is not None:
        last = copy.get("at")
        if not last or now - datetime.fromisoformat(last) > timedelta(days=COPY_DAYS):
            found.append({"key": "disk", "title": "The second disk has no recent copy",
                          "body": copy.get("detail") if copy and not copy.get("ok") else f"Last copy: {last[:16].replace('T', ' ') if last else 'never'}"})
    room = auto_backups.space(backup_dir)
    if auto_backups.too_big(room):
        from .storage_use import _size

        if room["free"] < auto_backups.SPACE_FREE:
            found.append({"key": "space", "title": "The disk is nearly full",
                          "body": f"{_size(room['free'])} free of {_size(room['total'])}; old backups are thinned first. Settings, Data, Storage shows what takes the room"})
        else:
            found.append({"key": "space", "title": "Backups need more room",
                          "body": f"The database copies take {_size(room['backups'])}, more than a tenth of the disk; old ones are thinned first"})
    thinned = state(backup_dir).get("thinned") or {}
    if thinned.get("at", "")[:10] == now.date().isoformat():
        found.append({"key": "thinned", "title": "Old backups were removed to save room",
                      "body": "The oldest backups went before their time; a second disk keeps more"})
    rehearsal = state(backup_dir).get("rehearsal") or {}
    if rehearsal.get("at") and not rehearsal.get("ok"):
        found.append({"key": "rehearsal", "title": "A backup did not restore", "body": rehearsal.get("detail", "")})
    elif newest is not None and (not rehearsal.get("at")
                                 or now - datetime.fromisoformat(rehearsal["at"]) > timedelta(days=REHEARSE_DAYS + 1)):
        if newest["at"] < now - timedelta(days=1) or rehearsal.get("at"):  # a fresh install gets a day to make its first one
            found.append({"key": "unrehearsed", "title": "No restore was rehearsed this week",
                          "body": "Rehearse now in Settings, Data & Maintenance, Backups"})
    from . import restic_backup

    return found + restic_backup.warnings(backup_dir)


def report_warnings(db_path: Path, backup_dir: Path) -> int:
    """Each warning becomes a problem in the bell, once a day."""
    from . import db, notifications

    found = warnings(backup_dir)
    if not found:
        return 0
    day = _now().date().isoformat()
    with db.connect(db_path, reuse_schema=True) as conn:
        for w in found:
            notifications.problem(conn, w["title"], w["body"], "/settings/backups", key=f"backup-watch:{w['key']}:{day}")
    return len(found)


def after_backup(db_path: Path, backup_dir: Path, kind: str) -> None:
    """Runs after every backup the scheduler makes: the copy to the second disk, a rehearsal when one is due, then
    the differences-only backup in a thread of its own (the rehearsal reads the snapshot before it)."""
    from . import restic_backup

    try:
        result = copy_to_disk(db_path, backup_dir)
        if result is not None and not result["ok"]:
            logger.warning("Second-disk copy: %s", result["detail"])
    except Exception:
        logger.exception("Copying to the second disk failed")
    if kind in auto_backups.DAILY and rehearsal_due(backup_dir):
        rehearse_safely(db_path, backup_dir)
    restic_backup.after_backup(db_path, backup_dir)


_last_watch: dict[str, datetime] = {}


def tick(db_path: Path, backup_dir: Path) -> None:
    """Called every minute by the backup scheduler: the warnings, once an hour."""
    from . import restic_backup

    now = _now()
    last = _last_watch.get(str(backup_dir))
    if last and now - last < timedelta(hours=1):
        return
    _last_watch[str(backup_dir)] = now
    try:
        report_warnings(db_path, backup_dir)
        restic_backup.remind(db_path, backup_dir)
    except Exception:
        logger.exception("Looking at the backups failed")


def status(backup_dir: Path) -> dict[str, Any]:
    """What Settings, Data & Maintenance, Backups shows."""
    data = state(backup_dir)
    path = disk_path(backup_dir)
    from . import restic_backup

    return {"restic": restic_backup.status(backup_dir), "rehearsal": data.get("rehearsal") or {}, "copy": data.get("copy") or {}, "disk": str(path) if path else "",
            "warnings": warnings(backup_dir), "running": _running.locked()}


# Command line, for curodav-ctl backup ...

def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def main(argv: list[str]) -> int:
    """`python -m src.backup_watch rehearse | copy | status | disk <folder> | disk --off`, run as the app's user with its env."""
    from .config import apply_curodav_aliases, load_settings

    apply_curodav_aliases()
    settings = load_settings()
    db_path, backup_dir = settings.db_path, settings.backup_dir
    if argv[:1] == ["rehearse"]:
        result = rehearse(db_path, backup_dir)
        _say(("Rehearsal passed: " if result["ok"] else "Rehearsal FAILED: ") + result["detail"])
        if result.get("backup"):
            _say(f"Backup: {result['backup']}; migrations it would need: {', '.join(map(str, result.get('migrations') or [])) or 'none'}")
        if result.get("pictures_missing"):
            _say(f"{result['pictures_missing']} picture files have no copy in the backups yet (the next backup copies them).")
        return 0 if result["ok"] else 1
    if argv[:1] == ["copy"]:
        result = copy_to_disk(db_path, backup_dir)
        if result is None:
            _say("No second disk is set up: curodav-ctl backup disk <mount point>")
            return 1
        _say(("Copied: " if result["ok"] else "Not copied: ") + result["detail"])
        return 0 if result["ok"] else 1
    if argv[:1] == ["disk"] and len(argv) == 2:
        if argv[1] == "--off":
            set_disk(backup_dir, None)
            _say("The second disk is forgotten; the copies on it stay.")
            return 0
        path = Path(argv[1])
        problem = disk_problem(backup_dir, path)
        if problem:
            _say(problem)
            return 1
        set_disk(backup_dir, path)
        result = copy_to_disk(db_path, backup_dir)
        _say(("Second disk set up: " if result and result["ok"] else "Set up, but the first copy failed: ") + (result or {}).get("detail", ""))
        return 0 if result and result["ok"] else 1
    if argv[:1] == ["status"]:
        backups = auto_backups.list_backups(backup_dir)
        _say(f"Newest backup: {backups[0]['day']} {backups[0]['time']} ({backups[0]['label']})" if backups else "Newest backup: none")
        s = status(backup_dir)
        r = s["rehearsal"]
        _say(f"Last rehearsal: {r['at'].replace('T', ' ')}, {'passed' if r.get('ok') else 'FAILED'}: {r.get('detail', '')}" if r else "Last rehearsal: never")
        c = s["copy"]
        _say(f"Second disk: {s['disk']}; {c.get('detail', 'no copy yet')}" if s["disk"] else "One disk; a second one is optional: curodav-ctl backup disk <mount point>")
        d = s["restic"]
        if not d["set_up"]:
            _say("Differences-only backups: " + ("they start with the next backup" if d["installed"] else "restic is not installed (curodav-ctl backup setup installs it)"))
        for repo in d["repos"]:
            last = f"last snapshot {repo['at'].replace('T', ' ')} ({repo.get('snapshot', '')})" if repo.get("at") else "no snapshot yet"
            _say(f"Differences-only backups {repo['name']}: {last}" + (f"; {repo['detail']}" if repo.get("detail") else "")
                 + ("; books, music, films, pictures and photos are not in them: not enough room" if repo.get("media_left_out") else ""))
        for w in s["warnings"]:
            _say(f"Warning: {w['title']}. {w['body']}")
        return 1 if s["warnings"] else 0
    sys.stderr.write("usage: python -m src.backup_watch rehearse | copy | status | disk <folder> | disk --off\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
