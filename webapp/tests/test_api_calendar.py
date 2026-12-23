"""Task and event writes over /api/v1 (write:calendar), used by the phone apps."""

from __future__ import annotations

from datetime import date, timedelta

from src import db, modules, tags, university_plan as up
from src.routers.labels import COLORS
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401
from university_helpers import add_exam


def _token(client, scopes):
    return _personal_token(client, scopes)[1]


def test_task_create_change_and_read_back(app_client):
    h = _bearer(_token(app_client, "write:calendar"))
    with _conn(app_client) as conn:
        tags.add_tag(conn, "home")
    due = (date.today() + timedelta(days=3)).isoformat()
    made = app_client.post("/api/v1/tasks", json={"title": "Buy milk", "due_at": due, "tags": ["home"]}, headers=h)
    assert made.status_code == 201
    uid = made.json()["uid"]
    assert made.json()["status"] == "active"
    done = app_client.patch(f"/api/v1/tasks/{uid}", json={"status": "done"}, headers=h).json()
    assert (done["status"], done["title"], done["due_at"]) == ("done", "Buy milk", due)
    assert app_client.get(f"/api/v1/tasks/{uid}", headers=h).json()["tags"] == ["home"]


def test_event_create_change_and_validation(app_client):
    h = _bearer(_token(app_client, "write:calendar"))
    made = app_client.post("/api/v1/events", json={"title": "Dentist", "start_at": "2026-12-02T10:00", "end_at": "2026-12-02T11:00"}, headers=h)
    assert made.status_code == 201
    uid = made.json()["uid"]
    moved = app_client.patch(f"/api/v1/events/{uid}", json={"start_at": "2026-12-03T10:00", "end_at": "2026-12-03T11:00"}, headers=h).json()
    assert moved["title"] == "Dentist" and moved["start_at"].startswith("2026-12-03")
    bad = app_client.post("/api/v1/events", json={"title": "x", "start_at": "2026-12-03T10:00", "end_at": "2026-12-03T09:00"}, headers=h)
    assert bad.status_code == 422
    assert app_client.patch("/api/v1/tasks/nope", json={"title": "x"}, headers=h).status_code == 404


def test_read_only_token_cannot_write(app_client):
    h = _bearer(_token(app_client, "read:calendar"))
    assert app_client.post("/api/v1/tasks", json={"title": "x"}, headers=h).status_code == 403


def test_tags_are_picked_never_made_and_stay_in_one_space(app_client):
    h = _bearer(_token(app_client, "write:calendar"))
    with _conn(app_client) as conn:
        tags.add_tag(conn, "Home", "Personal")
        tags.add_tag(conn, "Study", "School")
        db.upsert_task(conn, {"uid": "t1", "title": "Old", "description": "", "status": "active", "start_at": "2026-12-01", "created_at": "x", "updated_at": "x", "tags": ["leftover"]})
    for url in ("/api/v1/tasks", "/api/v1/events"):
        for wanted in (["nonsense"], ["Home", "Study"]):
            body = {"title": "x", "start_at": "2026-12-01T10:00", "tags": wanted}
            assert app_client.post(url, json=body, headers=h).status_code == 422
    assert [t["title"] for t in app_client.get("/api/v1/tasks", headers=h).json()["items"]] == ["Old"]
    kept = app_client.patch("/api/v1/tasks/t1", json={"tags": ["leftover", "home"]}, headers=h)
    assert kept.status_code == 200 and sorted(kept.json()["tags"]) == ["Home", "leftover"]


def test_a_habit_is_not_changed_as_a_task(app_client):
    h = _bearer(_token(app_client, "write:calendar"))
    with _conn(app_client) as conn:
        db.upsert_task(conn, {"uid": "h1", "title": "Read", "description": "", "status": "active", "start_at": "2026-12-01", "is_habit": 1, "created_at": "x", "updated_at": "x"})
    assert app_client.patch("/api/v1/tasks/h1", json={"title": "x"}, headers=h).status_code == 404


