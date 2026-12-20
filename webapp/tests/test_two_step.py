"""Two-step sign-in (src/two_step.py, routers/auth.py /login/code, routers/settings_two_step.py)."""

from __future__ import annotations

import re
import time
import tempfile
import uuid
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.testclient import TestClient

from src import auth, db, secret_store, two_step
from src.config import Settings
from src.routers import auth as auth_router
from src.routers import settings_two_step

T0 = 1_800_000_000.0  # a fixed moment, so codes do not depend on the clock


@pytest.fixture(autouse=True)
def _clean_limits():
    auth.reset_rate_limits()
    yield
    auth.reset_rate_limits()


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "curodav.sqlite") as c:
        yield c


def _on(conn, at=T0) -> tuple[str, list[str]]:
    """Turns two-step sign-in on with a code from a minute before `at` (pass time.time() when the app checks codes)."""
    key = two_step.start(conn)
    codes = two_step.confirm(conn, two_step.code_now(key, at - 60), at - 60)
    assert codes
    return key, codes


# ------------------------------------------------------------------ the codes


def test_rfc6238_test_vector():
    # RFC 6238 appendix B, SHA-1 key "12345678901234567890" at 59 s gives 94287082; six digits are its last six.
    key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert two_step.code_now(key, 59) == "287082"
    assert two_step.code_now(key, 1111111109) == "081804"


def test_off_until_a_correct_code_confirms_the_key(conn):
    key = two_step.start(conn)
    assert not two_step.is_on(conn)
    assert two_step.confirm(conn, "000000" if two_step.code_now(key, T0) != "000000" else "111111", T0) is None
    assert not two_step.is_on(conn)
    codes = two_step.confirm(conn, two_step.code_now(key, T0), T0)
    assert two_step.is_on(conn) and len(codes) == 10 and len(set(codes)) == 10
    assert two_step.pending_key(conn) is None


def test_the_key_lives_in_the_secrets_file_not_the_database(conn):
    _on(conn)
    assert conn.execute("SELECT COUNT(*) FROM app_meta WHERE key LIKE 'auth_totp%'").fetchone()[0] == 0
    assert secret_store.get(conn, two_step.KEY)


def test_a_code_from_the_step_before_or_after_works(conn):
    key, _ = _on(conn)
    assert two_step.check(conn, two_step.code_now(key, T0 - 30), T0)
    assert two_step.check(conn, two_step.code_now(key, T0 + 30), T0)


def test_an_old_code_fails(conn):
    key, _ = _on(conn)
    assert not two_step.check(conn, two_step.code_now(key, T0 - 120), T0)


def test_each_code_signs_in_once(conn):
    key, _ = _on(conn)
    code = two_step.code_now(key, T0)
    assert two_step.check(conn, code, T0)
    assert not two_step.check(conn, code, T0 + 5)


def test_a_backup_code_works_once_and_ignores_case_and_dash(conn):
    _, codes = _on(conn)
    assert two_step.check(conn, codes[3].upper().replace("-", " "), T0)
    assert not two_step.check(conn, codes[3], T0)
    assert two_step.backup_codes_left(conn) == 9


def test_new_backup_codes_replace_the_old_ones(conn):
    _, codes = _on(conn)
    fresh = two_step.new_backup_codes(conn)
    assert not two_step.check(conn, codes[0], T0)
    assert two_step.check(conn, fresh[0], T0)


def test_turning_off_forgets_everything(conn):
    _on(conn)
    two_step.turn_off(conn)
    assert not two_step.is_on(conn) and two_step.backup_codes_left(conn) == 0


def test_the_recovery_token_reset_turns_two_step_off(conn):
    _on(conn)
    from types import SimpleNamespace

    settings = SimpleNamespace(auth_session_secret=None, auth_username=None, auth_password=None, deploy_mode="local")
    auth.reset_credentials_with_token(settings, conn, auth.ensure_recovery_token(conn), "alice", "long-enough-pw")
    assert not two_step.is_on(conn)


def test_a_pending_note_never_passes_as_a_session():
    note = two_step.pending_token("secret", "alice")
    assert two_step.read_pending("secret", note) == "alice"
    assert auth.read_session_token("secret", note) is None


def test_the_otpauth_link_names_curodav_and_the_account():
    link = two_step.otpauth_link("ABCDEFGH", "alice")
    assert link.startswith("otpauth://totp/Curodav:alice?") and "secret=ABCDEFGH" in link and "issuer=Curodav" in link


# ------------------------------------------------------------------ the login


def _settings(tmp_path) -> Settings:
    base = Settings(db_path=tmp_path / f"two-step-{uuid.uuid4().hex}.sqlite", backup_dir=Path(tempfile.gettempdir()) / "x",
                    photo_cache_dir=Path(tempfile.gettempdir()) / "y")
    return replace(base, auth_username="alice", auth_password="s3cret", auth_session_secret="test-signing-secret")


