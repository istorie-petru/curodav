"""Captures albums: manual albums list what was put in them, auto albums gather by rules and keep up with new pictures from an upload or
the indexer, items taken out of an auto album stay out, and deleting an album never deletes a picture."""

from __future__ import annotations

import io
import sqlite3

import pytest
from PIL import Image

from src import captures, captures_albums, captures_index, captures_timeline
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401
from tests.test_captures import _jpeg

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def env(tmp_path):
    db_path = tmp_path / "data" / "c.sqlite"
    db_path.parent.mkdir()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    captures._schema(conn)
    captures._albums_schema(conn)
    captures._albums_schema(conn)  # the migration can run twice
    captures._pins_schema(conn)
    captures._pins_schema(conn)
    yield conn, db_path
    conn.close()


def _keep(env, tmp_path, name, colour, taken, gps=True, camera=("Google", "Pixel 8"), size=None):
    conn, db_path = env
    path = _jpeg(tmp_path / f"src-{name}", colour, taken, gps, camera)
    if size:
        Image.open(path).resize(size).save(path, "JPEG", exif=Image.open(path).getexif())
    return captures.add(conn, db_path, path, name)[0]


def _uids(conn, uid):
    return {i["uid"] for i in captures_albums.items(conn, uid, limit=200)["items"]}


def test_each_rule_matches_only_what_it_says(env, tmp_path):
    conn, _ = env
    summer = _keep(env, tmp_path, "a.jpg", "red", "2025:07:10 09:00:00")
    winter = _keep(env, tmp_path, "b.jpg", "blue", "2026:01:03 09:00:00", gps=False, camera=("Apple", "iPhone 15"))
    tall = _keep(env, tmp_path, "c.jpg", "green", "2026:05:04 10:00:00", size=(60, 90))
    captures.mark(conn, winter, favourite=True)
    cases = {
        "season": ({"season": "summer"}, {summer}),
        "winter across the new year": ({"season": "winter"}, {winter}),
        "year": ({"year": 2026}, {winter, tall}),
        "month": ({"month": 7}, {summer}),
        "date range": ({"date_from": "2026-01-01", "date_to": "2026-02-01"}, {winter}),
        "place": ({"place": "bucharest"}, {summer, tall}),
        "country": ({"country": "Romania"}, {summer, tall}),
        "camera": ({"camera": "iPhone"}, {winter}),
        "favourite": ({"favourite": True}, {winter}),
        "portrait": ({"orientation": "portrait"}, {tall}),
        "landscape": ({"orientation": "landscape"}, {summer, winter}),
        "no position": ({"gps": "no"}, {winter}),
        "folder path": ({"path": "2025/07"}, {summer}),
        "photos only": ({"kind": "photo"}, {summer, winter, tall}),
        "videos only": ({"kind": "video"}, set()),
        "all of two": ({"year": 2026, "gps": "yes"}, {tall}),
        "any of two": ({"match": "any", "month": 7, "favourite": True}, {summer, winter}),
        "no rule at all": ({}, set()),
    }
    for name, (rules, expected) in cases.items():
        uid = captures_albums.save(conn, "", {"name": name, "kind": "auto", "rules": rules})
        assert _uids(conn, uid) == expected, name
        assert captures_albums.count_matching(conn, rules) == len(expected), name


def test_wide_and_skyscraper_are_the_far_ends_of_landscape_and_portrait(env, tmp_path):
    conn, _ = env
    plain = _keep(env, tmp_path, "a.jpg", "red", "2025:07:10 09:00:00")
    tall = _keep(env, tmp_path, "c.jpg", "green", "2026:05:04 10:00:00", size=(60, 90))
    tower = _keep(env, tmp_path, "d.jpg", "green", "2026:05:05 10:00:00", size=(45, 90))
    banner = _keep(env, tmp_path, "e.jpg", "green", "2026:05:06 10:00:00", size=(210, 90))
    cases = {"wide": {banner}, "skyscraper": {tower}, "landscape": {plain, banner}, "portrait": {tall, tower}}
    for shape, expected in cases.items():
        uid = captures_albums.save(conn, "", {"name": shape, "kind": "auto", "rules": {"orientation": shape}})
        assert _uids(conn, uid) == expected, shape


def test_bad_rules_are_refused_with_the_rule_named(env):
    conn, _ = env
    for rules in ({"date_from": "7 May"}, {"month": 13}, {"season": "monsoon"}, {"date_from": "2026-02-01", "date_to": "2026-01-01"},
                  {"duration_min": 30, "duration_max": 5}, {"orientation": "round"}):
        with pytest.raises(ValueError):
            captures_albums.clean_rules(rules)
    assert captures_albums.clean_rules({"place": "a%b_"}) == {"match": "all", "place": "a%b_"}


