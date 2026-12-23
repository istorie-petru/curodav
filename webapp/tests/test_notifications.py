"""Stored notifications and the process list (src/notifications.py, routers/notifications_page.py)."""

from __future__ import annotations

import threading
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from src import clock, db, modules, notifications, reminders


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "n.sqlite") as c:
        yield c


def test_a_notification_is_stored_once_by_its_key(conn):
    assert notifications.notify(conn, "problem", "Backup failed", key="b:1", push=False)
    assert not notifications.notify(conn, "problem", "Backup failed", key="b:1", push=False)
    assert [n["title"] for n in notifications.latest(conn)] == ["Backup failed"]
    assert notifications.summary(conn)["unread"] == 1


def test_reading_and_clearing(conn):
    notifications.notify(conn, "reminder", "Standup", push=False)
    notifications.notify(conn, "reminder", "Lunch", push=False)
    first = notifications.latest(conn)[-1]
    assert notifications.open_url(conn, first["id"]) == "/"
    assert notifications.summary(conn)["unread"] == 1
    notifications.clear_read(conn)
    assert [n["title"] for n in notifications.latest(conn)] == ["Lunch"]
    notifications.mark_read(conn)
    assert notifications.summary(conn)["unread"] == 0


def test_a_process_keeps_one_row_per_run(conn):
    notifications.report(conn, "library:scan", "Scanning")
    notifications.report(conn, "library:scan", "Scanning", done=3, total=10)
    assert notifications.summary(conn)["running"] == 1
    notifications.report(conn, "library:scan", "Scanning", "done", 10, 10, message="10 found")
    notifications.report(conn, "library:scan", "Scanning")  # a new run
    rows = notifications.processes(conn)
    assert [r["state"] for r in rows] == ["running", "done"]
    assert rows[1]["message"] == "10 found" and rows[1]["finished_at"]
    assert notifications.summary(conn)["ended"]["title"] == "Scanning"
    notifications.end_interrupted(conn)
    notifications.clear_finished(conn)
    assert notifications.processes(conn) == []


def test_read_ones_and_finished_processes_go_after_thirty_days(conn):
    clock.set_override(datetime(2026, 1, 1, tzinfo=timezone.utc))
    try:
        notifications.notify(conn, "problem", "Old", push=False)
        notifications.notify(conn, "problem", "Old but unread", push=False)
        notifications.mark_read(conn, notifications.latest(conn)[-1]["id"])
        notifications.report(conn, "x", "Old run", "done")
        clock.set_override(datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=notifications.KEEP_DAYS + 1))
        notifications.prune(conn)
    finally:
        clock.set_override(None)
    assert [n["title"] for n in notifications.latest(conn)] == ["Old but unread"]
    assert notifications.processes(conn) == []


