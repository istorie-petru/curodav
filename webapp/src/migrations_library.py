"""Library migrations: one entry is one edition (2026-11-30, plan-next-2026-11-26/views-one-field-per-row-plan.md).

An entry that held several editions keeps its first one (the first by year, then by when it was added); every other edition
becomes an entry of its own, a copy of the work with that edition, its file, its handle and the notes that cite it.
"""

from __future__ import annotations

import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Rows that belong to the work and follow it to each new entry; reading state, annotations and progress stay with the first.
_COPIED = ("citation_ratings",)
_COPIED_BY_OBJECT = ("object_labels", "object_spaces")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info('{table}')")]


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone())


def _text_columns(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Every text column of every ordinary table, where a reference "work@edition" can sit (note bodies, versions, exports)."""
    out = []
    for (table, sql) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"):
        if "fts" in table or (sql or "").upper().startswith("CREATE VIRTUAL"):
            continue
        for r in conn.execute(f"PRAGMA table_info('{table}')"):
            if (r[2] or "").upper() in ("TEXT", ""):
                out.append((table, r[1]))
    return out


def _copy_cover(conn: sqlite3.Connection, name: str, new_uid: str) -> str:
    """A copy of the cover under a new name, so deleting one entry's cover never takes the other's."""
    if not name:
        return name
    try:
        from .db.media import covers_dir

        folder = covers_dir(conn)
    except Exception:  # noqa: BLE001 -- no cover folder: the name stays shared
        return name
    source = Path(folder) / name
    if not source.is_file():
        return name
    target = f"{new_uid}-{name}"
    shutil.copy2(source, Path(folder) / target)
    return target


def split_editions(conn: sqlite3.Connection) -> None:
    if not _has(conn, "citation_editions"):
        return
    cols = _columns(conn, "citations")
    many = conn.execute("SELECT citation_uid FROM citation_editions GROUP BY citation_uid HAVING COUNT(*) > 1").fetchall()
    text_cols = _text_columns(conn) if many else []
    for (work,) in many:
        row = conn.execute("SELECT * FROM citations WHERE uid = ?", (work,)).fetchone()
        if row is None:
            continue
        editions = conn.execute("SELECT uid FROM citation_editions WHERE citation_uid = ? ORDER BY year, created_at", (work,)).fetchall()
        for (edition,) in editions[1:]:
            new = str(uuid.uuid4())
            values = dict(zip(cols, row))
            values["uid"] = new
            for cover in ("cover_custom", "cover_fetched"):
                if cover in values:
                    values[cover] = _copy_cover(conn, values[cover] or "", new)
            if "created_at" in values:
                values["created_at"] = values["created_at"] or _now()
            if "updated_at" in values:
                values["updated_at"] = _now()
            conn.execute(f"INSERT INTO citations ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", [values[c] for c in cols])
            for table in _COPIED:
                if _has(conn, table):
                    tcols = _columns(conn, table)
                    rest = [c for c in tcols if c != "citation_uid"]
                    conn.execute(f"INSERT OR IGNORE INTO {table} (citation_uid, {', '.join(rest)}) SELECT ?, {', '.join(rest)} FROM {table} WHERE citation_uid = ?",
                                 (new, work))
            for table in _COPIED_BY_OBJECT:
                if _has(conn, table):
                    tcols = _columns(conn, table)
                    rest = [c for c in tcols if c != "object_id"]
                    conn.execute(f"INSERT OR IGNORE INTO {table} (object_id, {', '.join(rest)}) SELECT ?, {', '.join(rest)} FROM {table} WHERE object_id = ?",
                                 (new, work))
            conn.execute("UPDATE citation_editions SET citation_uid = ? WHERE uid = ?", (new, edition))
            if _has(conn, "citation_handles"):
                conn.execute("UPDATE citation_handles SET citation_uid = ? WHERE citation_uid = ? AND edition_uid = ?", (new, work, edition))
            if _has(conn, "notebook_citations"):
                conn.execute("UPDATE notebook_citations SET citation_uid = ? WHERE citation_uid = ? AND edition_uid = ?", (new, work, edition))
            old_ref, new_ref = f"{work}@{edition}", f"{new}@{edition}"
            for table, column in text_cols:
                conn.execute(f'UPDATE "{table}" SET "{column}" = replace("{column}", ?, ?) WHERE instr("{column}", ?) > 0',
                             (old_ref, new_ref, old_ref))
