"""Settings > Notifications, Phones: whether the Curodav apps give the reminders on phones, and when one last checked in."""

from pathlib import Path

from starlette.testclient import TestClient

from src import db, main, reminders


def test_the_phone_row_shows_the_last_check_in_and_its_switch_turns_the_handover_off(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    with TestClient(main.create_app(), base_url="http://127.0.0.1", follow_redirects=False) as c:
        assert "No app has checked in yet" in c.get("/settings/notifications").text
        with db.connect(Path(tmp_path / "c.sqlite")) as conn:
            reminders.phone_checkin(conn, "productivity", ["events"])
        assert "Last check-in" in c.get("/settings/notifications").text
        c.post("/settings/notifications/phone-handover", data={})
        with db.connect(Path(tmp_path / "c.sqlite")) as conn:
            assert reminders.phone_settings(conn)["handover"] is False
        c.post("/settings/notifications/phone-handover", data={"on": "1"})
        with db.connect(Path(tmp_path / "c.sqlite")) as conn:
            assert reminders.phone_settings(conn)["handover"] is True
