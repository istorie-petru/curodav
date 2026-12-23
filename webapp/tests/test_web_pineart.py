"""Pineart in the browser: the page, its data, and the writes its screens make."""

import io

import pytest
from PIL import Image

from tests.test_music import client  # noqa: F401
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture(autouse=True)
def _token(request):
    if "client" in request.fixturenames:
        as_web_app(request.getfixturevalue("client"), "pineart")


def _png(colour="red", size=(40, 30)):
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def _save(client, colour="red", **data):
    got = client.post("/api/v1/media/art/items", files={"file": ("a.png", _png(colour), "image/png")}, data=data, headers=ORIGIN)
    assert got.status_code == 201
    return got.json()["uid"]


def _data(client):
    return client.get("/api/v1/media/art?sensitive=true").json()


def test_a_picture_is_kept_tagged_cropped_and_put_on_a_board(client):
    assert "pineart.js" in client.get("/pineart").text
    uid = _save(client, title="One", tags="coast,study")
    assert client.get(f"/pineart/image/{uid}?size=480").status_code == 200
    board = client.post("/api/v1/media/art/boards", json={"name": "Sea"}, headers=ORIGIN).json()["uid"]
    assert client.put(f"/api/v1/media/art/boards/{board}/items", json={"add": [uid]}, headers=ORIGIN).status_code == 200
    cover = client.post(f"/api/v1/media/art/items/{uid}/crop", json={"box": [0, 0, 0.5, 0.5], "target": "board_cover", "board": board}, headers=ORIGIN).json()["uid"]
    version = client.post(f"/api/v1/media/art/items/{uid}/crop", json={"box": [0, 0, 0.5, 0.5], "target": "version", "width": 10, "show": True}, headers=ORIGIN).json()["uid"]
    client.patch(f"/api/v1/media/art/items/{version}", json={"variant_label": "detail"}, headers=ORIGIN)
    found = _data(client)
    item = found["items"][0]
    assert item["shown"] == version and item["width"] == 10 and [v["label"] for v in item["versions"]] == ["", "detail"]
    assert next(b for b in found["boards"] if b["uid"] == board)["cover"] == cover
    own = client.get(f"/pineart/image/{uid}?own=1").content
    assert Image.open(io.BytesIO(own)).size == (40, 30)
    client.delete(f"/api/v1/media/art/items/{uid}/versions/{version}", headers=ORIGIN)
    assert len(_data(client)["items"]) == 2


def test_keywords_categories_and_the_bin(client):
    uid = _save(client, "blue", tags="old")
    assert client.put("/api/v1/media/art/categories/Place", json={"color": "#112233"}, headers=ORIGIN).status_code == 200
    client.put("/api/v1/media/art/keywords/old", json={"name": "sea shore", "category": "Place", "sensitive": True}, headers=ORIGIN)
    word = _data(client)["keywords"][0]
    assert (word["name"], word["category"], word["sensitive"]) == ("sea shore", "Place", True)
    client.delete(f"/api/v1/media/art/items/{uid}", headers=ORIGIN)
    assert [t["uid"] for t in _data(client)["trash"]] == [uid]
    client.delete(f"/api/v1/media/art/items/{uid}?forever=true", headers=ORIGIN)
    assert _data(client)["trash"] == [] and client.get(f"/pineart/image/{uid}").status_code == 404
    assert client.patch("/api/v1/media/art/boards/nope", json={"name": "x"}, headers=ORIGIN).status_code == 404


def test_a_pineart_host_opens_pineart_at_its_root(client):
    got = client.get("/", headers={"Host": "pineart.example.test"}, follow_redirects=False)
    assert got.status_code == 303 and got.headers["location"] == "/pineart"
