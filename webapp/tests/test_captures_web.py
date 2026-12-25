"""The Captures page in the browser, served by the Captures worker: it loads with the shared pieces, answers only behind the Captures
sign-in, and a file added there appears once."""

from __future__ import annotations

import hashlib
import io
import logging
from datetime import timedelta

import pytest
from PIL import Image

from src import api_log, clock
from src.apps.kit import sessions
from tests.captures_helpers import ADMIN_TOKEN, API, ORIGIN, bearer, cap  # noqa: F401


@pytest.fixture
def client(cap):
    stranger = cap.client()
    page = stranger.get("/captures", headers={"Accept": "text/html"}, follow_redirects=False)
    assert page.status_code == 303 and page.headers["location"] == "/captures/signin?next=/captures", "it needs the Captures sign-in"
    assert stranger.get("/api/v1/captures").status_code == 401
    return cap.signed_in(cap.make("anna"))


def _jpeg(colour="red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (120, 80), colour).save(out, "JPEG")
    return out.getvalue()


def test_the_page_loads_the_shared_tools_settings_and_sign_out(client):
    page = client.get("/captures").text
    for needle in ("tokens.css", "themes.css", "ui/theme.js", "ui/kit.js", "captures/captures.js", 'data-mode="system"',
                   'href="/captures/settings"', 'action="/captures/signout"'):
        assert needle in page, needle


def test_a_file_added_in_chunks_or_whole_appears_once_and_can_be_binned(client):
    data = _jpeg()
    made = client.post("/api/v1/captures/uploads", json={"name": "a.jpg", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}, headers=ORIGIN).json()
    assert client.put(f"/api/v1/captures/uploads/{made['id']}", params={"offset": 0}, content=data[:100], headers=ORIGIN).json() == {"received": 100}
    wrong = client.put(f"/api/v1/captures/uploads/{made['id']}", params={"offset": 0}, content=data[:5], headers=ORIGIN)
    assert wrong.status_code == 409 and wrong.json()["received"] == 100
    client.put(f"/api/v1/captures/uploads/{made['id']}", params={"offset": 100}, content=data[100:], headers=ORIGIN)
    uid = client.post(f"/api/v1/captures/uploads/{made['id']}/finish", json={}, headers=ORIGIN).json()["uid"]
    again = client.post("/api/v1/captures/files", files={"file": ("b.jpg", data, "image/jpeg")}, headers=ORIGIN).json()
    assert again == {"uid": uid, "new": False}
    assert [i["uid"] for i in client.get("/api/v1/captures").json()["items"]] == [uid]
    assert client.get("/api/v1/captures/summary").json()["total"] == 1
    assert client.get(f"/api/v1/captures/{uid}/rendition").status_code == 200 and client.get(f"/api/v1/captures/{uid}/file", headers={"Range": "bytes=0-9"}).status_code == 206
    assert client.post("/api/v1/captures/items", json={"uids": [uid], "favourite": True}, headers=ORIGIN).json() == {"changed": 1}
    assert client.post("/api/v1/captures/items", json={"uids": [uid], "bin": True}, headers=ORIGIN).json() == {"changed": 1}
    assert client.get("/api/v1/captures").json()["items"] == []
    assert client.post("/api/v1/captures/items", json={"uids": [uid], "restore": True}, headers=ORIGIN).json() == {"changed": 1}
    assert client.post("/api/v1/captures/files", files={"file": ("x.txt", b"hi", "text/plain")}, headers=ORIGIN).status_code == 422
    assert client.post("/api/v1/captures/items", json={"uids": ["nope"], "bin": True}, headers=ORIGIN).json() == {"changed": 0}


def test_the_similar_review_answers_on_the_web(client):
    assert "#/similar" in client.get("/captures").text
    got = client.get("/api/v1/captures/similar").json()
    assert got == {"groups": [], "waiting": 0, "by_look": False}
    assert client.post("/api/v1/captures/similar/keep", json={"uids": ["x"]}, headers=ORIGIN).json() == {"kept": 0}  # not one of the account's items
    uid = client.post("/api/v1/captures/files", files={"file": ("a.jpg", _jpeg(), "image/jpeg")}, headers=ORIGIN).json()["uid"]
    assert client.post("/api/v1/captures/similar/keep", json={"uids": [uid, "x"]}, headers=ORIGIN).json() == {"kept": 1}


# ---------------------------------------------------------------- the page's own token (kit/sessions.web_token)

def test_a_pages_token_lives_with_its_sign_in(cap):
    ana, bo = cap.make("ana"), cap.make("bo")
    stranger = cap.client()
    assert stranger.post("/captures/web-token").status_code == 401
    browser, other = cap.signed_in(ana), cap.signed_in(bo)
    assert browser.post("/captures/web-token", headers={"Origin": "https://elsewhere.example"}).status_code == 403
    cookie = browser.cookies.get(sessions.cookie("captures"))
    got = browser.post("/captures/web-token")
    assert got.headers["cache-control"] == "no-store" and [c.split("=")[0] for c in got.headers.get_list("set-cookie")] == ["cdv_media_captures"] and got.json()["expires_in"] == 1800
    assert browser.cookies.get(sessions.cookie("captures")) == cookie
    token = got.json()["token"]
    ask = lambda secret: stranger.get(API, headers=bearer(secret))  # noqa: E731
    assert ask(token).status_code == 200 and cookie not in token
    session, until, mac = token.removeprefix(sessions.WEB_PREFIX).split(".")
    theirs = other.post("/captures/web-token").json()["token"].removeprefix(sessions.WEB_PREFIX).split(".")[0]
    for forged in (f"{session}.{int(until) + 9}.{mac}", f"{theirs}.{until}.{mac}", f"{session}.{until}", "", "a.b.c"):
        assert ask(sessions.WEB_PREFIX + forged).json()["error"] == "invalid_token", forged
    sessions.reset_limits()
    browser.post("/captures/signout")
    assert ask(token).json()["error"] == "expired_token", "signing out ends it at once"


def test_a_token_that_ran_out_is_told_apart_and_is_not_guessing(cap):
    browser = cap.signed_in(cap.make("ana"))
    clock.set_override(clock.now() + timedelta(minutes=31))
    for _ in range(sessions.LIMIT + 5):
        assert browser.get(API).json()["error"] == "expired_token"
    cap.with_token(browser)
    assert browser.get(API).status_code == 200


def test_what_the_page_could_not_reach_is_written_down(cap, caplog):
    api_log.forget()
    browser = cap.signed_in(cap.make("ana"))
    with caplog.at_level(logging.WARNING):
        got = browser.post(API + "/problems", json={"problems": [{"method": "GET", "path": API + "?q=x", "kind": "network", "reason": "Failed to fetch"}]})
    assert got.json() == {"written": 1} and f"GET {API}: no answer (Failed to fetch)" in [r.getMessage() for r in caplog.records]
    assert cap.client().post(API + "/problems", json={"problems": []}).status_code == 401
    assert cap.client().post(API + "/problems", json={"problems": []}, headers=bearer(ADMIN_TOKEN)).json() == {"written": 0}


def test_every_page_has_the_frame_of_sound_and_plack(client):
    """canon 2.2 and 2.8: the avatar menu at the right (with Settings and Sign out), at most two page buttons besides Add, no
    floating button, Captures' sidebar with Settings at its foot; Settings is drawn in the same frame, as rows."""
    import re
    for url in ("/captures", "/captures/settings"):
        page = client.get(url).text
        assert 'class="header-profile"' in page and "avatar-circle" in page, url
        menu = page[page.index('class="header-profile"'):page.index("</cd-menu>")]
        assert 'href="/captures/settings"' in menu and 'action="/captures/signout"' in menu, url
        assert 'id="capSide"' in page and "cap-tabbar" in page and "cap-fab" not in page, url
    page = client.get("/captures").text
    bar = page[page.index("<cd-header-bar"):page.index("</cd-header-bar>")]
    tools = re.findall(r'<button type="button" class="icon-btn[^"]*"', bar)
    assert len(tools) <= 2, "at most two page buttons besides Add"
    # One timeline (István 2026-12-23): no view per way of looking in the sidebar; they are the Filters panel's.
    side = page[page.index('id="capSide"'):page.index("</aside>")]
    for gone in ("#/videos", "#/favourites", "#/people", "#/places", "#/folders", "#/similar"):
        assert gone not in side, gone
    assert 'href="#/archive"' in side and 'href="#/bin"' in side and 'href="#/albums"' in side and 'href="#/shared"' in side  # Shared kept (2026-12-24)
    settings = client.get("/captures/settings").text
    assert "settings-field-row" in settings and "<select" not in settings and "<table" not in settings
