"""The promise: with two-step sign-in on, the password alone opens nothing, and only the owner's recovery token turns it off
from outside. Losing this makes a leaked password enough to read everything."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

from src import auth, two_step
from tests.trust.conftest import PASSWORD, USER, secrets_of, sign_in, signed_in


@pytest.fixture
def codes(data) -> list[str]:
    """Two-step sign-in is on; the ten backup codes."""
    with data.conn() as conn:
        key = two_step.start(conn)
        then = time.time() - 120  # a code from two minutes ago, so the current one is still unused
        return two_step.confirm(conn, two_step.code_now(key, then), then)


def _code(data) -> str:
    return two_step.code_now(secrets_of(data)[two_step.KEY])


def test_the_password_alone_opens_no_page_and_gets_no_session(codes, app, data):
    answer = sign_in(app)
    assert answer.headers["location"].startswith("/login/code")
    assert auth.SESSION_COOKIE not in app.cookies and not signed_in(app)
    with data.conn() as conn:
        assert conn.execute("SELECT count(*) FROM login_sessions").fetchone()[0] == 0


def test_the_note_between_password_and_code_is_not_a_session(codes, app):
    sign_in(app)
    note = app.cookies.get(two_step.PENDING_COOKIE, path="/login")
    assert note
    app.cookies.set(auth.SESSION_COOKIE, note)
    assert not signed_in(app)


def test_a_code_without_the_password_opens_nothing(codes, app, data):
    answer = app.post("/login/code", data={"code": _code(data), "next": "/settings"})
    assert answer.headers["location"] == "/login" and not signed_in(app)


@pytest.mark.parametrize("wrong", ["", "0", "000000 or 1", "abcde-fghjk"])
def test_a_wrong_code_opens_nothing(codes, app, wrong):
    sign_in(app)
    assert app.post("/login/code", data={"code": wrong}).status_code == 401
    assert not signed_in(app)


def test_the_password_and_the_code_together_sign_in(codes, app, data):
    sign_in(app)
    assert app.post("/login/code", data={"code": _code(data)}).status_code == 303
    assert signed_in(app)


def test_a_code_signs_in_once(codes, app, data):
    code = _code(data)
    sign_in(app)
    app.post("/login/code", data={"code": code})
    app.cookies.clear()
    sign_in(app)
    assert app.post("/login/code", data={"code": code}).status_code == 401
    assert not signed_in(app)


def test_a_backup_code_signs_in_once(codes, app):
    sign_in(app)
    assert app.post("/login/code", data={"code": codes[0]}).status_code == 303 and signed_in(app)
    app.cookies.clear()
    sign_in(app)
    assert app.post("/login/code", data={"code": codes[0]}).status_code == 401
    assert not signed_in(app)


def test_the_password_cannot_turn_two_step_off(codes, app, data):
    sign_in(app)
    app.post("/settings/two-step/off", data={"code": codes[0]})
    with data.conn() as conn:
        assert two_step.is_on(conn)


def test_a_restore_does_not_turn_two_step_off(app, data):
    from src import auto_backups

    name = auto_backups.make(data.db, data.backups, "manual").name  # from before it was on
    with data.conn() as conn:
        key = two_step.start(conn)
        two_step.confirm(conn, two_step.code_now(key))
    auto_backups.restore_all(data.db, data.backups, name)
    assert sign_in(app).headers["location"].startswith("/login/code") and not signed_in(app)


def _login_reset(monkeypatch, token: str) -> int:
    """What `curodav-ctl login reset` runs, answered from here."""
    spec = importlib.util.spec_from_file_location("password_reset", Path(__file__).resolve().parents[2] / "scripts" / "password_reset.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    answers = iter([token, USER])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": "a new password")
    return script.main([])


def test_login_reset_with_the_recovery_token_turns_two_step_off(codes, data, monkeypatch, capsys):
    from src.config import load_settings

    assert _login_reset(monkeypatch, secrets_of(data)[auth.AUTH_RECOVERY_TOKEN_KEY]) == 0
    with data.conn() as conn:
        assert not two_step.is_on(conn) and two_step.backup_codes_left(conn) == 0
        assert auth.verify_credentials(load_settings(), USER, "a new password", conn)


def test_login_reset_with_a_wrong_token_changes_nothing(codes, data, monkeypatch, capsys):
    from src.config import load_settings

    before = data.secrets.read_bytes()
    assert _login_reset(monkeypatch, "AAAA-AAAA-AAAA-AAAA") == 1
    assert data.secrets.read_bytes() == before
    with data.conn() as conn:
        assert two_step.is_on(conn) and auth.verify_credentials(load_settings(), USER, PASSWORD, conn)
