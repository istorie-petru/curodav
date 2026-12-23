"""Tests for "Event format for simple events" (plans/open.md, small,
2026-08-15): `_event_form_fields.html` gained a Format field (In person /
Online) that reveals only Location or only Meeting URL, instead of always
showing both. Format has no backing column -- it's derived from which of
`events.location`/`events.meeting_url` already has a value, so these tests
check the rendered markup (which radio is `checked`, which field carries
the hidden-by-default class) rather than any new DB field. The actual
show/hide is plain CSS (style.css's `#event-form:has(...)` rules); the
value-clearing-on-switch behavior lives in static/event_format_toggle.js
and is covered structurally alongside sw.js's precache list in
test_pwa_shell.py's convention, plus a source-shape check here.

2026-09-03 direct feedback (Format toggle read as "cramped between icons
and text... no clear 'not one of these' state"): the control is now built
on the app's existing tile/card picker pattern (.tile-select/.tile-option)
instead of the cramped .segmented/.seg-btn pill row, and "neither picked"
is now a real, explicitly-selectable third radio (`event_format_none`)
rather than just both other radios sitting unchecked. The original two
ids/wrapper class are unchanged so the pre-existing tests below (written
against `.segmented`/`.seg-btn`-era markup, but only ever asserting id
strings and `checked`/not-`checked`, never the class names) still hold.

2026-09-26 (Peter): rebuilt again on the app's shared single-select
dropdown (_widget_list_multiselect.html, ms_mode="single") instead of the
tile/card picker -- same pattern the habit form's Kind/How often fields
use. The three ids are passed through via the macro's new `it.id` support
(added for this), so every pre-existing test below still holds unchanged.
Format also gains a half-width state (grid-column:span 1) once In
person/Online reveals its Location/Meeting URL follow-up, same rule the
habit form's How often/Daily goal fields use -- new coverage in
TestFormatFieldIsNowADropdown/TestFormatFieldCss below.

2026-11-30 (István): the event's view has no Format choice any more. Its Where row is one box: a link becomes the meeting
link and anything else the place (TestWhereBox). Quick add keeps its Format field.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from starlette.requests import Request

from src import db
from src.routers import calendar as calendar_router

_STATIC_DIR = Path(__file__).resolve().parents[1] / "src" / "static"
_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "src" / "templates"


@pytest.fixture()
def conn(tmp_path):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path) as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request(path="/"):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "query_string": b"",
            "scheme": "http",
            "server": ("testserver", 80),
            "root_path": "",
            "headers": [],
        }
    )


def _seed_event(conn, uid, **overrides):
    row = {
        "uid": uid,
        "title": uid,
        "description": "",
        "start_at": "2026-08-10T09:00:00",
        "status": "active",
        "all_day": False,
        "created_at": _now(),
        "updated_at": _now(),
    }
    row.update(overrides)
    db.upsert_event(conn, row)
    return db.get_event(conn, uid)


class TestQuickAddKeepsTheFormatField:
    def test_quick_add_event_tab_has_the_where_row(self, conn):
        from src.routers import dashboard as dashboard_router

        resp = dashboard_router.quick_add_form(_request("/quick/add"), conn=conn)
        body = resp.body.decode()
        assert 'name="where_pick"' in body and 'id="event-form"' in body  # one Where picker; New place and Online open their typed rows


class TestFormatFieldDoesNotChangeSavePath:
    def test_create_and_update_event_still_only_take_location_and_meeting_url(self, conn):
        # event_format is a pure client-side/derived field -- create_event/
        # update_event never gained a matching parameter, and an unknown
        # posted field is silently ignored by FastAPI's Form(...) params.
        import inspect

        create_params = inspect.signature(calendar_router.create_event).parameters
        update_params = inspect.signature(calendar_router.update_event).parameters
        assert "event_format" not in create_params
        assert "event_format" not in update_params
        assert "location" in create_params and "meeting_url" in create_params
        assert "location" in update_params and "meeting_url" in update_params






class TestAllDayKeepsDatePickerVisible:
    """2026-09-21 direct report: All day used to hide the WHOLE start/end
    picker via `#event-form:has(#all_day:checked)
    .event-start-end-field{display:none;}` -- date included, so there was
    no way to pick which day an all-day event actually falls on. That
    rule is gone; the date picker must stay reachable regardless of this
    switch."""

    def test_new_event_form_start_and_end_carry_no_hidden_state(self, conn):
        from src.routers import calendar as calendar_router

        resp = calendar_router.new_event_form(_request(), conn=conn)
        body = resp.body.decode()
        assert all(name in body for name in ('name="start_at"', 'name="end_at"', 'name="all_day"'))
        assert 'class="dtr" data-dtr>' in body


class TestWhereBox:
    def test_the_view_has_one_where_box_holding_the_place_or_the_link(self, conn):
        _seed_event(conn, "e1", location="Room 204")
        _seed_event(conn, "e2", meeting_url="https://meet.example.com/abc123")
        one = calendar_router.event_detail("e1", _request("/events/e1"), conn=conn).body.decode()
        two = calendar_router.event_detail("e2", _request("/events/e2"), conn=conn).body.decode()
        assert '<cd-option value="Room 204"' in one and "Room 204" in one.split('name="where_pick"')[1].split("</cd-choice>")[0]
        assert "event_format_in_person" not in one
        assert 'name="where_link" value="https://meet.example.com/abc123"' in two

    @pytest.mark.parametrize("typed, place, link", [
        ("Room 204, Faculty of History", "Room 204, Faculty of History", ""),
        ("https://meet.example.com/abc", "", "https://meet.example.com/abc"),
        ("meet.google.com/abc-defg-hij", "", "https://meet.google.com/abc-defg-hij"),
        ("www.zoom.us/j/123", "", "https://www.zoom.us/j/123"),
        ("", "", ""),
    ])
    def test_a_link_is_the_meeting_and_anything_else_the_place(self, typed, place, link):
        assert calendar_router._split_where(typed) == (place, link)


class TestProjectDeadlineOption:
    def test_project_items_carry_the_deadline_for_the_recurrence_picker(self, conn):
        db.upsert_label_config(conn, {"name": "Alpha", "is_project": 1, "has_deadline": 1, "deadline_date": "2026-12-01"})
        db.upsert_label_config(conn, {"name": "Beta", "is_project": 1})
        items = {i["uid"]: i for i in db.project_picker_context(conn)["project_items"]}
        assert items["Alpha"]["data"] == {"deadline": "2026-12-01"}
        assert "data" not in items["Beta"]
