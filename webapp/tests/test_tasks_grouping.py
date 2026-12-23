"""The Tasks list's grouping: by default sections by due date (Overdue, Today, This week, Later, No date) with a task
appearing once; `space` or `tag` gives one section per space or tag, `none` one plain list. Completed is always last."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from starlette.requests import Request

from src import db, tags
from src.routers import tasks as tasks_router


@pytest.fixture()
def conn(tmp_path):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path) as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request(query_string=b""):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/tasks",
            "query_string": query_string,
            "scheme": "http",
            "server": ("testserver", 80),
            "root_path": "",
            "headers": [],
        }
    )


def _task(conn, uid, tags=None, status="active", due_at=None, title=None):
    db.upsert_task(
        conn,
        {
            "uid": uid, "title": title or uid, "description": "", "status": status,
            "tags": tags or [], "created_at": _now(), "due_at": due_at,
        },
    )


def _shelf_tag(conn, shelf, name):
    """A tag `name` on shelf `shelf`."""
    db.ensure_group(conn, shelf)
    db.upsert_label_config(conn, {"name": name, "label_group": shelf})


def _tagged(conn, uid, names, **kw):
    _task(conn, uid, tags=[], **kw)
    tags.set_object_tags(conn, "task", uid, names)


def _group(groups, kind, name=None):
    for g in groups:
        if g["kind"] == kind and (name is None or g["name"] == name):
            return g
    raise AssertionError(f"no group kind={kind} name={name} in {[ (g['kind'], g['name']) for g in groups ]}")


def _groups(conn, group=""):
    return tasks_router.list_tasks(_request(), group=group, conn=conn).context["groups"]


def _day(offset):
    from src import clock
    return (clock.today() + timedelta(days=offset)).isoformat()


class TestDateSections:
    def test_tasks_fall_into_their_section_in_fixed_order(self, conn):
        for uid, off in (("late", -2), ("now", 0), ("soon", 3), ("far", 30)):
            _task(conn, uid, due_at=_day(off))
        _task(conn, "undated")
        _task(conn, "fin", status="done")
        groups = _groups(conn)
        assert [g["name"] for g in groups] == ["Overdue", "Today", "This week", "Later", "No date", "Completed"]
        assert [[t["uid"] for t in g["tasks"]] for g in groups] == [["late"], ["now"], ["soon"], ["far"], ["undated"], ["fin"]]

    def test_a_task_with_two_tags_appears_once(self, conn):
        _shelf_tag(conn, "Work", "Client A")
        _shelf_tag(conn, "Work", "Client B")
        _tagged(conn, "t1", ["Client A", "Client B"], due_at=_day(0))
        assert [t["uid"] for g in _groups(conn) for t in g["tasks"]] == ["t1"]

    def test_empty_sections_are_left_out(self, conn):
        _task(conn, "a", due_at=_day(0))
        assert [g["name"] for g in _groups(conn)] == ["Today"]

    def test_a_section_is_due_date_ascending(self, conn):
        for uid, off in (("z", 3), ("a", 1), ("m", 2)):
            _task(conn, uid, due_at=_day(off))
        assert [t["uid"] for t in _groups(conn)[0]["tasks"]] == ["a", "m", "z"]


class TestSpaceAndTagSections:
    def test_spaces_then_untagged_then_completed(self, conn):
        _shelf_tag(conn, "Home", "Chores")
        _tagged(conn, "a1", ["Chores"])
        _task(conn, "loose1", tags=[])
        _tagged(conn, "done1", ["Chores"], status="done")
        assert [g["kind"] for g in _groups(conn, "space")] == ["label", "unassigned", "completed"]

    def test_spaces_are_alphabetical_case_insensitive(self, conn):
        for shelf in ("banana", "Apple", "cherry"):
            _shelf_tag(conn, shelf, shelf)
            _tagged(conn, shelf, [shelf])
        assert [g["name"] for g in _groups(conn, "space")] == ["Apple", "banana", "cherry"]

    def test_two_tags_on_one_shelf_list_the_task_once(self, conn):
        _shelf_tag(conn, "Work", "Client A")
        _shelf_tag(conn, "Work", "Client B")
        _tagged(conn, "t1", ["Client A", "Client B"])
        work = _group(_groups(conn, "space"), "label", "Work")
        assert [t["uid"] for t in work["tasks"]] == ["t1"]

    def test_by_tag_a_task_with_two_tags_appears_in_both_sections(self, conn):
        _shelf_tag(conn, "Work", "Client A")
        _shelf_tag(conn, "Work", "Client B")
        _tagged(conn, "t1", ["Client A", "Client B"])
        assert [g["name"] for g in _groups(conn, "tag")] == ["Client A", "Client B"]

    def test_a_task_with_a_space_and_no_tag_sits_in_its_space(self, conn):
        _shelf_tag(conn, "Work", "Client A")
        _tagged(conn, "t1", ["Client A"])
        db.delete_label_config(conn, "Client A")
        assert [g["name"] for g in _groups(conn, "space")] == ["Work"]


class TestPlainList:
    def test_none_gives_one_list_without_headings(self, conn):
        _task(conn, "a", due_at=_day(0))
        _task(conn, "b")
        groups = _groups(conn, "none")
        assert [g["kind"] for g in groups] == ["plain"]
        assert [t["uid"] for t in groups[0]["tasks"]] == ["a", "b"]
        body = tasks_router.list_tasks(_request(), group="none", conn=conn).body.decode()
        assert 'class="section-row' not in body


class TestCompletedGroup:
    def test_completed_tasks_pulled_out_of_their_section(self, conn):
        _task(conn, "open", due_at=_day(0))
        _task(conn, "done", status="done")
        _task(conn, "loose_done", status="archived")
        groups = _groups(conn)
        assert {t["uid"] for t in _group(groups, "date", "Today")["tasks"]} == {"open"}
        assert {t["uid"] for t in _group(groups, "completed")["tasks"]} == {"done", "loose_done"}

    def test_completed_group_is_most_recent_first(self, conn):
        for uid, stamp in (("old", "2026-01-01T00:00:00+00:00"), ("new", "2026-06-01T00:00:00+00:00")):
            db.upsert_task(conn, {"uid": uid, "title": uid, "description": "", "status": "done",
                                  "tags": [], "created_at": _now(), "updated_at": stamp})
        assert [t["uid"] for t in _group(_groups(conn), "completed")["tasks"]] == ["new", "old"]


class TestLateDates:
    def test_only_a_late_open_task_shows_its_date_in_red(self, conn):
        from src import clock
        today = clock.today()
        for uid, days in (("late", -3), ("tomorrow", 1)):
            _task(conn, uid, due_at=(today + timedelta(days=days)).isoformat())
        _task(conn, "done", due_at=(today - timedelta(days=3)).isoformat(), status="done")
        html = tasks_router.list_tasks(_request(), conn=conn).body.decode()
        date = lambda uid: re.search(rf'data-uid="{uid}".*?<span class="(task-row-date[^"]*)"', html, re.S).group(1)
        assert date("late") == "task-row-date is-late"
        assert date("tomorrow") == "task-row-date" and date("done") == "task-row-date"
        assert "task-row-flag" not in html


class TestGroupPages:
    """OR-1: a long group shows its first page; region=group brings the rest of that group only."""

    def test_a_long_group_shows_one_page_then_loads_the_rest(self, conn, monkeypatch):
        monkeypatch.setattr(tasks_router, "GROUP_PAGE", 3)
        for i in range(7):
            _task(conn, f"t{i}", title=f"Task {i}")
        _task(conn, "late", due_at=_day(-2))
        page = tasks_router.list_tasks(_request(), group="", conn=conn)
        nodate = _group(page.context["groups"], "unassigned", "No date")
        assert len(nodate["tasks"]) == 3 and nodate["more"] == 4
        assert _group(page.context["groups"], "date", "Overdue")["more"] == 0
        rest = tasks_router.tasks_regions(_request(), region="group", kind="unassigned", name="No date", offset=3, conn=conn).body.decode()
        assert rest.count("data-task-check") == 3 and 'data-offset="6"' in rest
        last = tasks_router.tasks_regions(_request(), region="group", kind="unassigned", name="No date", offset=6, conn=conn).body.decode()
        assert last.count("data-task-check") == 1 and "data-task-more" not in last
        assert tasks_router.tasks_regions(_request(), region="group", kind="label", name="Gone", offset=0, conn=conn).body == b""
