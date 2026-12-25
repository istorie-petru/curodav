"""The dry run of a split for every app beside the hub: `sudo curodav-ctl apps split <name> --dry-run`, which runs
`python -m src.apps.split_plan <name>` as the app user while Curodav keeps running. canon: 23. Spheres and the ecosystem

Captures has its own, finished split (src/apps/captures/split.py). For Sound, Plack and Pineart the real split comes one app at a
time (SP-10); until then this tells what it would do, so each can be rehearsed on a copy of the server:

1. rows: every table the app owns (table_owners.py) is copied into a scratch database with its indexes, and each table's row count
   and checksum (SHA-256 over every row in a fixed order) are compared between the hub and the copy. Full-text tables are made
   empty, as the app builds them again. A column that points at a hub table is listed, since the app will reach it by API instead;
2. files: each folder that would move into apps/<name>/ is counted (files and bytes), and with --checksums every file's SHA-256 is
   read too; a move is planned only when it is a rename on the same disk into a place that is empty;
3. joints: the hub's source files that still read the app's tables by SQL (table_owners.reach), which become API calls first.

Nothing is changed: the hub's database is opened read-only, the copy lives in a temporary folder that goes at the end, and neither
Syncthing nor any file is touched.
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
from pathlib import Path
from typing import Any

from .. import table_owners
from ..log import get_logger

logger = get_logger(__name__)
APPS = ("sound", "plack", "pineart")  # Captures: src/apps/captures/split.py


def folders(db_path: Path, name: str) -> list[tuple[Path, Path]]:
    """(where it is now, where it would go) for each folder of the app's files, for the hub database at `db_path`."""
    base = db_path.parent
    files = Path(os.environ.get("CC_FILES_DIR", "").strip() or base / "files").expanduser()
    app = base / "apps" / name
    return {
        "sound": [(base / "libraries" / "Music", app / "files" / "admin"), (base / "libraries" / "MusicCache", app / "thumbs")],
        "pineart": [(base / "libraries" / "Art", app / "files" / "admin")],
        "plack": [(files / "Collections" / "Books", app / "files" / "admin" / "Books"), (files / "Collections" / "Videos", app / "files" / "admin" / "Videos"),
                  (base / "library_files", app / "library_files")],
    }[name]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def table_checksum(conn: sqlite3.Connection, table: str, schema: str = "main") -> tuple[int, str]:
    """(rows, SHA-256 over every row in the order of all its columns): the same rows give the same answer in any database."""
    width = len(conn.execute(f'PRAGMA {schema}.table_info("{table}")').fetchall())
    digest, rows = hashlib.sha256(), 0
    order = ", ".join(str(n) for n in range(1, width + 1))
    for row in conn.execute(f'SELECT * FROM {schema}."{table}" ORDER BY {order}'):
        digest.update(repr(tuple(row)).encode())
        rows += 1
    return rows, digest.hexdigest()


def copy_rows(hub_path: Path, target: Path, name: str) -> dict[str, Any]:
    """Copies the app's tables from the hub (opened read-only) into a new database at `target` and compares them."""
    conn = sqlite3.connect(f"file:{target}", uri=True)
    try:
        conn.execute("ATTACH DATABASE ? AS hub", (f"file:{hub_path}?mode=ro",))
        made = {r[0]: r[1] for r in conn.execute("SELECT name, sql FROM hub.sqlite_master WHERE type = 'table' AND sql IS NOT NULL")}
        owned = [t for t in table_owners.tables_of(name) if t in made]
        tables, rebuilt, points_out = {}, [], []
        for table in owned:
            conn.execute(made[table])
            if made[table].upper().startswith("CREATE VIRTUAL TABLE"):
                rebuilt.append(table)
                continue
            for (sql,) in conn.execute("SELECT sql FROM hub.sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL", (table,)).fetchall():
                conn.execute(sql)
            conn.execute(f'INSERT INTO main."{table}" SELECT * FROM hub."{table}"')
            before, after = table_checksum(conn, table, "hub"), table_checksum(conn, table, "main")
            tables[table] = {"rows": before[0], "copied": after[0], "checksum": before[1], "same": before == after}
            for ref in conn.execute(f'PRAGMA hub.foreign_key_list("{table}")').fetchall():
                if table_owners.owner_of(ref[2]) != name:
                    points_out.append(f"{table}.{ref[3]} -> {ref[2]}")
        conn.commit()
        missing = [t for t in table_owners.tables_of(name) if t not in made]
        return {"tables": tables, "rebuilt": rebuilt, "points_out": sorted(set(points_out)), "not_in_this_database": missing}
    finally:
        conn.close()


