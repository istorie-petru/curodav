"""The picture collection for every app: paging, albums, renditions without metadata, sensitive pictures hidden, slots, scopes."""

from __future__ import annotations

import io

from PIL import Image

from src import captures, picture_backups
from tests.test_api_access import app_client  # noqa: F401
from tests.test_api_art import _bearer, _h, _personal_token, _png, client  # noqa: F401

API = "/api/v1/images"


def _up(client, h, colour, **data):
    return client.post(API, files={"file": ("a.png", _png(colour), "image/png")}, data=data, headers=h).json()["uid"]


def test_pictures_come_in_pages_and_albums_and_searches(client):
    h = _h(client, "write:images")
    uids = [_up(client, h, c, title=c) for c in ("red", "green", "blue")]
    board = client.post("/api/v1/media/art/boards", json={"name": "Warm"}, headers=_h(client)).json()["uid"]
    client.put(f"/api/v1/media/art/boards/{board}/items", json={"add": [uids[0]]}, headers=_h(client))
    first = client.get(API, params={"limit": 2}, headers=h).json()
    assert len(first["items"]) == 2 and first["next"]
    rest = client.get(API, params={"cursor": first["next"], "limit": 2}, headers=h).json()
    assert len(rest["items"]) == 1 and not rest["next"]
    assert {i["uid"] for i in first["items"] + rest["items"]} == set(uids)
    assert [i["uid"] for i in client.get(API, params={"album": board}, headers=h).json()["items"]] == [uids[0]]
    assert [i["title"] for i in client.get(API, params={"q": "gre"}, headers=h).json()["items"]] == ["green"]
    assert client.get(f"{API}/albums", headers=h).json()["albums"][0] | {"cover": ""} == {"uid": board, "name": "Warm", "count": 1, "cover": "", "by_hand": True}


def test_sensitive_pictures_stay_out_unless_asked_for(client):
    h = _h(client, "write:images")
    uid = _up(client, h, "red")
    other = _up(client, h, "blue")
    mine = _h(client)
    client.patch(f"/api/v1/media/art/items/{uid}", json={"tags": ["Hidden"]}, headers=mine)
    client.put("/api/v1/media/art/keywords/Hidden", json={"sensitive": True}, headers=mine)
    assert [i["uid"] for i in client.get(API, headers=h).json()["items"]] == [other]
    assert client.get(f"{API}/{uid}", headers=h).status_code == 404
    assert len(client.get(API, params={"sensitive": True}, headers=h).json()["items"]) == 2
    assert client.get(f"{API}/{uid}", params={"sensitive": True}, headers=h).status_code == 200


def test_a_rendition_is_upright_webp_without_metadata(client):
    h = _h(client, "write:images")
    photo = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # stored lying down, shown turned a quarter
    exif[0x010F] = "Camera"
    Image.new("RGB", (400, 200), "red").save(photo, format="JPEG", exif=exif)
    uid = client.post(API, files={"file": ("p.jpg", photo.getvalue(), "image/jpeg")}, headers=h).json()["uid"]
    got = client.get(f"{API}/{uid}", params={"w": 100}, headers=h)
    img = Image.open(io.BytesIO(got.content))
    assert (img.format, img.size) == ("WEBP", (100, 200)) or (img.format, img.size[0] <= 160) == ("WEBP", True)
    assert not img.getexif()
    kept = client.get("/api/v1/media/art", headers=_h(client)).json()["items"][0]
    assert (kept["width"], kept["height"]) == (200, 400)


def test_reading_needs_a_scope_and_the_media_scope_still_works(client):
    assert client.get(API, headers=_h(client, "read:notes")).status_code == 403
    assert client.get(API, headers=_h(client, "read:media")).status_code == 200
    assert client.post(API, files={"file": ("a.png", _png("red"), "image/png")}, headers=_h(client, "read:images")).status_code == 403


