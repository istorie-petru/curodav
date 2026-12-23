"""Captures folders: the real folders of an account's files folder as they are on disk (YYYY/MM from uploads, and whatever Syncthing or the
user put there), each with how many pictures and videos it holds and a cover. Nothing is generated or copied: the disk is the truth,
and the index only says which files are pictures.
canon: 10. Captures (photos)
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import search as captures_search, timeline
from .store import Owner

KEPT = timeline.SHOWN  # archived items stay in the Archive, as on the timeline


def _order(name: str) -> tuple[int, str]:
    """Year and month folders newest first, then every other folder by name."""
    return (0, f"{9999 - int(name):04d}") if name.isdigit() and len(name) <= 4 else (1, name.lower())


def scope(path: str) -> tuple[str, list[Any]]:
    """The items directly in a folder (not in its subfolders), as a condition on captures_items."""
    if not path:
        return "instr(path, '/') = 0", []
    prefix = captures_search.escape(path) + "/"
    return "(path LIKE ? ESCAPE '\\' AND instr(substr(path, ?), '/') = 0)", [prefix + "%", len(path) + 2]


def listing(conn: sqlite3.Connection, who: Owner, path: str = "") -> dict[str, Any]:
    """A folder: its breadcrumb, its subfolders with counts and covers, and how many items sit directly in it."""
    path = captures_search.folder_path(path)
    root = who.root.resolve()
    here = (root / path).resolve() if path else root
    if root not in (here, *here.parents) or not here.is_dir():
        raise KeyError(path)
    folders = []
    for child in sorted((c for c in here.iterdir() if c.is_dir() and not c.name.startswith(".")), key=lambda c: _order(c.name)):  # .edits, .stfolder
        rel = f"{path}/{child.name}" if path else child.name
        prefix = captures_search.escape(rel) + "/%"
        stats = conn.execute(f"SELECT COUNT(*) AS n, MIN(taken_day) AS first, MAX(taken_day) AS last FROM captures_items WHERE owner = ? AND {KEPT} AND path LIKE ? ESCAPE '\\'",  # noqa: S608
                             (who.id, prefix)).fetchone()
        cover = conn.execute(f"SELECT uid FROM captures_items WHERE owner = ? AND {KEPT} AND path LIKE ? ESCAPE '\\' ORDER BY kind = 'video', taken_at DESC, uid DESC LIMIT 1", (who.id, prefix)).fetchone()  # noqa: S608
        folders.append({"name": child.name, "path": rel, "count": stats["n"], "first": stats["first"] or "", "last": stats["last"] or "",
                        "cover": cover["uid"] if cover else ""})
    where, args = scope(path)
    direct = conn.execute(f"SELECT COUNT(*) FROM captures_items WHERE owner = ? AND {KEPT} AND {where}", [who.id, *args]).fetchone()[0]  # noqa: S608
    parts = path.split("/") if path else []
    crumbs = [{"name": "Photos", "path": ""}] + [{"name": p, "path": "/".join(parts[: i + 1])} for i, p in enumerate(parts)]
    return {"path": path, "name": parts[-1] if parts else "Photos", "crumbs": crumbs, "folders": folders, "count": direct}