def survey(folder: Path, checksums: bool, progress: Callable[[str], None]) -> dict[str, Any]:
    """Files and bytes under `folder`; with `checksums`, one SHA-256 over every file's path and SHA-256, in path order."""
    count, size, digest = 0, 0, hashlib.sha256()
    if folder.is_dir():
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
            count += 1
            size += path.stat().st_size
            if checksums:
                digest.update(f"{path.relative_to(folder).as_posix()}\0{_sha256(path)}\n".encode())
                if count % 1000 == 0:
                    progress(f"{folder.name}: {count} files read")
    return {"files": count, "bytes": size, **({"checksum": digest.hexdigest()} if checksums else {})}


def _device(path: Path) -> int | None:
    """The disk a path is on, or would be on: that of its nearest folder that exists."""
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate.stat().st_dev
    return None


def plan_moves(pairs: list[tuple[Path, Path]]) -> tuple[list[tuple[str, str]], list[str]]:
    """The renames a split would make, and why any of them could not be made as a rename."""
    moves, problems = [], []
    for source, target in pairs:
        if not source.exists():
            continue
        if target.exists() and any(target.iterdir()):
            problems.append(f"{target} is not empty")
        elif _device(source) != _device(target.parent):
            problems.append(f"{source} and {target.parent} are on different disks, so the move would be a copy")
        else:
            moves.append((str(source), str(target)))
    return moves, problems


def dry_run(db_path: Path | str, name: str, checksums: bool = False, progress: Callable[[str], None] = logger.info) -> dict[str, Any]:
    """What splitting `name` out of the hub at `db_path` would do. Changes nothing."""
    if name not in APPS:
        raise ValueError(f"No split is planned for {name}")
    db_path = Path(db_path)
    if not db_path.is_file():
        raise ValueError(f"There is no database at {db_path}")
    progress(f"Copying {name}'s tables into a scratch database")
    with tempfile.TemporaryDirectory(prefix=f"curodav-split-{name}-") as scratch:
        rows = copy_rows(db_path, Path(scratch) / f"{name}.sqlite", name)
    pairs = folders(db_path, name)
    files = {}
    for source, _ in pairs:
        progress(f"Counting {source}")
        files[str(source)] = survey(source, checksums, progress)
    moves, problems = plan_moves(pairs)
    problems += [f"{t}: the hub has {v['rows']} rows, the copy {v['copied']}" for t, v in rows["tables"].items() if not v["same"]]
    if (db_path.parent / "apps" / name / "split.json").exists():
        problems.append(f"{name} was split already")
    return {"ok": not problems, "app": name, "problems": problems, **rows, "files": files, "moves": moves,
            "joints": table_owners.joints_of(name)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="curodav-ctl apps split", description="Plan moving an app's rows and files out of the hub, changing nothing")
    parser.add_argument("name", choices=APPS)
    parser.add_argument("--dry-run", action="store_true", help="the only way it runs for now: check and plan, change nothing")
    parser.add_argument("--checksums", action="store_true", help="also read every file's SHA-256 (slow on a large library)")
    parser.add_argument("--db", help="the hub's database (default: CC_DB_PATH)")
    parser.add_argument("--report", help="also write the result as JSON here")
    args = parser.parse_args(argv)
    if not args.dry_run:
        sys.stderr.write(f"Only the dry run exists for {args.name} until its split is built: add --dry-run\n")
        return 2
    from ..config import load_settings

    db_path = Path(args.db) if args.db else Path(load_settings().db_path)

    def say(text: str) -> None:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()

    try:
        result = dry_run(db_path, args.name, args.checksums, say)
    except (ValueError, sqlite3.Error) as exc:
        sys.stderr.write(f"Stopped: {exc}\n")
        return 1
    say(json.dumps({k: v for k, v in result.items() if k != "moves"}, indent=1, ensure_ascii=False))
    for source, target in result["moves"]:
        say(f"  {source} -> {target}")
    if args.report:
        Path(args.report).write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
