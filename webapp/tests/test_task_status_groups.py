"""Protects the Tasks list grouping: tasks In Progress and Waiting each get their own section ahead of the date sections,
so the user sees what is moving and what is blocked at a glance. Helps the next developer touching _build_task_groups."""
from src.routers.tasks import _build_task_groups


def _task(uid, status, due=None):
    return {"uid": uid, "status": status, "due_at": due, "tag_items": [], "updated_at": ""}


def test_in_progress_and_waiting_lead_in_their_own_groups():
    tasks = [_task("a", "active", "2026-12-07"), _task("b", "waiting"), _task("c", "in_progress", "2026-12-01")]
    groups = _build_task_groups(None, tasks, [_task("d", "done")], "", "2026-12-06")
    assert [g["name"] for g in groups] == ["In Progress", "Waiting", "This week", "Completed"]
    assert [t["uid"] for t in groups[0]["tasks"]] == ["c"]
    assert [t["uid"] for t in groups[1]["tasks"]] == ["b"]


def test_no_status_groups_when_nothing_is_waiting_or_in_progress():
    groups = _build_task_groups(None, [_task("a", "active")], [], "none", "2026-12-06")
    assert [g["kind"] for g in groups] == ["plain"]
