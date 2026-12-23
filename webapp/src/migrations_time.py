"""Time allocations: Work joins the Sleep and Leisure rules, and the old work sessions become Work allocations.

A work session was an event linked to its task. Each dated one becomes a Work allocation on its day, at its hours, carrying its
task; a title of its own becomes the allocation's aim. Its event goes (with a delete the phones learn of). A session with no
hours yet had nothing on the calendar and goes too: its task stays as it was.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone


def _time_blocks_take_work(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'time_blocks'").fetchone()
    if row is None or "'work'" in (row[0] or ""):
        return
    conn.execute("ALTER TABLE time_blocks RENAME TO time_blocks_before_work")
    conn.execute("""
        CREATE TABLE time_blocks (
            uid TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('sleep', 'leisure', 'work')),
            label TEXT NOT NULL DEFAULT '',
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            days TEXT NOT NULL DEFAULT ''
        )""")
    conn.execute("INSERT INTO time_blocks (uid, kind, label, start_time, end_time, days) "
                 "SELECT uid, kind, label, start_time, end_time, days FROM time_blocks_before_work")
    conn.execute("DROP TABLE time_blocks_before_work")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_time_blocks_kind ON time_blocks(kind)")


def _tables(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS time_allocations (
            uid TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('work', 'leisure', 'sleep', 'transport')),
            day TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            aim TEXT NOT NULL DEFAULT '',
            rule_uid TEXT,
            skipped INTEGER NOT NULL DEFAULT 0,
            created_at TEXT,
            updated_at TEXT
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_time_allocations_day ON time_allocations(day)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_time_allocations_rule_day ON time_allocations(rule_uid, day) WHERE rule_uid IS NOT NULL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS time_allocation_tasks (
            allocation_uid TEXT NOT NULL,
            task_uid TEXT NOT NULL,
            position INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (allocation_uid, task_uid)
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_time_allocation_tasks_task ON time_allocation_tasks(task_uid)")


def _pieces(start_at: str, end_at: str) -> list[tuple[str, str, str]]:
    """(day, start, end) for each day a session covers; one past midnight is cut at each day's end."""
    from datetime import timedelta
    start = datetime.fromisoformat(start_at[:19])
    end = datetime.fromisoformat(end_at[:19])
    out = []
    day = start.date()
    while day <= end.date():
        a = start.strftime("%H:%M") if day == start.date() else "00:00"
        b = end.strftime("%H:%M") if day == end.date() else "23:59"
        if b > a:
            out.append((day.isoformat(), a, b))
        day += timedelta(days=1)
    return out


def sessions_become_allocations(conn: sqlite3.Connection) -> None:
    _time_blocks_take_work(conn)
    _tables(conn)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'event_task_relations'").fetchone():
        return
    columns = {row[1] for row in conn.execute("PRAGMA table_info(event_task_relations)")}
    own_title = "r.own_title" if "own_title" in columns else "0"
    kind_test = "(r.is_work_allocation = 1 OR r.kind = 'work_session')" if "kind" in columns else "r.is_work_allocation = 1"
    rows = conn.execute(
        f"SELECT r.event_uid, r.task_uid, {own_title} AS own_title, e.title, e.start_at, e.end_at "
        f"FROM event_task_relations r LEFT JOIN events e ON e.uid = r.event_uid WHERE {kind_test}"
    ).fetchall()
    now = datetime.now(timezone.utc).isoformat()
    from .db.sync import record_server_delete
    for row in rows:
        event_uid, task_uid = row[0], row[1]
        aim = (row[3] or "") if row[2] else ""
        if row[4] and row[5]:
            for i, (day, start, end) in enumerate(_pieces(row[4], row[5])):
                uid = f"ws-{event_uid}" if i == 0 else f"ws-{event_uid}-{i}"
                conn.execute(
                    "INSERT OR IGNORE INTO time_allocations (uid, kind, day, start_time, end_time, aim, rule_uid, skipped, created_at, updated_at) "
                    "VALUES (?, 'work', ?, ?, ?, ?, NULL, 0, ?, ?)", (uid, day, start, end, aim, now, now))
                conn.execute("INSERT OR IGNORE INTO time_allocation_tasks (allocation_uid, task_uid, position) VALUES (?, ?, 0)",
                             (uid, task_uid))
        conn.execute("DELETE FROM event_task_relations WHERE event_uid = ?", (event_uid,))
        if conn.execute("SELECT 1 FROM events WHERE uid = ?", (event_uid,)).fetchone():
            conn.execute("DELETE FROM events WHERE uid = ?", (event_uid,))
            conn.execute("DELETE FROM object_labels WHERE object_type = 'event' AND object_id = ?", (event_uid,))
            record_server_delete(conn, "event", event_uid)
