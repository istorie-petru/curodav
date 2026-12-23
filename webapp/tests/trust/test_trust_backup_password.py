"""The promise: a browser left signed in does not give the backup password away. Settings shows it only after the account's password,
and a code when two-step sign-in is on; once, and to that session alone."""

from __future__ import annotations

import pytest

from src import restic_backup, two_step
from tests.test_restic_backup import stand_in
from tests.trust.conftest import PASSWORD, sign_in

PATH = "/settings/backups/password"


@pytest.fixture
def secret(data, tmp_path, monkeypatch) -> str:
    monkeypatch.setenv("CC_RESTIC_BIN", stand_in(tmp_path))
    data.backups.mkdir(exist_ok=True)
    restic_backup.set_up(data.db, data.backups)
    monkeypatch.setenv("CC_RESTIC_BIN", "")  # only the password matters here
    return restic_backup.password(data.db)


def test_nobody_sees_it_without_signing_in(app, secret):
    answer = app.get(PATH)
    assert answer.status_code in (302, 303, 401) and secret not in answer.text
    assert app.post(PATH, data={"password": PASSWORD}).status_code in (302, 303, 401)


def test_a_signed_in_browser_is_asked_for_the_password_and_sees_it_once(app, secret):
    sign_in(app)
    asked = app.get(PATH)
    assert asked.status_code == 200 and secret not in asked.text
    assert app.post(PATH, data={"password": "wrong"}).status_code == 400 and secret not in app.get(PATH).text
    assert app.post(PATH, data={"password": PASSWORD}).status_code == 303
    shown = app.get(PATH)
    assert secret in shown.text and shown.headers["cache-control"] == "no-store"
    assert secret not in app.get(PATH).text, "asked again the next time"
    assert secret not in app.get("/settings/backups").text


def test_another_session_cannot_use_the_answer_of_this_one(app, secret):
    sign_in(app)
    app.post(PATH, data={"password": PASSWORD})
    app.cookies.clear()
    sign_in(app)
    assert secret not in app.get(PATH).text


def test_two_step_sign_in_asks_for_a_code_too(app, data, secret):
    sign_in(app)
    with data.conn() as conn:
        key = two_step.start(conn)
        codes = two_step.confirm(conn, two_step.code_now(key))
    assert app.post(PATH, data={"password": PASSWORD}).status_code == 400
    assert app.post(PATH, data={"password": PASSWORD, "code": "000000"}).status_code == 400
    assert secret not in app.get(PATH).text
    assert app.post(PATH, data={"password": PASSWORD, "code": codes[0]}).status_code == 303
    assert secret in app.get(PATH).text


def test_guessing_is_stopped_and_does_not_sign_anyone_out(app, secret):
    sign_in(app)
    answers = [app.post(PATH, data={"password": f"guess {n}"}).status_code for n in range(30)]
    assert answers[0] == 400 and answers[-1] == 429
    assert app.post(PATH, data={"password": PASSWORD}).status_code == 429
    assert app.get("/settings/backups").status_code == 200


def test_written_down_ends_the_reminders(app, data, secret):
    sign_in(app)
    restic_backup.remind(data.db, data.backups)
    assert app.post(PATH + "/written").status_code == 303
    with data.conn() as conn:
        assert conn.execute("SELECT count(*) FROM notifications WHERE key LIKE 'backup-password:%'").fetchone()[0] == 0
    assert restic_backup.written_down(data.backups)
