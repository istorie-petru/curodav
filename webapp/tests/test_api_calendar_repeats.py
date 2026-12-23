"""Repeats and reminders over /api/v1 (feature calendar.repeats): what the phones send when they set a repeat, a reminder, or
which dates of a repeating event a change covers. Each date stays a row of its own, as the web's form makes them."""

from __future__ import annotations

from datetime import date, timedelta

from src import db, modules, university_plan as up
from src.routers.labels import COLORS
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401
from university_helpers import add_exam


def _h(client):
    return _bearer(_personal_token(client, "write:calendar")[1])


def _dates(client, h, series_uid):
    with _conn(client) as conn:
        return [(r["uid"], r["title"], r["start_at"][:10]) for r in db.events_of_series(conn, series_uid)]


def test_the_server_says_it_takes_repeats(app_client):
    assert "calendar.repeats" in app_client.get("/api/v1/server", headers=_h(app_client)).json()["features"]


def test_a_task_keeps_its_repeat_and_reminders_and_a_save_without_them_leaves_them(app_client):
    h = _h(app_client)
    made = app_client.post("/api/v1/tasks", json={"title": "Water plants", "due_at": "2027-01-04T18:00",
                                                  "recurrence": "FREQ=WEEKLY;BYDAY=MO,TH", "reminders": [60, 0, 60]}, headers=h).json()
    assert (made["recurrence"], made["reminders"], made["recurring"]) == ("FREQ=WEEKLY;BYDAY=MO,TH", [0, 60], True)
    kept = app_client.patch(f"/api/v1/tasks/{made['uid']}", json={"title": "Water the plants"}, headers=h).json()
    assert (kept["recurrence"], kept["reminders"]) == ("FREQ=WEEKLY;BYDAY=MO,TH", [0, 60])
    off = app_client.patch(f"/api/v1/tasks/{made['uid']}", json={"recurrence": "", "reminders": []}, headers=h).json()
    assert (off["recurrence"], off["reminders"], off["recurring"]) == (None, [], False)
    for bad in ({"recurrence": "EVERY TUESDAY"}, {"reminders": [-5]}, {"reminders": ["ten"]}):
        assert app_client.patch(f"/api/v1/tasks/{made['uid']}", json=bad, headers=h).status_code == 422


def test_a_repeating_event_is_a_row_per_date_and_reads_back_its_rule(app_client):
    h = _h(app_client)
    start = date.today() + timedelta(days=1)
    made = app_client.post("/api/v1/events", json={"title": "Run", "start_at": f"{start}T07:00", "end_at": f"{start}T08:00",
                                                   "recurrence": "FREQ=DAILY;COUNT=5", "reminders": [10]}, headers=h)
    assert made.status_code == 201
    first = made.json()
    assert first["recurrence"] == "FREQ=DAILY;COUNT=5" and first["series_uid"] and first["reminders"] == [10]
    rows = _dates(app_client, h, first["series_uid"])
    assert len(rows) == 5 and rows[0][0] == first["uid"]
    listed = app_client.get("/api/v1/events", params={"start": str(start), "end": str(start + timedelta(days=10))}, headers=h).json()["items"]
    assert sum(1 for e in listed if e["series_uid"] == first["series_uid"]) == 5
    assert all(e["recurrence"] == "FREQ=DAILY;COUNT=5" for e in listed if e["series_uid"] == first["series_uid"])


def test_a_change_covers_the_dates_its_scope_names(app_client):
    h = _h(app_client)
    start = date.today() + timedelta(days=1)
    first = app_client.post("/api/v1/events", json={"title": "Yoga", "start_at": f"{start}T18:00", "end_at": f"{start}T19:00",
                                                    "recurrence": "FREQ=DAILY;COUNT=4"}, headers=h).json()
    rows = _dates(app_client, h, first["series_uid"])
    third = rows[2][0]
    # This date only: the others keep their title.
    app_client.patch(f"/api/v1/events/{rows[1][0]}", params={"scope": "this"}, json={"title": "Yoga (short)"}, headers=h)
    assert [r[1] for r in _dates(app_client, h, first["series_uid"])] == ["Yoga", "Yoga (short)", "Yoga", "Yoga"]
    # This and the later ones: a series of their own from that date.
    later = app_client.patch(f"/api/v1/events/{third}", params={"scope": "following"}, json={"title": "Pilates"}, headers=h)
    assert later.status_code == 200 and later.json()["title"] == "Pilates"
    assert [r[1] for r in _dates(app_client, h, first["series_uid"])] == ["Yoga", "Yoga (short)"]
    assert [r[1] for r in _dates(app_client, h, later.json()["series_uid"])] == ["Pilates", "Pilates"]
    # All dates, with an hour later and a reminder.
    every = app_client.patch(f"/api/v1/events/{first['uid']}", params={"scope": "all"},
                             json={"start_at": f"{start}T19:00", "end_at": f"{start}T20:00", "reminders": [30]}, headers=h)
    assert every.status_code == 200
    with _conn(app_client) as conn:
        assert all(r["start_at"][11:16] == "19:00" and r["reminders"] == [30] for r in db.events_of_series(conn, first["series_uid"]))
    assert app_client.patch(f"/api/v1/events/{third}", params={"scope": "some"}, json={"title": "x"}, headers=h).status_code == 422


