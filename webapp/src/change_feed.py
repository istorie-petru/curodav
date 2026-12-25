"""The changes feed (SP-6): what an app worker follows to stay in step with the hub, whoever made the change.

Every change to a space, a tag, a link, a task or an event, and to the tags or space of a link, a task or an event, adds one row:
its number, the area, the key (a space's or tag's name, "<app>/<kind>/<item>" of a link, the uid of a task or event) and "set" or
"gone". The database writes the rows
itself (triggers), so the web pages, the phones, the API, MCP and imports are all in it without each remembering to. A worker keeps
the number of the last row it read and asks for what came after; it reads the items themselves through the API.

Rows are kept KEEP_DAYS days. A worker whose number is older than the oldest row kept, or who has none, gets `reset`: it reads
everything once and goes on from the cursor it was given. That is the same promise as the lists' `since=` (list_changes.py).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta
from typing import Any

from . import clock

TABLE = """
CREATE TABLE IF NOT EXISTS change_feed (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    area TEXT NOT NULL,
    key TEXT NOT NULL,
    action TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_change_feed_at ON change_feed(at);
"""
AREAS = ("space", "tag", "link", "task", "event")
KEEP_DAYS = 30
MAX_PAGE = 1000
_AT = "strftime('%Y-%m-%dT%H:%M:%S+00:00', 'now')"


def _watch(table: str, area: str, key: str, gone_when: str = "0") -> list[str]:
    """Triggers on a table whose rows are items of `area`. `key` is the SQL of an item's key over the row `R`. A row is "gone" when
    it is deleted, or when `gone_when` (written over NEW) holds after a change, such as a task moved to the bin."""
    new, old = key.replace("R.", "NEW."), key.replace("R.", "OLD.")
    put = "INSERT INTO change_feed (at, area, key, action)"
    return [
        f"CREATE TRIGGER IF NOT EXISTS feed_{table}_insert AFTER INSERT ON {table} BEGIN {put} VALUES ({_AT}, '{area}', {new}, 'set'); END",
        f"CREATE TRIGGER IF NOT EXISTS feed_{table}_update AFTER UPDATE ON {table} BEGIN "
        f"{put} SELECT {_AT}, '{area}', {old}, 'gone' WHERE {old} IS NOT {new}; "
        f"{put} VALUES ({_AT}, '{area}', {new}, CASE WHEN {gone_when} THEN 'gone' ELSE 'set' END); END",
        f"CREATE TRIGGER IF NOT EXISTS feed_{table}_delete AFTER DELETE ON {table} BEGIN {put} VALUES ({_AT}, '{area}', {old}, 'gone'); END",
    ]


# A link's key says whose item it is, so a worker knows its own at once: "<app>/<kind>/<item>".
LINK_KEY = "R.app || '/' || R.kind || '/' || R.item"
_LINK_OF = "COALESCE((SELECT app || '/' || kind || '/' || item FROM app_links WHERE uid = R.object_id), R.object_id)"


def _watch_tags(table: str) -> list[str]:
    """An item's tags (object_labels) or space (object_spaces) changed: the item itself is "set", for the areas the feed has."""
    out = []
    for event, row in (("insert", "NEW"), ("update", "NEW"), ("delete", "OLD")):
        key = f"CASE WHEN {row}.object_type = 'link' THEN {_LINK_OF.replace('R.', row + '.')} ELSE {row}.object_id END"
        out.append(f"CREATE TRIGGER IF NOT EXISTS feed_{table}_{event} AFTER {event.upper()} ON {table} "
                   f"WHEN {row}.object_type IN ('link', 'task', 'event') "
                   f"BEGIN INSERT INTO change_feed (at, area, key, action) VALUES ({_AT}, {row}.object_type, {key}, 'set'); END")
    return out


TRIGGERS = [
    *_watch("label_groups", "space", "R.name"),
    *_watch("label_config", "tag", "R.name"),
    *_watch("app_links", "link", LINK_KEY),
    *_watch("tasks", "task", "R.uid", "NEW.deleted_at IS NOT NULL"),
    *_watch("events", "event", "R.uid", "NEW.deleted_at IS NOT NULL"),
    *_watch_tags("object_labels"),
    *_watch_tags("object_spaces"),
]


def install(conn: sqlite3.Connection) -> None:
    """The table and its triggers; running it again changes nothing."""
    conn.executescript(TABLE)
    for trigger in TRIGGERS:
        conn.execute(trigger)


def _newest(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'change_feed'").fetchone()
    return int(row[0]) if row else 0


def _oldest(conn: sqlite3.Connection) -> int:
    """The number of the oldest row still kept; the next number to come when none is."""
    row = conn.execute("SELECT MIN(seq) FROM change_feed").fetchone()
    return int(row[0]) if row and row[0] is not None else _newest(conn) + 1


def prune(conn: sqlite3.Connection) -> int:
    """Lets rows older than KEEP_DAYS go. The caller commits."""
    return conn.execute("DELETE FROM change_feed WHERE at < ?", ((clock.now() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds"),)).rowcount


def read(conn: sqlite3.Connection, since: str = "", areas: list[str] | None = None, limit: int = 500,
         link_apps: list[str] | None = None) -> dict[str, Any]:
    """What changed after the cursor `since`: {cursor, reset, more, items}.

    `items` holds each changed item once, at its last change in this page, oldest first. `more` says another page waits; ask again
    with `cursor`. `reset` says the cursor was missing or too old: read everything, then go on from `cursor`. Only the `areas`
    asked for are answered (all of them when None), and of the links only those of `link_apps` (all when None); the cursor still
    moves past the rest."""
    wanted = [a for a in (areas or AREAS) if a in AREAS]
    limit = max(1, min(int(limit), MAX_PAGE))
    start = int(since) if since.isdigit() else -1
    if start < 0 or start + 1 < _oldest(conn) or start > _newest(conn):
        return {"cursor": str(_newest(conn)), "reset": True, "more": False, "items": []}
    rows = conn.execute("SELECT seq, at, area, key, action FROM change_feed WHERE seq > ? ORDER BY seq LIMIT ?", (start, limit + 1)).fetchall()
    page = rows[:limit]
    last: dict[tuple[str, str], dict[str, Any]] = {}
    for r in page:
        if r["area"] in wanted and (r["area"] != "link" or link_apps is None or r["key"].split("/", 1)[0] in link_apps):
            last.pop((r["area"], r["key"]), None)
            last[(r["area"], r["key"])] = {"seq": r["seq"], "at": r["at"], "area": r["area"], "key": r["key"], "action": r["action"]}
    return {"cursor": str(page[-1]["seq"] if page else start), "reset": False, "more": len(rows) > limit, "items": list(last.values())}