def test_an_auto_album_takes_in_a_new_upload_and_a_file_the_indexer_finds(env, tmp_path):
    conn, db_path = env
    album = captures_albums.save(conn, "", {"name": "Bucharest", "kind": "auto", "rules": {"place": "Bucharest"}})
    assert captures_albums.get(conn, album)["count"] == 0
    uploaded = _keep(env, tmp_path, "up.jpg", "red", "2026:05:04 10:00:00")
    assert _uids(conn, album) == {uploaded}
    synced = _jpeg(captures.folder(db_path) / "from-computer.jpg", "white", "2026:06:01 12:00:00")
    assert synced.exists() and captures_index.scan(conn, db_path)["added"] == 1
    assert len(_uids(conn, album)) == 2 and captures_albums.get(conn, album)["count"] == 2
    assert conn.execute("SELECT COUNT(*) FROM captures_album_items").fetchone()[0] == 0, "an auto album stores no copies"


def test_an_item_taken_out_of_an_auto_album_stays_out_until_put_back(env, tmp_path):
    conn, _ = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2026:05:04 10:00:00")
    b = _keep(env, tmp_path, "b.jpg", "blue", "2026:05:05 10:00:00")
    album = captures_albums.save(conn, "", {"name": "May", "kind": "auto", "rules": {"month": 5}})
    captures_albums.change_items(conn, album, remove=[a])
    assert _uids(conn, album) == {b} and captures_albums.get(conn, album)["excluded"] == 1
    with pytest.raises(ValueError):
        captures_albums.change_items(conn, album, add=[b])  # an auto album fills itself
    captures_albums.change_items(conn, album, add=[a])
    assert _uids(conn, album) == {a, b}
    captures_albums.change_items(conn, album, remove=[a, b])
    assert captures_albums.restore_excluded(conn, album) == 2 and _uids(conn, album) == {a, b}


def test_a_manual_album_lists_what_was_put_in_it_in_its_own_order(env, tmp_path):
    conn, _ = env
    old = _keep(env, tmp_path, "old.jpg", "red", "2024:05:04 10:00:00")
    new = _keep(env, tmp_path, "new.jpg", "blue", "2026:05:04 10:00:00")
    album = captures_albums.save(conn, "", {"name": "Trip", "kind": "manual"})
    assert captures_albums.change_items(conn, album, add=[old, new, new, "nope"]) == {"added": 2, "removed": 0}
    assert [i["uid"] for i in captures_albums.items(conn, album)["items"]] == [new, old]
    captures_albums.save(conn, album, {"sort": "oldest"})
    page = captures_albums.items(conn, album, limit=1)
    assert [i["uid"] for i in page["items"]] == [old] and page["next"]
    assert [i["uid"] for i in captures_albums.items(conn, album, page["next"], 1)["items"]] == [new]
    assert captures_albums.get(conn, album)["cover"] == old, "the first item is the cover until one is set"
    captures_albums.save(conn, album, {"cover": new})
    assert captures_albums.get(conn, album)["cover"] == new
    captures.bin_item(conn, new)
    assert captures_albums.get(conn, album)["count"] == 1 and captures_albums.get(conn, album)["cover"] == old, "a binned item leaves the album's view"
    with pytest.raises(ValueError):
        captures_albums.save(conn, album, {"rules": {"month": 5}})


