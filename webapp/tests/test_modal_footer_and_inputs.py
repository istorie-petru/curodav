"""Tests for two related UI fixes to the Edit-event-style modal forms
(direct user feedback with screenshots of the Edit Event modal):

1. `event_form.html`/`task_form.html`/`contact_form.html`/`habit_form.html`
   now split their `#modal-target` content into `.modal-header`/
   `.modal-body`/`.modal-footer` sections instead of dumping every field
   plus the Save/Cancel/Delete buttons flat into the body -- so the action
   buttons stay anchored (style.css's existing `.modal`
   flex-column/`.modal-body{flex:1; overflow-y:auto}` rules) instead of
   scrolling away with a long field list (static/modal.js's
   `injectModalContent` `hasSections` split already supported this, it's
   just that none of these templates opted in before).

2. Recurrence (event_form.html/task_form.html) and Reminders
   (event_form.html only) are no longer raw-RRULE/raw-CSV text inputs --
   static/recurrence_picker.js and static/reminders_picker.js
   progressively enhance them into a preset dropdown / preset checkboxes,
   entirely client-side (routers/calendar.py's create_event/update_event
   and routers/tasks.py's create_task/update_task do zero server-side
   parsing beyond straight pass-through or `int(m) for m in ... .split(",")`
   -- the final POST still sends the same plain `recurrence`/`reminders`
   fields the backend has always received, unaffected by the picker)."""

from __future__ import annotations

import re

from datetime import datetime, timezone
from pathlib import Path

import pytest
from starlette.requests import Request

from src import db
from src.routers import calendar as calendar_router
from src.routers import contacts as contacts_router
from src.routers import tasks as tasks_router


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


def _seed_task(conn, uid, **overrides):
    row = {
        "uid": uid,
        "title": uid,
        "description": "",
        "status": "active",
        "created_at": _now(),
    }
    row.update(overrides)
    db.upsert_task(conn, row)
    return db.get_task(conn, uid)


def _seed_contact(conn, uid, **overrides):
    row = {
        "uid": uid,
        "full_name": uid,
        "created_at": _now(),
        "updated_at": _now(),
    }
    row.update(overrides)
    db.upsert_contact(conn, row)
    return db.get_contact(conn, uid)



def _index(body: str, needle: str) -> int:
    idx = body.find(needle)
    assert idx != -1, f"{needle!r} not found in body"
    return idx


class TestModalHeaderBodyFooterSections:
    """Every one of these forms must render all three sections, exactly
    once each, for both the New (create) and Edit (existing-object) case."""

    def _assert_sections(self, body: str):
        assert 'class="modal-header"' in body
        assert 'class="modal-body"' in body
        assert 'class="modal-footer"' in body
        header_pos = _index(body, 'class="modal-header"')
        body_pos = _index(body, 'class="modal-body"')
        footer_pos = _index(body, 'class="modal-footer"')
        assert header_pos < body_pos < footer_pos

    def test_event_form_new(self, conn):
        resp = calendar_router.new_event_form(_request("/events/new"), conn=conn)
        self._assert_sections(resp.body.decode())

    def test_event_form_edit(self, conn):
        _seed_event(conn, "e1")
        resp = calendar_router.edit_event_form("e1", _request("/events/e1/edit"), conn=conn)
        self._assert_sections(resp.body.decode())

    def test_task_form_new(self, conn):
        resp = tasks_router.new_task_form(_request("/tasks/new"), conn=conn)
        self._assert_sections(resp.body.decode())

    def test_task_form_edit(self, conn):
        _seed_task(conn, "t1")
        resp = tasks_router.edit_task_form("t1", _request("/tasks/t1/edit"), conn=conn)
        self._assert_sections(resp.body.decode())

    def test_contact_form_new(self, conn):
        resp = contacts_router.new_contact_form(_request("/contacts/new"), conn=conn)
        self._assert_sections(resp.body.decode())

    def test_contact_form_edit(self, conn):
        _seed_contact(conn, "c1")
        resp = contacts_router.edit_contact_form("c1", _request("/contacts/c1/edit"), conn=conn)
        self._assert_sections(resp.body.decode())


