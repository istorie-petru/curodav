"""Tasks, habits, completions and work sessions.

Part of the db package; src/db/__init__.py re-exports every name.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from .. import tags as tag_store

from .core import ENTITY_SYNC_FIELDS, _row_columns, _row_to_dict
from .labels import _attach_tags, _attach_tags_bulk, _reject_multiple_project_labels, list_object_ids_for_label, set_object_labels
from .pages import banner_for_object
from .events import _EVENT_JSON_FIELDS, get_event


def set_task_habit_look(conn: sqlite3.Connection, uid: str, icon: str | None, color: str | None) -> None:
    """A habit's icon and colour -- see the tasks.habit_icon
        column comment. Callers validate the names; blank = default.
    """
    conn.execute(
        "UPDATE tasks SET habit_icon = ?, habit_color = ? WHERE uid = ?", (icon or None, color or None, uid)
    )
    conn.commit()


# --------------------------------------------------------------------- #
# Tasks
# --------------------------------------------------------------------- #

_TASK_JSON_FIELDS: tuple[str, ...] = ("reminders_json",)  # read as `reminders`; written only by set_task_reminders


_TASK_DONE_STATUSES = ("done", "archived")


def upsert_task(
    conn: sqlite3.Connection, row: dict[str, Any], *, record_server_write: bool = True
) -> None:
    from .sync import record_server_sync_write
    data = dict(row)
    if record_server_write:
        previous = _row_columns(conn, "tasks", str(data.get("uid")), _TASK_SYNC_COLUMNS)
    tags = data.pop("tags", None)
    space = data.pop("space", None)
    # Validated before anything is written (not just before set_object_labels
    # further down) so a rejected label set never leaves a partial write --
    # the task row's other columns and its labels are kept consistent by
    # never touching either on a rejected call.
    if tags is not None:
        _reject_multiple_project_labels(conn, tags)
    existing_status = conn.execute("SELECT status FROM tasks WHERE uid = ?", (data.get("uid"),)).fetchone()
    was_done = bool(existing_status and existing_status["status"] in _TASK_DONE_STATUSES)
    now_done = data.get("status") in _TASK_DONE_STATUSES
    if now_done and not was_done:
        data["completed_at"] = datetime.now(timezone.utc).isoformat()
    elif not now_done:
        data["completed_at"] = None
    else:
        # Still done, was already done (e.g. editing title while status
        # stays "done") -- leave the existing completed_at exactly alone
        # rather than re-stamping "now" on every unrelated edit.
        prev = conn.execute("SELECT completed_at FROM tasks WHERE uid = ?", (data.get("uid"),)).fetchone()
        data["completed_at"] = prev["completed_at"] if prev else None
    # timeline_lane is deliberately NOT in this column list -- same
    # "upsert never touches it, only a dedicated setter does" pattern as
    # schedule_classes.project_uid (see set_task_timeline_lane below).
    # Every existing caller of upsert_task builds its row from
    # `dict(existing)` first (routers/tasks.py's update_task/update_field/
    # complete_task), so omitting it here just means those callers' own
    # unrelated edits can never accidentally clobber a manual timeline
    # placement to NULL -- there'd be no way to *un*-clobber it via the
    # round-trip pattern if it were in this list and a caller ever forgot
    # to carry it through.
    # NOT NULL DEFAULT 0 columns -- same coercion upsert_event already does
    # for its own holiday-policy columns, see that function's comment.
    if "is_habit" in data:
        data["is_habit"] = 1 if data["is_habit"] else 0
    else:  # rows built without the flag (imports, sync) keep what the task already is
        data["is_habit"] = conn.execute("SELECT is_habit FROM tasks WHERE uid = ?", (data.get("uid"),)).fetchone()
        data["is_habit"] = data["is_habit"][0] if data["is_habit"] else 0
    data["exclude_saturday"] = 1 if data.get("exclude_saturday") else 0
    data["exclude_sunday"] = 1 if data.get("exclude_sunday") else 0
    cols = [
        "uid", "title", "description",
        "start_at", "due_at", "status", "progress",
        "recurrence", "completed_at", "created_at", "updated_at",
        "target_per_day", "habits_per_period", "habit_unit", "habit_kind", "is_habit",
        "holiday_calendar", "exclude_saturday", "exclude_sunday",
    ]
    values = [(data.get(c) if c != "target_per_day" else (data.get(c) or 1)) for c in cols]
    placeholders = ", ".join("?" for _ in cols)
    updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "uid")
    conn.execute(
        f"INSERT INTO tasks ({', '.join(cols)}) VALUES ({placeholders}) "
        f"ON CONFLICT(uid) DO UPDATE SET {updates}",
        values,
    )
    if tags is not None:
        set_object_labels(conn, "task", data["uid"], tags)
    if space is not None:
        tag_store.apply_space(conn, "task", data["uid"], space)
    if record_server_write:
        record_server_sync_write(
            conn,
            "task",
            data["uid"],
            previous,
            _row_columns(conn, "tasks", data["uid"], _TASK_SYNC_COLUMNS),
        )
    conn.commit()


def delete_task(
    conn: sqlite3.Connection, uid: str, *, record_server_write: bool = True
) -> None:
    from .sync import record_server_delete
    if record_server_write:
        record_server_delete(conn, "task", uid)
    from .. import finance
    finance.unlink_task(conn, uid)
    conn.execute("DELETE FROM tasks WHERE uid = ?", (uid,))
    conn.execute("DELETE FROM object_labels WHERE object_type = 'task' AND object_id = ?", (uid,))
    # Mirror of delete_event's relation cleanup -- the linked event survives,
    # only this task's rows go.
    conn.execute("DELETE FROM event_task_relations WHERE task_uid = ?", (uid,))
    # Habits H6: a habit's own pauses go with it (all-habit pauses stay).
    conn.execute("DELETE FROM habit_pauses WHERE task_uid = ?", (uid,))
    conn.commit()


def delete_completed_tasks(conn: sqlite3.Connection) -> int:
    """Settings' "Purge completed" -- every task with
        status done/archived, deleted the same way a single delete_task
        would (object_labels cascade included), just looped. Doesn't touch
        task_checklist_items/task_completions for those tasks -- same gap
        delete_task already has for a single task, not something this purge
        action should silently start cleaning up on its own. Returns the
        count deleted, so the caller can report what actually happened.
    """
    rows = conn.execute("SELECT uid FROM tasks WHERE status IN ('done', 'archived')").fetchall()
    for row in rows:
        delete_task(conn, row["uid"])
    return len(rows)


def delete_old_completed_tasks(conn: sqlite3.Connection, days: int) -> int:
    """"Auto-archive completed tasks" --
        the automatic, age-based sibling of delete_completed_tasks above:
        deletes every done/archived task whose `completed_at` is older than
        `days`, instead of every completed task regardless of age. Same
        per-task delete_task() cascade (object_labels included, task_checklist
        _items/task_completions not -- identical gap, see
        delete_completed_tasks' own docstring).

        A task can be done/archived with `completed_at` NULL -- e.g. one
        whose status was set directly in the database, or synced in from
        somewhere that predates this column -- deliberately excluded here
        rather than treated as "infinitely old" and swept up immediately;
        an unknown completion date is a reason to leave a task alone, not
        delete it. `days <= 0` is a no-op (routers/tasks.py's lazy caller
        only invokes this when the Settings > Advanced preference is a
        positive number -- "Never" stores 0/empty and never reaches this at
        all -- but this function stays a safe no-op either way, not relying
        on the caller alone to enforce that).
    """
    if days <= 0:
        return 0
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    rows = conn.execute(
        "SELECT uid FROM tasks WHERE status IN ('done', 'archived') AND completed_at IS NOT NULL AND completed_at < ?",
        (cutoff,),
    ).fetchall()
    for row in rows:
        delete_task(conn, row["uid"])
    return len(rows)


def get_task(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM tasks WHERE uid = ?", (uid,)).fetchone()
    return _attach_tags(conn, "task", _row_to_dict(row, _TASK_JSON_FIELDS)) if row else None


def get_tasks(conn: sqlite3.Connection, uids: list[str]) -> list[dict[str, Any]]:
    """The tasks of these uids in the given order (missing ones left out), each as `get_task` gives it, in two queries."""
    if not uids:
        return []
    rows = {}
    for i in range(0, len(uids), 500):
        chunk = uids[i:i + 500]
        for r in conn.execute(f"SELECT * FROM tasks WHERE uid IN ({', '.join('?' for _ in chunk)})", chunk):
            rows[r["uid"]] = r
    return _attach_tags_bulk(conn, "task", [_row_to_dict(rows[u], _TASK_JSON_FIELDS) for u in uids if u in rows])


def list_tasks(
    conn: sqlite3.Connection,
    status: str | None = None,
    q: str | None = None,
    include_habit_tasks: bool = False,
) -> list[dict[str, Any]]:
    """`include_habit_tasks` defaults False -- a habit (`is_habit`) is meant to live *only* on Tasks >
        Habits, not the normal Table/Timeline/Board/Calendar/dashboard-widget
        views this function backs almost everywhere in the app. Every one of
        those call sites gets the exclusion for free without needing its own
        change; the two callers that genuinely need every task regardless
        (routers/tasks.py's own habits_view, and export.py's full backup) pass
        True explicitly.
    """
    query = "SELECT * FROM tasks"
    params: list[str] = []
    clauses = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if q:
        clauses.append("title LIKE ?")
        params.append(f"%{q}%")
    if not include_habit_tasks:
        clauses.append("is_habit = 0")
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    # Importance/Urgency used to sort here before that whole feature was
    # removed outright -- see src/derived_state.py's module docstring.
    query += " ORDER BY (due_at IS NULL), due_at ASC"
    rows = conn.execute(query, params).fetchall()
    return _attach_tags_bulk(conn, "task", [_row_to_dict(r, _TASK_JSON_FIELDS) for r in rows])


def list_habit_tasks(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """The mirror image of list_tasks' default exclusion -- every habit, for Tasks > Habits itself."""
    rows = conn.execute("SELECT * FROM tasks WHERE is_habit = 1 ORDER BY title COLLATE NOCASE").fetchall()
    return _attach_tags_bulk(conn, "task", [_row_to_dict(r, _TASK_JSON_FIELDS) for r in rows])


def all_task_uids(conn: sqlite3.Connection) -> set[str]:
    return {r["uid"] for r in conn.execute("SELECT uid FROM tasks").fetchall()}


def set_task_timeline_lane(conn: sqlite3.Connection, uid: str, lane: int | None) -> None:
    """Explicit setter for a task's manual Timeline row placement -- see
    the `tasks.timeline_lane` column comment in init_schema. Pass None to
    clear it (falls back to auto-packing, timeline_layout.py's
    assign_swimlanes). Not folded into upsert_task's own column list, same
    "a dedicated setter, not a field an ordinary save can clobber"
    convention as every other setter in this file (see upsert_task's own
    comment on why timeline_lane is deliberately excluded there)."""
    conn.execute("UPDATE tasks SET timeline_lane = ? WHERE uid = ?", (lane, uid))
    conn.commit()


def normalize_reminder_time(value: str | None) -> str | None:
    """"H:MM"/"HH:MM" (24h) -> "HH:MM"; blank or unparseable -> None."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", value or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


def set_task_reminders(conn: sqlite3.Connection, uid: str, minutes: list[int]) -> None:
    """A task's reminders, in minutes before it is due (the phones remind on their own). Kept apart from upsert_task, so a
    save that does not name them leaves them as they are."""
    clean = sorted({int(m) for m in minutes if isinstance(m, (int, float)) and not isinstance(m, bool) and 0 <= m <= 40320})
    conn.execute("UPDATE tasks SET reminders_json = ? WHERE uid = ?", (json.dumps(clean), uid))


def set_task_reminder_time(conn: sqlite3.Connection, uid: str, value: str | None) -> None:
    """A habit's own reminder time -- see the tasks.reminder_time
        column comment. Dedicated setter, same reason as set_task_timeline_lane:
        an ordinary save (or a CalDAV sync) must not be able to clear it.
    """
    conn.execute("UPDATE tasks SET reminder_time = ? WHERE uid = ?", (normalize_reminder_time(value), uid))
    conn.commit()


LINK_KINDS = ("related", "work_session", "exam")
LINK_KIND_LABELS = {"related": "Related", "work_session": "Work session", "exam": "Exam"}
# A row with no explicit kind is a work session when it carries the old flag, and a plain link otherwise.
_LINK_KIND_SQL = "COALESCE(r.kind, CASE WHEN r.is_work_allocation = 1 THEN 'work_session' ELSE 'related' END)"


def add_event_task_relation(
    conn: sqlite3.Connection, event_uid: str, task_uid: str, is_work_allocation: int = 0, kind: str | None = None
) -> None:
    """Idempotent link insert (composite PK means a duplicate is a no-op) --
    the caller is responsible for the "must share a label" rule (the UI's
    picker enforces it, the routers re-check it defensively); the DB itself
    doesn't -- same "constraint lives in the app layer" convention as every
    other table in this file. `is_work_allocation` defaults to 0 (an
    ordinary Relations-card link, this function's original purpose) --
    routers/export.py's restore path is the one caller that passes a
    backed-up row's real value through, so a work allocation round-trips
    through a JSON backup as one instead of silently downgrading to a plain
    relation."""
    if kind is not None and kind not in LINK_KINDS:
        raise ValueError(f"Unknown link kind: {kind}")
    if kind == "work_session":
        is_work_allocation = 1
    conn.execute(
        "INSERT OR IGNORE INTO event_task_relations (event_uid, task_uid, created_at, is_work_allocation, kind) "
        "VALUES (?, ?, ?, ?, ?)",
        (event_uid, task_uid, datetime.now(timezone.utc).isoformat(), int(is_work_allocation), kind),
    )
    conn.commit()


def links_for_task(conn: sqlite3.Connection, task_uid: str) -> list[dict[str, Any]]:
    """Every link of a task as {"event": event dict, "kind": kind}, ordered by the event's start."""
    rows = conn.execute(
        f"SELECT events.*, {_LINK_KIND_SQL} AS link_kind FROM events JOIN event_task_relations r ON r.event_uid = events.uid "
        "WHERE r.task_uid = ? ORDER BY events.start_at ASC",
        (task_uid,),
    ).fetchall()
    kinds = [r["link_kind"] for r in rows]
    events = _attach_tags_bulk(conn, "event", [_row_to_dict(r, _EVENT_JSON_FIELDS) for r in rows])
    return [{"event": e, "kind": k, "kind_label": LINK_KIND_LABELS[k]} for e, k in zip(events, kinds)]


def links_for_event(conn: sqlite3.Connection, event_uid: str) -> list[dict[str, Any]]:
    """Every link of an event as {"task": task dict, "kind": kind}, ordered like a task list."""
    rows = conn.execute(
        f"SELECT tasks.*, {_LINK_KIND_SQL} AS link_kind FROM tasks JOIN event_task_relations r ON r.task_uid = tasks.uid "
        "WHERE r.event_uid = ? ORDER BY (tasks.due_at IS NULL), tasks.due_at ASC",
        (event_uid,),
    ).fetchall()
    kinds = [r["link_kind"] for r in rows]
    tasks = _attach_tags_bulk(conn, "task", [_row_to_dict(r, _TASK_JSON_FIELDS) for r in rows])
    return [{"task": t, "kind": k, "kind_label": LINK_KIND_LABELS[k]} for t, k in zip(tasks, kinds)]


def _tag_overlap_uids(conn: sqlite3.Connection, object_type: str, other_type: str, tags: list[str], since: str | None, limit: int) -> list[str]:
    if not tags:
        return []
    marks = ",".join("?" * len(tags))
    table = "events" if other_type == "event" else "tasks"
    order = "start_at" if other_type == "event" else "COALESCE(due_at, created_at)"
    where = f" AND {table}.start_at >= ?" if since and other_type == "event" else ""
    args = [other_type, *tags] + ([since] if where else []) + [limit]
    rows = conn.execute(
        f"SELECT DISTINCT {table}.uid, {order} AS o FROM {table} JOIN object_labels ot ON ot.object_type = ? AND ot.object_id = {table}.uid "
        f"WHERE ot.label_name IN ({marks}){where} ORDER BY o LIMIT ?",
        args,
    ).fetchall()
    return [r["uid"] for r in rows]


def link_candidate_events(conn: sqlite3.Connection, task: dict[str, Any], since: str, limit: int = 200) -> list[dict[str, Any]]:
    """Events a task can be linked to: those sharing one of its tags from `since` on, plus the ones already linked."""
    from .. import tags as tag_store

    uids = _tag_overlap_uids(conn, "task", "event", tag_store.tags_for_object(conn, "task", task["uid"]), since, limit)
    uids += [r["event_uid"] for r in conn.execute("SELECT event_uid FROM event_task_relations WHERE task_uid = ?", (task["uid"],)) if r["event_uid"] not in uids]
    events = [e for e in (get_event(conn, u) for u in uids) if e]
    return [{"uid": e["uid"], "name": f"{e['title']} ({str(e['start_at'])[:10]})"} for e in events]


def link_candidate_tasks(conn: sqlite3.Connection, event: dict[str, Any], limit: int = 200) -> list[dict[str, Any]]:
    """Tasks an event can be linked to: those sharing one of its tags, plus the ones already linked."""
    from .. import tags as tag_store

    uids = _tag_overlap_uids(conn, "event", "task", tag_store.tags_for_object(conn, "event", event["uid"]), None, limit)
    uids += [r["task_uid"] for r in conn.execute("SELECT task_uid FROM event_task_relations WHERE event_uid = ?", (event["uid"],)) if r["task_uid"] not in uids]
    tasks = [t for t in (get_task(conn, u) for u in uids) if t]
    return [{"uid": t["uid"], "name": t["title"]} for t in tasks]


def sync_task_links(conn: sqlite3.Connection, task_uid: str, event_uids: list[str]) -> None:
    """Makes the task's links other than work sessions exactly `event_uids`; an existing link keeps its kind."""
    wanted = set(event_uids)
    rows = conn.execute(
        f"SELECT r.event_uid, {_LINK_KIND_SQL} AS link_kind FROM event_task_relations r WHERE r.task_uid = ?", (task_uid,)
    ).fetchall()
    have = {r["event_uid"]: r["link_kind"] for r in rows}
    for event_uid, kind in have.items():
        if kind != "work_session" and event_uid not in wanted:
            conn.execute("DELETE FROM event_task_relations WHERE event_uid = ? AND task_uid = ?", (event_uid, task_uid))
    conn.commit()
    for event_uid in wanted - set(have):
        add_event_task_relation(conn, event_uid, task_uid, kind="related")


def sync_event_links(conn: sqlite3.Connection, event_uid: str, task_uids: list[str]) -> None:
    """Makes the event's links other than work sessions exactly `task_uids`; an existing link keeps its kind."""
    wanted = set(task_uids)
    rows = conn.execute(
        f"SELECT r.task_uid, {_LINK_KIND_SQL} AS link_kind FROM event_task_relations r WHERE r.event_uid = ?", (event_uid,)
    ).fetchall()
    have = {r["task_uid"]: r["link_kind"] for r in rows}
    for task_uid, kind in have.items():
        if kind != "work_session" and task_uid not in wanted:
            conn.execute("DELETE FROM event_task_relations WHERE event_uid = ? AND task_uid = ?", (event_uid, task_uid))
    conn.commit()
    for task_uid in wanted - set(have):
        add_event_task_relation(conn, event_uid, task_uid, kind="related")


def plan_link_kinds(conn: sqlite3.Connection) -> dict[str, int]:
    """Dry run of the link migration: how many links exist and which kind each takes. Changes nothing."""
    plan = {"links": 0, "work_session": 0, "related": 0, "exam": 0, "already_set": 0}
    for row in conn.execute("SELECT is_work_allocation, kind FROM event_task_relations"):
        plan["links"] += 1
        if row["kind"]:
            plan["already_set"] += 1
            plan[row["kind"]] += 1
        else:
            plan["work_session" if row["is_work_allocation"] else "related"] += 1
    return plan


def remove_event_task_relation(conn: sqlite3.Connection, event_uid: str, task_uid: str) -> None:
    conn.execute(
        "DELETE FROM event_task_relations WHERE event_uid = ? AND task_uid = ?",
        (event_uid, task_uid),
    )
    conn.commit()


def list_event_task_relations(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM event_task_relations ORDER BY created_at").fetchall()]


def restore_work_session_fields(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    """Re-apply a backed-up relation row's work session fields (hours, difficulty, own title)."""
    if not row.get("is_work_allocation"):
        return
    conn.execute(
        "UPDATE event_task_relations SET hours_estimate = ?, difficulty = ?, own_title = ? "
        "WHERE event_uid = ? AND task_uid = ?",
        (row.get("hours_estimate"), row.get("difficulty"), int(row.get("own_title") or 0), row["event_uid"], row["task_uid"]),
    )
    conn.commit()


def related_tasks_for_event(conn: sqlite3.Connection, event_uid: str) -> list[dict[str, Any]]:
    """Every task currently linked to `event_uid`, ordered the same way
    list_tasks orders (undated last, then due date -- importance/urgency
    are computed, not SQL-orderable columns, see list_tasks' own comment)
    so a Relations card's list reads like every other task list in the
    app."""
    rows = conn.execute(
        "SELECT tasks.* FROM tasks JOIN event_task_relations r ON r.task_uid = tasks.uid "
        "WHERE r.event_uid = ? ORDER BY (tasks.due_at IS NULL), tasks.due_at ASC",
        (event_uid,),
    ).fetchall()
    return _attach_tags_bulk(conn, "task", [_row_to_dict(r, _TASK_JSON_FIELDS) for r in rows])


def related_events_for_task(conn: sqlite3.Connection, task_uid: str) -> list[dict[str, Any]]:
    """Every event currently linked to `task_uid`, ordered by start time."""
    rows = conn.execute(
        "SELECT events.* FROM events JOIN event_task_relations r ON r.event_uid = events.uid "
        "WHERE r.task_uid = ? ORDER BY events.start_at ASC",
        (task_uid,),
    ).fetchall()
    return _attach_tags_bulk(conn, "event", [_row_to_dict(r, _EVENT_JSON_FIELDS) for r in rows])


def work_allocation_task_uid(conn: sqlite3.Connection, event_uid: str) -> str | None:
    """If `event_uid` is a work-allocation event, its task's uid; otherwise
    None. Used to redirect a title edit on the event back onto the task --
    see routers/calendar.py's update_event."""
    row = conn.execute(
        "SELECT task_uid FROM event_task_relations WHERE event_uid = ? AND is_work_allocation = 1",
        (event_uid,),
    ).fetchone()
    return row["task_uid"] if row else None


def list_tasks_sharing_labels(conn: sqlite3.Connection, label_names: list[str]) -> list[dict[str, Any]]:
    """Every non-habit task carrying at least one of `label_names` -- the
    "link an existing task" pool for an event's Relations card. Mirrors
    list_tasks' default habit-task exclusion (a habit task is hidden from
    every non-Habits view, so it shouldn't surface as a link candidate
    here either) and the same label-membership test every label filter in
    this app uses (object_labels membership, case-sensitive on the stored
    name)."""
    labels = [n for n in (label_names or []) if n]
    if not labels:
        return []
    placeholders = ", ".join("?" for _ in labels)
    rows = conn.execute(
        f"SELECT tasks.* FROM tasks "
        f"WHERE tasks.is_habit = 0 AND tasks.uid IN (SELECT DISTINCT object_id FROM object_labels "
        f"  WHERE object_type = 'task' AND label_name IN ({placeholders})) "
        f"ORDER BY tasks.title COLLATE NOCASE",
        tuple(labels),
    ).fetchall()
    return _attach_tags_bulk(conn, "task", [_row_to_dict(r, _TASK_JSON_FIELDS) for r in rows])


def _search_tasks(
    conn: sqlite3.Connection,
    q: str | None,
    labels: list[str] | None,
    task_status: str | None,
    task_due_on: str | None,
    excluded: set[str],
    include_habit_tasks: bool,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM tasks"
    params: list[str] = []
    clauses: list[str] = []

    if q:
        like = f"%{q}%"
        # Labels match through object_labels membership so "find a task with
        # a label called X" and "find a task whose title is X" are one box.
        clauses.append(
            "(title LIKE ? OR description LIKE ? OR uid IN (SELECT object_id FROM object_labels "
            "WHERE object_type = 'task' AND label_name LIKE ?))"
        )
        params.extend([like, like, like])
    if task_status:
        clauses.append("status = ?")
        params.append(task_status)
    if task_due_on:
        clauses.append("due_at = ?")
        params.append(task_due_on)
    if labels:
        placeholders = ", ".join("?" for _ in labels)
        clauses.append(
            f"uid IN (SELECT DISTINCT object_id FROM object_labels WHERE object_type = 'task' AND label_name IN ({placeholders}))"
        )
        params.extend(labels)
    if excluded:
        placeholders = ", ".join("?" for _ in excluded)
        clauses.append(f"uid NOT IN ({placeholders})")
        params.extend(excluded)
    if not include_habit_tasks:
        clauses.append("is_habit = 0")

    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    # Importance/Urgency used to sort here before that whole feature was
    # removed outright -- see src/derived_state.py's module docstring.
    query += " ORDER BY (due_at IS NULL), due_at ASC"
    rows = conn.execute(query, params).fetchall()
    dicts = _attach_tags_bulk(conn, "task", [_row_to_dict(r, _TASK_JSON_FIELDS) for r in rows])
    out: list[dict[str, Any]] = []
    for d in dicts:
        out.append(
            {
                "type": "task",
                "uid": d["uid"],
                "title": d["title"],
                "subtitle": f"Due {d['due_at'][:10]}" if d.get("due_at") else "No due date",
                "tags": d["tags"],
                "entity": d,
            }
        )
    return out


def delete_checklist_items_for_task(conn: sqlite3.Connection, task_uid: str) -> None:
    """Called when a task is deleted -- see routers/tasks.py's delete_task.
    Without this, a re-created task that happened to reuse the same uid
    (never actually possible, uids are uuid4) is the only scenario that'd
    resurrect stale rows, but it's cheap correctness hygiene regardless --
    an orphaned checklist row pointing at a task_uid that no longer exists
    in `tasks` serves no purpose."""
    conn.execute("DELETE FROM task_checklist_items WHERE task_uid = ?", (task_uid,))
    conn.commit()


def upsert_task_completion(
    conn: sqlite3.Connection,
    task_uid: str,
    due_date: str,
    completed_at: str,
    value: float = 1,
    note: str | None = None,
) -> None:
    """Records (or updates) that a recurring task was completed on `due_date`
        -- the row that feeds its heatmap/streak. `completed_at` is when the
        check-off actually happened (usually today), `due_date` the pattern's
        day being checked off. `value` is only meaningful for a
        habit-labeled task with target_per_day > 1 -- every other caller
        (the plain recurring-task complete_task path) leaves it at the
        default 1, same as before this column existed.

        `note`: None leaves an existing note alone (a
        check-in or +1 never wipes what you wrote); "" clears it.
    """
    conn.execute(
        "INSERT INTO task_completions (task_uid, due_date, completed_at, value, note) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(task_uid, due_date) DO UPDATE SET completed_at=excluded.completed_at, value=excluded.value, "
        "note=COALESCE(excluded.note, task_completions.note)",
        (task_uid, due_date, completed_at, value, note),
    )
    conn.commit()


def add_habit_pause(
    conn: sqlite3.Connection, uid: str, task_uid: str | None, start_date: str, end_date: str, created_at: str
) -> None:
    """Habits H6: pause one habit (`task_uid`) or all (None), inclusive."""
    conn.execute(
        "INSERT INTO habit_pauses (uid, task_uid, start_date, end_date, created_at) VALUES (?, ?, ?, ?, ?)",
        (uid, task_uid, start_date, end_date, created_at),
    )
    conn.commit()


def list_habit_pauses(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM habit_pauses ORDER BY start_date, end_date").fetchall()
    return [dict(r) for r in rows]


def delete_habit_pause(conn: sqlite3.Connection, uid: str) -> None:
    conn.execute("DELETE FROM habit_pauses WHERE uid = ?", (uid,))
    conn.commit()


def delete_task_completion(conn: sqlite3.Connection, task_uid: str, due_date: str) -> None:
    conn.execute("DELETE FROM task_completions WHERE task_uid = ? AND due_date = ?", (task_uid, due_date))
    conn.commit()


def get_task_completion(conn: sqlite3.Connection, task_uid: str, due_date: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM task_completions WHERE task_uid = ? AND due_date = ?", (task_uid, due_date)
    ).fetchone()
    return dict(row) if row else None


def list_task_completions(conn: sqlite3.Connection, task_uid: str | None = None) -> list[dict[str, Any]]:
    """All completion rows, optionally scoped to one task. The backup
    (export.data.json) round-trips the whole table; the tasks page scopes
    to a single recurring task's history."""
    if task_uid is None:
        rows = conn.execute("SELECT * FROM task_completions ORDER BY task_uid, due_date ASC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM task_completions WHERE task_uid = ? ORDER BY due_date ASC", (task_uid,)
        ).fetchall()
    return [dict(r) for r in rows]


def banner_for_task(conn: sqlite3.Connection, task: dict[str, Any]) -> dict[str, Any] | None:
    """Thin, name-preserving wrapper over `banner_for_object` for task's
        two pre-existing consumers (task_detail.html's cover, project_detail.
    """
    return banner_for_object(conn, "task", task)


# The sync-whitelist columns for each entity, as a fixed ORDERED list --
# the diff/read substrate for the server-as-author recording above (a
# stable ordering keeps the generated SELECTs deterministic).
_TASK_SYNC_COLUMNS = sorted(ENTITY_SYNC_FIELDS["task"])


def set_task_completed_at(conn: sqlite3.Connection, uid: str, completed_at: str | None) -> None:
    """Writes a task's completion time as is, for a backup restore (upsert_task derives it from the status change)."""
    conn.execute("UPDATE tasks SET completed_at = ? WHERE uid = ?", (completed_at, uid))
    conn.commit()
