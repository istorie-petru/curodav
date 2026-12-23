"""1.6 ("Manual recurrence exceptions") -- router-level coverage on top of
test_recurrence_expand.py's pure-logic tests. Covers: db.py's
event_occurrence_overrides accessors, the three /events/{uid}/occurrences/*
routes, event_detail rendering the "This occurrence" card, and calendar
week_view actually reflecting a cancel/move end to end.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from cd_tags import tag
from starlette.requests import Request

from src import db
from src.routers import calendar as calendar_router


@pytest.fixture()
def conn(tmp_path):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path) as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request(path="/calendar"):
    return Request({
        "type": "http", "method": "GET", "path": path, "query_string": b"",
        "scheme": "http", "server": ("t", 80), "root_path": "", "headers": [],
    })


def _seed_recurring_event(conn, uid="e1"):
    """A legacy repeating event (a master row with an RRULE): what imports and unreadable rules still look like."""
    db.upsert_event(conn, {
        "uid": uid, "title": "Class", "description": "", "start_at": "2026-09-01T10:00", "end_at": "2026-09-01T12:00",
        "all_day": False, "status": "active", "recurrence": "FREQ=WEEKLY;UNTIL=2026-09-22", "tags": [],
        "created_at": _now(), "updated_at": _now(),
    })
    return uid


class TestListEventsIncludesFarFutureRecurringOccurrences:
    """Regression test for the db.list_events bug found while building this
    feature (see that function's own comment): a recurring event's own
    literal start_at/end_at only anchor its first occurrence, so the
    date-range query must never exclude a recurring row just because that
    literal anchor predates the queried window -- recurrence_expand.py is
    what actually decides whether it produces any occurrence inside it."""

    def test_recurring_event_is_returned_for_a_window_long_after_its_own_end_at(self, conn):
        db.upsert_event(conn, {
            "uid": "e1", "title": "Weekly", "description": "", "status": "active", "all_day": False,
            "start_at": "2026-01-05T10:00:00", "end_at": "2026-01-05T11:00:00",
            "recurrence": "FREQ=WEEKLY;UNTIL=2026-12-20",
            "created_at": _now(), "updated_at": _now(),
        })
        # A window many months past the event's own literal end_at.
        events = db.list_events(conn, start="2026-09-07", end="2026-09-13T23:59:59")
        assert any(e["uid"] == "e1" for e in events)

    def test_non_recurring_event_still_respects_the_date_window(self, conn):
        db.upsert_event(conn, {
            "uid": "e1", "title": "One-off", "description": "", "status": "active", "all_day": False,
            "start_at": "2026-01-05T10:00:00", "end_at": "2026-01-05T11:00:00",
            "created_at": _now(), "updated_at": _now(),
        })
        events = db.list_events(conn, start="2026-09-07", end="2026-09-13T23:59:59")
        assert events == []


class TestOverrideAccessors:
    def test_upsert_and_list_by_master(self, conn):
        uid = db.upsert_event_occurrence_override(conn, {
            "master_uid": "e1", "occurrence_date": "2026-09-08T10:00:00", "cancelled": True,
            "created_at": _now(), "updated_at": _now(),
        })
        overrides = db.list_event_occurrence_overrides(conn, "e1")
        assert len(overrides) == 1
        assert overrides[0]["uid"] == uid
        assert overrides[0]["cancelled"] == 1

    def test_upsert_is_idempotent_per_master_and_occurrence(self, conn):
        row = {"master_uid": "e1", "occurrence_date": "2026-09-08T10:00:00", "cancelled": True, "created_at": _now(), "updated_at": _now()}
        db.upsert_event_occurrence_override(conn, row)
        db.upsert_event_occurrence_override(conn, dict(row, cancelled=False, start_at="2026-09-09T14:00:00"))
        overrides = db.list_event_occurrence_overrides(conn, "e1")
        assert len(overrides) == 1
        assert overrides[0]["cancelled"] == 0
        assert overrides[0]["start_at"] == "2026-09-09T14:00:00"

    def test_delete_restores_the_occurrence(self, conn):
        db.upsert_event_occurrence_override(conn, {
            "master_uid": "e1", "occurrence_date": "2026-09-08T10:00:00", "cancelled": True,
            "created_at": _now(), "updated_at": _now(),
        })
        db.delete_event_occurrence_override(conn, "e1", "2026-09-08T10:00:00")
        assert db.list_event_occurrence_overrides(conn, "e1") == []

    def test_deleting_the_master_event_cascades_overrides(self, conn):
        uid = _seed_recurring_event(conn)
        db.upsert_event_occurrence_override(conn, {
            "master_uid": uid, "occurrence_date": "2026-09-08T10:00:00", "cancelled": True,
            "created_at": _now(), "updated_at": _now(),
        })
        db.delete_event(conn, uid)
        assert db.list_event_occurrence_overrides(conn, uid) == []

    def test_list_by_master_groups_correctly(self, conn):
        db.upsert_event_occurrence_override(conn, {"master_uid": "e1", "occurrence_date": "2026-09-08T10:00:00", "cancelled": True, "created_at": _now(), "updated_at": _now()})
        db.upsert_event_occurrence_override(conn, {"master_uid": "e2", "occurrence_date": "2026-09-09T10:00:00", "cancelled": True, "created_at": _now(), "updated_at": _now()})
        by_master = db.list_event_occurrence_overrides_by_master(conn)
        assert set(by_master) == {"e1", "e2"}


class TestOccurrenceRoutes:
    def test_cancel_route_creates_an_override(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.cancel_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        overrides = db.list_event_occurrence_overrides(conn, uid)
        assert len(overrides) == 1
        assert overrides[0]["cancelled"] == 1

    def test_move_route_creates_an_override_with_new_time(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.move_occurrence(
            uid, occurrence_date="2026-09-08T10:00:00", start_at="2026-09-09T14:00:00",
            end_at="2026-09-09T16:00:00", title="", location="", conn=conn,
        )
        overrides = db.list_event_occurrence_overrides(conn, uid)
        assert overrides[0]["cancelled"] == 0
        assert overrides[0]["start_at"] == "2026-09-09T14:00:00"

    def test_restore_route_removes_the_override(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.cancel_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        calendar_router.restore_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        assert db.list_event_occurrence_overrides(conn, uid) == []


class TestEventDetailOccurrenceCard:
    def test_no_occurrence_date_hides_the_card(self, conn):
        uid = _seed_recurring_event(conn)
        resp = calendar_router.event_detail(uid, _request(f"/events/{uid}"), occurrence_date=None, conn=conn)
        assert "This occurrence" not in resp.body.decode()

    def test_view_only_shows_the_occurrence_state(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.cancel_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        body = calendar_router.event_detail(
            uid, _request(f"/events/{uid}"), occurrence_date="2026-09-08T10:00:00", conn=conn,
        ).body.decode()
        assert "This occurrence" in body and "Cancelled" in body
        assert "Cancel this occurrence" not in body and "Restore to series" not in body
        assert 'name="occurrence_date" value="2026-09-08T10:00:00"' in body  # this occurrence's own date and time edit in the view

    def test_the_edit_form_offers_the_occurrence_date_and_time_instead_of_buttons(self, conn):
        uid = _seed_recurring_event(conn)
        body = calendar_router.edit_event_form(
            uid, _request(f"/events/{uid}/edit"), occurrence_date="2026-09-08T10:00:00", conn=conn,
        ).body.decode()
        assert "This occurrence" in body and tag(body, "cd-date-time-field", name="occ_start_at")["value"] == "2026-09-08T10:00"
        assert "Cancel this occurrence" not in body and "Move this occurrence" not in body and "Restore to series" not in body

    def test_a_moved_occurrence_shows_its_new_time(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.move_occurrence(uid, occurrence_date="2026-09-08T10:00:00", start_at="2026-09-09T14:00:00",
                                        end_at="2026-09-09T16:00:00", title="", location="", conn=conn)
        body = calendar_router.edit_event_form(
            uid, _request(f"/events/{uid}/edit"), occurrence_date="2026-09-08T10:00:00", conn=conn,
        ).body.decode()
        assert tag(body, "cd-date-time-field", name="occ_start_at")["value"] == "2026-09-09T14:00"


class TestSavingTheOccurrenceTimes:
    def _save(self, conn, uid, start, end, initial=("2026-09-08T10:00", "")):
        calendar_router.apply_occurrence_times(
            conn, uid, "2026-09-08T10:00:00", initial, (start, end), ("2026-09-08T10:00", ""))

    def test_a_changed_time_moves_only_that_occurrence(self, conn):
        uid = _seed_recurring_event(conn)
        self._save(conn, uid, "2026-09-09T14:00", "2026-09-09T15:00")
        [override] = db.list_event_occurrence_overrides(conn, uid)
        assert override["cancelled"] == 0 and override["start_at"] == "2026-09-09T14:00"

    def test_setting_the_series_time_again_removes_the_move(self, conn):
        uid = _seed_recurring_event(conn)
        self._save(conn, uid, "2026-09-09T14:00", "")
        self._save(conn, uid, "2026-09-08T10:00", "", initial=("2026-09-09T14:00", ""))
        assert db.list_event_occurrence_overrides(conn, uid) == []

    def test_an_untouched_occurrence_keeps_a_cancelled_state(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.cancel_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        self._save(conn, uid, "2026-09-08T10:00", "")
        assert db.list_event_occurrence_overrides(conn, uid)[0]["cancelled"] == 1


class TestEventFormLayoutAndFormat:
    def test_the_format_dropdown_has_no_weekend_options(self, conn):
        uid = _seed_recurring_event(conn)
        body = calendar_router.edit_event_form(uid, _request(f"/events/{uid}/edit"), conn=conn).body.decode()
        assert 'name="weekends"' in body and 'name="exclude_saturday"' not in body


class TestWeekViewReflectsOverrides:
    def test_cancelled_occurrence_does_not_render_in_its_original_week(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.cancel_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        resp = calendar_router.week_view(_request("/calendar/week"), date_="2026-09-07", conn=conn)
        assert "Class" not in resp.body.decode()

    def test_moved_occurrence_renders_in_its_new_week(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.move_occurrence(
            uid, occurrence_date="2026-09-08T10:00:00", start_at="2026-09-30T14:00:00",
            end_at="2026-09-30T16:00:00", title="Moved class", location="", conn=conn,
        )
        # Original week (Sep 7-13): no occurrence anymore.
        resp_old = calendar_router.week_view(_request("/calendar/week"), date_="2026-09-07", conn=conn)
        assert "Moved class" not in resp_old.body.decode()
        # New week (Sep 28-Oct 4), well past the master's own literal
        # start_at/end_at: the moved occurrence still shows up, renamed --
        # regression coverage for the db.list_events date-filter bug this
        # test uncovered (see that function's own comment).
        resp_new = calendar_router.week_view(_request("/calendar/week"), date_="2026-09-28", conn=conn)
        assert "Moved class" in resp_new.body.decode()


class TestRestoringACancelledOccurrence:
    def test_the_event_lists_its_cancelled_occurrences_with_restore(self, conn):
        uid = _seed_recurring_event(conn)
        calendar_router.cancel_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        body = calendar_router.event_detail(uid, _request(f"/events/{uid}"), occurrence_date=None, conn=conn).body.decode()
        assert "Cancelled occurrences" in body and f'action="/events/{uid}/occurrences/restore"' in body
        calendar_router.restore_occurrence(uid, occurrence_date="2026-09-08T10:00:00", x_requested_with=None, conn=conn)
        assert "Cancelled occurrences" not in calendar_router.event_detail(uid, _request(f"/events/{uid}"), occurrence_date=None, conn=conn).body.decode()
