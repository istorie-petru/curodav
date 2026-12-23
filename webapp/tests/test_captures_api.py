"""Curodav Captures through the API as a phone uses it, against the Captures worker: the hub vouches for the phone's token, which acts
as the admin. Hash check, chunked upload that resumes, timeline, places, a video that plays with Range, files put in the admin's
folder by hand or by Syncthing, and the hub's own search call."""

from __future__ import annotations

import hashlib
import io
import re

from PIL import Image

from src.apps import SECRET_HEADER
from src.apps.captures import store as captures
from tests.captures_helpers import API, READ_TOKEN, SECRET, bearer, cap, jpeg_bytes, video  # noqa: F401


def _send(client, h, name, data, cut=None):
    digest = hashlib.sha256(data).hexdigest()
    made = client.post(f"{API}/uploads", json={"name": name, "size": len(data), "sha256": digest}, headers=h).json()
    if "duplicate" in made:
        return made
    at = made["received"]
    stop = cut if cut is not None else len(data)
    for i in range(at, stop, 40_000):
        step = client.put(f"{API}/uploads/{made['id']}", params={"offset": i}, content=data[i:min(i + 40_000, stop)], headers=h)
        assert step.status_code == 200
    return made if cut is not None else client.post(f"{API}/uploads/{made['id']}/finish", headers=h).json()


def _clip(tmp_path) -> bytes:
    return video(tmp_path / "clip.mp4", "2026-05-04T08:00:00.000000Z", seconds=2).read_bytes()


def test_a_scoped_token_is_needed(cap):
    client = cap.client()
    cap.hub.tokens["cdv_plain"] = {"scopes": ["read"]}
    assert client.get(f"{API}/days").status_code == 401
    assert client.get(f"{API}/days", headers=bearer("cdv_plain")).status_code == 403
    assert client.get(f"{API}/days", headers=bearer(READ_TOKEN)).status_code == 200
    assert client.post(f"{API}/known", json={"hashes": []}, headers=bearer(READ_TOKEN)).status_code == 403


def test_a_read_only_token_can_list_but_not_upload(cap):
    client = cap.client()
    _send(client, bearer(), "a.jpg", jpeg_bytes())
    assert len(client.get(API, headers=bearer(READ_TOKEN)).json()["items"]) == 1
    data = jpeg_bytes("blue")
    sent = client.post(f"{API}/uploads", json={"name": "b.jpg", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}, headers=bearer(READ_TOKEN))
    assert sent.status_code == 403 and sent.json()["error"] == "insufficient_scope"


def test_an_unknown_token_is_refused(cap):
    answer = cap.client().get(API, headers=bearer("cdv_nobody"))
    assert answer.status_code == 401 and answer.json()["error"] == "invalid_token"


def test_when_the_hub_is_down_the_phone_hears_so(cap):
    cap.hub.down = True
    answer = cap.client().get(API, headers=bearer())
    assert answer.status_code == 503 and answer.json()["error"] == "hub_down"


def test_the_phone_asks_first_then_sends_once_and_can_resume(cap):
    client, h = cap.client(), bearer()
    data = jpeg_bytes()
    digest = hashlib.sha256(data).hexdigest()
    half = 50_000 if len(data) > 50_000 else len(data) // 2
    assert client.post(f"{API}/known", json={"hashes": [digest]}, headers=h).json() == {"known": {}}
    cut = _send(client, h, "IMG_1.jpg", data, cut=half)
    again = client.post(f"{API}/uploads", json={"name": "IMG_1.jpg", "size": len(data), "sha256": digest}, headers=h).json()
    assert again["id"] == cut["id"] and again["received"] == half
    wrong = client.put(f"{API}/uploads/{again['id']}", params={"offset": 0}, content=data[:10], headers=h)
    assert wrong.status_code == 409 and wrong.json()["received"] == again["received"]
    for i in range(again["received"], len(data), 40_000):
        assert client.put(f"{API}/uploads/{again['id']}", params={"offset": i}, content=data[i:i + 40_000], headers=h).status_code == 200
    done = client.post(f"{API}/uploads/{again['id']}/finish", headers=h)
    assert done.status_code == 201 and done.json()["new"]
    assert client.post(f"{API}/known", json={"hashes": [digest]}, headers=h).json()["known"] == {digest: done.json()["uid"]}
    assert client.post(f"{API}/uploads", json={"name": "IMG_1.jpg", "size": len(data), "sha256": digest}, headers=h).json() == {"duplicate": done.json()["uid"]}


def test_the_timeline_counts_places_and_the_smaller_copy_has_no_position(cap, tmp_path):
    client, h = cap.client(), bearer()
    _send(client, h, "a.jpg", jpeg_bytes("red", "2026:05:04 10:00:00"))
    _send(client, h, "b.jpg", jpeg_bytes("blue", "2026:05:04 11:00:00", gps=False))
    clip = _send(client, h, "clip.mp4", _clip(tmp_path))
    got = client.get(f"{API}/days", headers=h).json()
    assert got["days"] == [{"day": "2026-05-04", "count": 3, "photos": 2, "videos": 1}] and (got["total"], got["videos"]) == (3, 1)
    assert client.get(f"{API}/months", headers=h).json() == {"months": [{"month": "2026-05", "count": 3}]}
    assert client.get(f"{API}/places", headers=h).json()["places"] == [{"place": "Bucharest, Romania", "count": 1, "latest": "2026-05-04"}]
    items = client.get(API, headers=h).json()["items"]
    photo = next(i for i in items if i["kind"] == "photo" and i["place"])
    small = client.get(f"{API}/{photo['uid']}/rendition", params={"w": 300}, headers=h)
    with Image.open(io.BytesIO(small.content)) as img:
        assert img.format == "WEBP" and not img.getexif()
    assert client.get(f"{API}/{clip['uid']}/rendition", headers=h).status_code == 200  # the poster frame
    assert client.get(f"{API}/nope/file", headers=h).status_code == 404


