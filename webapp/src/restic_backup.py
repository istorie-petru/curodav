"""Backups that keep only differences (roadmap SV-13): the whole data folder in restic repositories, each snapshot complete to
restore and storing only what changed since the one before, encrypted.

- On by itself (István 2026-12-21): with restic installed, the first backup makes a password and the repository. One disk is a
  whole setup, not half of one. `CC_RESTIC_BIN=` (empty) turns it off.
- One disk: `<backup_dir>/restic` holds everything, the media (LOCAL_LEAVES_OUT) only while the disk keeps `reserve` free after
  them; without room they are left out and Settings says so.
- With a second disk, `restic/` in its folder holds everything and the one on the data's own disk leaves the media out.
- Databases are never read while the app writes them: each is copied with SQLite's backup API into `database-copy/` in the data
  folder, which is what the snapshot holds, and removed after the run.
- Made after each backup of the scheduler (`after_backup`), in a thread of its own because a first copy can take hours. Old
  snapshots go by the same tiers as the database copies; room is given back (`--prune`) and a part of the stored data read and
  checked (`check --read-data-subset`) once a week.
- The password lives in secrets.json, reaches restic through an owner-only file and is never logged; secrets.json itself is not
  backed up, as with every other backup. Settings shows it after the account's password, `curodav-ctl backup password` on the
  server, and the bell reminds weekly until it is marked as written down. `curodav-ctl backup setup` repairs or takes over.
- Without restic nothing here runs and the database copies carry on alone.
- `restore` writes a new folder; `put_back` (István 2026-12-22) puts a whole snapshot back over the live data, a snapshot of now
  first and nothing deleted. What a run found is kept in `watch.json` (backup_watch).

Feature document: curodav-notes/documentation/canon.md (21. Server)
"""

from __future__ import annotations

import fcntl
import getpass
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import auto_backups, backup_watch, secret_store
from .log import get_logger

logger = get_logger(__name__)

SECRET = "restic_password"
HOST = "curodav"  # a fixed name, so snapshots made before a move to another machine still belong together
STAGING = "database-copy"
WITHOUT_MEDIA = "without-media"  # the tag of a snapshot that leaves the media out
FOLDER = "restic"
LOCAL, DISK = "local", "disk"
NAMES = {LOCAL: "on this disk", DISK: "on the second disk"}
WEEKLY = timedelta(days=7)
CHECK_SHARE = "5%"
# Made again when needed, passing, or already a copy of something
LEAVES_OUT = ("photo_cache", "browse_covers", "video-cache", "services", "atlas", "apps/captures/thumbs", "apps/captures/models",
              "apps/captures/backups", "libraries/PhotosCache", "libraries/MusicCache", "libraries/MusicBin", "syncthing/index*", "book_search.sqlite*",
              "*.before-migration-*", secret_store.FILE_NAME, secret_store.FILE_NAME + ".tmp")
LEAVES_OUT_ANYWHERE = (".stversions", ".thumbs", ".cache", "*.part")
LOCAL_LEAVES_OUT = ("libraries", "library_files", "apps/captures/files")
LOCAL_LEAVES_OUT_COLLECTIONS = ("Books", "Articles", "Library", "Music", "Videos", "Photos", "Pictures")
_ID = re.compile(r"^(latest|[0-9a-f]{8,64})$")


class ResticError(RuntimeError):
    pass


# The program

def binary() -> str | None:
    chosen = os.environ.get("CC_RESTIC_BIN")
    return shutil.which("restic") if chosen is None else chosen or None


def password(db_path: Path) -> str:
    return secret_store._read(Path(db_path).parent / secret_store.FILE_NAME).get(SECRET) or ""


def ready(db_path: Path) -> bool:
    return bool(binary() and password(db_path))


def _run(args: list[str], repo: Path, secret: str, *, cwd: Path | None = None, into: Path | None = None, fine: tuple[int, ...] = (0,),
         timeout: float = 24 * 3600) -> tuple[int, str]:
    """Runs restic on `repo` and returns its exit code and output (`into` takes the output as a file instead). The password goes
    through an owner-only file that is gone afterwards; errors carry restic's own last words, never the environment."""
    exe = binary()
    if not exe:
        raise ResticError("restic is not installed")
    env = {k: v for k, v in os.environ.items() if not k.startswith("RESTIC_")}
    nice = ["nice", "-n", "10"] if shutil.which("nice") else []
    fd, key_file = tempfile.mkstemp(prefix="curodav-restic-")  # mkstemp makes it 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(secret)
        env["RESTIC_PASSWORD_FILE"] = key_file
        command = [*nice, exe, "--repo", str(repo), "--no-cache", *args]
        try:
            if into is None:
                done = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
            else:
                with open(into, "wb") as out:
                    done = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.PIPE, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise ResticError(f"restic {args[0]} did not finish in {timeout / 3600:.0f} hours") from exc
        except OSError as exc:
            raise ResticError(f"restic could not be started: {exc}") from exc
    finally:
        os.unlink(key_file)
    if done.returncode not in fine:
        said = [line for line in done.stderr.decode("utf-8", "replace").splitlines() if line.strip()]
        raise ResticError(f"restic {args[0]} failed: " + (" ".join(said[-3:]) or f"exit code {done.returncode}"))
    return done.returncode, "" if into is not None else done.stdout.decode("utf-8", "replace")