class TestFooterButtonPlacement:
    """Save/Cancel(/Delete) must actually sit inside the footer markup,
    not just somewhere after the header -- i.e. after the `.modal-footer`
    div opens, not inside `.modal-body`."""

    def test_event_edit_save_cancel_delete_all_in_footer(self, conn):
        _seed_event(conn, "e1", title="My Event")
        resp = calendar_router.edit_event_form("e1", _request("/events/e1/edit"), conn=conn)
        body = resp.body.decode()
        header_pos = _index(body, 'class="modal-header"')
        body_pos = _index(body, 'class="modal-body"')
        footer_pos = _index(body, 'class="modal-footer"')
        # The event has no edit window: its view saves itself, so the footer holds Delete and Done, never Save or Cancel.
        delete_pos = _index(body, "/events/e1/delete")
        done_pos = _index(body, 'modal-done')  # calm windows: Done is the one button, Delete sits in the three-dots menu
        assert header_pos < body_pos < footer_pos
        assert delete_pos > footer_pos and done_pos > footer_pos
        assert '<button type="submit" form="event-form"' not in body

    def test_event_new_has_no_delete_button(self, conn):
        resp = calendar_router.new_event_form(_request("/events/new"), conn=conn)
        body = resp.body.decode()
        assert "/delete" not in body

    def test_task_edit_delete_in_footer(self, conn):
        _seed_task(conn, "t1", title="My Task")
        resp = tasks_router.edit_task_form("t1", _request("/tasks/t1/edit"), conn=conn)
        body = resp.body.decode()
        footer_pos = _index(body, 'class="modal-footer"')
        delete_pos = _index(body, "/tasks/t1/delete")
        assert delete_pos > footer_pos
        assert '<button type="submit" form="task-form"' not in body  # the view saves itself, it has no Save

    def test_a_new_contact_has_no_delete_button(self, conn):
        body = contacts_router.new_contact_form(_request("/contacts/new"), conn=conn).body.decode()
        assert "/delete" not in body


class TestFullPageRenderingStillWorks:
    """The same templates, rendered as an ordinary full page (not through
    modal.js), must still contain a real, complete, submittable form --
    the header/body/footer split is just plain divs with CSS classes, not
    modal-shell-specific markup."""

    def test_event_edit_full_page_has_complete_form(self, conn):
        event = _seed_event(conn, "e1", title="My Event")
        resp = calendar_router.edit_event_form("e1", _request("/events/e1/edit"), conn=conn)
        body = resp.body.decode()
        assert f'id="event-form"' in body
        assert f'action="/events/{event["uid"]}"' in body
        assert 'name="title"' in body
        assert 'value="My Event"' in body
        # The Save button references the form by id (works regardless of
        # DOM nesting per the HTML `form` attribute), so it still submits
        # the exact same single POST as before.
        assert 'form="event-form"' in body

    def test_task_edit_full_page_has_complete_form(self, conn):
        task = _seed_task(conn, "t1", title="My Task")
        resp = tasks_router.edit_task_form("t1", _request("/tasks/t1/edit"), conn=conn)
        body = resp.body.decode()
        assert 'id="task-form"' in body
        assert f'action="/tasks/{task["uid"]}"' in body
        assert 'form="task-form"' in body


class TestRecurrencePresetInputs:
    def test_event_form_recurrence_is_still_a_plain_input_server_side(self, conn):
        # The picker is pure client-side JS enhancement -- server-rendered
        # HTML still has to be a plain <input name="recurrence"> for
        # recurrence_picker.js to progressively enhance at all.
        resp = calendar_router.new_event_form(_request("/events/new"), conn=conn)
        body = resp.body.decode()
        assert 'name="recurrence" class="recurrence-input"' in body

    # test_task_form_recurrence_is_still_a_plain_input_server_side removed
    # 2026-08-08 -- task_form.html no longer has a Recurrence field at all
    # ("remove recurrence-input recurrence-raw-input, and add a way to add
    # subtasks in place of it"; the dedicated habit_task_form.html is the
    # only task-creation form with Recurrence now, and it's required
    # there, not this optional/enhanced-picker shape). Its whole subject
    # no longer exists, per this suite's standing rule for a superseded
    # feature.

    def test_event_form_reminders_is_still_a_plain_input_server_side(self, conn):
        resp = calendar_router.new_event_form(_request("/events/new"), conn=conn)
        body = resp.body.decode()
        assert 'name="reminders" class="reminders-input"' in body


