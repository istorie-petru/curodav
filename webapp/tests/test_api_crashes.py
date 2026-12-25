"""Phone app crashes sent over /api/v1/crashes land in the server log."""

from __future__ import annotations

from src import log
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


def test_a_crash_is_written_to_the_log(app_client):
    h = _bearer(_personal_token(app_client, "read:media")[1])
    report = {"app": "sound", "version": "6.5.5.0 Focșani", "device": "Pixel 7, Android 15", "at": "2026-12-16T07:00:00Z",
              "trace": "java.lang.IllegalStateException: boom\n\tat org.curodav.sound.music.Player.play(Player.kt:84)"}
    got = app_client.post("/api/v1/crashes", json={"reports": [report]}, headers=h)
    assert got.json() == {"written": 1}
    found = [e for e in log.entries("errors") if e["component"] == "phone.sound"]
    assert "6.5.5.0 Focșani" in found[-1]["message"] and "Player.kt:84" in found[-1]["message"]


def test_a_desktop_crash_is_logged_as_the_desktop(app_client):
    h = _bearer(_personal_token(app_client, "read:media")[1])
    report = {"app": "desktop-service", "version": "0.1.0", "device": "laptop, Arch", "trace": "Traceback: KeyError: 'x'"}
    assert app_client.post("/api/v1/crashes", json={"reports": [report]}, headers=h).json() == {"written": 1}
    assert [e for e in log.entries("errors") if e["component"] == "desktop.service"]


def test_bad_reports_are_refused(app_client):
    h = _bearer(_personal_token(app_client, "read:media")[1])
    assert app_client.post("/api/v1/crashes", json={"reports": [{"app": "Sound!", "trace": "x"}]}, headers=h).status_code == 422
    assert app_client.post("/api/v1/crashes", json={"reports": [{"app": "sound", "trace": ""}]}, headers=h).status_code == 422
    assert app_client.post("/api/v1/crashes", json={"reports": "x"}, headers=h).status_code == 422
    assert app_client.post("/api/v1/crashes", json={"reports": []}).status_code == 401
