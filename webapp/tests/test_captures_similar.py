"""Similar pictures in Captures: same-day look-alikes are offered as a group, a different picture or another day is not, keeping a
group hides it, and nothing is ever binned by the review itself."""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw

from tests.captures_helpers import API, READ_TOKEN, bearer, cap, upload  # noqa: F401


@pytest.fixture
def client(cap):  # noqa: F811
    cap.admin()  # the phone's token is the admin's
    return cap.client()


def _h(client, token=None):
    return bearer(token) if token else bearer()


def _send(client, h, name, data):
    return upload(client, data, name, prefix=API, headers=h)


def _shot(shade: int, taken: str, flip: bool = False) -> bytes:
    img = Image.new("RGB", (400, 300), (shade, shade, shade))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 200, 300) if not flip else (200, 0, 400, 300), fill=(250, 250, 250))
    draw.ellipse((120, 60, 300, 240), fill=(20, 20, 20) if not flip else (240, 240, 240))
    exif = Image.Exif()
    exif[0x8769] = {0x9003: taken}
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif, quality=90 - shade % 7)
    return out.getvalue()


def test_same_day_look_alikes_are_offered_and_can_be_kept(client):
    h = _h(client)
    a = _send(client, h, "a.jpg", _shot(40, "2026:05:04 10:00:00"))["uid"]
    b = _send(client, h, "b.jpg", _shot(44, "2026:05:04 10:00:02"))["uid"]
    _send(client, h, "c.jpg", _shot(40, "2026:05:04 11:00:00", flip=True))  # the same day, another picture
    _send(client, h, "d.jpg", _shot(42, "2026:05:05 09:00:00"))  # alike, but another day
    got = client.get(f"{API}/similar", headers=h).json()
    assert got["waiting"] == 0
    assert [sorted(i["uid"] for i in g["items"]) for g in got["groups"]] == [sorted([a, b])] and got["groups"][0]["day"] == "2026-05-04"
    assert client.get(API, headers=h).json()["items"].__len__() == 4  # nothing was binned
    assert client.post(f"{API}/similar/keep", json={"uids": [a, b]}, headers=h).json() == {"kept": 2}
    assert client.get(f"{API}/similar", headers=h).json()["groups"] == []
    assert client.post(f"{API}/similar/keep", json={"uids": []}, headers=h).status_code == 422
    assert client.post(f"{API}/similar/keep", json={"uids": [a]}, headers=_h(client, READ_TOKEN)).status_code == 403


def test_a_binned_look_alike_leaves_its_group(client):
    h = _h(client)
    a = _send(client, h, "a.jpg", _shot(40, "2026:05:04 10:00:00"))["uid"]
    b = _send(client, h, "b.jpg", _shot(44, "2026:05:04 10:00:02"))["uid"]
    assert len(client.get(f"{API}/similar", headers=h).json()["groups"]) == 1
    client.post(f"{API}/items", json={"uids": [b], "bin": True}, headers=h)
    assert client.get(f"{API}/similar", headers=h).json()["groups"] == []
    assert client.get(f"{API}/{a}", headers=h).json()["binned"] is False