def test_a_reminder_reaches_the_bell_without_any_device(conn):
    today = date.today()
    start = datetime(today.year, today.month, today.day, 9, 0)
    db.upsert_event(conn, {"uid": "standup", "title": "Standup", "description": "", "status": "active", "all_day": 0,
                           "start_at": start.isoformat(timespec="seconds"), "end_at": (start + timedelta(hours=1)).isoformat(timespec="seconds"),
                           "reminders": [0], "created_at": datetime.now(timezone.utc).isoformat()})
    assert reminders.run_once(conn, start + timedelta(minutes=2)) == 0  # no device: nothing pushed
    reminders.run_once(conn, start + timedelta(minutes=3))
    assert [n["title"] for n in notifications.latest(conn)] == ["Standup"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src import auto_backups
    from src.main import create_app

    monkeypatch.setattr(reminders, "start_scheduler", lambda *a: (None, threading.Event()))
    monkeypatch.setattr(auto_backups, "start_scheduler", lambda *a: threading.Event())
    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def test_the_bell_and_its_panel(client):
    with db.connect(client.app.state.settings.db_path) as c:
        notifications.problem(c, "The morning backup failed", "Disk full", "/settings/backups")
        notifications.report(c, "library:scan", "Scanning music", done=2, total=4)
    assert 'data-notif-bell' in client.get("/settings/general").text
    s = client.get("/notifications/summary").json()
    assert s["unread"] == 1 and s["running"] == 1
    panel = client.get("/notifications/panel").text
    assert "The morning backup failed" in panel and "Scanning music" in panel and "2 / 4" in panel
    ident = s["newest"]["id"]
    opened = client.get(f"/notifications/{ident}/open", follow_redirects=False)
    assert opened.status_code == 303 and opened.headers["location"] == "/settings/backups"
    assert client.get("/notifications/summary").json()["unread"] == 0
    assert client.post("/notifications/clear").status_code == 200
    assert client.post("/notifications/processes/clear").status_code == 200


def test_a_card_click_reads_one_follows_a_run_or_removes_a_finished_one(client):
    with db.connect(client.app.state.settings.db_path) as c:
        notifications.problem(c, "Feed failed", "Timed out", "/feeds")
        notifications.problem(c, "Scan failed", "Disk full", "/library")
        notifications.report(c, "library:scan", "Scanning music", done=2, total=4)
        notifications.report(c, "backup", "Backing up", "done", message="Saved")
        running, ended = notifications.processes(c)
        first = notifications.latest(c)[-1]["id"]
    panel = client.get("/notifications/panel").text
    assert "data-notif-expand" in panel and f'href="/notifications/{first}/open"' in panel
    assert f'data-proc-id="{running["id"]}" data-proc-state="running"' in panel
    assert client.post(f"/notifications/{first}/read").json() == {"ok": True}
    assert client.get("/notifications/summary").json()["unread"] == 1
    one = client.get(f"/notifications/processes/{running['id']}").json()
    assert (one["state"], one["done"], one["total"]) == ("running", 2, 4)
    assert client.get("/notifications/processes/999999").status_code == 404
    client.post(f"/notifications/processes/{running['id']}/clear")  # a running one stays
    client.post(f"/notifications/processes/{ended['id']}/clear")
    with db.connect(client.app.state.settings.db_path) as c:
        assert [p["title"] for p in notifications.processes(c)] == ["Scanning music"]


from tests.test_api_access import app_client  # noqa: E402,F401
from tests.test_api_art import _h, client as api_client  # noqa: E402,F401


def test_every_phone_app_reads_the_bell(api_client):
    with db.connect(api_client.app.state.settings.db_path) as c:
        notifications.problem(c, "The morning backup failed", "Disk full", "/settings/backups")
        notifications.report(c, "library:scan", "Scanning music", done=2, total=4)
    assert api_client.get("/api/v1/notifications").status_code == 401
    for scopes in ("read:finance", "read:media", "read:feeds"):
        mine = api_client.get("/api/v1/notifications", headers=_h(api_client, scopes)).json()
        assert mine["summary"]["unread"] == 1 and mine["items"][0]["title"] == "The morning backup failed"
        assert [p["total"] for p in mine["processes"] if p["title"] == "Scanning music"] == [4]
    h = _h(api_client, "read:feeds")
    assert api_client.post("/api/v1/notifications/read", json={"id": mine["items"][0]["id"]}, headers=h).json() == {"ok": True}
    assert api_client.get("/api/v1/notifications", headers=h).json()["summary"]["unread"] == 0
    assert api_client.post("/api/v1/notifications/clear", headers=h).status_code == 200
    assert api_client.get("/api/v1/notifications", headers=h).json()["items"] == []


def test_a_quiet_toast_sits_in_the_list_already_read(conn, monkeypatch):
    moment = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(clock, "now", lambda: moment)
    notifications.quiet(conn, "Saved", "Your Profile - Settings", "/settings/your-profile")
    notifications.quiet(conn, "Saved", "Your Profile - Settings", "/settings/your-profile")  # again within a minute: one row
    notifications.quiet(conn, "Saved", "", "//elsewhere.example")  # another body, an outside url is dropped
    notifications.quiet(conn, "  ")  # nothing to say
    rows = notifications.latest(conn)
    assert [(r["kind"], r["body"], r["url"]) for r in rows] == [
        ("quiet", "", ""), ("quiet", "Your Profile - Settings", "/settings/your-profile")]
    assert all(r["read_at"] for r in rows)
    assert notifications.summary(conn)["unread"] == 0
    moment += timedelta(minutes=2)
    notifications.quiet(conn, "Saved")
    assert len(notifications.latest(conn)) == 3


def test_the_quiet_route_keeps_a_toast(client):
    assert client.post("/notifications/quiet", json={"title": "Saved", "body": "Settings", "url": "/settings/general"}).json() == {"ok": True}
    assert client.post("/notifications/quiet", content=b"not json", headers={"Content-Type": "application/json"}).status_code == 200
    panel = client.get("/notifications/panel").text
    assert "notif-quiet" in panel and "Saved" in panel
    assert client.get("/notifications/summary").json()["unread"] == 0


def test_the_bells_bin_empties_the_whole_list_unread_ones_too(client):
    """István 2026-12-16: the bin left unread problems behind, so the list could never be emptied."""
    with db.connect(client.app.state.settings.db_path) as c:
        notifications.problem(c, "Unread problem", "body")
        notifications.quiet(c, "Saved", "Tasks")
    assert client.post("/notifications/clear").status_code == 200
    with db.connect(client.app.state.settings.db_path) as c:
        assert notifications.latest(c) == []


def test_reminders_never_pile_up_unread_and_only_fresh_ones_toast(conn):
    """István 2026-12-16: 13 unread reminders in every bell, and each new one a toast on every web page."""
    notifications.notify(conn, "reminder", "Midterm", "It starts now", push=False, read=True)
    s = notifications.summary(conn)
    assert s["unread"] == 0 and s["newest"]["title"] == "Midterm"  # told once, at its moment
    conn.execute("INSERT INTO notifications (kind, title, created_at) VALUES ('reminder', 'Before 5.6.4', '2026-12-01T08:00:00')")
    notifications.prune(conn)
    assert notifications.summary(conn)["unread"] == 0
    clock.set_override(datetime.now(timezone.utc) + timedelta(minutes=notifications.TOAST_MINUTES + 1))
    try:
        assert notifications.summary(conn)["newest"] is None  # an old one is never replayed as a toast
    finally:
        clock.set_override(None)


def test_stop_ends_a_run_at_its_next_step_and_kills_its_command(client):
    import sys
    import pytest

    db_path = client.app.state.settings.db_path
    with db.connect(db_path) as c:
        notifications.report(c, "library:music_scan", "Scanning music", done=1, total=9)
        notifications.report(c, "backup:daily", "Daily backup")  # nothing listens for its Stop
        scan, backup = sorted(notifications.processes(c), key=lambda p: p["id"])
    with notifications.stoppable("library:music_scan"):
        panel = client.get("/notifications/panel?tab=processes").text
        assert f'data-proc-stop="{scan["id"]}"' in panel and f'data-proc-stop="{backup["id"]}"' not in panel
        assert client.post(f"/notifications/processes/{backup['id']}/stop").json() == {"ok": False}
        notifications.check("library:music_scan")  # not asked yet
        assert client.post(f"/notifications/processes/{scan['id']}/stop").json() == {"ok": True}
        assert client.get(f"/notifications/processes/{scan['id']}").json()["note"] == "Stopping"
        with pytest.raises(notifications.Stopped):
            notifications.check("library:music_scan")
        with pytest.raises(notifications.Stopped):
            notifications.run("library:music_scan", [sys.executable, "-c", "import time; time.sleep(30)"], timeout=60)
    notifications.check("library:music_scan")  # the run is over: nothing left to stop
    done = notifications.run("", [sys.executable, "-c", "print('hi')"], timeout=30)
    assert done.returncode == 0 and done.stdout.strip() == b"hi"
