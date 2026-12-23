"""Time allocations: time set aside for Work, Leisure, Sleep or Transport (canon: Calendar).

The weekly rules are the `time_blocks` rows (Settings > Calendar > Time allocations). A `time_allocations` row is one day:
made by hand, or, with `rule_uid` set, one day of a rule changed by hand. `day_allocations` puts both together for one day.

Part of the db package; src/db/__init__.py re-exports every name.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import date, datetime, timezone
from typing import Any

from .pages import list_time_blocks, time_block_days

ALLOCATION_KINDS = ("work", "leisure", "sleep", "transport")
ALLOCATION_KIND_NAMES = {"work": "Work", "leisure": "Leisure", "sleep": "Sleep", "transport": "Transport"}
CARRIES_TASKS = ("work", "leisure")  # Sleep and Transport carry no aim and no tasks


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _minutes(hhmm: str) -> int:
    hours, _, minutes = (hhmm or "0:0").partition(":")
    return int(hours) * 60 + int(minutes or 0)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def get_allocation(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM time_allocations WHERE uid = ?", (uid,)).fetchone()
    return dict(row) if row else None


def rule_day_allocation(conn: sqlite3.Connection, rule_uid: str, day: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM time_allocations WHERE rule_uid = ? AND day = ?", (rule_uid, day)).fetchone()
    return dict(row) if row else None


def create_allocation(conn: sqlite3.Connection, kind: str, day: str, start_time: str, end_time: str, aim: str = "",
                      rule_uid: str | None = None, uid: str | None = None) -> str:
    uid = uid or str(uuid.uuid4())
    now = _now()
    conn.execute(
        "INSERT INTO time_allocations (uid, kind, day, start_time, end_time, aim, rule_uid, skipped, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
        (uid, kind, day, start_time, end_time, aim if kind in CARRIES_TASKS else "", rule_uid, now, now),
    )
    conn.commit()
    return uid


def rule_day_uid(conn: sqlite3.Connection, rule_uid: str, day: str) -> str | None:
    """The row for one day of a rule, made from the rule the first time that day is changed. None if there is no such rule."""
    row = rule_day_allocation(conn, rule_uid, day)
    if row:
        return row["uid"]
    rule = conn.execute("SELECT * FROM time_blocks WHERE uid = ?", (rule_uid,)).fetchone()
    if rule is None:
        return None
    return create_allocation(conn, rule["kind"], day, rule["start_time"], rule["end_time"], rule_uid=rule_uid)


def update_allocation(conn: sqlite3.Connection, uid: str, **fields: Any) -> None:
    allowed = {k: v for k, v in fields.items() if k in ("kind", "day", "start_time", "end_time", "aim", "skipped")}
    if not allowed:
        return
    row = get_allocation(conn, uid)
    if row is None:
        return
    kind = allowed.get("kind", row["kind"])
    if kind not in CARRIES_TASKS:
        allowed["aim"] = ""
        conn.execute("DELETE FROM time_allocation_tasks WHERE allocation_uid = ?", (uid,))
    sets = ", ".join(f"{k} = ?" for k in allowed)
    conn.execute(f"UPDATE time_allocations SET {sets}, updated_at = ? WHERE uid = ?", (*allowed.values(), _now(), uid))
    conn.commit()


def delete_allocation(conn: sqlite3.Connection, uid: str) -> None:
    conn.execute("DELETE FROM time_allocation_tasks WHERE allocation_uid = ?", (uid,))
    conn.execute("DELETE FROM time_allocations WHERE uid = ?", (uid,))
    conn.commit()


def set_allocation_tasks(conn: sqlite3.Connection, uid: str, task_uids: list[str]) -> None:
    conn.execute("DELETE FROM time_allocation_tasks WHERE allocation_uid = ?", (uid,))
    seen: list[str] = []
    for task_uid in task_uids:
        if task_uid and task_uid not in seen:
            seen.append(task_uid)
    conn.executemany("INSERT INTO time_allocation_tasks (allocation_uid, task_uid, position) VALUES (?, ?, ?)",
                     [(uid, t, i) for i, t in enumerate(seen)])
    conn.commit()


def allocation_tasks(conn: sqlite3.Connection, uids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Each allocation's tasks, {uid, title, done}, in their order. A deleted task is left out."""
    if not uids:
        return {}
    marks = ",".join("?" * len(uids))
    rows = conn.execute(
        f"SELECT a.allocation_uid, t.uid, t.title, t.status FROM time_allocation_tasks a JOIN tasks t ON t.uid = a.task_uid "
        f"WHERE a.allocation_uid IN ({marks}) AND t.deleted_at IS NULL ORDER BY a.position", uids,
    ).fetchall()
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["allocation_uid"], []).append({"uid": r["uid"], "title": r["title"], "done": r["status"] == "done"})
    return out


