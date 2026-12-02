"""Duplicating a task or an event, extra classes of a course, and the inline attendance of a class window."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi import HTTPException

from src import db, duplicate, tags
from src import university_attendance as ua
from src import university_plan as up
from src.api_write import EditError
from src.routers import calendar as calendar_router
from src.routers import tasks as tasks_router
from src.routers.labels import COLORS
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "academic")
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


@pytest.fixture()
def sem(conn):
    uid = up.save_semester(conn, uid=None, name="Autumn 2026", shelf_name="", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18")
    s = up.get_semester(conn, uid)
    up.save_discipline(conn, s, old="", name="Biology", color="green", icon="leaf", teacher_names="", colors=COLORS)
    up.save_slot(conn, s, "Biology", {"weekday": 0, "start": "10:00", "end": "12:00", "kind": "lecture", "weeks": "all"})
    return s


def _task(conn, **over):
    row = {"uid": "t1", "title": "Write report", "description": "Chapter one", "start_at": "2026-12-01", "due_at": "2026-12-10", "status": "done", "progress": 100,
           "created_at": "2026-12-01T08:00:00", "updated_at": "2026-12-01T08:00:00", "tags": [], **over}
    db.upsert_task(conn, row)
    return row


def test_a_duplicated_task_keeps_its_fields_but_starts_open(conn):
    tags.add_tag(conn, "work")
    _task(conn, tags=["work"])
    copy = duplicate.duplicate_task(conn, "t1")
    assert copy["uid"] != "t1"
    assert (copy["title"], copy["description"], copy["due_at"], copy["status"], copy["progress"]) == ("Write report", "Chapter one", "2026-12-10", "active", 0)
    assert db.get_task(conn, copy["uid"])["tags"] == ["work"] and db.get_task(conn, "t1")["status"] == "done"


def test_a_habit_is_not_duplicated_as_a_task(conn):
    _task(conn, uid="h1", is_habit=True)
    with pytest.raises(EditError):
        duplicate.duplicate_task(conn, "h1")


def _event(conn, **over):
    row = {"uid": "e1", "title": "Dentist", "description": "", "start_at": "2026-12-03T10:00", "end_at": "2026-12-03T11:00", "all_day": 0, "location": "Clinic",
           "status": "active", "reminders": [15], "tags": [], "created_at": "2026-12-01T08:00:00", "updated_at": "2026-12-01T08:00:00", **over}
    db.upsert_event(conn, row)
    return row


def test_a_duplicated_event_is_a_single_event_with_the_same_fields(conn):
    _event(conn)
    copy = duplicate.duplicate_event(conn, "e1")
    assert copy["uid"] != "e1" and (copy["title"], copy["start_at"], copy["end_at"], copy["location"], copy["reminders"]) == ("Dentist", "2026-12-03T10:00", "2026-12-03T11:00", "Clinic", [15])
    assert not copy.get("series_uid") and not copy.get("recurrence")


def test_duplicating_one_occurrence_of_a_repeating_event_leaves_the_series_alone(conn):
    from src import event_series

    first = _event(conn, uid="r1", title="Standup", recurrence=None)
    event_series.create_series(conn, first, "FREQ=WEEKLY;COUNT=3", today=date(2026, 12, 1))
    members = db.events_of_series(conn, db.get_event(conn, "r1")["series_uid"])
    copy = duplicate.duplicate_event(conn, members[1]["uid"])
    assert not copy.get("series_uid") and copy["start_at"] == members[1]["start_at"]
    assert len(db.events_of_series(conn, members[0]["series_uid"])) == len(members)


def test_a_missing_event_is_reported_not_found(conn):
    with pytest.raises(EditError) as err:
        duplicate.duplicate_event(conn, "nope")
    assert err.value.code == "not_found"


def _classes(conn, sem):
    return up.list_classes(conn, sem["uid"], "Biology", date(2026, 12, 14))


def test_a_duplicated_class_is_an_extra_class_of_the_same_course_counted_in_attendance(conn, sem):
    before = _classes(conn, sem)
    source = next(c for c in before if c["date"] == "2026-10-26")
    copy = duplicate.duplicate_event(conn, source["uid"])
    after = _classes(conn, sem)
    assert len(after) == len(before) + 1
    extra = next(c for c in after if c["uid"] == copy["uid"])
    assert (extra["kind"], extra["date"], extra["start"], extra["end"]) == ("lecture", "2026-10-26", "10:00", "12:00")
    data = ua.discipline_attendance(conn, sem["uid"], "Biology", date(2026, 12, 14))
    lecture = next(k for k in data["kinds"] if k["kind"] == "lecture")
    assert lecture["total"] == len(before) + 1


def test_an_extra_class_survives_a_timetable_edit_and_can_be_marked_missed(conn, sem):
    source = _classes(conn, sem)[0]
    extra = duplicate.duplicate_event(conn, source["uid"])["uid"]
    up.save_slot(conn, sem, "Biology", {"weekday": 1, "start": "14:00", "end": "16:00", "kind": "seminar", "weeks": "all"})
    assert db.get_event(conn, extra) is not None
    ua.set_status(conn, extra, "missed", "Overslept")
    data = ua.discipline_attendance(conn, sem["uid"], "Biology", date(2026, 12, 14))
    assert extra in [c["uid"] for c in data["missed"]]


def test_moving_an_extra_class_only_moves_it(conn, sem):
    source = _classes(conn, sem)[0]
    extra = duplicate.duplicate_event(conn, source["uid"])["uid"]
    ua.make_up(conn, extra, "2026-10-30T16:00", "2026-10-30T18:00")
    assert db.get_event(conn, extra)["start_at"] == "2026-10-30T16:00"
    assert ua.statuses_of(conn, [extra]) == {}


def test_the_attendance_of_a_class_is_edited_inline(conn, sem):
    uid = _classes(conn, sem)[0]["uid"]
    saved = ua.set_field(conn, uid, "status", "excused")
    assert (saved["status"], saved["label"]) == ("excused", "Excused")
    saved = ua.set_field(conn, uid, "note", "Doctor's note")
    assert (saved["status"], saved["note"]) == ("excused", "Doctor's note")
    assert ua.set_field(conn, uid, "status", "attended")["note"] == "Doctor's note"


def test_a_note_on_an_unmarked_class_keeps_it_attended(conn, sem):
    uid = _classes(conn, sem)[0]["uid"]
    assert ua.set_field(conn, uid, "note", "Borrowed slides")["status"] == "attended"


def test_a_made_up_status_cannot_be_picked_inline_without_a_new_date(conn, sem):
    uid = _classes(conn, sem)[0]["uid"]
    with pytest.raises(up.PlanError):
        ua.set_field(conn, uid, "status", "made_up")
    with pytest.raises(up.PlanError):
        ua.set_field(conn, uid, "title", "x")


def test_the_task_route_redirects_to_the_copy_and_refuses_a_missing_task(conn):
    _task(conn)
    answered = tasks_router.duplicate_task("t1", conn=conn)
    assert answered.status_code == 303 and answered.headers["location"].startswith("/tasks/") and answered.headers["location"] != "/tasks/t1"
    with pytest.raises(HTTPException) as err:
        tasks_router.duplicate_task("nope", conn=conn)
    assert err.value.status_code == 404


def test_the_event_route_redirects_a_form_post_to_the_copy(conn):
    _event(conn)
    answered = calendar_router.duplicate_event("e1", conn=conn)
    assert answered.status_code == 303 and answered.headers["location"].startswith("/events/") and answered.headers["location"] != "/events/e1"


def test_the_api_duplicates_a_task_and_an_event_and_needs_the_write_scope(app_client):
    h = _bearer(_personal_token(app_client, "write:calendar")[1])
    task = app_client.post("/api/v1/tasks", json={"title": "Buy milk"}, headers=h).json()
    event = app_client.post("/api/v1/events", json={"title": "Dentist", "start_at": "2026-12-03T10:00", "end_at": "2026-12-03T11:00"}, headers=h).json()
    task_copy = app_client.post(f"/api/v1/tasks/{task['uid']}/duplicate", headers=h)
    event_copy = app_client.post(f"/api/v1/events/{event['uid']}/duplicate", headers=h)
    assert task_copy.status_code == 201 and task_copy.json()["uid"] != task["uid"] and task_copy.json()["title"] == "Buy milk"
    assert event_copy.status_code == 201 and event_copy.json()["start_at"] == event["start_at"]
    assert app_client.post("/api/v1/tasks/nope/duplicate", headers=h).status_code == 404
    read_only = _bearer(_personal_token(app_client, "read:calendar")[1])
    assert app_client.post(f"/api/v1/tasks/{task['uid']}/duplicate", headers=read_only).status_code == 403