def _app(settings) -> FastAPI:
    app = FastAPI()
    app.state.settings = settings
    app.state.bridge = None
    app.include_router(auth_router.router)
    app.include_router(settings_two_step.router)

    @app.get("/hello")
    def hello():
        return JSONResponse({"hello": "world"})

    app.add_middleware(auth.AuthMiddleware)
    return app


def _log_in(client, password="s3cret", next_url="/hello"):
    return client.post("/login", data={"username": "alice", "password": password, "next": next_url})


def test_without_two_step_the_password_alone_signs_in(tmp_path):
    client = TestClient(_app(_settings(tmp_path)), follow_redirects=False)
    resp = _log_in(client)
    assert resp.status_code == 303 and resp.headers["location"] == "/hello"
    assert client.get("/hello").status_code == 200


def test_with_two_step_the_password_leads_to_the_code_page(tmp_path):
    settings = _settings(tmp_path)
    with db.connect(settings.db_path) as c:
        _on(c, at=time.time())
    client = TestClient(_app(settings), follow_redirects=False)
    resp = _log_in(client)
    assert resp.status_code == 303 and resp.headers["location"].startswith("/login/code")
    assert auth.SESSION_COOKIE not in resp.cookies
    assert client.get("/hello").status_code == 302  # not signed in yet
    assert client.get("/login/code").status_code == 200

    resp = client.post("/login/code", data={"code": "12345", "next": "/hello"})
    assert resp.status_code == 401
    with db.connect(settings.db_path) as c:
        code = two_step.code_now(secret_store.get(c, two_step.KEY))
    resp = client.post("/login/code", data={"code": code, "next": "/hello"})
    assert resp.status_code == 303 and resp.headers["location"] == "/hello"
    assert client.get("/hello").status_code == 200


def test_the_code_page_without_a_password_goes_back_to_login(tmp_path):
    settings = _settings(tmp_path)
    with db.connect(settings.db_path) as c:
        _on(c)
    client = TestClient(_app(settings), follow_redirects=False)
    assert client.get("/login/code").headers["location"].startswith("/login")
    assert client.post("/login/code", data={"code": "123456"}).headers["location"] == "/login"


def test_the_password_does_not_reset_the_code_limit(tmp_path):
    settings = _settings(tmp_path)
    with db.connect(settings.db_path) as c:
        _on(c)
    client = TestClient(_app(settings), follow_redirects=False)
    for _ in range(auth.RATE_LIMIT_MAX_ATTEMPTS):
        _log_in(client)
        client.post("/login/code", data={"code": "badbadbad1"})
    _log_in(client)
    assert client.post("/login/code", data={"code": "badbadbad1"}).status_code == 429


# ------------------------------------------------------------------ settings


def _signed_in_client(settings) -> TestClient:
    client = TestClient(_app(settings), follow_redirects=False)
    assert _log_in(client).status_code == 303
    return client


def test_turning_on_from_settings_keeps_the_session(tmp_path):
    settings = _settings(tmp_path)
    client = _signed_in_client(settings)
    window = client.get("/settings/two-step/on")
    assert window.status_code == 200 and "<svg" in window.text
    with db.connect(settings.db_path) as c:
        key = two_step.pending_key(c)
    shown = re.sub(r"\s", "", re.search(r'class="api-secret">([A-Z2-7 ]+)<', window.text).group(1))
    assert shown == key
    assert client.post("/settings/two-step/on", data={"code": "x"}).status_code == 400
    resp = client.post("/settings/two-step/on", data={"code": two_step.code_now(key)})
    assert resp.status_code == 303 and resp.headers["location"] == "/settings/two-step/backup-codes"
    codes_page = client.get("/settings/two-step/backup-codes")
    assert codes_page.text.count("<li><code>") == 10
    assert client.get("/settings/two-step/backup-codes").text.count("<li><code>") == 0  # shown once
    assert client.get("/hello").status_code == 200  # still signed in


def test_turning_off_needs_a_code(tmp_path):
    settings = _settings(tmp_path)
    client = _signed_in_client(settings)
    with db.connect(settings.db_path) as c:
        _, codes = _on(c, at=time.time())
    assert client.post("/settings/two-step/off", data={"code": "nope"}).status_code == 400
    with db.connect(settings.db_path) as c:
        assert two_step.is_on(c)
    assert client.post("/settings/two-step/off", data={"code": codes[0]}).status_code == 303
    with db.connect(settings.db_path) as c:
        assert not two_step.is_on(c)
    assert client.get("/hello").status_code == 200