def test_deleting_an_album_never_deletes_a_picture(env, tmp_path):
    conn, db_path = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2026:05:04 10:00:00")
    manual = captures_albums.save(conn, "", {"name": "Keep", "kind": "manual"})
    auto = captures_albums.save(conn, "", {"name": "All May", "kind": "auto", "rules": {"month": 5}})
    captures_albums.change_items(conn, manual, add=[a])
    captures_albums.change_items(conn, auto, remove=[a])
    captures_albums.delete(conn, manual)
    captures_albums.delete(conn, auto)
    assert captures_albums.list_albums(conn) == []
    for table in ("captures_album_items", "captures_album_excluded"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    assert captures.get(conn, a) and captures.file_of(conn, db_path, a).is_file()
    assert [i["uid"] for i in captures_timeline.page(conn)["items"]] == [a]


def test_a_selection_can_be_favourited_archived_and_binned_at_once(env, tmp_path):
    conn, _ = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2026:05:04 10:00:00")
    b = _keep(env, tmp_path, "b.jpg", "blue", "2026:05:05 10:00:00")
    assert captures.mark_many(conn, [a, b, "nope"], favourite=True) == 2
    assert all(captures.get(conn, u)["favourite"] for u in (a, b))
    assert captures.bin_many(conn, [a]) == 1 and captures.mark_many(conn, [a, b], archived=True) == 1
    with pytest.raises(ValueError):
        captures.mark_many(conn, "a,b", favourite=True)


def test_the_rule_builder_offers_what_the_pictures_have(env, tmp_path):
    conn, _ = env
    _keep(env, tmp_path, "a.jpg", "red", "2025:07:10 09:00:00")
    _keep(env, tmp_path, "b.jpg", "blue", "2026:01:03 09:00:00", gps=False, camera=("Apple", "iPhone 15"))
    choices = captures_albums.choices(conn)
    assert choices["years"] == [2026, 2025] and choices["countries"] == ["Romania"] and choices["places"] == ["Bucharest, Romania"]
    assert choices["cameras"] == ["Apple iPhone 15", "Google Pixel 8"]


# ---------------------------------------------------------------- through the browser page and the API


def _bytes(colour="red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (120, 80), colour).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def client(app_client, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "library,captures")
    app_client.post("/login", data={"username": "alice", "password": "s3cret-pass"}, headers=ORIGIN)
    return app_client


def test_albums_through_the_browser_page(client):
    uids = [client.post("/captures/upload", files={"file": (f"{c}.jpg", _bytes(c), "image/jpeg")}, headers=ORIGIN).json()["uid"] for c in ("red", "blue")]
    made = client.post("/captures/albums", json={"name": "Trip", "kind": "manual"}, headers=ORIGIN).json()
    assert made["count"] == 0 and made["kind"] == "manual"
    assert client.post(f"/captures/albums/{made['uid']}/items", json={"add": uids}, headers=ORIGIN).json() == {"added": 2, "removed": 0}
    assert {i["uid"] for i in client.get("/captures/data/items", params={"album": made["uid"]}).json()["items"]} == set(uids)
    assert client.get(f"/captures/data/item/{uids[0]}/albums").json() == {"albums": [made["uid"]]}
    assert client.post("/captures/albums/preview", json={"rules": {"kind": "photo"}}, headers=ORIGIN).json() == {"count": 2}
    assert client.post("/captures/albums/preview", json={"rules": {"month": 14}}, headers=ORIGIN).status_code == 422
    auto = client.post("/captures/albums", json={"name": "Photos", "kind": "auto"}, headers=ORIGIN).json()
    renamed = client.post(f"/captures/albums/{auto['uid']}", json={"name": "All photos", "rules": {"kind": "photo"}}, headers=ORIGIN).json()
    assert renamed["name"] == "All photos" and renamed["count"] == 2
    assert [a["name"] for a in client.get("/captures/data/albums").json()["albums"]] == ["Trip", "All photos"]
    assert client.post("/captures/items", json={"uids": uids, "favourite": True}, headers=ORIGIN).json() == {"changed": 2}
    assert client.post("/captures/items", json={"uids": uids[:1], "binned": True}, headers=ORIGIN).json() == {"changed": 1}
    assert client.get(f"/captures/data/albums/{made['uid']}").json()["count"] == 1
    assert client.post(f"/captures/albums/{made['uid']}/delete", json={}, headers=ORIGIN).status_code == 200
    assert client.get(f"/captures/data/albums/{made['uid']}").status_code == 404
    assert client.get(f"/captures/file/{uids[1]}").status_code == 200


def test_albums_through_the_api(client):
    headers = _bearer(_personal_token(client, "read:images write:images")[1])
    reader = _bearer(_personal_token(client, "read:images")[1])
    uid = client.post("/captures/upload", files={"file": ("a.jpg", _bytes(), "image/jpeg")}, headers=ORIGIN).json()["uid"]
    made = client.post("/api/v1/captures/albums", json={"name": "Photos", "kind": "auto", "rules": {"kind": "photo"}}, headers=headers)
    assert made.status_code == 201 and made.json()["count"] == 1
    album = made.json()["uid"]
    assert client.post("/api/v1/captures/albums", json={"name": "No"}, headers=reader).status_code == 403
    assert [i["uid"] for i in client.get("/api/v1/captures", params={"album": album}, headers=reader).json()["items"]] == [uid]
    assert client.patch(f"/api/v1/captures/albums/{album}", json={"sort": "oldest"}, headers=headers).json()["sort"] == "oldest"
    assert client.post(f"/api/v1/captures/albums/{album}/items", json={"remove": [uid]}, headers=headers).json() == {"added": 0, "removed": 1}
    assert client.get(f"/api/v1/captures/albums/{album}", headers=reader).json()["count"] == 0
    assert client.delete(f"/api/v1/captures/albums/{album}", headers=headers).json() == {"ok": True}
    assert client.get("/api/v1/captures/albums", headers=reader).json() == {"albums": []}
