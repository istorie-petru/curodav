"""The web picker's routes: the same pictures as the API, behind the session, and the upload window that offers them."""

from __future__ import annotations

import pytest

from cd_tags import tag
from tests.test_music import client  # noqa: F401
from tests.test_web_pineart import ORIGIN, _save
from tests.web_api import as_web_app


@pytest.fixture(autouse=True)
def _token(request):
    if "client" in request.fixturenames:
        as_web_app(request.getfixturevalue("client"), "pineart")


def test_the_picker_lists_albums_and_serves_small_copies(client):
    uid = _save(client, title="Red")
    got = client.get("/picker/list").json()
    assert [i["uid"] for i in got["items"]] == [uid] and got["next"] == ""
    assert client.get("/picker/list", params={"q": "nothing"}).json()["items"] == []
    board = client.post("/api/v1/media/art/boards", json={"name": "Sea"}, headers=ORIGIN).json()["uid"]
    client.put(f"/api/v1/media/art/boards/{board}/items", json={"add": [uid]}, headers=ORIGIN)
    assert client.get("/picker/albums").json()["albums"][0]["count"] == 1
    assert client.get("/picker/list", params={"album": board}).json()["items"][0]["uid"] == uid
    assert client.get(f"/picker/{uid}", params={"w": 100}).headers["content-type"] == "image/webp"
    assert client.get("/picker/nobody").status_code == 404


def test_the_upload_window_offers_the_picker(client):
    page = client.get("/settings/profile-photo/upload").text
    assert tag(page, "cd-uploads")["ratio"] == "1"


def test_the_banner_window_offers_the_picker_too(client):
    assert tag(client.get("/banners/editor").text, "cd-uploads")["ratio"] == "12"


def test_the_picker_can_keep_to_pictures_that_suit_the_shape(client):
    wide = _save(client, title="Wide")
    got = lambda fit: [i["uid"] for i in client.get("/picker/list", params={"fit": fit}).json()["items"]]
    assert got(1) == [wide] and got(1.33) == [wide] and got(12) == [wide] and got(0.6667) == []
    assert len(client.get("/picker/list").json()["items"]) == 1