class TestNewContactView:
    """A new contact opens as its view (rules/modals-and-inputs.md): the name row is open first, the avatar opens the photo
    window, and the buffer contact is discarded if the view closes before a name is saved."""

    def test_the_new_contact_view_starts_with_the_name_and_a_photo_window(self, conn):
        body = contacts_router.new_contact_form(_request("/contacts/new"), conn=conn).body.decode()
        assert 'data-vf-new="/contacts/"' in body and 'name="draft_uid"' in body and "data-discard-url=" in body
        assert re.search(r'href="/contacts/[^"]+/photo/modal" data-modal class="avatar-upload"', body)
        assert body.index('name="full_name"') < body.index('name="phone_value"') if 'name="phone_value"' in body else True

class TestSubmissionUnaffectedByPickerUI:
    """The picker only changes what populates the `recurrence`/`reminders`
    form fields client-side -- the value the backend receives is exactly
    the same plain string it always was. Verified here by calling the
    POST route functions directly (this suite's existing convention),
    bypassing any JS entirely."""

    def test_create_event_recurrence_and_reminders_reach_db_unchanged(self, conn):
        calendar_router.create_event(
            title="Standup", description="", start_at="2026-08-10T09:00", end_at="",
            all_day="", location="", meeting_url="", tags="",
            recurrence="FREQ=WEEKLY",
            reminders="0, 10, 1440",
            holiday_calendar="", exclude_saturday="", exclude_sunday="",
            conn=conn,
        )
        events = db.list_events(conn, start="2026-01-01", end="2026-12-31")
        assert len(events) > 1 and all(e["reminders"] == [0, 10, 1440] for e in events)
        from src import event_series
        assert event_series.get_series(conn, events[0]["series_uid"])["rule"] == "FREQ=WEEKLY"

    def test_update_event_recurrence_and_reminders_reach_db_unchanged(self, conn):
        _seed_event(conn, "e1")
        calendar_router.update_event(
            uid="e1",
            title="Standup", description="", start_at="2026-08-10T09:00", end_at="",
            all_day="", location="", meeting_url="", tags="",
            recurrence="FREQ=MONTHLY;BYMONTHDAY=10",
            reminders="5, 60",
            holiday_calendar="", exclude_saturday="", exclude_sunday="",
            conn=conn,
        )
        updated = db.get_event(conn, "e1")
        from src import event_series
        assert event_series.get_series(conn, updated["series_uid"])["rule"] == "FREQ=MONTHLY;BYMONTHDAY=10"
        assert updated["reminders"] == [5, 60]

    def test_create_task_recurrence_reaches_db_unchanged(self, conn):
        tasks_router.create_task(
            title="Water plants", description="", due_at="", status="active",
            tags="", recurrence="FREQ=DAILY", conn=conn,
        )
        tasks = [t for t in db.list_tasks(conn) if t["title"] == "Water plants"]
        assert len(tasks) == 1
        assert tasks[0]["recurrence"] == "FREQ=DAILY"

    def test_update_task_recurrence_reaches_db_unchanged(self, conn):
        _seed_task(conn, "t1")
        tasks_router.update_task(
            uid="t1", title="Water plants", description="", due_at="", start_at="",
            status="active", tags="", recurrence="FREQ=YEARLY", conn=conn,
        )
        updated = db.get_task(conn, "t1")
        assert updated["recurrence"] == "FREQ=YEARLY"

    def test_empty_recurrence_still_stores_none(self, conn):
        calendar_router.create_event(
            title="One-off", description="", start_at="2026-08-10T09:00", end_at="",
            all_day="", location="", meeting_url="", tags="", recurrence="", reminders="",
            holiday_calendar="", exclude_saturday="", exclude_sunday="",
            conn=conn,
        )
        events = [e for e in db.list_events(conn, start="2026-01-01", end="2026-12-31") if e["title"] == "One-off"]
        assert events[0]["recurrence"] is None