def test_university_classes_and_exams_follow_the_web_rules(app_client, monkeypatch):
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    h = _bearer(_token(app_client, "write:calendar"))
    with _conn(app_client) as conn:
        sem = up.get_semester(conn, up.save_semester(conn, uid=None, name="A", shelf_name="University", start_date="2026-10-05", end_date="2027-02-14",
                                                     class_end_date="2026-12-18"))
        up.save_discipline(conn, sem, old="", name="Biology", color="green", icon="leaf", teacher_names="", colors=COLORS)
        series = up.save_slot(conn, sem, "Biology", {"weekday": 0, "start": "10:00", "end": "12:00", "room": "A2", "kind": "lecture", "weeks": "all"}, None)
        lesson = up.series_members(conn, series)[0]["uid"]
        exam = add_exam(conn, sem, title="Final", day="2027-01-20", due="2027-01-19")
    moved = app_client.patch(f"/api/v1/events/{lesson}", json={"start_at": "2026-10-06T14:00", "end_at": "2026-10-06T16:00"}, headers=h)
    assert moved.status_code == 200 and moved.json()["start_at"].startswith("2026-10-06T14:00")
    with _conn(app_client) as conn:
        assert conn.execute("SELECT status, original_start FROM university_attendance WHERE event_uid = ?", (lesson,)).fetchone()["status"] == "made_up"
        row = dict(conn.execute("SELECT * FROM university_milestones WHERE task_uid = ?", (exam,)).fetchone())
    assert app_client.delete(f"/api/v1/events/{lesson}", headers=h).status_code == 409
    event, task = row["event_uid"], row["task_uid"]
    late = {"start_at": "2027-01-21T09:00", "end_at": "2027-01-21T11:00"}
    assert app_client.patch(f"/api/v1/events/{event}", json=late, headers=h).status_code == 409
    assert app_client.patch(f"/api/v1/events/{event}", json={"location": "Aula", "title": "Last exam"}, headers=h).status_code == 200
    assert app_client.patch(f"/api/v1/tasks/{task}", json={"due_at": "2027-01-22"}, headers=h).status_code == 409
    with _conn(app_client) as conn:
        row = conn.execute("SELECT title, location FROM university_milestones WHERE task_uid = ?", (exam,)).fetchone()
    assert (row["title"], row["location"]) == ("Last exam", "Aula")


def test_a_change_from_an_older_copy_is_refused_with_the_item_as_it_is(app_client, caplog):
    h = _bearer(_token(app_client, "write:calendar"))
    for kind, change in (("tasks", {"title": "Mine"}), ("events", {"title": "Mine"})):
        made = app_client.post(f"/api/v1/{kind}", json={"title": "First", "start_at": "2026-12-02T10:00"}, headers=h).json()
        url, read = f"/api/v1/{kind}/{made['uid']}", app_client.get(f"/api/v1/{kind}/{made['uid']}", headers=h)
        assert read.headers["etag"] == f'"{made["updated_at"]}"'
        changed = app_client.patch(url, json={"title": "Second"}, headers={**h, "If-Match": read.headers["etag"]})
        assert changed.status_code == 200 and changed.headers["etag"] == f'"{changed.json()["updated_at"]}"' != read.headers["etag"]
        caplog.clear()
        for refused in (app_client.patch(url, json=change, headers={**h, "If-Match": read.headers["etag"]}),
                        app_client.patch(url, json={**change, "expected_updated": made["updated_at"]}, headers=h),
                        app_client.delete(url, headers={**h, "If-Match": read.headers["etag"]})):
            assert refused.status_code == 409
            assert refused.json()["detail"]["error"] == "conflict" and refused.json()["detail"]["current"] == changed.json()
        assert any(r.levelname == "WARNING" and "conflict" in r.getMessage() for r in caplog.records)
        # Without the check, or with the present moment, everything works as before.
        assert app_client.patch(url, json=change, headers=h).status_code == 200
        now = app_client.patch(url, json={"title": "Third", "expected_updated": app_client.get(url, headers=h).json()["updated_at"]}, headers=h)
        assert now.status_code == 200 and "expected_updated" not in now.json()
        assert app_client.delete(url, headers={**h, "If-Match": now.headers["etag"]}).status_code == 200
        assert app_client.delete(url, headers={**h, "If-Match": now.headers["etag"]}).status_code == 404


def test_ticking_a_task_off_on_the_web_counts_as_a_change(app_client):
    h = _bearer(_token(app_client, "write:calendar"))
    made = app_client.post("/api/v1/tasks", json={"title": "Buy milk"}, headers=h).json()
    from src.routers import tasks
    with _conn(app_client) as conn:
        tasks.complete_task(made["uid"], "fetch", conn)
    refused = app_client.patch(f"/api/v1/tasks/{made['uid']}", json={"title": "x"}, headers={**h, "If-Match": made["updated_at"]})
    assert refused.status_code == 409 and refused.json()["detail"]["current"]["status"] == "done"


def test_editing_a_whole_series_on_the_web_counts_as_a_change_of_each_event(app_client):
    from src import event_series
    old = "2026-01-01T00:00:00+00:00"
    with _conn(app_client) as conn:
        db.upsert_event(conn, {"uid": "s1", "title": "Choir", "description": "", "start_at": "2026-12-02T10:00", "end_at": None, "all_day": False,
                               "status": "active", "created_at": old, "updated_at": old})
        event_series.create_series(conn, db.get_event(conn, "s1"), "FREQ=WEEKLY;COUNT=3")
        event_series.apply_edit(conn, "s1", "all", {"title": "Singing"}, timedelta(0), timedelta(0), None, None)
        rows = event_series.members(conn, db.get_event(conn, "s1")["series_uid"])
    assert len(rows) == 3 and all(r["updated_at"] > old for r in rows)
