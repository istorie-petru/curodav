"""Captures albums: manual albums list what was put in them, auto albums gather by rules and keep up with new pictures from an upload or
the indexer, items taken out of an auto album stay out, deleting an album never deletes a picture, and one account's albums are its own."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from src.apps.captures import albums as captures_albums, index as captures_index, store as captures, timeline as captures_timeline
from tests.captures_helpers import API, READ_TOKEN, bearer, cap, jpeg  # noqa: F401


@pytest.fixture
def env(cap):  # noqa: F811
    conn = cap.conn()
    yield conn, cap.owner(cap.admin())
    conn.close()


def _keep(env, tmp_path, name, colour, taken, gps=True, camera=("Google", "Pixel 8"), size=None):
    conn, who = env
    path = jpeg(tmp_path / f"src-{name}", colour, taken, gps, camera)
    if size:
        Image.open(path).resize(size).save(path, "JPEG", exif=Image.open(path).getexif())
    return captures.add(conn, who, path, name)[0]


def _uids(env, uid):
    conn, who = env
    return {i["uid"] for i in captures_albums.items(conn, who, uid, limit=200)["items"]}


def test_each_rule_matches_only_what_it_says(env, tmp_path):
    conn, who = env
    summer = _keep(env, tmp_path, "a.jpg", "red", "2025:07:10 09:00:00")
    winter = _keep(env, tmp_path, "b.jpg", "blue", "2026:01:03 09:00:00", gps=False, camera=("Apple", "iPhone 15"))
    tall = _keep(env, tmp_path, "c.jpg", "green", "2026:05:04 10:00:00", size=(60, 90))
    captures.mark(conn, who, winter, favourite=True)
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
        uid = captures_albums.save(conn, who, "", {"name": name, "kind": "auto", "rules": rules})
        assert _uids(env, uid) == expected, name
        assert captures_albums.count_matching(conn, who, rules) == len(expected), name


def test_wide_and_skyscraper_are_the_far_ends_of_landscape_and_portrait(env, tmp_path):
    conn, who = env
    plain = _keep(env, tmp_path, "a.jpg", "red", "2025:07:10 09:00:00")
    tall = _keep(env, tmp_path, "c.jpg", "green", "2026:05:04 10:00:00", size=(60, 90))
    tower = _keep(env, tmp_path, "d.jpg", "green", "2026:05:05 10:00:00", size=(45, 90))
    banner = _keep(env, tmp_path, "e.jpg", "green", "2026:05:06 10:00:00", size=(210, 90))
    cases = {"wide": {banner}, "skyscraper": {tower}, "landscape": {plain, banner}, "portrait": {tall, tower}}
    for shape, expected in cases.items():
        uid = captures_albums.save(conn, who, "", {"name": shape, "kind": "auto", "rules": {"orientation": shape}})
        assert _uids(env, uid) == expected, shape


def test_bad_rules_are_refused_with_the_rule_named():
    for rules in ({"date_from": "7 May"}, {"month": 13}, {"season": "monsoon"}, {"date_from": "2026-02-01", "date_to": "2026-01-01"},
                  {"duration_min": 30, "duration_max": 5}, {"orientation": "round"}):
        with pytest.raises(ValueError):
            captures_albums.clean_rules(rules)
    assert captures_albums.clean_rules({"place": "a%b_"}) == {"match": "all", "place": "a%b_"}


def test_an_auto_album_takes_in_a_new_upload_and_a_file_the_indexer_finds(env, tmp_path):
    conn, who = env
    album = captures_albums.save(conn, who, "", {"name": "Bucharest", "kind": "auto", "rules": {"place": "Bucharest"}})
    assert captures_albums.get(conn, who, album)["count"] == 0
    uploaded = _keep(env, tmp_path, "up.jpg", "red", "2026:05:04 10:00:00")
    assert _uids(env, album) == {uploaded}
    synced = jpeg(who.root / "from-computer.jpg", "white", "2026:06:01 12:00:00")
    assert synced.exists() and captures_index.scan(conn, who)["added"] == 1
    assert len(_uids(env, album)) == 2 and captures_albums.get(conn, who, album)["count"] == 2
    assert conn.execute("SELECT COUNT(*) FROM captures_album_items").fetchone()[0] == 0, "an auto album stores no copies"


def test_an_item_taken_out_of_an_auto_album_stays_out_until_put_back(env, tmp_path):
    conn, who = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2026:05:04 10:00:00")
    b = _keep(env, tmp_path, "b.jpg", "blue", "2026:05:05 10:00:00")
    album = captures_albums.save(conn, who, "", {"name": "May", "kind": "auto", "rules": {"month": 5}})
    captures_albums.change_items(conn, who, album, remove=[a])
    assert _uids(env, album) == {b} and captures_albums.get(conn, who, album)["excluded"] == 1
    with pytest.raises(ValueError):
        captures_albums.change_items(conn, who, album, add=[b])  # an auto album fills itself
    captures_albums.change_items(conn, who, album, add=[a])
    assert _uids(env, album) == {a, b}
    captures_albums.change_items(conn, who, album, remove=[a, b])
    assert captures_albums.restore_excluded(conn, who, album) == 2 and _uids(env, album) == {a, b}


def test_a_manual_album_lists_what_was_put_in_it_in_its_own_order(env, tmp_path):
    conn, who = env
    old = _keep(env, tmp_path, "old.jpg", "red", "2024:05:04 10:00:00")
    new = _keep(env, tmp_path, "new.jpg", "blue", "2026:05:04 10:00:00")
    album = captures_albums.save(conn, who, "", {"name": "Trip", "kind": "manual"})
    assert captures_albums.change_items(conn, who, album, add=[old, new, new, "nope"]) == {"added": 2, "removed": 0}
    assert [i["uid"] for i in captures_albums.items(conn, who, album)["items"]] == [new, old]
    captures_albums.save(conn, who, album, {"sort": "oldest"})
    page = captures_albums.items(conn, who, album, limit=1)
    assert [i["uid"] for i in page["items"]] == [old] and page["next"]
    assert [i["uid"] for i in captures_albums.items(conn, who, album, page["next"], 1)["items"]] == [new]
    assert captures_albums.get(conn, who, album)["cover"] == old, "the first item is the cover until one is set"
    captures_albums.save(conn, who, album, {"cover": new})
    assert captures_albums.get(conn, who, album)["cover"] == new
    captures.bin_item(conn, who, new)
    summary = captures_albums.get(conn, who, album)
    assert summary["count"] == 1 and summary["cover"] == old, "a binned item leaves the album's view"
    with pytest.raises(ValueError):
        captures_albums.save(conn, who, album, {"rules": {"month": 5}})


def test_deleting_an_album_never_deletes_a_picture(env, tmp_path):
    conn, who = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2026:05:04 10:00:00")
    manual = captures_albums.save(conn, who, "", {"name": "Keep", "kind": "manual"})
    auto = captures_albums.save(conn, who, "", {"name": "All May", "kind": "auto", "rules": {"month": 5}})
    captures_albums.change_items(conn, who, manual, add=[a])
    captures_albums.change_items(conn, who, auto, remove=[a])
    captures_albums.delete(conn, who, manual)
    captures_albums.delete(conn, who, auto)
    assert captures_albums.list_albums(conn, who) == []
    for table in ("captures_album_items", "captures_album_excluded"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    assert captures.get(conn, who, a) and captures.file_of(conn, who, a).is_file()
    assert [i["uid"] for i in captures_timeline.page(conn, who)["items"]] == [a]


def test_a_selection_can_be_favourited_archived_and_binned_at_once(env, tmp_path):
    conn, who = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2026:05:04 10:00:00")
    b = _keep(env, tmp_path, "b.jpg", "blue", "2026:05:05 10:00:00")
    assert captures.mark_many(conn, who, [a, b, "nope"], favourite=True) == 2
    assert all(captures.get(conn, who, u)["favourite"] for u in (a, b))
    assert captures.bin_many(conn, who, [a]) == 1 and captures.mark_many(conn, who, [a, b], archived=True) == 1
    with pytest.raises(ValueError):
        captures.mark_many(conn, who, "a,b", favourite=True)


def test_the_rule_builder_offers_what_the_pictures_have(env, tmp_path):
    conn, who = env
    _keep(env, tmp_path, "a.jpg", "red", "2025:07:10 09:00:00")
    _keep(env, tmp_path, "b.jpg", "blue", "2026:01:03 09:00:00", gps=False, camera=("Apple", "iPhone 15"))
    choices = captures_albums.choices(conn, who)
    assert choices["years"] == [2026, 2025] and choices["countries"] == ["Romania"] and choices["places"] == ["Bucharest, Romania"]
    assert choices["cameras"] == ["Apple iPhone 15", "Google Pixel 8"]


def test_one_account_never_reaches_another_accounts_albums_or_items(cap, tmp_path):  # noqa: F811
    conn = cap.conn()
    alice, bob = cap.owner(cap.make("alice")), cap.owner(cap.make("bob"))
    hers = captures.add(conn, alice, jpeg(tmp_path / "a.jpg", "red", "2026:05:04 10:00:00"), "a.jpg")[0]
    mine = captures.add(conn, bob, jpeg(tmp_path / "b.jpg", "blue", "2026:05:05 10:00:00"), "b.jpg")[0]
    album = captures_albums.save(conn, alice, "", {"name": "Hers", "kind": "manual"})
    captures_albums.change_items(conn, alice, album, add=[hers])
    for call, args in ((captures_albums.get, ()), (captures_albums.items, ()), (captures_albums.save, ({"name": "Taken"},)), (captures_albums.delete, ()),
                       (captures_albums.pin, ()), (captures_albums.restore_excluded, ()), (captures_albums.change_items, ([mine], [hers]))):
        with pytest.raises(KeyError):
            call(conn, bob, album, *args)
    assert captures_albums.list_albums(conn, bob) == [] and captures_albums.sidebar(conn, bob) == []
    own = captures_albums.save(conn, bob, "", {"name": "Bob's", "kind": "manual"})
    assert captures_albums.change_items(conn, bob, own, add=[hers, mine]) == {"added": 1, "removed": 0}, "another's item is passed over"
    captures_albums.save(conn, bob, own, {"cover": hers})
    assert captures_albums.get(conn, bob, own)["cover"] == mine, "another's item is never a cover"
    assert captures_albums.owned(conn, bob, [hers, mine]) == {mine}
    assert captures_albums.manual_albums_of(conn, bob, hers) == [] and captures_albums.albums_of(conn, bob, hers) == []
    assert captures_albums.get(conn, alice, album)["name"] == "Hers" and _uids((conn, alice), album) == {hers}
    conn.close()

    browser = cap.signed_in(cap.make("carol"))
    assert browser.get(f"/api/v1/captures/albums/{album}").status_code == 404
    assert browser.get("/api/v1/captures", params={"album": album}).status_code == 404
    assert browser.patch(f"/api/v1/captures/albums/{album}", json={"name": "Taken"}).status_code == 404
    assert browser.delete(f"/api/v1/captures/albums/{album}").status_code == 404
    for path, body in (("/items", {"add": [hers], "remove": [hers]}), ("/pin", {"pinned": True}), ("/restore", {})):
        assert browser.post(f"/api/v1/captures/albums/{album}{path}", json=body).status_code == 404, path
    assert browser.get(f"/api/v1/captures/{hers}/albums").json() == {"albums": []}
    assert browser.get("/api/v1/captures/albums").json() == {"albums": []}
    conn = cap.conn()
    try:
        assert captures_albums.get(conn, alice, album)["count"] == 1 and not captures_albums.get(conn, alice, album)["pinned"]
    finally:
        conn.close()


# ---------------------------------------------------------------- through the browser page and the API


def _bytes(colour="red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (120, 80), colour).save(out, "JPEG")
    return out.getvalue()


def test_albums_through_the_browser_page(cap):  # noqa: F811
    client = cap.signed_in(cap.make("alice"))
    uids = [client.post("/api/v1/captures/files", files={"file": (f"{c}.jpg", _bytes(c), "image/jpeg")}).json()["uid"] for c in ("red", "blue")]
    made = client.post("/api/v1/captures/albums", json={"name": "Trip", "kind": "manual"}).json()
    assert made["count"] == 0 and made["kind"] == "manual"
    assert client.post(f"/api/v1/captures/albums/{made['uid']}/items", json={"add": uids}).json() == {"added": 2, "removed": 0}
    assert {i["uid"] for i in client.get("/api/v1/captures", params={"album": made["uid"]}).json()["items"]} == set(uids)
    assert client.get(f"/api/v1/captures/{uids[0]}/albums").json() == {"albums": [made["uid"]]}
    assert client.post("/api/v1/captures/albums/preview", json={"rules": {"kind": "photo"}}).json() == {"count": 2}
    assert client.post("/api/v1/captures/albums/preview", json={"rules": {"month": 14}}).status_code == 422
    auto = client.post("/api/v1/captures/albums", json={"name": "Photos", "kind": "auto"}).json()
    renamed = client.patch(f"/api/v1/captures/albums/{auto['uid']}", json={"name": "All photos", "rules": {"kind": "photo"}}).json()
    assert renamed["name"] == "All photos" and renamed["count"] == 2
    assert [a["name"] for a in client.get("/api/v1/captures/albums").json()["albums"]] == ["Trip", "All photos"]
    assert client.post("/api/v1/captures/items", json={"uids": uids, "favourite": True}).json() == {"changed": 2}
    assert client.post("/api/v1/captures/items", json={"uids": uids[:1], "bin": True}).json() == {"changed": 1}
    assert client.get(f"/api/v1/captures/albums/{made['uid']}").json()["count"] == 1
    assert client.delete(f"/api/v1/captures/albums/{made['uid']}").status_code == 200
    assert client.get(f"/api/v1/captures/albums/{made['uid']}").status_code == 404
    assert client.get(f"/api/v1/captures/{uids[1]}/file").status_code == 200


def test_albums_through_the_api(cap):  # noqa: F811
    client, headers, reader = cap.client(), bearer(), bearer(READ_TOKEN)
    admin = cap.signed_in(cap.admin())
    uid = admin.post("/api/v1/captures/files", files={"file": ("a.jpg", _bytes(), "image/jpeg")}).json()["uid"]
    made = client.post(f"{API}/albums", json={"name": "Photos", "kind": "auto", "rules": {"kind": "photo"}}, headers=headers)
    assert made.status_code == 201 and made.json()["count"] == 1
    album = made.json()["uid"]
    assert client.post(f"{API}/albums", json={"name": "No"}, headers=reader).status_code == 403
    assert [i["uid"] for i in client.get(API, params={"album": album}, headers=reader).json()["items"]] == [uid]
    assert client.patch(f"{API}/albums/{album}", json={"sort": "oldest"}, headers=headers).json()["sort"] == "oldest"
    assert client.post(f"{API}/albums/{album}/items", json={"remove": [uid]}, headers=headers).json() == {"added": 0, "removed": 1}
    assert client.get(f"{API}/albums/{album}", headers=reader).json()["count"] == 0
    assert client.delete(f"{API}/albums/{album}", headers=headers).json() == {"ok": True}
    assert client.get(f"{API}/albums", headers=reader).json() == {"albums": []}
