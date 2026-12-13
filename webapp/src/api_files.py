"""File tree reads and writes for the REST API (the phone Files app): list a folder, read a file, save a text file.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Built on explorer_files, so the same path rules apply (nothing outside the tree, Home is the only writable area, copies
that sync keeps are read-only). Protected areas (Finance, Accounts, System) are neither listed nor readable here.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import drops, explorer_files, files_tree, images
from .api_write import EditError


def _clean(rel: str) -> str:
    rel = (rel or "").strip("/")
    if rel and files_tree.kind_of(rel) == files_tree.PROTECTED:
        raise EditError("not_found", "No such path")
    return rel


def _here(conn, rel: str) -> str:
    """The path as asked, or, when nothing is there and Curodav renamed or moved it (or a folder above it), where it is now:
    a phone that kept an old path keeps working, and every answer names the present path."""
    rel = _clean(rel)
    path = explorer_files.resolve(conn, rel)
    if path is not None and (path.exists() or path.is_symlink()):
        return rel
    moved = files_tree.moved_to(conn, rel)
    found = explorer_files.resolve(conn, moved) if moved else None
    if found is not None and found.exists():
        return _clean(moved)
    return _renamed_outside(conn, rel) or rel


# A phone keeps the paths it listed. A file renamed or moved by another program (Syncthing carrying a rename from the PC) leaves no
# record in Curodav, so each listing remembers what it showed: the same file is found again by its inode, or else by its size and
# time together, first in its old folder, then anywhere in its top folder.
_SEEN_SQL = "CREATE TABLE IF NOT EXISTS api_files_seen (path TEXT PRIMARY KEY, inode INTEGER NOT NULL, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL)"
_WALK_LIMIT = 20000


def _remember(conn, rows: list[tuple[str, os.stat_result]]) -> None:
    if not rows:
        return
    conn.execute(_SEEN_SQL)
    conn.executemany("INSERT INTO api_files_seen (path, inode, size, mtime_ns) VALUES (?, ?, ?, ?) ON CONFLICT(path) DO UPDATE SET "
                     "inode = excluded.inode, size = excluded.size, mtime_ns = excluded.mtime_ns",
                     [(rel, st.st_ino, st.st_size, st.st_mtime_ns) for rel, st in rows])
    conn.commit()


def _renamed_outside(conn, rel: str) -> str:
    """Where a file the phone last saw at `rel` is now, when another program renamed or moved it; "" when it can't be told."""
    conn.execute(_SEEN_SQL)
    seen = conn.execute("SELECT inode, size, mtime_ns FROM api_files_seen WHERE path = ?", (rel,)).fetchone()
    if seen is None or "/" not in rel:
        return ""
    parent, top = rel.rsplit("/", 1)[0], rel.split("/", 1)[0]
    for area in dict.fromkeys((parent, top)):
        base = explorer_files.resolve(conn, area)
        if base is None or not base.is_dir():
            continue
        by_time, count = [], 0
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")] if area != parent else []
            for name in filenames:
                count += 1
                if name.startswith(".") or count > _WALK_LIMIT:
                    continue
                path = Path(dirpath) / name
                try:
                    st = path.stat()
                except OSError:
                    continue
                child = area + "/" + path.relative_to(base).as_posix()
                if st.st_ino == seen[0] and st.st_size == seen[1]:
                    return child
                if st.st_size == seen[1] and st.st_mtime_ns == seen[2]:
                    by_time.append(child)
        if len(by_time) == 1:
            return by_time[0]
    return ""


def _row(conn, rel: str, p: Path) -> dict[str, Any]:
    st = p.stat()
    return {"name": p.name, "path": rel, "type": "folder" if p.is_dir() else "file", "size": 0 if p.is_dir() else st.st_size,
            "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(), "kind": files_tree.kind_of(rel),
            "can_change": explorer_files.changeable(conn, rel) and not p.is_symlink()}


def list_folder(conn: sqlite3.Connection, rel: str = "") -> dict[str, Any]:
    rel = _here(conn, rel)
    path = explorer_files.resolve(conn, rel)
    if path is None or not path.is_dir():
        raise EditError("not_found", "No such folder")
    items, seen = [], []
    for p in explorer_files._entries(path):
        child = (rel + "/" if rel else "") + p.name
        if files_tree.kind_of(child) == files_tree.PROTECTED:
            continue
        try:
            items.append(_row(conn, child, p))
            if items[-1]["type"] == "file":
                seen.append((child, p.stat()))
        except OSError:
            continue
    _remember(conn, seen)
    return {"path": rel, "can_add": explorer_files.accepts(rel), "can_add_folder": explorer_files.custom_area(rel), "items": items}


