"""Dragging a task from one section of the Tasks list onto another (src/task_moves.py): the section says what changes."""

from __future__ import annotations

import pytest

from src import db, tags, task_moves

TODAY = "2026-12-13"
NOW = "2026-12-13T09:00:00+00:00"


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _task(conn, uid, status="active", due_at=None, start_at=None, recurrence=None):
    db.upsert_task(conn, {"uid": uid, "title": uid, "description": "", "status": status, "tags": [], "created_at": NOW,
                          "due_at": due_at, "start_at": start_at, "recurrence": recurrence})


def _tag(conn, space, name):
    db.ensure_group(conn, space)
    db.upsert_label_config(conn, {"name": name, "label_group": space})


def _move(conn, uid, **kw):
    task_moves.move_task(conn, uid, today=TODAY, now=NOW, **kw)
    return db.get_task(conn, uid)


@pytest.mark.parametrize("bucket,due,expected", [
    ("Today", "2026-12-20", "2026-12-13"),
    ("Today", "2026-12-20T14:30", "2026-12-13T14:30"),
    ("This week", "2026-12-16", "2026-12-16"),
    ("This week", None, "2026-12-14"),
    ("Later", "2026-12-15", "2026-12-20"),
    ("Later", "2027-01-05", "2027-01-05"),
    ("No date", "2026-12-15", None),
])
def test_date_sections_set_the_due_day(conn, bucket, due, expected):
    _task(conn, "a", due_at=due)
    kind = "unassigned" if bucket == "No date" else "date"
    assert _move(conn, "a", mode="", to_kind=kind, to_name=bucket, from_kind="date", from_name="x")["due_at"] == expected


def test_overdue_takes_no_drop(conn):
    _task(conn, "a", due_at="2026-12-20")
    with pytest.raises(task_moves.MoveError):
        _move(conn, "a", mode="", to_kind="date", to_name="Overdue", from_kind="date", from_name="Later")


def test_a_start_date_after_the_new_day_is_refused(conn):
    _task(conn, "a", due_at="2026-12-30", start_at="2026-12-25")
    with pytest.raises(task_moves.MoveError):
        _move(conn, "a", mode="", to_kind="date", to_name="Today", from_kind="date", from_name="Later")
    assert db.get_task(conn, "a")["due_at"] == "2026-12-30"


def test_status_sections_set_the_status_and_leaving_them_makes_it_open_again(conn):
    _task(conn, "a", due_at="2026-12-13")
    row = _move(conn, "a", mode="", to_kind="in_progress", to_name="In Progress", from_kind="date", from_name="Today")
    assert row["status"] == "in_progress" and row["due_at"] == "2026-12-13"
    row = _move(conn, "a", mode="", to_kind="completed", to_name="Completed", from_kind="in_progress", from_name="In Progress")
    assert row["status"] == "done" and row["completed_at"]
    row = _move(conn, "a", mode="", to_kind="date", to_name="Later", from_kind="completed", from_name="Completed")
    assert row["status"] == "active" and row["due_at"] == "2026-12-20"


def test_completing_a_recurring_task_records_today(conn):
    _task(conn, "a", recurrence="FREQ=DAILY")
    _move(conn, "a", mode="", to_kind="completed", to_name="Completed", from_kind="unassigned", from_name="No date")
    assert db.get_task_completion(conn, "a", TODAY)


def test_tag_sections_swap_the_tag(conn):
    _tag(conn, "Work", "Reports")
    _tag(conn, "Work", "Meetings")
    _task(conn, "a")
    tags.set_object_tags(conn, "task", "a", ["Reports"])
    _move(conn, "a", mode="tag", to_kind="label", to_name="Meetings", from_kind="label", from_name="Reports")
    assert tags.tags_for_object(conn, "task", "a") == ["Meetings"]
    _move(conn, "a", mode="tag", to_kind="unassigned", to_name="No tag", from_kind="label", from_name="Meetings")
    assert tags.tags_for_object(conn, "task", "a") == []


def test_space_sections_set_the_space_unless_its_tags_say_otherwise(conn):
    _tag(conn, "Work", "Reports")
    db.ensure_group(conn, "Home")
    _task(conn, "a")
    _move(conn, "a", mode="space", to_kind="label", to_name="Home", from_kind="unassigned", from_name="No space")
    assert tags.item_space(conn, "task", "a") == "Home"
    _move(conn, "a", mode="space", to_kind="unassigned", to_name="No space", from_kind="label", from_name="Home")
    assert tags.item_space(conn, "task", "a") is None
    tags.set_object_tags(conn, "task", "a", ["Reports"])
    with pytest.raises(task_moves.MoveError):
        _move(conn, "a", mode="space", to_kind="label", to_name="Home", from_kind="label", from_name="Work")


def test_move_route_reports_a_refused_drop(tmp_path, monkeypatch):
    """The route answers 400 with the reason, which the page shows as a toast."""
    from fastapi.testclient import TestClient
    from src.main import create_app
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        resp = c.post("/tasks/missing/move", json={"to_kind": "date", "to_name": "Today"})
        assert resp.status_code == 400 and resp.json()["error"]
