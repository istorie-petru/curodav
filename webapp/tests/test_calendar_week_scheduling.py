"""Acceptance tests for the merged Week view's scheduling affordances
(`routers/calendar.py::week_view`, `GET /calendar/week`): the former
standalone "Timetable" sub-view (1.7/1.9) folded directly into Week (1.9 side
work, direct feedback: "merge the calendar's week view with the timetable
view"). One grid, both capabilities at once -- ordinary events stay fully
interactive (drag-to-move/resize, drag-to-create on empty space, both via
static/calendar.js) AND every work-allocation event renders prominently with
its own move/resize/delete (block only) via static/project_calendar.js, plus
the "Unscheduled work" sidebar (now collapsible) that drags a task onto the
grid to schedule it. The create/move/delete allocation endpoints live at
/calendar/week/allocations... and redirect back to /calendar/week. Same
direct-router-call convention as test_week_planning.py. Formerly
test_calendar_timetable.py, testing the since-removed timetable_view/
calendar_timetable.html."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from starlette.requests import Request

from src import db
from src.routers import calendar as calendar_router

_MONDAY = "2026-08-17"  # a real Monday
_STATIC_DIR = Path(__file__).resolve().parent.parent / "src" / "static"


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
            "path": "/calendar/week",
            "query_string": query_string,
            "scheme": "http",
            "server": ("testserver", 80),
            "root_path": "",
            "headers": [],
        }
    )


def _task(conn, uid, tags=None, status="active", **overrides):
    row = {
        "uid": uid, "title": uid, "description": "", "status": status,
        "tags": tags or [], "created_at": _now(),
    }
    row.update(overrides)
    db.upsert_task(conn, row)
    return db.get_task(conn, uid)


def _project(conn, name):
    db.upsert_label_config(
        conn, {"name": name, "is_project": 1, "start_date": "2026-08-01", "end_date": "2026-09-01", "created_at": _now()}
    )


class TestWeekViewRoute:

    def test_open_task_with_no_allocation_is_not_unscheduled(self, conn):
        # audit-fixes-2.1.md (2026-09-10, direct bug report): a task with
        # zero work sessions at all used to still show up on this panel
        # (with a bare "0" pill) -- there's nothing to place yet, so it
        # shouldn't appear until the task actually has an undated session
        # (see test_task_with_undated_session_stays_on_unscheduled_panel
        # below for that case).
        _task(conn, "t1", title="Research")
        body = calendar_router.week_view(_request(), conn=conn).body.decode()
        assert 'data-task-uid="t1"' not in body


    def test_completed_task_never_appears_unscheduled(self, conn):
        _task(conn, "t1", title="Done thing", status="done")
        body = calendar_router.week_view(_request(), conn=conn).body.decode()
        assert "Done thing" not in body


    def test_ordinary_event_renders_fully_interactive_not_subdued(self, conn):
        """The merged Week view is the ordinary Calendar grid FIRST -- an
        ordinary event stays a plain, fully interactive `.time-event`
        (draggable/clickable via calendar.js), unlike the old Timetable
        sub-view where it was a read-only `.context-event`."""
        db.upsert_event(
            conn,
            {
                "uid": "e-plain", "title": "Ordinary meeting", "description": "",
                "start_at": f"{_MONDAY}T12:00:00", "end_at": f"{_MONDAY}T13:00:00",
                "all_day": False, "status": "active", "tags": [],
                "created_at": _now(), "updated_at": _now(),
            },
        )
        body = calendar_router.week_view(
            _request(query_string=f"date_={_MONDAY}".encode()), date_=_MONDAY, conn=conn
        ).body.decode()
        assert "context-event" not in body
        assert "Ordinary meeting" in body
        assert 'href="/events/e-plain"' in body

    def test_label_filter_applies_to_events(self, conn):
        db.upsert_event(
            conn,
            {
                "uid": "e-a", "title": "Blue meeting", "description": "",
                "start_at": f"{_MONDAY}T12:00:00", "end_at": f"{_MONDAY}T13:00:00",
                "all_day": False, "status": "active", "tags": ["work"],
                "created_at": _now(), "updated_at": _now(),
            },
        )
        db.upsert_event(
            conn,
            {
                "uid": "e-b", "title": "Personal thing", "description": "",
                "start_at": f"{_MONDAY}T14:00:00", "end_at": f"{_MONDAY}T15:00:00",
                "all_day": False, "status": "active", "tags": ["personal"],
                "created_at": _now(), "updated_at": _now(),
            },
        )
        body = calendar_router.week_view(
            _request(query_string=f"date_={_MONDAY}&label=work".encode()), date_=_MONDAY, label="work", conn=conn
        ).body.decode()
        assert "Blue meeting" in body
        assert "Personal thing" not in body


    def test_no_separate_timetable_link_in_subnav(self, conn):
        body = calendar_router.week_view(_request(), conn=conn).body.decode()
        assert ">Timetable<" not in body
        assert "/calendar/timetable" not in body


class TestPlannerHeaderButtons:
    """2026-09-27 direct feedback reverted item 11's mockup header row --
    "+ New Task" was redundant with the sidebar's own global quick-add, and
    the header's second panel-collapse trigger was redundant with the
    panel's own toggle button. Planner's narrow header goes back to just
    prev/next/label-filter (calendar_week.html)."""

    def test_no_new_task_button_in_header(self, conn):
        """The sidebar's own global "+ New" still opens the same quick-add
        modal at this href (base.html) -- only the header's OWN redundant
        copy of that link, labeled "New Task", is what's gone."""
        body = calendar_router.week_view(_request(), conn=conn).body.decode()
        assert "New Task" not in body

    def test_panel_has_no_toggle_of_its_own(self, conn):
        body = calendar_router.week_view(_request(), conn=conn).body.decode()
        assert "unscheduled-panel-toggle" not in body