# The repositories

def repo_path(backup_dir: Path, where: str) -> Path | None:
    if where == LOCAL:
        return Path(backup_dir) / FOLDER
    disk = backup_watch.disk_path(backup_dir)
    return disk / FOLDER if disk else None


def problem(backup_dir: Path, where: str) -> str:
    """Why a repository cannot be used now, or ""."""
    if where == DISK:
        disk = backup_watch.disk_path(backup_dir)
        return backup_watch.disk_problem(backup_dir, disk) if disk else "No second disk is set up"
    return ""


def exists(repo: Path) -> bool:
    return (repo / "config").is_file()


def _ensure(repo: Path, secret: str) -> None:
    if not exists(repo):
        repo.mkdir(mode=0o700, parents=True, exist_ok=True)
        _run(["init"], repo, secret)


def usable(backup_dir: Path) -> list[str]:
    """The repositories that are there now."""
    found = []
    for where in (LOCAL, DISK):
        repo = repo_path(backup_dir, where)
        if repo is not None and not problem(backup_dir, where) and exists(repo):
            found.append(where)
    return found


@contextmanager
def held(backup_dir: Path, wait: float = 0) -> Iterator[bool]:
    """One run at a time, the app's and curodav-ctl's together; False when another still runs after `wait` seconds."""
    path = Path(backup_dir) / "restic.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        until = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= until:
                    yield False
                    return
                time.sleep(0.5)
        yield True


# A snapshot

def databases(db_path: Path) -> list[Path]:
    """The live databases in the data folder: the app's, and one per web app that keeps its own (Captures)."""
    base = Path(db_path).parent
    others = sorted(p for p in base.glob("apps/*/*.sqlite") if p.is_file() and not p.is_symlink())
    return [Path(db_path), *others]


def _stage(db_path: Path) -> Path:
    """A checked copy of every live database, at its own place inside `database-copy/`."""
    base = Path(db_path).parent
    staging = base / STAGING
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(mode=0o700)
    for source in databases(db_path):
        target = staging / source.relative_to(base)
        target.parent.mkdir(parents=True, exist_ok=True)
        live, copy = sqlite3.connect(f"file:{source}?mode=ro", uri=True), sqlite3.connect(target)
        try:
            live.backup(copy)
            check = [r[0] for r in copy.execute("PRAGMA quick_check").fetchall()]
        finally:
            copy.close()
            live.close()
        if check != ["ok"]:
            raise ResticError(f"The copy of {source.name} failed its check: " + "; ".join(check[:3]))
        target.chmod(0o600)
    return staging


def _files_root(db_path: Path) -> Path:
    return Path(os.environ.get("CC_FILES_DIR", "").strip() or Path(db_path).parent / "files").expanduser().resolve()


def _literal(path: Path) -> str:
    """A path as a pattern that matches only itself."""
    return re.sub(r"([\\*?\[\]])", r"\\\1", str(path))


def _media(db_path: Path) -> list[Path]:
    base, files = Path(db_path).parent.resolve(), _files_root(db_path)
    return [*(base / part for part in LOCAL_LEAVES_OUT), *(files / "Collections" / name for name in LOCAL_LEAVES_OUT_COLLECTIONS)]


def media_bytes(db_path: Path) -> int:
    """What the books, music, films, pictures and photos take, without what no snapshot holds."""
    skipped, total = {Path(part).name for part in LEAVES_OUT if part.startswith("libraries/")} | set(LEAVES_OUT_ANYWHERE), 0
    for root in _media(db_path):
        for folder, inside, names in os.walk(root):
            inside[:] = [name for name in inside if name not in skipped]
            for name in names:
                try:
                    total += os.lstat(os.path.join(folder, name)).st_size
                except OSError:
                    continue
    return total


