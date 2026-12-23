"""Only what changed in a long list, for a phone or a page that keeps the list (since= on /api/v1, feature "changes.since").

A list answer carries a `cursor`. Asked again with `since=<cursor>`, the answer's `items` hold only the entries that are new or
different since then, `removed` the keys of those gone, and `partial` is true. A cursor this server cannot serve (too old,
unknown, from another server) gets the whole list with `partial` false, so the caller simply replaces what it keeps.

Each entry is compared by a hash of exactly what the answer sends, so any change counts, whatever caused it (a scan, an edit on
the web, a tag renamed, Latin letters switched on), and nothing has to log changes as they happen. The cursor is the hash of the
whole list: the same list always gives the same cursor, and asking again with nothing changed writes nothing. The entries'
hashes of the last few lists are kept in list_snapshots (a few hundred KB for thousands of songs).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zlib
from datetime import datetime, timezone
from typing import Any

KEEP = 12  # lists kept per kind: a phone that last asked a dozen changes ago gets the whole list again
FORMAT = "1"  # the cursor's own version: a later change of how entries are hashed starts every phone over, once

TABLE = ("CREATE TABLE IF NOT EXISTS list_snapshots (list TEXT NOT NULL, cursor TEXT NOT NULL, made_at TEXT NOT NULL, "
         "hashes BLOB NOT NULL, PRIMARY KEY (list, cursor))")


def _hash(entry: dict[str, Any]) -> str:
    text = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def _kept(conn: sqlite3.Connection, name: str, cursor: str) -> dict[str, str] | None:
    if not cursor.startswith(FORMAT + "."):
        return None
    try:
        row = conn.execute("SELECT hashes FROM list_snapshots WHERE list = ? AND cursor = ?", (name, cursor)).fetchone()
    except sqlite3.OperationalError:  # a database the migration has not reached
        return None
    if row is None:
        return None
    try:
        hashes = json.loads(zlib.decompress(row[0]))
    except (zlib.error, ValueError):
        return None
    return hashes if isinstance(hashes, dict) else None


def _keep(conn: sqlite3.Connection, name: str, cursor: str, hashes: dict[str, str]) -> None:
    try:
        if conn.execute("SELECT 1 FROM list_snapshots WHERE list = ? AND cursor = ?", (name, cursor)).fetchone():
            return
        blob = zlib.compress(json.dumps(hashes, separators=(",", ":")).encode(), 6)
        conn.execute("INSERT INTO list_snapshots (list, cursor, made_at, hashes) VALUES (?, ?, ?, ?)",
                     (name, cursor, datetime.now(timezone.utc).isoformat(), blob))
        conn.execute("DELETE FROM list_snapshots WHERE list = ? AND cursor NOT IN "
                     "(SELECT cursor FROM list_snapshots WHERE list = ? ORDER BY made_at DESC LIMIT ?)", (name, name, KEEP))
        conn.commit()
    except sqlite3.OperationalError:
        conn.rollback()  # no table yet, or the database is busy: this answer's cursor is simply not served later


def answer(conn: sqlite3.Connection, name: str, items: list[dict[str, Any]], key: str, since: str = "") -> dict[str, Any]:
    """`items`, `cursor`, `partial` and `removed` for a list of entries told apart by `key`: every entry when `since` is empty or
    cannot be served, else only those new or changed since it."""
    since = since if isinstance(since, str) else ""  # a route called as a function, its Query default unfilled
    hashes = {str(item[key]): _hash(item) for item in items}
    cursor = FORMAT + "." + hashlib.blake2b("\n".join(f"{k}\t{v}" for k, v in sorted(hashes.items())).encode(), digest_size=12).hexdigest()
    old = _kept(conn, name, since) if since else None
    _keep(conn, name, cursor, hashes)
    if old is None:
        return {"items": items, "cursor": cursor, "partial": False, "removed": []}
    return {"items": [item for item in items if old.get(str(item[key])) != hashes[str(item[key])]], "cursor": cursor, "partial": True,
            "removed": sorted(k for k in old if k not in hashes)}