def file_path(conn: sqlite3.Connection, rel: str) -> Path:
    rel = _here(conn, rel)
    path = explorer_files.resolve(conn, rel)
    if path is None or not path.is_file():
        raise EditError("not_found", "No such file")
    return path


def save_text(conn: sqlite3.Connection, rel: str, text: str) -> dict[str, Any]:
    rel = _here(conn, rel)
    try:
        explorer_files.write_text(conn, rel, text)
    except PermissionError as exc:
        raise EditError("forbidden", str(exc)) from None
    except ValueError as exc:
        raise EditError("invalid", str(exc)) from None
    except (KeyError, FileNotFoundError):
        raise EditError("not_found", "No such file") from None
    return _row(conn, rel, file_path(conn, rel))


def _guard(run, *args) -> Any:
    try:
        return run(*args)
    except PermissionError as exc:
        raise EditError("forbidden", str(exc)) from None
    except ValueError as exc:
        raise EditError("invalid", str(exc)) from None


def _item(conn, rel: str) -> dict[str, Any]:
    return _row(conn, rel, explorer_files.resolve(conn, rel))


def make_folder(conn: sqlite3.Connection, rel: str, name: str) -> dict[str, Any]:
    return _item(conn, _guard(explorer_files.make_folder, conn, _here(conn, rel), name))


def upload(conn: sqlite3.Connection, rel: str, name: str, stream, conflict: str = "keep_both") -> dict[str, Any]:
    if conflict not in ("keep_both", "replace", "skip"):
        raise EditError("invalid", "conflict must be keep_both, replace or skip")
    saved = _guard(explorer_files.save_upload, conn, _here(conn, rel), name, stream, conflict)
    if saved is None:
        return {"skipped": True, "name": name}
    if isinstance(saved, drops.Imported):
        return {"imported": str(saved), "name": name}  # taken in by the app that owns the folder
    return _item(conn, saved)


def rename(conn: sqlite3.Connection, rel: str, name: str) -> dict[str, Any]:
    return _item(conn, _guard(explorer_files.rename, conn, _here(conn, rel), name))


def move(conn: sqlite3.Connection, rel: str, dest: str) -> dict[str, Any]:
    return _item(conn, _guard(explorer_files.move, conn, _here(conn, rel), _here(conn, dest)))


def delete(conn: sqlite3.Connection, rel: str) -> dict[str, str]:
    """Moves the file or folder into the trash (never removes it for good) and returns its trash id, for Undo."""
    rel = _here(conn, rel)
    base = _trash_root(conn)
    before = set(p.name for p in base.iterdir()) if base.is_dir() else set()
    if not explorer_files.to_bin(conn, rel):
        raise EditError("forbidden", explorer_files.why_not(conn, rel))
    new = [p.name for p in base.iterdir() if p.name not in before]
    return {"trash_id": new[0] if new else ""}


def _trash_root(conn: sqlite3.Connection) -> Path:
    return explorer_files.bin_dir(conn) or Path("/nonexistent")


def _trash_entry(base: Path, d: Path) -> dict[str, Any] | None:
    items = [p for p in d.iterdir() if p.name != explorer_files.ORIGIN]
    if not items:
        return None
    p = items[0]
    origin = (d / explorer_files.ORIGIN).read_text(encoding="utf-8") if (d / explorer_files.ORIGIN).exists() else ""
    size = p.stat().st_size if p.is_file() else sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    stamp = d.name[:15]
    try:
        deleted = datetime.strptime(stamp, "%Y%m%d-%H%M%S").replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        deleted = ""
    return {"id": d.name, "name": p.name, "type": "folder" if p.is_dir() else "file", "size": size, "deleted": deleted, "origin": origin}


def trash_count(conn: sqlite3.Connection) -> int:
    """How many items the Bin holds, as trash_list counts them, without reading their sizes (a binned folder can hold thousands of
    files): the count beside the Bin in the explorer's root and tree."""
    base = _trash_root(conn)
    if not base.is_dir():
        return 0
    n = 0
    with os.scandir(base) as listing:
        for d in listing:
            try:
                if d.is_dir():
                    with os.scandir(d.path) as inside:
                        n += any(e.name != explorer_files.ORIGIN for e in inside)
            except OSError:
                continue
    return n


def trash_list(conn: sqlite3.Connection) -> dict[str, Any]:
    base = _trash_root(conn)
    rows = []
    for d in sorted(base.iterdir(), reverse=True) if base.is_dir() else []:
        if d.is_dir() and (row := _trash_entry(base, d)):
            rows.append(row)
    return {"items": rows}