def allocations_for_task(conn: sqlite3.Connection, task_uid: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT al.* FROM time_allocation_tasks a JOIN time_allocations al ON al.uid = a.allocation_uid "
        "WHERE a.task_uid = ? AND al.skipped = 0 ORDER BY al.day, al.start_time", (task_uid,),
    ).fetchall()
    return [dict(r) for r in rows]


def make_room(conn: sqlite3.Connection, uid: str) -> None:
    """Allocations made by hand never overlap: other ones that day lose the hours of `uid` (trimmed, split in two, or gone).
    A rule's hours give way already when the day is drawn (day_allocations)."""
    row = get_allocation(conn, uid)
    if row is None or row["rule_uid"] or row["skipped"]:
        return
    start, end = _minutes(row["start_time"]), _minutes(row["end_time"])
    others = conn.execute("SELECT * FROM time_allocations WHERE day = ? AND uid != ? AND rule_uid IS NULL", (row["day"], uid)).fetchall()
    for other in map(dict, others):
        a, b = _minutes(other["start_time"]), _minutes(other["end_time"])
        if end <= a or start >= b:
            continue
        pieces = _cut([(a, b)], start, end)
        if not pieces:
            delete_allocation(conn, other["uid"])
            continue
        update_allocation(conn, other["uid"], start_time=_hhmm(pieces[0][0]), end_time=_hhmm(pieces[0][1]))
        if len(pieces) > 1:
            rest = create_allocation(conn, other["kind"], other["day"], _hhmm(pieces[1][0]), _hhmm(pieces[1][1]), aim=other["aim"])
            set_allocation_tasks(conn, rest, [t["uid"] for t in allocation_tasks(conn, [other["uid"]]).get(other["uid"], [])])


def _cut(pieces: list[tuple[int, int]], start: int, end: int) -> list[tuple[int, int]]:
    out = []
    for a, b in pieces:
        if end <= a or start >= b:
            out.append((a, b))
            continue
        if a < start:
            out.append((a, start))
        if end < b:
            out.append((end, b))
    return out


def day_allocations(conn: sqlite3.Connection, days: list[date], rules: list[dict[str, Any]] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Every allocation of each day, by ISO day, ordered by start.

    A rule gives its hours on its weekdays unless that day of it was changed by hand (other hours, or skipped). An allocation
    made by hand takes its hours out of any rule's on that day: the rule stays, that day only. Each item has `from_rule`,
    `rule_uid`, `uid` (None for a rule day never changed), `kind`, `label`, `aim`, `tasks`, `start`/`end` (HH:MM) and `url`.
    """
    rules = list_time_blocks(conn) if rules is None else rules
    keys = [d.isoformat() for d in days]
    rows = []
    if keys:
        marks = ",".join("?" * len(keys))
        rows = [dict(r) for r in conn.execute(f"SELECT * FROM time_allocations WHERE day IN ({marks})", keys)]
    tasks = allocation_tasks(conn, [r["uid"] for r in rows])
    out: dict[str, list[dict[str, Any]]] = {}
    for d, key in zip(days, keys):
        weekday = d.strftime("%A")
        own = [r for r in rows if r["day"] == key and not r["rule_uid"]]
        changed = {r["rule_uid"]: r for r in rows if r["day"] == key and r["rule_uid"]}
        items = []
        for rule in rules:
            if weekday not in time_block_days(rule):
                continue
            row = changed.get(rule["uid"])
            if row and row["skipped"]:
                continue
            start, end = (row["start_time"], row["end_time"]) if row else (rule["start_time"], rule["end_time"])
            pieces = [(_minutes(start), _minutes(end))] if _minutes(end) > _minutes(start) else []
            for r in own:
                pieces = _cut(pieces, _minutes(r["start_time"]), _minutes(r["end_time"]))
            for i, (a, b) in enumerate(pieces):
                items.append({
                    "from_rule": True, "rule_uid": rule["uid"], "uid": row["uid"] if row else None, "day": key,
                    "kind": rule["kind"], "label": rule.get("label") or "", "aim": (row["aim"] if row else "") if i == 0 else "",
                    "tasks": (tasks.get(row["uid"], []) if row else []) if i == 0 else [],
                    "start": _hhmm(a), "end": _hhmm(b), "url": f"/calendar/time/rule/{rule['uid']}/{key}",
                })
        for r in own:
            if _minutes(r["end_time"]) <= _minutes(r["start_time"]):
                continue
            items.append({
                "from_rule": False, "rule_uid": None, "uid": r["uid"], "day": key, "kind": r["kind"], "label": "", "aim": r["aim"],
                "tasks": tasks.get(r["uid"], []), "start": r["start_time"], "end": r["end_time"], "url": f"/calendar/time/{r['uid']}",
            })
        items.sort(key=lambda it: it["start"])
        out[key] = items
    return out
