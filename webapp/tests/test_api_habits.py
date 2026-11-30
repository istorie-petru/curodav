"""Habits, and deleting tasks and events, over /api/v1, used by the phone Productivity app."""

from __future__ import annotations

from datetime import timedelta

from src import clock, db
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401


def _headers(client, scopes="read:calendar write:calendar"):
    return _bearer(_personal_token(client, scopes)[1])


def _habit(client, target=None):
    with _conn(client) as conn:
        db.upsert_task(conn, {"uid": "h1", "title": "Water", "description": "", "status": "active", "is_habit": 1, "recurrence": "FREQ=DAILY",
                              "target_per_day": target, "created_at": clock.now().isoformat()})


def test_habit_days_are_logged_read_and_removed(app_client):
    _habit(app_client, target=8)
    h = _headers(app_client)
    today = clock.today().isoformat()
    listed = app_client.get("/api/v1/habits", headers=h).json()["items"]
    assert [(i["uid"], i["is_quantity"], i["done_today"]) for i in listed] == [("h1", True, False)]
    part = app_client.put(f"/api/v1/habits/h1/days/{today}", json={"value": 3, "note": "slow"}, headers=h).json()
    assert (part["today_value"], part["partial_today"]) == (3, True)
    full = app_client.put(f"/api/v1/habits/h1/days/{today}", json={"value": 8}, headers=h).json()
    assert full["done_today"] and full["days"] == [{"date": today, "value": 8, "note": "slow"}]
    gone = app_client.put(f"/api/v1/habits/h1/days/{today}", json={"value": 0, "note": ""}, headers=h).json()
    assert gone["days"] == []


def test_habit_days_refuse_the_future_and_bad_values(app_client):
    _habit(app_client)
    h = _headers(app_client)
    later = (clock.today() + timedelta(days=1)).isoformat()
    assert app_client.put(f"/api/v1/habits/h1/days/{later}", json={"value": 1}, headers=h).status_code == 422
    assert app_client.put("/api/v1/habits/h1/days/nonsense", json={"value": 1}, headers=h).status_code == 422
    assert app_client.put(f"/api/v1/habits/h1/days/{clock.today()}", json={"value": -1}, headers=h).status_code == 422
    assert app_client.get("/api/v1/habits/nope", headers=h).status_code == 404
    read = _headers(app_client, "read:calendar")
    assert app_client.put(f"/api/v1/habits/h1/days/{clock.today()}", json={"value": 1}, headers=read).status_code == 403


def test_task_and_event_delete(app_client):
    _habit(app_client)
    h = _headers(app_client)
    task = app_client.post("/api/v1/tasks", json={"title": "Old"}, headers=h).json()["uid"]
    event = app_client.post("/api/v1/events", json={"title": "Gone", "start_at": "2026-12-02T10:00"}, headers=h).json()["uid"]
    assert app_client.delete(f"/api/v1/tasks/{task}", headers=_headers(app_client, "read:calendar")).status_code == 403
    assert app_client.delete(f"/api/v1/tasks/{task}", headers=h).status_code == 200
    assert app_client.delete(f"/api/v1/events/{event}", headers=h).status_code == 200
    assert app_client.get(f"/api/v1/tasks/{task}", headers=h).status_code == 404
    assert app_client.get(f"/api/v1/events/{event}", headers=h).status_code == 404
    assert app_client.delete("/api/v1/tasks/h1", headers=h).status_code == 404


def test_completing_a_recurring_task_keeps_the_day(app_client):
    with _conn(app_client) as conn:
        db.upsert_task(conn, {"uid": "r1", "title": "Bins", "description": "", "status": "active", "recurrence": "FREQ=WEEKLY",
                              "start_at": clock.today().isoformat(), "created_at": clock.now().isoformat()})
    h = _headers(app_client)
    assert app_client.patch("/api/v1/tasks/r1", json={"status": "done"}, headers=h).json()["recurring"]
    with _conn(app_client) as conn:
        assert [c["due_date"] for c in db.list_task_completions(conn, "r1")] == [clock.today().isoformat()]
    app_client.patch("/api/v1/tasks/r1", json={"status": "active"}, headers=h)
    with _conn(app_client) as conn:
        assert db.list_task_completions(conn, "r1") == []
