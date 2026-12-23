"""Moves a server's pictures out of the hub into Captures' own folder: `sudo curodav-ctl apps split captures [--dry-run | --revert]`,
which runs `python -m src.apps.captures.split` as the app user with Curodav stopped. canon: 10. Captures (photos), 23. Spheres and the ecosystem

The hub kept Captures in its own database (captures_* tables) and in libraries/Photos, with smaller copies in libraries/PhotosCache.
The split, in order:

1. backup: a copy of the hub's database (auto_backups, kind "split");
2. rehearsal: the new captures.sqlite is built in a scratch folder and checked, so a mistake shows before anything changes;
3. copy: the same build in the app's folder, as captures.sqlite.split-new; every row becomes the admin's (the hub's owner);
4. check: every table's count, and every file's SHA-256 read once before the move;
5. move: with every Syncthing folder on the machine that holds the photos paused (syncthing_hold), libraries/Photos is renamed to
   apps/captures/files/admin and the smaller copies to apps/captures/thumbs, each rename written to the move list first;
   both are on one disk, so nothing is copied and nothing is half-written;
6. check again: every file is where the list says, with its size and SHA-256;
7. switch: the new database takes its place, split.json says "done", and the hub's old tables refuse changes for one release.

A failure before the switch puts every renamed folder back. `--revert` undoes a finished split from its move list: the folders go
back, the hub's tables open again and the app's database is kept aside. `--dry-run` does steps 2 and 4 on the real data and
changes nothing at all, Syncthing included. Unfinished uploads are not moved; the phone sends them again.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ... import clock
from ...log import get_logger
from ..kit import accounts, store as kit_store
from . import schema

logger = get_logger(__name__)
NAME = "captures"
COPIED = ("captures_items", "captures_albums", "captures_album_items", "captures_album_excluded", "captures_album_pins", "captures_looks",
          "captures_similar_kept")  # captures_uploads is left: an unfinished upload is sent again
LOCKED_OPS = ("INSERT", "UPDATE", "DELETE")
REASON = "Captures moves its pictures into its own folder"


class SplitError(RuntimeError):
    """The split stopped; nothing is left half-done (what moved was put back)."""


def _now() -> str:
    return clock.now().isoformat(timespec="seconds")


class Paths:
    """Where everything is for the hub database at `db_path`."""

    def __init__(self, db_path: Path | str):
        self.db = Path(db_path)
        self.base = self.db.parent
        self.photos = self.base / "libraries" / "Photos"
        self.cache = self.base / "libraries" / "PhotosCache"
        self.app = self.base / "apps" / NAME
        self.files = self.app / "files" / accounts.ADMIN_FOLDER
        self.thumbs = self.app / "thumbs"
        self.app_db = self.app / f"{NAME}.sqlite"
        self.new_db = self.app / f"{NAME}.sqlite.split-new"
        self.marker = self.app / "split.json"
        self.moves = self.app / "split-moves.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _hub_tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'captures_%'")}


def counts(conn: sqlite3.Connection, owner: int | None = None) -> dict[str, int]:
    found = {}
    tables = _hub_tables(conn)
    for table in COPIED:
        if table in tables:
            where = " WHERE owner = ?" if owner is not None else ""
            found[table] = conn.execute(f"SELECT COUNT(*) FROM {table}{where}", (owner,) if owner is not None else ()).fetchone()[0]  # noqa: S608
        else:
            found[table] = 0
    return found


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def build(hub: sqlite3.Connection, target: Path) -> dict[str, int]:
    """A new Captures database at `target` holding every hub row as the admin's. Returns its counts."""
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    conn = kit_store.connect(target)
    try:
        kit_store.migrate(conn, schema.SERIES)
        admin = accounts.admin(conn)
        present = _hub_tables(hub)
        for table in COPIED:
            if table not in present:
                continue
            shared = [c for c in _columns(hub, table) if c in set(_columns(conn, table)) and c != "owner"]
            listed = ", ".join(shared)
            rows = hub.execute(f"SELECT {listed} FROM {table}").fetchall()  # noqa: S608
            conn.executemany(f"INSERT INTO {table} (owner, {listed}) VALUES (?, {', '.join('?' * len(shared))})",  # noqa: S608
                             [(admin["id"], *tuple(r)) for r in rows])
        conn.commit()
        made = counts(conn, admin["id"])
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SplitError("The new database failed its integrity check")
    finally:
        conn.close()
    return made