class TestUnscheduledPanelHeaderCountAndSearch:
    """Item 11 redesign: an item-count badge joins the panel's existing
    collapse toggle in its header. (The client-side search box this class
    name still references was added in that same redesign and removed
    2026-09-28, direct feedback -- see test_search_box_removed below.)"""


    def test_search_box_removed(self, conn):
        """2026-09-28 direct feedback ("remove unscheduled-search"): the
        panel header's search box and its dedicated JS are gone outright,
        not just hidden -- the header is back to title+count and the
        collapse toggle only."""
        body = calendar_router.week_view(_request(), conn=conn).body.decode()
        assert 'id="unscheduled-search"' not in body
        # Checks the actual <script> reference, not prose -- the removal's
        # own history comments (this file's docstring above, style.css,
        # _calendar_week_grid.html) still mention the retired filename by
        # name, which a blanket substring check would trip on.
        assert 'src="/static/unscheduled_panel_search.js' not in body


class TestTimetableRedirect:
    def test_old_timetable_link_redirects_to_week(self, conn):
        resp = calendar_router.timetable_view_redirect()
        assert resp.status_code == 303
        assert resp.headers["location"] == "/calendar/week"

    def test_redirect_preserves_date_and_label(self, conn):
        resp = calendar_router.timetable_view_redirect(date_=_MONDAY, label="work")
        assert resp.status_code == 303
        assert resp.headers["location"] == f"/calendar/week?date_={_MONDAY}&label=work"


class TestWeekGridAsyncCrud:
    """async-CRUD (features/async-crud.md) for the merged Week grid: the
    work-allocation create/move/delete endpoints stay dual-mode -- plain 303
    redirect to /calendar/week without the fetch header (no-JS forms keep
    working), JSON when `X-Requested-With: fetch` (project_calendar.js now
    POSTs through ccApi instead of submitting a hidden form), so a drag no
    longer reloads the page. And `GET /calendar/regions?region=week` renders
    the #week-grid fragment async_calendar.js swaps in after such a change."""


    def test_week_region_renders_the_week_grid_fragment(self, conn):
        _task(conn, "t1", title="Research")
        resp = calendar_router.calendar_regions(_request(query_string=b"region=week&date_=" + _MONDAY.encode()), region="week", date_=_MONDAY, conn=conn)
        body = resp.body.decode()
        assert 'id="week-grid"' in body
        assert 'id="unscheduled-panel"' in body
        assert 'time-col calendar-create-col project-calendar-col' in body
