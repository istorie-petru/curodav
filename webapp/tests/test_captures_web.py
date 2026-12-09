"""The Captures page in the browser: it loads with the shared pieces, answers behind the login, and a file added there appears once."""

from __future__ import annotations

import hashlib
import io

import pytest
from PIL import Image

from tests.test_api_access import app_client  # noqa: F401

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def client(app_client, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "library,captures")
    assert app_client.get("/captures").status_code in (302, 303), "it needs the normal login"
    app_client.post("/login", data={"username": "alice", "password": "s3cret-pass"}, headers=ORIGIN)
    return app_client


def _jpeg(colour="red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (120, 80), colour).save(out, "JPEG")
    return out.getvalue()


def test_the_page_loads_the_shared_tools_and_the_avatar_menu(client):
    page = client.get("/captures").text
    for needle in ("tokens.css", "themes.css", "ui/theme.js", "ui/modal.js", "ui/menu.js", "ui/profile_menu.js", "ui/drop.js", "captures/captures.js", 'data-mode="system"', "#/favourites"):
        assert needle in page, needle


def test_a_file_added_in_chunks_or_whole_appears_once_and_can_be_binned(client):
    data = _jpeg()
    made = client.post("/captures/uploads", json={"name": "a.jpg", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}, headers=ORIGIN).json()
    assert client.put(f"/captures/uploads/{made['id']}", params={"offset": 0}, content=data[:100], headers=ORIGIN).json() == {"received": 100}
    wrong = client.put(f"/captures/uploads/{made['id']}", params={"offset": 0}, content=data[:5], headers=ORIGIN)
    assert wrong.status_code == 409 and wrong.json() == {"received": 100}
    client.put(f"/captures/uploads/{made['id']}", params={"offset": 100}, content=data[100:], headers=ORIGIN)
    uid = client.post(f"/captures/uploads/{made['id']}/finish", json={}, headers=ORIGIN).json()["uid"]
    again = client.post("/captures/upload", files={"file": ("b.jpg", data, "image/jpeg")}, headers=ORIGIN).json()
    assert again == {"uid": uid, "new": False}
    assert [i["uid"] for i in client.get("/captures/data/items").json()["items"]] == [uid]
    assert client.get("/captures/data/summary").json()["total"] == 1
    assert client.get(f"/captures/image/{uid}").status_code == 200 and client.get(f"/captures/file/{uid}", headers={"Range": "bytes=0-9"}).status_code == 206
    assert client.post(f"/captures/item/{uid}", json={"favourite": True}, headers=ORIGIN).status_code == 200
    assert client.post(f"/captures/item/{uid}/delete", json={}, headers=ORIGIN).status_code == 200
    assert client.get("/captures/data/items").json()["items"] == []
    assert client.post(f"/captures/item/{uid}/restore", json={}, headers=ORIGIN).status_code == 200
    assert client.post("/captures/upload", files={"file": ("x.txt", b"hi", "text/plain")}, headers=ORIGIN).status_code == 422
    assert client.post("/captures/item/nope/delete", json={}, headers=ORIGIN).status_code == 404


def test_a_host_name_starting_with_captures_opens_it_at_the_root(client):
    answer = client.get("/", headers={"host": "captures.example.test"})
    assert answer.status_code in (302, 303)


def test_backups_can_include_photos_from_data_and_maintenance(client):
    page = client.get("/settings/data-maintenance").text
    assert "Files in backups" in page and "With pictures and photos" in page
    from src import picture_backups
    assert picture_backups.level(client.app.state.settings.db_path) == "all"  # the default: photos are backed up too
    assert client.post("/settings/picture-backups", data={"level": "mirror"}, headers=ORIGIN).status_code == 303
    assert picture_backups.level(client.app.state.settings.db_path) == "mirror"
    client.post("/settings/picture-backups", data={"level": "everything"}, headers=ORIGIN)
    assert picture_backups.level(client.app.state.settings.db_path) == "all"


def test_the_similar_review_answers_on_the_web(client):
    assert "#/similar" in client.get("/captures").text
    got = client.get("/captures/data/similar").json()
    assert got == {"groups": [], "waiting": 0}
    assert client.post("/captures/similar/keep", json={"uids": ["x"]}, headers=ORIGIN).json() == {"kept": 1}