def files_of(hub: sqlite3.Connection) -> list[dict[str, Any]]:
    return [{"uid": r[0], "path": r[1], "hash": r[2], "size": r[3]}
            for r in hub.execute("SELECT uid, path, hash, filesize FROM captures_items ORDER BY uid")] if "captures_items" in _hub_tables(hub) else []


def survey(root: Path, items: list[dict[str, Any]], progress: Callable[[str], None]) -> dict[str, Any]:
    """Every file of the folder with its size and SHA-256, and how the items' files compare with what their rows say."""
    sums: dict[str, tuple[int, str]] = {}
    every = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else []
    for n, path in enumerate(every, 1):
        sums[path.relative_to(root).as_posix()] = (path.stat().st_size, _sha256(path))
        if n % 500 == 0:
            progress(f"read {n} of {len(every)} files")
    missing = [i["uid"] for i in items if i["path"] not in sums]
    changed = [i["uid"] for i in items if i["path"] in sums and sums[i["path"]][1] != i["hash"]]
    return {"files": sums, "count": len(sums), "bytes": sum(s for s, _ in sums.values()), "missing": missing, "changed": changed}


def _same_disk(a: Path, b: Path) -> bool:
    probe = b
    while not probe.exists():
        probe = probe.parent
    return a.stat().st_dev == probe.stat().st_dev


def _empty_dir(path: Path) -> bool:
    return path.is_dir() and not any(path.iterdir())


def plan_moves(paths: Paths) -> list[tuple[str, str]]:
    """The renames, in order: the Photos folder, then each kind of smaller copy (unfinished uploads stay behind)."""
    moves = []
    if paths.photos.is_dir():
        moves.append((str(paths.photos), str(paths.files)))
    if paths.cache.is_dir():
        for sub in sorted(paths.cache.iterdir()):
            if sub.is_dir() and sub.name != "uploads":
                moves.append((str(sub), str(paths.thumbs / sub.name)))
    return moves


def check_moves(moves: list[tuple[str, str]]) -> list[str]:
    """What stops the moves: a target that holds something, or a target on another disk."""
    problems = []
    for source, target in moves:
        s, t = Path(source), Path(target)
        if t.exists() and not _empty_dir(t):
            problems.append(f"{t} already holds files")
        elif not _same_disk(s, t):
            problems.append(f"{s} and {t} are on different disks")
    return problems


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    os.replace(temp, path)


def _rename(source: Path, target: Path) -> None:
    if _empty_dir(target):
        target.rmdir()
    target.parent.mkdir(parents=True, exist_ok=True)
    os.rename(source, target)


def lock(hub: sqlite3.Connection) -> None:
    """The hub's old tables refuse every change while the split stands (for one release, then they are dropped)."""
    for table in sorted(_hub_tables(hub)):
        for op in LOCKED_OPS:
            hub.execute(f"CREATE TRIGGER IF NOT EXISTS captures_split_{table}_{op.lower()} BEFORE {op} ON {table} "  # noqa: S608
                        "BEGIN SELECT RAISE(ABORT, 'Captures moved into its own app: these rows are kept only to go back'); END")
    hub.commit()


def unlock(hub: sqlite3.Connection) -> None:
    for (name,) in hub.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'captures_split_%'").fetchall():
        hub.execute(f'DROP TRIGGER IF EXISTS "{name}"')
    hub.commit()


