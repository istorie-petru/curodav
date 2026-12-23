"""Phone apps that make their own reminders: while one has checked in, phone browsers stop getting those types as Web Push."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from src import db, reminders
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401

TODAY = date.today()
PHONE = "Mozilla/5.0 (Linux; Android 15; Pixel 7) Mobile Safari/537.36"
DESKTOP = "Mozilla/5.0 (X11; Linux x86_64) Firefox/133.0"


def at(hh, mm=0):
    return datetime(TODAY.year, TODAY.month, TODAY.day, hh, mm)


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        db.upsert_event(c, {"uid": "standup", "title": "Standup", "description": "", "status": "active", "all_day": 0,
                            "start_at": at(9).isoformat(timespec="seconds"), "end_at": at(10).isoformat(timespec="seconds"),
                            "reminders": [0], "created_at": datetime.now(timezone.utc).isoformat()})
        db.upsert_push_subscription(c, "https://push.example/phone", "k", "a", PHONE, "now")
        db.upsert_push_subscription(c, "https://push.example/desk", "k", "a", DESKTOP, "now")
        yield c


def _sent_to(conn, now):
    calls = []
    reminders.run_once(conn, now, sender=lambda **kw: calls.append(kw["subscription_info"]["endpoint"]))
    return sorted(calls)


def test_without_a_phone_app_every_browser_gets_it(conn):
    assert _sent_to(conn, at(9, 1)) == ["https://push.example/desk", "https://push.example/phone"]


def test_a_recent_check_in_keeps_the_phone_browser_quiet(conn):
    reminders.phone_checkin(conn, "productivity", ["events", "tasks"], now=at(8))
    assert _sent_to(conn, at(9, 1)) == ["https://push.example/desk"]
    assert _sent_to(conn, at(9, 2)) == []  # recorded once, never twice


def test_only_the_types_the_app_makes_are_held_back(conn):
    reminders.phone_checkin(conn, "productivity", ["habits"], now=at(8))
    assert _sent_to(conn, at(9, 1)) == ["https://push.example/desk", "https://push.example/phone"]


def test_a_stale_check_in_or_the_switch_off_restores_web_push(conn):
    reminders.phone_checkin(conn, "productivity", ["events"], now=at(9) - reminders.PHONE_FRESH - timedelta(minutes=5))
    assert reminders.phone_types(conn, at(9)) == set()
    reminders.phone_checkin(conn, "productivity", ["events"], now=at(8))
    db.set_app_meta(conn, reminders.PHONE_OFF_KEY, "1")
    assert reminders.phone_types(conn, at(9)) == set()
    assert reminders.phone_settings(conn)["handover"] is False


def test_only_phone_browsers_held_back_even_when_all_are_phones(conn):
    db.delete_push_subscription(conn, "https://push.example/desk")
    reminders.phone_checkin(conn, "productivity", ["events"], now=at(8))
    assert _sent_to(conn, at(9, 1)) == []
    assert db.push_was_sent(conn, f"event:standup:{at(9).isoformat()}:0")


def test_api_check_in_needs_the_calendar_scope(app_client):
    no = _bearer(_personal_token(app_client, "read:notes")[1])
    assert app_client.post("/api/v1/reminders/phone", json={"types": ["events"]}, headers=no).status_code == 403
    h = _bearer(_personal_token(app_client, "read:calendar")[1])
    assert app_client.post("/api/v1/reminders/phone", json={"types": "events"}, headers=h).status_code == 422
    got = app_client.post("/api/v1/reminders/phone", json={"types": ["events", "nonsense"]}, headers=h)
    assert got.status_code == 200 and got.json()["handover"] is True and "events" in got.json()["types"]
    assert app_client.get("/api/v1/reminders", headers=h).json()["digest_time"] == "08:00"


def test_events_carry_their_reminder_offsets_for_the_phone(app_client):
    with db.connect(app_client.app.state.settings.db_path, reuse_schema=True) as c:
        db.upsert_event(c, {"uid": "dentist", "title": "Dentist", "description": "", "status": "active", "all_day": 0,
                            "start_at": at(15).isoformat(timespec="seconds"), "end_at": at(16).isoformat(timespec="seconds"),
                            "reminders": [10, 60], "created_at": datetime.now(timezone.utc).isoformat()})
    h = _bearer(_personal_token(app_client, "read:calendar")[1])
    assert app_client.get("/api/v1/events/dentist", headers=h).json()["reminders"] == [10, 60]


def test_time_blocks_reach_the_phone(app_client):
    with db.connect(app_client.app.state.settings.db_path, reuse_schema=True) as c:
        c.execute("INSERT INTO time_blocks (uid, kind, label, start_time, end_time, days) VALUES ('s', 'sleep', '', '23:00', '07:00', 'Monday,Tuesday')")
        c.commit()
    assert app_client.get("/api/v1/time-blocks", headers=_bearer(_personal_token(app_client, "read:notes")[1])).status_code == 403
    got = app_client.get("/api/v1/time-blocks", headers=_bearer(_personal_token(app_client, "read:calendar")[1])).json()["items"]
    assert got == [{"uid": "s", "kind": "sleep", "label": "", "start_time": "23:00", "end_time": "07:00", "days": ["Monday", "Tuesday"]}]
