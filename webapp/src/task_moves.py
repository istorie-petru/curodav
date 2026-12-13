"""Moving a task from one section of the Tasks list to another by drag and drop (List view, desktop).

A section is what the list is grouped by: a date bucket (Today, This week, Later, No date), a tag, a space, or a status
section (In Progress, Waiting, Completed). Dropping a task on a section changes the one thing that section stands for:
its due day, its tag, its space or its status. Overdue takes no drop (no day there means anything).
"""
from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from . import db
from . import tags as tag_store

STATUS_KINDS = {"in_progress": "in_progress", "waiting": "waiting", "completed": "done"}
_PROGRESS = {"active": 0.0, "in_progress": 0.5, "waiting": 0.9, "done": 1.0, "archived": 1.0}


class MoveError(ValueError):
    """A drop that can't be done; the message is shown as it is."""


def _with_day(due_at: str | None, day: str) -> str:
    """The due date moved to `day`, keeping its time of day when it has one."""
    rest = (due_at or "")[10:]
    return day + rest


def new_due(due_at: str | None, bucket: str, today: str) -> str | None:
    """The due date a task gets when dropped on a date section. A date already inside the section stays as it is."""
    day = (due_at or "")[:10]
    week_end = (date.fromisoformat(today) + timedelta(days=6)).isoformat()
    if bucket == "No date":
        return None
    if bucket == "Today":
        return _with_day(due_at, today)
    if bucket == "This week":
        if day and today < day <= week_end:
            return due_at
        return _with_day(due_at, (date.fromisoformat(today) + timedelta(days=1)).isoformat())
    if bucket == "Later":
        if day and day > week_end:
            return due_at
        return _with_day(due_at, (date.fromisoformat(today) + timedelta(days=7)).isoformat())
    raise MoveError("Tasks can't be dropped there")


def move_task(conn: sqlite3.Connection, uid: str, *, mode: str, to_kind: str, to_name: str,
              from_kind: str = "", from_name: str = "", today: str, now: str) -> None:
    """Applies a drop. `mode` is the list's grouping ('' = by date, 'tag', 'space', 'none')."""
    row = db.get_task(conn, uid)
    if row is None:
        raise MoveError("That task is gone")
    if to_kind == from_kind and to_name == from_name:
        return
    row = dict(row)
    row.pop("space", None)
    new_space: str | None = None
    set_space = False
    if to_kind in STATUS_KINDS:
        row["status"] = STATUS_KINDS[to_kind]
    else:
        # Leaving a status section for a date, tag or space section makes the task plain open work again.
        if row.get("status") in ("in_progress", "waiting", "done", "archived"):
            row["status"] = "active"
        if mode == "" and to_kind in ("date", "unassigned"):
            row["due_at"] = new_due(row.get("due_at"), to_name, today)
            if row["due_at"] and row.get("start_at") and row["start_at"][:10] > row["due_at"][:10]:
                raise MoveError("Its start date is after that day")
        elif mode == "tag" and to_kind in ("label", "unassigned"):
            add = [to_name] if to_kind == "label" else []
            remove = [from_name] if from_kind == "label" and from_name else []
            row["tags"] = sorted(tag_store.bulk_change(conn, "task", uid, row.get("tags") or [], add, remove))
        elif mode == "space" and to_kind in ("label", "unassigned"):
            new_space = to_name if to_kind == "label" else None
            set_space = True
        elif to_kind != "plain":
            raise MoveError("Tasks can't be dropped there")
    row["progress"] = _PROGRESS.get(row.get("status") or "active", 0.0)
    row["updated_at"] = now
    if set_space:
        current = tag_store.spaces_of(conn, tag_store.tags_for_object(conn, "task", uid))
        if current and (new_space is None or any(s.lower() != new_space.lower() for s in current)):
            raise MoveError(f"Its tags are in {current[0]}: change them in the task to move it")
    try:
        db.upsert_task(conn, row)
        if set_space:
            tag_store.set_item_space(conn, "task", uid, new_space)
        elif "tags" in row:
            tag_store.sync_space(conn, "task", uid)
    except (db.MultipleProjectLabelsError, tag_store.SpaceConflict) as exc:
        raise MoveError(str(exc) or "That tag can't go with its other tags") from None
    if to_kind == "completed" and row.get("recurrence"):
        db.upsert_task_completion(conn, uid, today, now)
    conn.commit()
