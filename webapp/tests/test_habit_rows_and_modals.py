"""Tests for the 2026-08-29 Habits UI rework (direct feedback):

  1. The Habits group's row (_habit_row.html): the streak's `repeat` icon
     is gone, and the Scheduled/Due columns are swapped back so Scheduled
     shows the streak (plain text) and Due shows the habit's cadence
     ("Daily"/"Weekly"/...) instead of a second streak readout.
  2. Recurrence displays as "Daily"/"Weekly"/etc, never the raw
     "FREQ=DAILY" a task's `recurrence` column stores.
  3. A habit-tracked task's edit/view modals are dedicated templates
     (habit_task_form.html/habit_task_detail.html) with no label dropdown,
     status dropdown, due date, or start date -- and the edit modal gained
     a Work sessions card; the view modal gained a non-interactive
     heatmap.
  4. The standalone Habit entity's edit modal (habit_form.html) dropped
     its Labels chip multiselect (tags are preserved via hidden inputs,
     not user-editable there anymore), and its view modal's heatmap
     (_habit_detail_body.html) is non-interactive too.
  5. A habit-tracked recurring task's work sessions persist on the Week
     view's "Unscheduled work" panel until its own period's requirement
     is met (daily: 7 dated sessions in the displayed week; weekly/
     monthly: just 1) -- db.habit_work_sessions_status and
     routers/calendar.py::week_view.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from cd_tags import tag
from starlette.requests import Request

from src import db, habit_heatmap
from src.routers import calendar as calendar_router
from src.routers import tasks as tasks_router

_MONDAY = "2026-08-17"  # a real Monday


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _seed_task(conn, uid, tags=None, **overrides):
    row = {
        "uid": uid,
        "title": uid,
        "description": "",
        "status": "active",
        "tags": tags or [],
        "target_per_day": 1,
        "created_at": _now(),
    }
    row.update(overrides)
    db.upsert_task(conn, row)
    return db.get_task(conn, uid)


def _request(path, query_string=b""):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "query_string": query_string,
            "scheme": "http",
            "server": ("testserver", 80),
            "root_path": "",
            "headers": [],
        }
    )


class TestRecurrenceLabel:
    def test_daily(self):
        assert habit_heatmap.recurrence_label("FREQ=DAILY") == "Daily"

    def test_weekly_with_interval_is_still_weekly(self):
        assert habit_heatmap.recurrence_label("FREQ=WEEKLY;INTERVAL=2") == "Weekly"

    def test_monthly(self):
        assert habit_heatmap.recurrence_label("FREQ=MONTHLY") == "Monthly"

    def test_yearly(self):
        assert habit_heatmap.recurrence_label("FREQ=YEARLY") == "Yearly"

    def test_no_freq_at_all_is_custom(self):
        assert habit_heatmap.recurrence_label("COUNT=5") == "Custom"

    def test_interval_qualifier_still_resolves_to_its_freq_bucket(self):
        assert habit_heatmap.recurrence_label("FREQ=DAILY;BYDAY=MO,WE") == "Daily"

    def test_blank_is_custom(self):
        assert habit_heatmap.recurrence_label("") == "Custom"
        assert habit_heatmap.recurrence_label(None) == "Custom"


class TestHabitTaskEditModal:
    def test_uses_dedicated_template_no_label_status_due_start(self, conn):
        _seed_task(conn, "h1", is_habit=1, title="Meditate", recurrence="FREQ=DAILY")
        resp = tasks_router.edit_task_form("h1", _request("/tasks/h1/edit"), conn=conn)
        body = resp.body.decode()
        assert 'name="due_at"' not in body
        assert 'name="start_at"' not in body
        assert 'name="status"' not in body
        assert 'data-ms-label="labels"' not in body
        assert 'data-ms-label="status"' not in body
        # still has the habit-relevant fields
        assert 'name="habit_repeat"' in body  # 2026-09-26: "How often" replaces the raw recurrence picker
        assert 'name="target_per_day"' in body


    def test_plain_task_still_uses_generic_form(self, conn):
        _seed_task(conn, "p1", title="Plain task")
        resp = tasks_router.edit_task_form("p1", _request("/tasks/p1/edit"), conn=conn)
        body = resp.body.decode()
        assert 'name="due_at"' in body
        assert 'name="status"' in body


class TestHabitTaskViewModal:
    def test_uses_dedicated_template_with_heatmap(self, conn):
        _seed_task(conn, "h1", is_habit=1, title="Meditate", recurrence="FREQ=DAILY")
        resp = tasks_router.task_detail("h1", _request("/tasks/h1"), conn=conn)
        body = resp.body.decode()
        assert "heatmap-grid" in body
        assert "Daily" in body

    def test_heatmap_is_clickable(self, conn):
        # 2026-09-25 (Peter): the view modal's heatmap is clickable again,
        # reversing the 2026-08-29 view-only call -- see test_habit_detail.py
        # for the amount-popup and period-habit cases.
        _seed_task(conn, "h1", is_habit=1, title="Meditate", recurrence="FREQ=DAILY")
        resp = tasks_router.task_detail("h1", _request("/tasks/h1"), conn=conn)
        body = resp.body.decode()
        assert 'class="heatmap-cell-form" data-modal-keep-open data-cc-change="task"' in body

    def test_no_status_due_start_meta(self, conn):
        _seed_task(conn, "h1", is_habit=1, title="Meditate", recurrence="FREQ=DAILY")
        resp = tasks_router.task_detail("h1", _request("/tasks/h1"), conn=conn)
        body = resp.body.decode()
        assert "detail-meta-label\">Status" not in body
        assert "detail-meta-label\">Due" not in body
        assert "detail-meta-label\">Start" not in body

    def test_plain_recurring_task_still_uses_generic_detail(self, conn):
        _seed_task(conn, "p1", title="Plain recurring", recurrence="FREQ=DAILY")
        resp = tasks_router.task_detail("p1", _request("/tasks/p1"), conn=conn)
        body = resp.body.decode()
        assert tag(body, "cd-row", label="Status")


class TestHabitWorkSessionsOnWeekView:
    def test_habit_task_appears_on_unscheduled_panel(self, conn):
        _seed_task(conn, "h1", is_habit=1, title="Meditate", recurrence="FREQ=DAILY")
        body = calendar_router.week_view(
            _request("/calendar/week", query_string=f"date_={_MONDAY}".encode()), date_=_MONDAY, conn=conn
        ).body.decode()
        assert "Meditate" in body