def reserve(backup_dir: Path) -> int:
    """What must stay free on a single disk after the media are copied."""
    return max(auto_backups.SPACE_FREE, shutil.disk_usage(backup_dir).total // 10)


def _takes_media(db_path: Path, backup_dir: Path, where: str) -> dict[str, Any]:
    """Whether a snapshot holds the media, and `media_left_out` when it only does not for want of room. What the last snapshot
    with media already stored costs nothing again, so only the growth since is counted."""
    if where == DISK:
        return {"media": True, "media_left_out": False}
    if backup_watch.disk_path(backup_dir) is not None:
        return {"media": False, "media_left_out": False}
    size, stored = media_bytes(db_path), int(_state(backup_dir, where).get("media_bytes") or 0)
    fits = shutil.disk_usage(backup_dir).free - max(size - stored, 0) >= reserve(backup_dir)
    return {"media": True, "media_left_out": False, "media_bytes": size} if fits else {"media": False, "media_left_out": size > 0}


def leaves_out(db_path: Path, backup_dir: Path, media: bool) -> list[str]:
    """The patterns restic skips: whole paths for what is ours, bare names for what may be anywhere."""
    base, files = Path(db_path).parent.resolve(), _files_root(db_path)
    skipped = [_literal(Path(backup_dir).resolve()), _literal(files / "System" / "Bin")]
    skipped += [_literal(base / live.relative_to(Path(db_path).parent)) + end for live in databases(db_path) for end in ("", "-wal", "-shm", "-journal")]
    skipped += [f"{_literal(base)}/{part}" for part in LEAVES_OUT]
    if not media:
        skipped += [_literal(path) for path in _media(db_path)]
    return skipped + list(LEAVES_OUT_ANYWHERE)


def keeping(tiers=auto_backups.TIERS) -> list[str]:
    """The database copies' tiers in restic's words."""
    out = ["--keep-within", f"{tiers[0][0].days}d"]
    for limit, period in tiers[1:]:
        out += [f"--keep-{ {'day': 'daily', 'week': 'weekly', 'month': 'monthly'}[period]}",
                str({"day": limit.days, "week": -(-limit.days // 7), "month": round(limit.days * 12 / 365)}[period])]
    return out


def _state(backup_dir: Path, where: str) -> dict[str, Any]:
    return backup_watch.state(backup_dir).get(f"restic-{where}") or {}


def _note(backup_dir: Path, where: str, **found: Any) -> dict[str, Any]:
    value = {**_state(backup_dir, where), **found}
    backup_watch._save(backup_dir, f"restic-{where}", value)
    return value


def _summary(output: str) -> dict[str, Any]:
    for line in reversed(output.splitlines()):
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("message_type") == "summary":
            return data
    return {}


def _week_since(stamp: str | None) -> bool:
    return not stamp or backup_watch._now() - datetime.fromisoformat(stamp) >= WEEKLY


def snapshot(db_path: Path, backup_dir: Path) -> dict[str, dict[str, Any]]:
    """One snapshot into each repository, then the old ones thinned and, once a week, checked. Returns what each one found, by
    repository; {} without restic or while another run is still going. The first one makes the password."""
    if not binary():
        if password(db_path):
            for where in (LOCAL, DISK):
                if repo_path(backup_dir, where) is not None:
                    _note(backup_dir, where, ok=False, checked=backup_watch._stamp(backup_watch._now()), detail="restic is not installed any more")
        return {}
    out: dict[str, dict[str, Any]] = {}
    with held(backup_dir) as free:
        if not free:
            logger.info("The previous differences-only backup is still running; this one is skipped")
            return {}
        staged = ""
        try:
            if not password(db_path):
                set_up(db_path, backup_dir)
            _stage(db_path)
        except (ResticError, OSError, sqlite3.Error) as exc:
            staged = str(exc)
        try:
            for where in (LOCAL, DISK):
                if repo_path(backup_dir, where) is not None:
                    out[where] = _one(db_path, backup_dir, where, staged)
        finally:
            shutil.rmtree(Path(db_path).parent / STAGING, ignore_errors=True)
    return out


def _one(db_path: Path, backup_dir: Path, where: str, staged: str) -> dict[str, Any]:
    repo, secret, now = repo_path(backup_dir, where), password(db_path), backup_watch._stamp(backup_watch._now())
    if not _state(backup_dir, where):
        _note(backup_dir, where, since=now)
    wrong = staged or problem(backup_dir, where)
    if not wrong and where == LOCAL and shutil.disk_usage(backup_dir).free < auto_backups.SPACE_FREE:
        wrong = "The disk has too little free room for it"
    if wrong:
        return _note(backup_dir, where, ok=False, checked=now, detail=wrong)
    base, files = Path(db_path).parent.resolve(), _files_root(db_path)
    targets = ["."] + ([] if files.is_relative_to(base) or not files.is_dir() else [str(files)])
    holds = _takes_media(db_path, backup_dir, where)
    args = ["backup", "--json", "--host", HOST, "--tag", FOLDER, *([] if holds["media"] else ["--tag", WITHOUT_MEDIA]),
            *(f"--exclude={p}" for p in leaves_out(db_path, backup_dir, holds["media"])), *targets]
    try:
        _ensure(repo, secret)
        _run(["unlock"], repo, secret)  # only locks whose run is gone
        code, output = _run(args, repo, secret, cwd=base, fine=(0, 3))  # 3: made, but some files could not be read
        made = _summary(output)
        found = _note(backup_dir, where, ok=True, at=now, checked=now, snapshot=str(made.get("snapshot_id", ""))[:8], partial=code == 3, **holds,
                      added=int(made.get("data_added") or 0), detail="Some files could not be read and are not in it" if code == 3 else "")
        prune = _week_since(found.get("pruned"))
        tiers = auto_backups.TIERS if where == LOCAL else backup_watch.COPY_TIERS
        _run(["forget", "--host", HOST, "--group-by", "host", *keeping(tiers), *(["--prune"] if prune else [])], repo, secret)
        if prune:
            found = _note(backup_dir, where, pruned=now)
    except (ResticError, OSError) as exc:
        logger.warning("Differences-only backup %s: %s", NAMES[where], exc)
        return _note(backup_dir, where, ok=False, checked=now, detail=str(exc))
    if _week_since(found.get("verified")):
        found = _verify(backup_dir, where, repo, secret, now)
    return found


def _verify(backup_dir: Path, where: str, repo: Path, secret: str, now: str) -> dict[str, Any]:
    """Reads a random part of the stored data back and checks it. A failure is tried again at the next backup, not in a week."""
    try:
        _run(["check", f"--read-data-subset={CHECK_SHARE}"], repo, secret)
    except ResticError as exc:
        logger.warning("Checking the differences-only backups %s failed: %s", NAMES[where], exc)
        return _note(backup_dir, where, damaged=str(exc))
    return _note(backup_dir, where, verified=now, damaged="")


def after_backup(db_path: Path, backup_dir: Path) -> threading.Thread | None:
    """Starts the snapshots in the background; None without restic (one that went away after use is noted there)."""
    if not binary() and not password(db_path):
        return None

    def work() -> None:
        try:
            snapshot(db_path, backup_dir)
        except Exception:
            logger.exception("The differences-only backup stopped")

    thread = threading.Thread(target=work, daemon=True, name="restic-backup")
    thread.start()
    return thread


# Looking and restoring

def snapshots(db_path: Path, backup_dir: Path, where: str) -> list[dict[str, Any]]:
    """The snapshots of one repository, newest first."""
    _, output = _run(["snapshots", "--json", "--host", HOST], repo_path(backup_dir, where), password(db_path))
    try:
        found = json.loads(output or "[]") or []
    except ValueError as exc:
        raise ResticError("restic's list of snapshots could not be read") from exc
    rows = [{"id": s["id"], "short": s["id"][:8], "at": s["time"][:16].replace("T", " "), "time": s["time"], "where": where,
             "media": WITHOUT_MEDIA not in (s.get("tags") or []), "size": (s.get("summary") or {}).get("total_bytes_processed", 0),
             "added": (s.get("summary") or {}).get("data_added", 0)} for s in found]
    return sorted(rows, key=lambda s: s["time"], reverse=True)


def every_snapshot(db_path: Path, backup_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """The snapshots of every repository that can be read, newest first, and why any other could not be."""
    rows, problems = [], []
    if not ready(db_path):
        return rows, problems
    for where in (LOCAL, DISK):
        if repo_path(backup_dir, where) is None:
            continue
        if where not in usable(backup_dir):
            problems.append(problem(backup_dir, where) or f"The snapshots {NAMES[where]} cannot be read now")
            continue
        try:
            rows += snapshots(db_path, backup_dir, where)
        except ResticError as exc:
            problems.append(str(exc))
    return sorted(rows, key=lambda s: s["time"], reverse=True), problems


# The database of the last snapshot opened stays out of restic, like auto_backups' last unpacked copy: opening its window is
# usually followed by restoring something from it. A snapshot never changes, so the copy stays right; one at a time, owner-only.
_opened_lock = threading.Lock()
_opened_dir: Path | None = None


def opened_database(db_path: Path, backup_dir: Path, wanted: str) -> tuple[dict[str, Any], Path]:
    """The snapshot and its database as a file of its own; read it with auto_backups.opened_file, never write it."""
    global _opened_dir
    row = find(db_path, backup_dir, wanted)
    with _opened_lock:
        if _opened_dir is None or not _opened_dir.is_dir():
            _opened_dir = Path(tempfile.mkdtemp(prefix="curodav-opened-snapshot-"))
            import atexit

            atexit.register(shutil.rmtree, _opened_dir, True)
        raw = _opened_dir / f"{row['id']}.sqlite"
        if not raw.is_file():
            for old in _opened_dir.iterdir():
                old.unlink(missing_ok=True)
            part = raw.with_suffix(".part")
            dump_database(db_path, backup_dir, row["where"], row["id"], part)
            part.chmod(0o600)
            part.replace(raw)
    return row, raw


def restore_database(db_path: Path, backup_dir: Path, wanted: str) -> Path:
    """The live database replaced by a snapshot's, as Settings restores a database copy: what is there now is kept as a
    backup first, sign-ins, API tokens and paired phones stay. The files are not touched. Returns the safety backup."""
    row, raw = opened_database(db_path, backup_dir, wanted)
    with tempfile.TemporaryDirectory() as tmp:
        own = Path(tmp) / "restore.sqlite"
        shutil.copyfile(raw, own)
        return auto_backups.restore_file(db_path, backup_dir, own)


_SKIP_ON_PUT_BACK = ("syncthing", STAGING)  # Syncthing's own state belongs to now, like the sign-ins


def put_back(db_path: Path, backup_dir: Path, wanted: str) -> dict[str, Any]:
    """A whole snapshot back over the live data (István 2026-12-22): its files and its databases as they were then.

    - A snapshot of now is made first; without it nothing changes.
    - Files made since stay where they are, as a note made since does when a database copy is restored; nothing is deleted.
      A file the snapshot holds is written back only when it differs, so the rest is not touched (nor synced again).
    - Syncthing's folders are paused meanwhile (syncthing_hold), so the other devices see the result, not the steps.
    - The app's database goes back as a database copy does (auto_backups.restore_file): a copy of now first, sign-ins, API
      tokens and paired phones kept. Other databases (Captures) are copied in with SQLite's backup API. secrets.json, the
      backups and Syncthing's own state are never touched. Media a snapshot left out stay as they are now.
    Returns what it did; raises ResticError before anything changed."""
    from . import db, syncthing_hold

    row = find(db_path, backup_dir, wanted)
    made = snapshot(db_path, backup_dir)
    if not made:
        raise ResticError("A differences-only backup is running; put the snapshot back when it is done")
    if not any(found.get("ok") for found in made.values()):
        raise ResticError("Nothing was changed: the snapshot of now could not be made. " + "; ".join(f.get("detail", "") for f in made.values()))
    base, files, backups = Path(db_path).parent.resolve(), _files_root(db_path), Path(backup_dir).resolve()
    with held(backup_dir, wait=60) as free:
        if not free:
            raise ResticError("A differences-only backup is running; put the snapshot back when it is done")
        target = backups / "restored" / f"{row['short']}-put-back-{int(time.time())}"
        try:
            row, target = restore(db_path, backup_dir, row["id"], target)
            others = {p.resolve() for p in databases(db_path)[1:]}
            outside = None if files.is_relative_to(base) else target / str(files).lstrip("/")
            written = 0
            with db.connect(db_path, reuse_schema=True) as conn, syncthing_hold.hold(conn, [base, files], "A snapshot is put back"):
                for source in sorted(target.rglob("*")):
                    if source.is_symlink() or not source.is_file():
                        continue
                    if outside is not None and source.is_relative_to(outside):
                        place = files / source.relative_to(outside)
                    else:
                        place = base / source.relative_to(target)
                    if _left_alone(place, base, backups, Path(db_path).resolve()):
                        continue
                    if place.resolve() in others or (place.suffix == ".sqlite" and place.parent.parent == base / "apps"):
                        _copy_database(source, place)
                        written += 1
                        continue
                    if place.is_file() and not place.is_symlink():
                        old = place.stat()
                        new = source.stat()
                        if old.st_size == new.st_size and int(old.st_mtime) == int(new.st_mtime):
                            continue
                    elif place.exists() or place.is_symlink():
                        continue  # a folder or a link where the file was: leave it, it is now's
                    place.parent.mkdir(parents=True, exist_ok=True)
                    part = place.with_name(place.name + ".restoring")
                    shutil.copy2(source, part)
                    part.replace(place)
                    written += 1
                safety = auto_backups.restore_file(db_path, backup_dir, target / Path(db_path).name)
        finally:
            shutil.rmtree(target, ignore_errors=True)
    return {"snapshot": row, "written": written, "safety": safety.name, "now": {w: f.get("snapshot", "") for w, f in made.items()}}


def _left_alone(place: Path, base: Path, backups: Path, main_db: Path) -> bool:
    """What putting a snapshot back never writes: the app's database (restored on its own), databases' side files, the
    secrets, the backups and Syncthing's own state."""
    if place.name.endswith(("-wal", "-shm", "-journal", ".restoring")) or place.name == secret_store.FILE_NAME:
        return True
    if place.resolve() == main_db or place.resolve().is_relative_to(backups):
        return True
    return place.is_relative_to(base) and place.relative_to(base).parts[:1] in [(s,) for s in _SKIP_ON_PUT_BACK]


def _copy_database(source: Path, place: Path) -> None:
    copy, live = sqlite3.connect(f"file:{source}?mode=ro", uri=True), sqlite3.connect(place)
    try:
        copy.backup(live)
    finally:
        copy.close()
        live.close()


_live = threading.Lock()


def put_back_in_background(db_path: Path, backup_dir: Path, wanted: str) -> bool:
    """put_back in a thread of its own, the bell showing it running and what it did. False while another one runs."""
    if not _live.acquire(blocking=False):
        return False

    def run() -> None:
        from . import db, notifications

        ref, title = "backup:snapshot-put-back", "Putting a snapshot back"
        try:
            with db.connect(db_path, reuse_schema=True) as conn:
                notifications.report(conn, ref, title, kind="backup", url="/settings/backups")
            try:
                done = put_back(db_path, backup_dir, wanted)
                state = "done"
                message = (f"Snapshot {done['snapshot']['short']} of {done['snapshot']['at']} is back: {done['written']} files written, "
                           f"the database restored. Now was kept as a snapshot and as a backup first")
            except (ResticError, OSError, auto_backups.BackupError, sqlite3.Error) as exc:
                state, message = "failed", str(exc)
            with db.connect(db_path, reuse_schema=True) as conn:
                notifications.report(conn, ref, title, state, message=message)
                if state == "failed":
                    notifications.problem(conn, "A snapshot was not put back", message, "/settings/backups", key=f"backup:put-back:{int(time.time())}")
        except Exception:  # noqa: BLE001  a thread's failure is logged, never lost
            logger.exception("Putting a snapshot back failed")
        finally:
            _live.release()

    threading.Thread(target=run, daemon=True, name="snapshot-put-back").start()
    return True


_to_folder = threading.Lock()


def to_folder_in_background(db_path: Path, backup_dir: Path, wanted: str) -> bool:
    """`restore` into backups/restored/<id> in a thread of its own, the bell showing it running and where it went. False while
    another one runs."""
    if not _to_folder.acquire(blocking=False):
        return False

    def run() -> None:
        from . import db, notifications

        ref, title = "backup:snapshot-folder", "Putting a snapshot into a folder"
        try:
            with db.connect(db_path, reuse_schema=True) as conn:
                notifications.report(conn, ref, title, kind="backup", url="/settings/backups")
            try:
                row, target = restore(db_path, backup_dir, wanted)
                state, message = "done", f"Snapshot {row['short']} of {row['at']} is in {target}. The live data was not changed"
            except (ResticError, OSError) as exc:
                state, message = "failed", str(exc)
            with db.connect(db_path, reuse_schema=True) as conn:
                notifications.report(conn, ref, title, state, message=message)
        except Exception:  # noqa: BLE001  a thread's failure is logged, never lost
            logger.exception("Putting a snapshot into a folder failed")
        finally:
            _to_folder.release()

    threading.Thread(target=run, daemon=True, name="snapshot-to-folder").start()
    return True


def dump_database(db_path: Path, backup_dir: Path, where: str, snapshot_id: str, target: Path) -> None:
    """The app's database as it is in a snapshot, written to `target`."""
    _run(["dump", snapshot_id, f"/{STAGING}/{Path(db_path).name}"], repo_path(backup_dir, where), password(db_path), into=target)


def find(db_path: Path, backup_dir: Path, wanted: str) -> dict[str, Any]:
    """The snapshot named by its id (or the start of it), or the latest; the second disk's first, which holds everything."""
    if not _ID.match(wanted):
        raise ResticError(f"{wanted} is no snapshot id: curodav-ctl backup snapshots lists them")
    there = [w for w in (DISK, LOCAL) if w in usable(backup_dir)]
    for where in there:
        for row in snapshots(db_path, backup_dir, where):
            if wanted == "latest" or row["id"].startswith(wanted):
                return row
    raise ResticError(f"There is no snapshot {wanted}" if there else "No repository can be read now")


def target_problem(db_path: Path, backup_dir: Path, target: Path) -> str:
    """Why a snapshot may not be restored into `target`, or "": never into the live data, never over anything."""
    target, base, files = target.resolve(), Path(db_path).parent.resolve(), _files_root(db_path)
    in_backups = target.is_relative_to(Path(backup_dir).resolve()) and target != Path(backup_dir).resolve()
    for live in (base, files):
        if live.is_relative_to(target) or (target.is_relative_to(live) and not in_backups):
            return f"{target} is part of the live data; choose a folder outside {live}"
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        return f"{target} already holds something; choose a new folder"
    return ""


def restore(db_path: Path, backup_dir: Path, wanted: str, target: Path | None = None) -> tuple[dict[str, Any], Path]:
    """Puts a whole snapshot into a new folder, laid out as a data folder, and returns the snapshot and the folder."""
    row = find(db_path, backup_dir, wanted)
    target = Path(target) if target else Path(backup_dir) / "restored" / row["short"]
    wrong = target_problem(db_path, backup_dir, target)
    if wrong:
        raise ResticError(wrong)
    target.mkdir(mode=0o700, parents=True, exist_ok=True)
    repo, secret = repo_path(backup_dir, row["where"]), password(db_path)
    _, output = _run(["stats", row["id"], "--mode", "restore-size", "--json"], repo, secret)
    try:
        size = int(json.loads(output)["total_size"])
    except (ValueError, KeyError, TypeError):
        size = 0
    if size > shutil.disk_usage(target).free:
        raise ResticError(f"The snapshot needs {size / 1e9:.1f} GB and {target} has {shutil.disk_usage(target).free / 1e9:.1f} GB free; use --to with a larger disk")
    _run(["restore", row["id"], "--target", str(target)], repo, secret)
    staged = target / STAGING
    for copy in sorted(staged.rglob("*")):
        if copy.is_file():
            place = target / copy.relative_to(staged)
            place.parent.mkdir(parents=True, exist_ok=True)
            copy.replace(place)
    shutil.rmtree(staged, ignore_errors=True)
    if not (target / Path(db_path).name).is_file():
        raise ResticError(f"The snapshot held no database; what it did hold is in {target}")
    return row, target


# What the watch and Settings say

def warnings(backup_dir: Path) -> list[dict[str, str]]:
    """What is wrong with the differences-only backups, in backup_watch's form; nothing while they are not set up."""
    now, found = backup_watch._now(), []
    for where, title in ((LOCAL, "The differences-only backup is old"), (DISK, "The differences-only backup on the second disk is old")):
        state = _state(backup_dir, where)
        if not state or repo_path(backup_dir, where) is None:
            continue
        if state.get("damaged"):
            found.append({"key": f"restic-damaged-{where}", "title": "A differences-only backup is damaged", "body": state["damaged"]})
        limit = timedelta(hours=backup_watch.OLD_HOURS) if where == LOCAL else timedelta(days=backup_watch.COPY_DAYS)
        last = state.get("at") or state.get("since")
        if last and now - datetime.fromisoformat(last) > limit:
            body = state.get("detail") if not state.get("ok") and state.get("detail") else ("Last one: " + state["at"].replace("T", " ") if state.get("at") else "None was made yet")
            found.append({"key": f"restic-old-{where}", "title": title, "body": body})
    return found


def status(backup_dir: Path) -> dict[str, Any]:
    """What Settings, Data & Maintenance shows: whether it is set up, and each repository's last run."""
    repos = [{"where": where, "name": NAMES[where], **_state(backup_dir, where)} for where in (LOCAL, DISK)
             if repo_path(backup_dir, where) is not None and _state(backup_dir, where)]
    return {"installed": bool(binary()), "set_up": bool(repos), "repos": repos, "written_down": written_down(backup_dir)}


# The password, shown on purpose only

def written_down(backup_dir: Path) -> bool:
    return bool((backup_watch.state(backup_dir).get("restic-password") or {}).get("written_down"))


def mark_written_down(conn: sqlite3.Connection, backup_dir: Path) -> None:
    """The user has the password somewhere else: the reminders go, and no new one comes."""
    backup_watch._save(backup_dir, "restic-password", {"written_down": backup_watch._stamp(backup_watch._now())})
    conn.execute("DELETE FROM notifications WHERE key LIKE 'backup-password:%'")
    conn.commit()


def remind(db_path: Path, backup_dir: Path) -> None:
    """Once a week in the bell, until the password is written down somewhere else."""
    from . import db, notifications

    if not password(db_path) or written_down(backup_dir):
        return
    week = auto_backups._period(backup_watch._now(), "week")
    with db.connect(db_path, reuse_schema=True) as conn:
        notifications.notify(conn, "reminder", "Write down the backup password",
                             "Without it the backups cannot be opened if this server is lost. Settings, Data, Backup password, Show",
                             "/settings/backups", key="backup-password:" + week)


# Setting up

def set_up(db_path: Path, backup_dir: Path, existing: str = "") -> tuple[str, list[str]]:
    """Keeps a password (a new one, or `existing` for repositories made before) and makes the repositories that are missing.
    Returns the password when it is new, else "", and the repositories ready to use."""
    if not binary():
        raise ResticError("restic is not installed")
    kept, there = password(db_path), usable(backup_dir)
    new = ""
    if existing:
        for where in there:
            _run(["cat", "config"], repo_path(backup_dir, where), existing)  # a wrong one stops here, before anything is kept
        _keep_password(db_path, existing)
    elif not kept:
        if there:
            raise ResticError(f"There are already differences-only backups {' and '.join(NAMES[w] for w in there)}. "
                              "Run curodav-ctl backup setup --existing with their password")
        backup_watch._save(backup_dir, "restic-password", {})  # a new password was not written down yet
        new = "-".join(secrets.token_hex(3) for _ in range(6))
        _keep_password(db_path, new)
    return new, there


def make_repositories(db_path: Path, backup_dir: Path) -> list[str]:
    """Makes the repositories that are missing and checks that the password opens the others; returns the ones ready."""
    out = []
    for where in (LOCAL, DISK):
        repo = repo_path(backup_dir, where)
        if repo is None:
            continue
        wrong = problem(backup_dir, where)
        if wrong:
            raise ResticError(wrong)
        _ensure(repo, password(db_path))
        _run(["cat", "config"], repo, password(db_path))
        if not _state(backup_dir, where):
            _note(backup_dir, where, since=backup_watch._stamp(backup_watch._now()))
        out.append(where)
    return out


def _keep_password(db_path: Path, value: str) -> None:
    """Adds the password to secrets.json; a file that cannot be read is left alone, or its other keys would be lost."""
    path = Path(db_path).parent / secret_store.FILE_NAME
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ResticError(f"{path} could not be read, so nothing was written to it: {exc}") from exc
        if not isinstance(data, dict):
            raise ResticError(f"{path} is not what it should be, so nothing was written to it")
    else:
        data = {}
    secret_store._write(path, {**data, SECRET: value})


# Command line, for curodav-ctl backup setup | password | snapshots | restore

def _say(text: str) -> None:
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def _setup_command(db_path: Path, backup_dir: Path, existing: bool) -> int:
    typed = getpass.getpass("The password of the existing backups: ").strip() if existing else ""
    if existing and not typed:
        _say("Nothing was typed, nothing changed.")
        return 1
    new, _ = set_up(db_path, backup_dir, typed)
    if new:  # shown before anything else can fail
        _say("The password of the differences-only backups. Write it down now and keep it off this server:")
        _say(f"\n    {new}\n")
        _say("Without it they cannot be opened if this server is lost. curodav-ctl backup password shows it again.")
    else:
        _say("The password is kept as it is." if not existing else "The password opens them and is kept.")
    for where in make_repositories(db_path, backup_dir):
        _say(f"Ready {NAMES[where]}: {repo_path(backup_dir, where)}")
    if backup_watch.disk_path(backup_dir) is None:
        _say("One disk: they protect against mistakes and damaged data, not against the disk failing. To add one: curodav-ctl backup disk <mount point>")
    _say("The first snapshot is made with the next backup (10:00, 18:00 or a restart of Curodav). With many files it can take hours.")
    return 0


def _now_command(db_path: Path, backup_dir: Path) -> int:
    """`curodav-ctl backup now`: a database copy, then a differences-only snapshot, waiting for both."""
    made = auto_backups.make(db_path, backup_dir, "manual")
    _say(f"Backed up the database: {made.name}")
    if not binary():
        _say("Differences-only backups: restic is not installed (sudo curodav-ctl backup setup installs it)")
        return 0
    result = snapshot(db_path, backup_dir)
    if not result:
        _say("A differences-only backup is running already; it shows in sudo curodav-ctl backup status when done")
        return 0
    for where, found in result.items():
        if found.get("ok"):
            left = ", without books, music, films, pictures and photos" if not found.get("media") else ""
            _say(f"Snapshot {NAMES[where]}: {found.get('snapshot', '')}{left}")
        else:
            _say(f"Snapshot {NAMES[where]} failed: {found.get('detail', '')}")
    return 0 if all(f.get("ok") for f in result.values()) else 1


def main(argv: list[str]) -> int:
    """`python -m src.restic_backup now | setup [--existing] | password | snapshots | restore SNAPSHOT [--to DIR]`, run as the app's user with its env."""
    from .config import apply_curodav_aliases, load_settings

    apply_curodav_aliases()
    settings = load_settings()
    db_path, backup_dir = settings.db_path, settings.backup_dir
    try:
        if argv in (["setup"], ["setup", "--existing"]):
            return _setup_command(db_path, backup_dir, len(argv) == 2)
        if argv[:1] in (["snapshots"], ["restore"], ["password"]) and not ready(db_path):
            _say("There are no differences-only backups yet; they start with the next backup, or now with curodav-ctl backup setup")
            return 1
        if argv == ["now"]:
            return _now_command(db_path, backup_dir)
        if argv == ["password"]:
            _say(password(db_path))
            return 0
        if argv == ["snapshots"]:
            for where in usable(backup_dir):
                _say(f"{NAMES[where].capitalize()}:")
                rows = snapshots(db_path, backup_dir, where)
                for row in rows:
                    _say(f"  {row['short']}  {row['at']}{'' if row['media'] else '  without books, music, films, pictures and photos'}")
                if not rows:
                    _say("  none yet")
            return 0
        if argv[:1] == ["restore"] and len(argv) == 3 and argv[2] == "--live":
            done = put_back(db_path, backup_dir, argv[1])
            _say(f"Snapshot {done['snapshot']['short']} of {done['snapshot']['at']} is back: {done['written']} files written and the database restored.")
            _say(f"Now was kept first: snapshot {', '.join(v for v in done['now'].values() if v)} and backup {done['safety']}. Files made since stayed.")
            return 0
        if argv[:1] == ["restore"] and (len(argv) == 2 or (len(argv) == 4 and argv[2] == "--to")):
            row, target = restore(db_path, backup_dir, argv[1], Path(argv[3]) if len(argv) == 4 else None)
            _say(f"Restored snapshot {row['short']} of {row['at']} ({NAMES[row['where']]}) into {target}")
            if not row["media"]:
                _say("This snapshot leaves out books, music, films, pictures and photos.")
            _say("The live data was not changed.")
            return 0
    except (ResticError, OSError, auto_backups.BackupError, sqlite3.Error) as exc:
        sys.stderr.write(f"{exc}\n")
        return 1
    sys.stderr.write("usage: python -m src.restic_backup now | setup [--existing] | password | snapshots | restore <snapshot> [--to <folder> | --live]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
