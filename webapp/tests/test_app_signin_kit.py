"""The sign-in every app beside the hub shares (src/apps/kit/), through Captures: setup codes, passwords, two-step, recovery, a
turned-off account, the limit on tries, the cookie's reach, the cross-site check and "Sign in with Curodav" for the admin."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlsplit

from src import two_step
from src.apps.kit import accounts, sessions
from tests.captures_helpers import PASSWORD, cap  # noqa: F401


def _signin(browser, username, password, **extra):
    return browser.post("/captures/signin", data={"username": username, "password": password, **extra}, follow_redirects=False)


def test_a_setup_code_works_once_and_gives_a_recovery_password(cap):
    conn = cap.conn()
    made, code = accounts.create(conn, "Ana", "Ana", 0)
    conn.close()
    assert made["username"] == "ana" and not made["set_up"]
    browser = cap.client()
    first = browser.post("/captures/setup", data={"code": code, "password": PASSWORD, "again": PASSWORD})
    assert first.status_code == 200 and "recovery" in first.text.lower()
    again = cap.client().post("/captures/setup", data={"code": code, "password": PASSWORD, "again": PASSWORD})
    assert again.status_code == 400, "a setup code works once"
    conn = cap.conn()
    row = conn.execute("SELECT password_hash, setup_hash FROM accounts WHERE id = ?", (made["id"],)).fetchone()
    conn.close()
    assert row["password_hash"].startswith("argon2id$") and row["setup_hash"] == ""


def test_signing_in_sets_a_cookie_only_for_captures_and_signing_out_ends_it(cap):
    ana = cap.make("ana")
    browser = cap.client()
    answer = _signin(browser, "ana", PASSWORD, next="https://elsewhere.example/x")
    assert answer.status_code == 303 and answer.headers["location"] == "/captures", "a next outside the app is not followed"
    cookie = answer.headers["set-cookie"]
    assert "Path=/captures" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert browser.post("/captures/web-token").status_code == 200
    browser.post("/captures/signout")
    conn = cap.conn()
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE account = ?", (ana["id"],)).fetchone()[0] == 0
    conn.close()


def test_a_wrong_password_is_refused_and_too_many_tries_wait(cap):
    cap.make("ana")
    browser = cap.client()
    for _ in range(sessions.LIMIT):
        assert _signin(browser, "ana", "wrong password here").status_code == 400
    assert _signin(browser, "ana", PASSWORD).status_code == 429, "even the right password waits once the limit is reached"
    assert _signin(browser, "admin", "anything").status_code == 429


def test_the_admin_has_no_password_and_signs_in_only_with_curodav(cap):
    cap.admin()
    assert _signin(cap.client(), "admin", "").status_code == 400


def test_two_step_asks_for_a_code_used_once(cap):
    ana = cap.make("ana")
    browser = cap.signed_in(ana)
    conn = cap.conn()
    key, link = accounts.two_step_start(conn, ana["id"])
    assert link.startswith("otpauth://totp/")
    accounts.two_step_confirm(conn, ana["id"], two_step.code_now(key))
    conn.close()
    browser.post("/captures/signout")
    answer = _signin(browser, "ana", PASSWORD)
    assert answer.status_code == 303 and answer.headers["location"].startswith("/captures/signin/code")
    assert browser.post("/captures/web-token").status_code == 401, "not in before the code"
    assert browser.post("/captures/signin/code", data={"code": "000000"}).status_code == 400
    later = two_step.code_now(key, time.time() + 30)  # the next step: the one used to turn it on is spent
    done = browser.post("/captures/signin/code", data={"code": later}, follow_redirects=False)
    assert done.status_code == 303 and browser.post("/captures/web-token").status_code == 200
    conn = cap.conn()
    assert not accounts.check_code(conn, ana["id"], later), "a code is used once"
    conn.close()


def test_a_forgotten_password_is_set_again_with_the_recovery_password(cap):
    conn = cap.conn()
    made, code = accounts.create(conn, "bo", "Bo", 0)
    _account, recovery = accounts.finish_setup(conn, code, PASSWORD)
    conn.close()
    signed = cap.signed_in(accounts.get(cap.conn(), made["id"]))
    new = "another long password"
    wrong = cap.client().post("/captures/recover", data={"username": "bo", "recovery": "WRONG-WRONG", "password": new, "again": new})
    assert wrong.status_code == 400
    right = cap.client().post("/captures/recover", data={"username": "bo", "recovery": recovery, "password": new, "again": new})
    assert right.status_code == 200
    assert signed.post("/captures/web-token").status_code == 401, "the old sessions end"
    assert _signin(cap.client(), "bo", new).status_code == 303
    assert cap.client().post("/captures/recover", data={"username": "bo", "recovery": recovery, "password": new, "again": new}).status_code == 400, \
        "a recovery password works once"


def test_a_turned_off_account_cannot_sign_in_and_is_signed_out(cap):
    ana = cap.make("ana")
    browser = cap.signed_in(ana)
    conn = cap.conn()
    accounts.change(conn, ana["id"], disabled=True)
    conn.close()
    assert browser.post("/captures/web-token").status_code == 401
    assert _signin(cap.client(), "ana", PASSWORD).status_code == 400


def test_a_change_from_another_site_is_refused(cap):
    browser = cap.signed_in(cap.make("ana"))
    answer = browser.post("/captures/item/x", json={"favourite": True}, headers={"Origin": "https://evil.example"})
    assert answer.status_code == 403


def test_sign_in_with_curodav_makes_the_admin_and_ends_the_hub_token(cap):
    browser = cap.client()
    start = browser.get("/captures/signin/curodav", follow_redirects=False)
    assert start.status_code == 303 and start.headers["location"].startswith("/oauth/authorize?")
    query = parse_qs(urlsplit(start.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"] and query["client_id"] == ["client-1"]
    state = query["state"][0]
    assert browser.get("/captures/signin/curodav/done", params={"code": "good", "state": "forged"}).status_code == 400
    done = browser.get("/captures/signin/curodav/done", params={"code": "good", "state": state}, follow_redirects=False)
    assert done.status_code == 303 and cap.hub.revoked == ["hub-access"], "the hub's token is ended at once"
    assert browser.get("/captures/settings").status_code == 200
    assert "István" in browser.get("/captures/settings").text
    assert cap.client().get("/captures/signin/curodav/done", params={"code": "good", "state": state}).status_code == 400, \
        "without the note in its cookie the answer is refused"


def _curodav_signin(cap):
    browser = cap.client()
    start = browser.get("/captures/signin/curodav", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    done = browser.get("/captures/signin/curodav/done", params={"code": "good", "state": state}, follow_redirects=False)
    assert done.status_code == 303
    return browser


def test_the_admin_wears_the_hubs_look_and_only_the_admin_gets_the_picture(cap, monkeypatch):
    """canon 2.2: the avatar at the right of the header. The admin's theme, accent and profile picture are copied at sign-in;
    the picture is served only to the admin, and everyone else has their initial and the default look."""
    picture = b"\xff\xd8\xff fake jpeg"
    monkeypatch.setattr(cap.hub, "profile", lambda access: {"name": "István", "theme": "nord", "accent": "#88c0d0", "avatar": "7", "banner": ""}, raising=False)
    monkeypatch.setattr(cap.hub, "picture", lambda access, kind: (picture, "image/jpeg"), raising=False)
    admin = _curodav_signin(cap)
    page = admin.get("/captures").text
    assert 'data-palette="nord"' in page and "--accent:#88c0d0" in page and 'src="/captures/look/avatar?v=7"' in page
    assert "/captures/look/banner" not in page, "no banner in the hub, none in the header"
    got = admin.get("/captures/look/avatar")
    assert got.status_code == 200 and got.content == picture and got.headers["content-type"] == "image/jpeg"
    assert admin.get("/captures/look/banner").status_code == 404
    ana = cap.signed_in(cap.make("ana", "Ana"))
    assert ana.get("/captures/look/avatar").status_code == 404, "another account never gets the admin's picture"
    theirs = ana.get("/captures").text
    assert "/captures/look/" not in theirs and 'data-palette="fidelity"' in theirs and ">A</span>" in theirs
    assert cap.client().get("/captures/look/avatar", follow_redirects=False).status_code in (303, 401)


def test_no_one_has_all_apps_in_captures(cap, monkeypatch):
    """István 2026-12-24: there is no All apps any more, in the hub or in an app; Captures' sidebar holds only its own places."""
    monkeypatch.setattr(cap.hub, "profile", lambda access: {"name": "István"}, raising=False)
    monkeypatch.setattr(cap.hub, "apps", lambda access: [{"title": "Plan", "apps": [{"key": "tasks", "name": "Tasks", "icon": "check-square", "href": "/tasks/open"}]}], raising=False)
    admin = _curodav_signin(cap)
    assert "data-all-apps" not in admin.get("/captures").text and "<cd-all-apps" not in admin.get("/captures/settings").text
    ana = cap.signed_in(cap.make("ana", "Ana"))
    assert "data-all-apps" not in ana.get("/captures").text


def test_a_hub_without_all_apps_keeps_the_look(cap, monkeypatch):
    def older(access):
        raise RuntimeError("404 on /api/v1/apps")
    monkeypatch.setattr(cap.hub, "profile", lambda access: {"name": "István", "accent": "#88c0d0"}, raising=False)
    monkeypatch.setattr(cap.hub, "apps", older, raising=False)
    page = _curodav_signin(cap).get("/captures").text
    assert "--accent:#88c0d0" in page and "data-all-apps" not in page


def test_a_look_that_cannot_be_copied_never_stops_the_sign_in(cap, monkeypatch):
    def broken(access, kind):
        raise RuntimeError("the hub is having a bad day")
    monkeypatch.setattr(cap.hub, "profile", lambda access: {"name": "István", "avatar": "3"}, raising=False)
    monkeypatch.setattr(cap.hub, "picture", broken, raising=False)
    admin = _curodav_signin(cap)
    page = admin.get("/captures").text
    assert "/captures/look/avatar" not in page and ">I</span>" in page and cap.hub.revoked == ["hub-access"]
