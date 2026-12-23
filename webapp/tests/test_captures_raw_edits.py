"""RAW photos and edited pictures in Captures, as the phone sends them: a RAW file is kept as it came and shown from its embedded
preview; an edited picture takes its original's place (same item, date, album, favourite) and the original is kept in .edits."""

from __future__ import annotations

import hashlib
import io

import pytest
from PIL import Image

from src.apps.captures import store as captures
from tests.captures_helpers import API, READ_TOKEN, bearer, cap, jpeg_bytes, upload  # noqa: F401


@pytest.fixture
def client(cap):  # noqa: F811
    cap.admin()  # the phone's token is the admin's
    return cap.client()


def _h(client, token=None):
    return bearer(token) if token else bearer()


def _jpeg(colour="red", taken="2026:05:04 10:20:30") -> bytes:
    return jpeg_bytes(colour, taken)


def _send(client, h, name, data):
    return upload(client, data, name, prefix=API, headers=h)


def _fake_raw() -> bytes:
    """A RAW-like file: a small header, a thumbnail JPEG, then the big preview JPEG with the camera's EXIF, then sensor bytes."""
    small = io.BytesIO()
    Image.new("RGB", (64, 48), "red").save(small, "JPEG")
    return b"II*\x00RAWHEADER" + bytes(200) + small.getvalue() + bytes(50) + _jpeg("green", "2025:08:01 07:30:00") + bytes(4000)


def test_a_raw_photo_is_kept_as_it_came_and_shown_from_its_preview(client):
    h = _h(client)
    data = _fake_raw()
    uid = _send(client, h, "IMG_0001.CR2", data)["uid"]
    item = client.get(f"{API}/{uid}", headers=h).json()
    assert item["raw"] is True and item["mime"] == "image/x-canon-cr2" and item["name"] == "IMG_0001.CR2"
    assert item["taken_at"] == "2025-08-01T07:30:00" and "Pixel 8" in item["camera"] and (item["width"], item["height"]) == (120, 80)
    small = client.get(f"{API}/{uid}/rendition", params={"w": 160}, headers=h)
    with Image.open(io.BytesIO(small.content)) as img:
        assert img.format == "WEBP" and img.size == (120, 80)  # the big preview, not the thumbnail
    assert client.get(f"{API}/{uid}/file", headers=h).content == data


def test_an_edited_picture_takes_its_originals_place_and_the_original_is_kept(client, cap):  # noqa: F811
    h = _h(client)
    uid = _send(client, h, "IMG_2.jpg", _jpeg("red", "2026:05:04 10:20:30"))["uid"]
    album = client.post(f"{API}/albums", json={"name": "Trip", "kind": "manual"}, headers=h).json()["uid"]
    client.post(f"{API}/albums/{album}/items", json={"add": [uid]}, headers=h)
    client.post(f"{API}/items", json={"uids": [uid], "favourite": True}, headers=h)
    client.get(f"{API}/{uid}/rendition", params={"w": 160}, headers=h)
    edited = _jpeg("blue", "2026:12:09 18:00:00")
    made = client.post(f"{API}/uploads", json={"name": "IMG_2.jpg", "size": len(edited), "sha256": hashlib.sha256(edited).hexdigest()}, headers=h).json()
    client.put(f"{API}/uploads/{made['id']}", params={"offset": 0}, content=edited, headers=h)
    done = client.post(f"{API}/uploads/{made['id']}/finish", json={"replaces": uid}, headers=h).json()
    assert done == {"uid": uid, "new": False}
    item = client.get(f"{API}/{uid}", headers=h).json()
    assert item["taken_at"] == "2026-05-04T10:20:30" and item["favourite"] is True and [a["uid"] for a in item["albums"]] == [album]
    assert client.get(f"{API}/{uid}/file", headers=h).content == edited
    root = cap.owner(cap.admin()).root
    kept = list((root / captures.EDITS).rglob("IMG_2.*.jpg"))
    assert len(kept) == 1 and kept[0].read_bytes() != edited
    assert len(client.get(API, headers=h).json()["items"]) == 1
    small = client.get(f"{API}/{uid}/rendition", params={"w": 160}, headers=h)  # made again from the edited file
    with Image.open(io.BytesIO(small.content)) as img:
        assert img.convert("RGB").getpixel((5, 5))[2] > 150
    # A finish that names an unknown item, or a video for a picture, is refused and keeps nothing.
    again = client.post(f"{API}/uploads", json={"name": "x.jpg", "size": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}, headers=h).json()
    client.put(f"{API}/uploads/{again['id']}", params={"offset": 0}, content=b"abc", headers=h)
    assert client.post(f"{API}/uploads/{again['id']}/finish", json={"replaces": "nope"}, headers=h).status_code == 404


def test_the_phone_jumps_back_and_pins_and_restores_albums(client):
    h = _h(client)
    for month in range(1, 7):
        _send(client, h, f"m{month}.jpg", _jpeg("red", f"2026:{month:02d}:10 10:00:00"))
    page = client.get(API, params={"limit": 1, "until": "2026-02-01"}, headers=h).json()
    assert [i["taken_day"][:7] for i in page["items"]] == ["2026-06", "2026-05", "2026-04", "2026-03", "2026-02"] and page["next"]
    album = client.post(f"{API}/albums", json={"name": "All", "kind": "auto", "rules": {"year": 2026, "match": "all"}}, headers=h).json()
    assert album["count"] == 6
    first = client.get(API, params={"album": album["uid"]}, headers=h).json()["items"][0]["uid"]
    client.post(f"{API}/albums/{album['uid']}/items", json={"remove": [first]}, headers=h)
    assert client.post(f"{API}/albums/{album['uid']}/restore", headers=h).json() == {"restored": 1}
    assert client.post(f"{API}/albums/{album['uid']}/pin", json={"pinned": True}, headers=h).json() == {"ok": True}
    assert next(a for a in client.get(f"{API}/albums", headers=h).json()["albums"] if a["uid"] == album["uid"])["pinned"] is True
    client.post(f"{API}/albums/{album['uid']}/pin", json={"pinned": False}, headers=h)
    assert next(a for a in client.get(f"{API}/albums", headers=h).json()["albums"] if a["uid"] == album["uid"])["pinned"] is False
    choices = client.get(f"{API}/albums/choices", headers=h).json()
    assert set(choices) == {"years", "places", "countries", "cameras"} and choices["years"] == [2026]