def _hub(db_path: Path, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def _held(db_path: Path, paths: list[Path]):
    from ... import syncthing_hold

    conn = _hub(db_path)
    try:
        with syncthing_hold.hold(conn, paths, REASON) as held:
            yield held
    finally:
        conn.close()


def _state(paths: Paths) -> dict[str, Any]:
    try:
        return json.loads(paths.marker.read_text())
    except (OSError, ValueError):
        return {}


def dry_run(db_path: Path | str, progress: Callable[[str], None] = logger.info) -> dict[str, Any]:
    """Builds the new database in a scratch folder, reads every file once and plans the renames. Changes nothing."""
    from ... import migrations

    paths = Paths(db_path)
    was, migrations.DRY_RUN = migrations.DRY_RUN, True  # nothing here may reach Syncthing
    try:
        hub = _hub(paths.db, readonly=True)
        try:
            before = counts(hub)
            items = files_of(hub)
            with tempfile.TemporaryDirectory() as scratch:
                made = build(hub, Path(scratch) / f"{NAME}.sqlite")
        finally:
            hub.close()
        files = survey(paths.photos, items, progress)
        moves = plan_moves(paths)
        problems = check_moves(moves) + [f"{t}: the hub has {before[t]} rows, the copy {made[t]}" for t in COPIED if before[t] != made[t]]
        if _state(paths).get("state") == "done":
            problems.append("The split is done already")
        return {"ok": not problems, "problems": problems, "rows": before, "copied": made, "files": files["count"], "bytes": files["bytes"],
                "missing": files["missing"], "changed": files["changed"], "moves": moves}
    finally:
        migrations.DRY_RUN = was


def split(db_path: Path | str, backup_dir: Path | str | None = None, progress: Callable[[str], None] = logger.info) -> dict[str, Any]:
    """The real split: backup, rehearsal, copy, check, move, check, switch. Raises SplitError with everything put back."""
    paths = Paths(db_path)
    if _state(paths).get("state") == "done":
        raise SplitError("The split is done already")
    progress("Rehearsal on a scratch copy")
    rehearsal = dry_run(paths.db, progress)
    if not rehearsal["ok"]:
        raise SplitError("The rehearsal found problems: " + "; ".join(rehearsal["problems"]))
    if backup_dir is not None:
        from ... import auto_backups

        progress("Backing up Curodav's database")
        rehearsal["backup"] = str(auto_backups.make(paths.db, Path(backup_dir), "split"))
    hub = _hub(paths.db)
    try:
        items = files_of(hub)
        progress("Copying the rows into Captures' own database")
        made = build(hub, paths.new_db)
        before = survey(paths.photos, items, progress)
    finally:
        hub.close()
    moves = plan_moves(paths)
    journal = {"started": _now(), "db": str(paths.db), "moves": [], "planned": moves}
    _write(paths.moves, journal)
    done: list[tuple[str, str]] = []
    try:
        with _held(paths.db, [paths.photos, paths.cache, paths.app]) as held:
            for source, target in moves:
                held.moved(source, target)
                journal["moves"].append([source, target])
                _write(paths.moves, journal)  # written before the rename: a crash leaves a list that names it
                _rename(Path(source), Path(target))
                done.append((source, target))
            progress("Checking every file in its new place")
            after = survey(paths.files, items, progress) if moves and moves[0][1] == str(paths.files) else {"files": {}}
            lost = [p for p, (size, digest) in before["files"].items() if after["files"].get(p) != (size, digest)]
            if lost:
                raise SplitError(f"{len(lost)} files are not the same after the move, for example {lost[0]}")
    except BaseException:
        progress("Putting everything back")
        _undo(done)
        paths.new_db.unlink(missing_ok=True)
        journal["moves"], journal["undone"] = [], _now()
        _write(paths.moves, journal)
        raise
    for suffix in ("", "-wal", "-shm"):
        old = Path(str(paths.app_db) + suffix)
        if old.exists():
            os.replace(old, paths.app / f"{NAME}.sqlite.before-split{suffix}")
    os.replace(paths.new_db, paths.app_db)
    hub = _hub(paths.db)
    try:
        lock(hub)
    finally:
        hub.close()
    report = {"state": "done", "at": _now(), "rows": made, "files": before["count"], "bytes": before["bytes"], "missing": before["missing"],
              "changed": before["changed"], "moves": done, "backup": rehearsal.get("backup", "")}
    journal["finished"] = report["at"]
    _write(paths.moves, journal)
    _write(paths.marker, report)
    progress("Done: Captures has its own folder")
    return report


def _undo(moves: list[tuple[str, str]]) -> list[str]:
    """Puts renamed folders back, the last first; returns what could not go back."""
    left = []
    for source, target in reversed(moves):
        s, t = Path(source), Path(target)
        if not t.exists():
            left.append(f"{t} is not there")
            continue
        if s.exists() and not _empty_dir(s):
            left.append(f"{s} holds files again; {t} stays")
            continue
        if _empty_dir(s):
            s.rmdir()
        s.parent.mkdir(parents=True, exist_ok=True)
        os.rename(t, s)
    return left


def revert(db_path: Path | str, move_list: Path | str | None = None, progress: Callable[[str], None] = logger.info) -> dict[str, Any]:
    """Undoes a finished split: the folders go back from the move list, the hub's tables open again, the app's database is kept aside.
    What the people added in Captures since the split stays in that kept database; the hub knows nothing of it."""
    paths = Paths(db_path)
    listed = json.loads(Path(move_list or paths.moves).read_text())
    moves = [tuple(m) for m in listed.get("moves", [])]
    with _held(paths.db, [paths.photos, paths.cache, paths.app]) as held:
        for source, target in moves:
            held.moved(target, source)
        left = _undo(moves)  # type: ignore[arg-type]
    if left:
        raise SplitError("Some folders could not go back: " + "; ".join(left))
    stamp = clock.now().strftime("%Y%m%d-%H%M%S")
    for suffix in ("", "-wal", "-shm"):
        current = Path(str(paths.app_db) + suffix)
        if current.exists():
            os.replace(current, paths.app / f"{NAME}.sqlite.reverted-{stamp}{suffix}")
    hub = _hub(paths.db)
    try:
        unlock(hub)
    finally:
        hub.close()
    report = {"state": "reverted", "at": _now(), "moves": [list(m) for m in moves], "kept": f"{NAME}.sqlite.reverted-{stamp}"}
    _write(paths.marker, report)
    progress("Reverted: the pictures are in Curodav's own folder again")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="curodav-ctl apps split captures", description="Move Captures' pictures into its own folder")
    parser.add_argument("--dry-run", action="store_true", help="check and plan, change nothing")
    parser.add_argument("--revert", nargs="?", const="", metavar="MOVELIST", help="undo the split from its move list")
    parser.add_argument("--db", help="the hub's database (default: CC_DB_PATH)")
    parser.add_argument("--report", help="also write the result as JSON here")
    args = parser.parse_args(argv)
    from ...config import load_settings

    settings = load_settings()
    db_path = Path(args.db) if args.db else Path(settings.db_path)
    def say(text: str) -> None:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()

    try:
        if args.dry_run:
            result = dry_run(db_path, say)
        elif args.revert is not None:
            result = revert(db_path, args.revert or None, say)
        else:
            result = split(db_path, settings.backup_dir, say)
    except SplitError as exc:
        sys.stderr.write(f"Stopped: {exc}\n")
        return 1
    shown = {k: v for k, v in result.items() if k != "moves"}
    say(json.dumps(shown, indent=1, ensure_ascii=False))
    for source, target in result.get("moves", []):
        say(f"  {source} -> {target}")
    if args.report:
        _write(Path(args.report), result)
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