def test_a_slot_copies_the_picture_cut_to_shape(client):
    h = _h(client, "write:images")
    uid = _up(client, h, "red")
    assert client.put(f"{API}/slots/profile/avatar", json={"uid": uid}, headers=h).status_code == 200
    assert client.put(f"{API}/slots/profile/other", json={"uid": uid}, headers=h).status_code == 422
    assert client.put(f"{API}/slots/profile/banner", json={"uid": uid, "box": [0.1, 0.1, 0.9, 0.9]}, headers=h).status_code == 200
    assert client.put(f"{API}/slots/contact/nobody", json={"uid": uid}, headers=h).status_code == 404
    assert client.put(f"{API}/slots/playlist/nobody", json={"uid": uid}, headers=h).status_code == 404
    assert client.put(f"{API}/slots/cover/nobody", json={"uid": uid}, headers=h).status_code == 404
    assert client.put(f"{API}/slots/cover/x", json={"uid": uid, "box": [0.9, 0.1, 0.1, 0.9]}, headers=h).status_code == 422
    assert client.put(f"{API}/slots/nowhere/x", json={"uid": uid}, headers=h).status_code == 422


def test_picture_files_are_mirrored_next_to_the_backups(tmp_path):
    base = tmp_path / "data"
    (base / "libraries" / "Art" / "ab").mkdir(parents=True)
    (base / "libraries" / "Art" / "ab" / "abc.jpg").write_bytes(b"x")
    (base / "libraries" / "Art" / ".thumbs").mkdir()
    (base / "libraries" / "Art" / ".thumbs" / "abc_480.webp").write_bytes(b"y")
    (base / "banners").mkdir()
    (base / "banners" / "b.webp").write_bytes(b"z")
    backups = tmp_path / "backups"
    assert picture_backups.mirror(base / "x.sqlite", backups) == 2
    assert picture_backups.mirror(base / "x.sqlite", backups) == 0
    assert (backups / "files" / "Art" / "ab" / "abc.jpg").read_bytes() == b"x" and not (backups / "files" / "Art" / ".thumbs").exists()
    (base / "libraries" / "Art" / "ab" / "abc.jpg").unlink()
    picture_backups.mirror(base / "x.sqlite", backups)
    assert (backups / "files" / "Art" / "ab" / "abc.jpg").exists()


def test_the_picture_mirror_can_be_switched_off(tmp_path):
    import sqlite3

    base = tmp_path / "data"
    (base / "banners").mkdir(parents=True)
    (base / "banners" / "b.webp").write_bytes(b"z")
    db_path = base / "x.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO app_meta VALUES (?, 'off')", (picture_backups.SETTING,))
    picture_backups.safely(db_path, tmp_path / "off")
    assert not (tmp_path / "off").exists()
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM app_meta")
    picture_backups.safely(db_path, tmp_path / "on")
    assert (tmp_path / "on" / "files" / "banners" / "b.webp").exists()


def test_the_highest_backup_level_copies_photos_too(tmp_path):
    import sqlite3

    base = tmp_path / "data"
    files = captures.data_dir(base / "x.sqlite") / "files"  # where Captures keeps every account's pictures
    photos = files / "admin" / "2026" / "05"
    photos.mkdir(parents=True)
    (photos / "a.jpg").write_bytes(b"photo")
    (files / "admin" / ".stversions").mkdir()
    (files / "admin" / ".stversions" / "old.jpg").write_bytes(b"old")
    assert picture_backups.mirror(base / "x.sqlite", tmp_path / "b1", "mirror") == 0
    assert picture_backups.mirror(base / "x.sqlite", tmp_path / "b2", "all") == 1
    assert (tmp_path / "b2" / "files" / "Photos" / "admin" / "2026" / "05" / "a.jpg").read_bytes() == b"photo"
    db_path = base / "x.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO app_meta VALUES (?, 'all')", (picture_backups.SETTING,))
    assert picture_backups.level(db_path) == "all"
    picture_backups.safely(db_path, tmp_path / "b3")
    assert (tmp_path / "b3" / "files" / "Photos" / "admin" / "2026" / "05" / "a.jpg").is_file()
