"""The sign-in kit (src/apps/kit/) is any app's, not only Captures': a bare worker named classroom gets accounts made from a setup
code, a recovery password, two-step under its own name, phones, "Sign in with Curodav" for the admin, and a cookie that never
reaches another app."""

from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from src.apps.kit import accounts, sessions, signin, store as kit_store, worker
from tests.captures_helpers import BASE, ORIGIN, PASSWORD, SECRET, FakeHub, cap  # noqa: F401

NAME = "classroom"


class Bare:
    def __init__(self, data):
        sessions.reset_limits()
        data.mkdir(parents=True)
        self.hub = FakeHub()
        self.app = worker.build(NAME, "Curodav Classroom", data, data / "templates", self.hub, SECRET)
        conn = kit_store.connect(self.app.state.db_path)
        try:
            kit_store.migrate(conn, [])
        finally:
            conn.close()

        @self.app.get(f"/{NAME}/me")
        def me(user=Depends(signin.account)):
            return {"username": user["username"], "admin": bool(user["admin"])}

    def conn(self):
        return kit_store.connect(self.app.state.db_path)

    def client(self) -> TestClient:
        return TestClient(self.app, base_url=BASE, headers=ORIGIN)


@pytest.fixture
def bare(tmp_path) -> Bare:
    return Bare(tmp_path / "apps" / NAME)


def _student(bare: Bare) -> tuple[dict, str]:
    conn = bare.conn()
    try:
        return accounts.create(conn, "elev.unu", "Elev Unu", 0)
    finally:
        conn.close()


def test_a_student_made_from_a_code_signs_in_only_to_this_app(bare):
    made, code = _student(bare)
    browser = bare.client()
    shown = browser.post(f"/{NAME}/setup", data={"code": code, "password": PASSWORD, "again": PASSWORD})
    assert shown.status_code == 200 and "Curodav Classroom" in shown.text
    assert browser.get(f"/{NAME}/me").json() == {"username": made["username"], "admin": False}
    signed = bare.client().post(f"/{NAME}/signin", data={"username": made["username"], "password": PASSWORD}, follow_redirects=False)
    cookie = signed.headers["set-cookie"]
    assert cookie.startswith(sessions.cookie(NAME) + "=") and f"Path=/{NAME}" in cookie and "HttpOnly" in cookie
    assert sessions.cookie(NAME) != sessions.cookie("captures")


def test_a_captures_session_does_not_open_another_app(bare, cap):
    ana = cap.make("ana")
    captures_browser = cap.signed_in(ana)
    raw = captures_browser.cookies.get(sessions.cookie("captures"))
    stranger = bare.client()
    stranger.cookies.set(sessions.cookie("captures"), raw, path=f"/{NAME}")
    assert stranger.get(f"/{NAME}/me").status_code == 401


def test_the_recovery_password_sets_a_new_one_and_is_replaced(bare):
    made, code = _student(bare)
    conn = bare.conn()
    try:
        _, recovery = accounts.finish_setup(conn, code, PASSWORD)
    finally:
        conn.close()
    new = "another long password"
    answer = bare.client().post(f"/{NAME}/recover", data={"username": made["username"], "recovery": recovery, "password": new, "again": new})
    assert answer.status_code == 200
    again = bare.client().post(f"/{NAME}/recover", data={"username": made["username"], "recovery": recovery, "password": new, "again": new})
    assert again.status_code == 400, "a recovery password works once"
    assert bare.client().post(f"/{NAME}/signin", data={"username": made["username"], "password": new}, follow_redirects=False).status_code == 303


def test_two_step_and_phones_carry_the_apps_own_name(bare):
    made, code = _student(bare)
    conn = bare.conn()
    try:
        accounts.finish_setup(conn, code, PASSWORD)
        _, link = accounts.two_step_start(conn, made["id"], "Curodav Classroom")
    finally:
        conn.close()
    assert unquote(link).startswith("otpauth://totp/Curodav Classroom:") and "Captures" not in unquote(link)
    phone = bare.client().post(f"/api/v1/{NAME}/signin", json={"username": made["username"], "password": PASSWORD, "device": "Tablet"})
    assert phone.status_code == 200 and phone.json()["account"]["username"] == made["username"]


def test_sign_in_with_curodav_makes_the_admin_of_this_app(bare):
    browser = bare.client()
    start = browser.get(f"/{NAME}/signin/curodav", follow_redirects=False)
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["redirect_uri"] == [f"{BASE}/{NAME}/signin/curodav/done"]
    done = browser.get(f"/{NAME}/signin/curodav/done", params={"code": "good", "state": query["state"][0]}, follow_redirects=False)
    assert done.status_code == 303 and bare.hub.revoked == ["hub-access"]
    assert browser.get(f"/{NAME}/me").json()["admin"] is True