def _trash_dir(conn: sqlite3.Connection, trash_id: str) -> Path:
    d = _trash_root(conn) / trash_id
    if not trash_id or "/" in trash_id or trash_id.startswith(".") or not d.is_dir():
        raise EditError("not_found", "Not in the trash")
    return d


def trash_restore(conn: sqlite3.Connection, trash_id: str) -> dict[str, Any]:
    """Puts the item back where it was (or into Home when that folder is gone); a taken name gets " (restored)"."""
    d = _trash_dir(conn, trash_id)
    entry = _trash_entry(d.parent, d)
    if entry is None:
        raise EditError("not_found", "Not in the trash")
    origin = entry["origin"]
    parent = origin.rsplit("/", 1)[0] if "/" in origin else "Home"
    target = explorer_files.resolve(conn, parent)
    if target is None or not target.is_dir() or not explorer_files.writable(parent):
        parent, target = "Home", explorer_files.resolve(conn, "Home")
    src = d / entry["name"]
    dest, n = target / entry["name"], 1
    stem, ext = Path(entry["name"]).stem, Path(entry["name"]).suffix
    while dest.exists():
        dest = target / f"{stem} (restored{'' if n == 1 else ' ' + str(n)}){ext}"
        n += 1
    shutil.move(str(src), str(dest))
    shutil.rmtree(d, ignore_errors=True)
    return _item(conn, f"{parent}/{dest.name}")


def trash_purge(conn: sqlite3.Connection, trash_id: str) -> None:
    """Removes one item from the trash for good."""
    shutil.rmtree(_trash_dir(conn, trash_id))


SEARCH_LIMIT = 100


def search(conn: sqlite3.Connection, query: str) -> dict[str, Any]:
    """Files and folders whose name contains `query`, anywhere in the readable tree (at most 100, folders first)."""
    needle = (query or "").strip().lower()
    if len(needle) < 2:
        raise EditError("invalid", "Type at least two letters")
    base = explorer_files.resolve(conn, "")
    if base is None or not base.is_dir():
        raise EditError("not_found", "No file tree")
    found: list[dict[str, Any]] = []
    stack = [""]
    while stack and len(found) < SEARCH_LIMIT:
        rel = stack.pop()
        path = explorer_files.resolve(conn, rel)
        if path is None or not path.is_dir():
            continue
        for p in explorer_files._entries(path):
            child = (rel + "/" if rel else "") + p.name
            if files_tree.kind_of(child) == files_tree.PROTECTED or p.is_symlink() and not p.exists():
                continue
            if needle in p.name.lower():
                try:
                    found.append(_row(conn, child, p))
                except OSError:
                    continue
            if p.is_dir() and not p.is_symlink():
                stack.append(child)
    found.sort(key=lambda r: (r["type"] != "folder", r["path"].lower()))
    return {"query": query, "items": found[:SEARCH_LIMIT]}


WALK_LIMIT = 20000
IMAGE_EXTS = {"jpg", "jpeg", "png", "webp", "gif", "bmp"}


def recent(conn: sqlite3.Connection, limit: int = 50) -> dict[str, Any]:
    """The most recently changed files in the readable tree, newest first (looks at up to 20 000 entries)."""
    stack, seen, files = [""], 0, []
    while stack and seen < WALK_LIMIT:
        rel = stack.pop()
        path = explorer_files.resolve(conn, rel)
        if path is None or not path.is_dir():
            continue
        for p in explorer_files._entries(path):
            child = (rel + "/" if rel else "") + p.name
            seen += 1
            if files_tree.kind_of(child) == files_tree.PROTECTED:
                continue
            if p.is_dir() and not p.is_symlink():
                stack.append(child)
            elif p.is_file():
                try:
                    files.append((p.stat().st_mtime, child, p))
                except OSError:
                    continue
    files.sort(key=lambda f: f[0], reverse=True)
    return {"items": [_row(conn, rel, p) for _, rel, p in files[: max(1, min(limit, 200))]]}


def thumbnail(conn: sqlite3.Connection, rel: str, size: int = 256) -> bytes:
    """A JPEG (or PNG, when the picture has transparency) no larger than `size` on its longer side."""
    path = file_path(conn, rel)
    if path.suffix.lower().lstrip(".") not in IMAGE_EXTS or path.stat().st_size > 40 * 1024 * 1024:
        raise EditError("invalid", "No thumbnail for this file")
    size = max(64, min(size, 1024))
    try:
        with images.open_oriented(path, size * 2) as img:
            images.fit(img, size)
            return images.encode(img, "png" if images._has_alpha(img) else "jpeg", 80)
    except Exception:
        raise EditError("invalid", "This picture cannot be read") from None