def test_a_new_rule_rebuilds_the_dates_and_an_empty_one_stops_the_repeat(app_client):
    h = _h(app_client)
    start = date.today() + timedelta(days=1)
    first = app_client.post("/api/v1/events", json={"title": "Swim", "start_at": f"{start}T08:00", "recurrence": "FREQ=DAILY;COUNT=3"}, headers=h).json()
    weekly = app_client.patch(f"/api/v1/events/{first['uid']}", params={"scope": "all"}, json={"recurrence": "FREQ=WEEKLY;COUNT=2"}, headers=h).json()
    assert weekly["recurrence"] == "FREQ=WEEKLY;COUNT=2"
    assert [r[2] for r in _dates(app_client, h, weekly["series_uid"])] == [str(start), str(start + timedelta(days=7))]
    single = app_client.patch(f"/api/v1/events/{first['uid']}", params={"scope": "all"}, json={"recurrence": ""}, headers=h).json()
    assert single["series_uid"] is None and single["recurrence"] is None
    # A plain event given a rule becomes the first date of a series; "this" leaves a rule alone.
    plain = app_client.post("/api/v1/events", json={"title": "Call", "start_at": f"{start}T12:00"}, headers=h).json()
    made = app_client.patch(f"/api/v1/events/{plain['uid']}", json={"recurrence": "FREQ=DAILY;COUNT=2"}, headers=h).json()
    assert made["series_uid"] and len(_dates(app_client, h, made["series_uid"])) == 2


def test_deleting_covers_this_date_the_later_ones_or_all(app_client):
    h = _h(app_client)
    start = date.today() + timedelta(days=1)
    first = app_client.post("/api/v1/events", json={"title": "Read", "start_at": f"{start}T21:00", "recurrence": "FREQ=DAILY;COUNT=5"}, headers=h).json()
    rows = _dates(app_client, h, first["series_uid"])
    assert app_client.delete(f"/api/v1/events/{rows[1][0]}", headers=h).status_code == 200  # no scope: this date, as before
    assert len(_dates(app_client, h, first["series_uid"])) == 4
    assert app_client.delete(f"/api/v1/events/{rows[3][0]}", params={"scope": "following"}, headers=h).status_code == 200
    assert [r[0] for r in _dates(app_client, h, first["series_uid"])] == [rows[0][0], rows[2][0]]
    assert app_client.delete(f"/api/v1/events/{rows[2][0]}", params={"scope": "all"}, headers=h).status_code == 200
    assert _dates(app_client, h, first["series_uid"]) == []
    with _conn(app_client) as conn:
        assert conn.execute("SELECT 1 FROM event_series WHERE uid = ?", (first["series_uid"],)).fetchone() is None


def test_a_university_class_or_exam_says_its_dates_follow_the_course_sheet_and_refuses_a_scope(app_client, monkeypatch):
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    h = _h(app_client)
    with _conn(app_client) as conn:
        sem = up.get_semester(conn, up.save_semester(conn, uid=None, name="A", shelf_name="University", start_date="2026-10-05",
                                                     end_date="2027-02-14", class_end_date="2026-12-18"))
        up.save_discipline(conn, sem, old="", name="Biology", color="green", icon="leaf", teacher_names="", colors=COLORS)
        series = up.save_slot(conn, sem, "Biology", {"weekday": 0, "start": "10:00", "end": "12:00", "room": "A2", "kind": "lecture", "weeks": "all"}, None)
        lessons = [e["uid"] for e in up.series_members(conn, series)]
        exam = add_exam(conn, sem, title="Final", day="2027-01-20", due="2027-01-19")
        exam_event = conn.execute("SELECT event_uid FROM university_milestones WHERE task_uid = ?", (exam,)).fetchone()[0]
    for uid in (lessons[0], exam_event):
        got = app_client.get(f"/api/v1/events/{uid}", headers=h).json()
        assert (got["locked_series"], got["source"]) == (True, "university")
    mine = app_client.post("/api/v1/events", json={"title": "Mine", "start_at": "2026-12-01T10:00"}, headers=h).json()
    assert (mine["locked_series"], mine["source"]) == (False, None)
    assert app_client.patch(f"/api/v1/events/{lessons[1]}", params={"scope": "all"}, json={"title": "x"}, headers=h).status_code == 409
    assert app_client.patch(f"/api/v1/events/{lessons[1]}", json={"recurrence": "FREQ=DAILY"}, headers=h).status_code == 409
    assert app_client.delete(f"/api/v1/events/{lessons[1]}", params={"scope": "all"}, headers=h).status_code == 409
    with _conn(app_client) as conn:
        assert [e["uid"] for e in up.series_members(conn, series)] == lessons