def test_a_video_plays_and_seeks_with_range_requests(cap, tmp_path):
    client, h = cap.client(), bearer()
    data = _clip(tmp_path)
    uid = _send(client, h, "clip.mp4", data)["uid"]
    part = client.get(f"{API}/{uid}/file", headers={**h, "Range": "bytes=0-99"})
    assert part.status_code == 206 and part.content == data[:100] and part.headers["content-type"].startswith("video/mp4")
    assert re.match(r"bytes 0-99/\d+", part.headers["content-range"])


def test_a_file_put_in_the_admins_folder_shows_after_a_scan(cap):
    client, h = cap.client(), bearer()
    folder = cap.data / "files" / "admin" / "2025" / "12"
    folder.mkdir(parents=True)
    (folder / "synced.jpg").write_bytes(jpeg_bytes("green", "2025:12:24 20:00:00"))
    assert client.post(f"{API}/scan", headers=h).json() == {"added": 1, "known": 0, "moved": 0, "gone": 0, "skipped": 0}
    assert client.get(f"{API}/months", headers=h).json()["months"] == [{"month": "2025-12", "count": 1}]


def test_a_file_that_is_not_a_picture_or_video_is_refused(cap):
    bad = cap.client().post(f"{API}/uploads", json={"name": "notes.txt", "size": 5, "sha256": "a" * 64}, headers=bearer())
    assert bad.status_code == 422


def test_the_phone_marks_bins_and_reads_one_item_with_its_albums(cap):
    client, h = cap.client(), bearer()
    a = _send(client, h, "IMG_A.jpg", jpeg_bytes("red"))["uid"]
    b = _send(client, h, "IMG_B.jpg", jpeg_bytes("blue", taken="2026:05:05 09:00:00"))["uid"]
    album = client.post(f"{API}/albums", json={"name": "Trip", "kind": "manual"}, headers=h).json()["uid"]
    client.post(f"{API}/albums/{album}/items", json={"add": [a]}, headers=h)
    one = client.get(f"{API}/{a}", headers=h).json()
    assert one["uid"] == a and one["name"] == "IMG_A.jpg" and one["camera"] and not one["binned"]
    assert one["albums"] == [{"uid": album, "name": "Trip", "kind": "manual"}]
    assert client.get(f"{API}/nothing-here", headers=h).status_code == 404

    assert client.post(f"{API}/items", json={"uids": [a, b, "nope"], "favourite": True}, headers=h).json() == {"changed": 2}
    assert client.post(f"{API}/items", json={"uids": [b], "archived": True}, headers=h).json() == {"changed": 1}
    assert [i["uid"] for i in client.get(API, params={"state": "archive"}, headers=h).json()["items"]] == [b]
    assert client.post(f"{API}/items", json={"uids": [a], "bin": True}, headers=h).json() == {"changed": 1}
    assert [i["uid"] for i in client.get(API, params={"state": "bin"}, headers=h).json()["items"]] == [a]
    assert client.get(API, headers=h).json()["items"] == []
    assert client.get(f"{API}/{a}", headers=h).json()["binned"] is True
    assert client.post(f"{API}/items", json={"uids": [a], "restore": True}, headers=h).json() == {"changed": 1}
    assert [i["uid"] for i in client.get(API, headers=h).json()["items"]] == [a]
    conn = cap.conn()
    try:
        assert captures.file_of(conn, cap.owner(cap.admin()), a).is_file()  # the bin never removed the file
    finally:
        conn.close()
    assert client.post(f"{API}/items", json={"uids": [a]}, headers=h).status_code == 422
    assert client.get(API, params={"state": "gone"}, headers=h).status_code == 422
    assert client.post(f"{API}/items", json={"uids": [a], "favourite": False}, headers=bearer(READ_TOKEN)).status_code == 403


def test_the_hubs_search_finds_places_albums_and_names_as_links_into_captures(cap):
    client, h = cap.client(), bearer()
    _send(client, h, "IMG_Sea.jpg", jpeg_bytes("red"))
    client.post(f"{API}/albums", json={"name": "Seaside", "kind": "manual"}, headers=h)
    signed = {SECRET_HEADER: SECRET}
    assert client.get("/captures/internal/search", params={"q": "bucharest"}).status_code == 403  # only the hub, with its secret
    found = client.get("/captures/internal/search", params={"q": "bucharest"}, headers=signed).json()["hits"]
    place = next(r for r in found if r["title"] == "Bucharest, Romania")
    assert place["url"] == "/captures#/?place=Bucharest%2C+Romania" and place["subtitle"].startswith("Captures · Place")
    urls = [r["url"] for r in client.get("/captures/internal/search", params={"q": "sea"}, headers=signed).json()["hits"]]
    assert any(u.startswith("/captures#/album/") for u in urls) and "/captures#/?name=IMG_Sea.jpg" in urls
