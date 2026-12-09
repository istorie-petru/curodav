"""Curodav Captures through the API as a phone uses it: hash check, chunked upload that resumes, timeline, places, a video that plays with
Range, the Collections > Photos folder, and files that arrive in libraries/Photos by themselves."""

from __future__ import annotations

import hashlib
import io
import re
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from src import captures, files_tree
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401

API = "/api/v1/captures"


@pytest.fixture
def client(app_client, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "library,notebook,captures")
    return app_client


def _h(client, scopes="read:images write:images"):
    return _bearer(_personal_token(client, scopes)[1])


def _db_path(client) -> Path:
    return Path(client.app.state.settings.db_path)


def _jpeg(colour="red", taken="2026:05:04 10:20:30", gps=True) -> bytes:
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = "Google", "Pixel 8"
    exif[0x8769] = {0x9003: taken}
    if gps:
        exif[0x8825] = {1: "N", 2: (44.0, 26.0, 36.0), 3: "E", 4: (26.0, 6.0, 9.0)}
    out = io.BytesIO()
    Image.new("RGB", (120, 80), colour).save(out, "JPEG", exif=exif)
    return out.getvalue()


def _video(tmp_path) -> bytes:
    path = tmp_path / "clip.mp4"
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=2:size=64x48:rate=5", "-metadata", "creation_time=2026-05-04T08:00:00Z",
                           "-pix_fmt", "yuv420p", str(path)], capture_output=True, check=False)
    if done.returncode != 0:
        pytest.skip("ffmpeg cannot make a test video here")
    return path.read_bytes()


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


def test_a_scoped_token_is_needed(client):
    assert client.get(f"{API}/days").status_code in (401, 403)
    assert client.get(f"{API}/days", headers=_h(client, "read")).status_code == 403
    assert client.get(f"{API}/days", headers=_h(client, "read:images")).status_code == 200
    assert client.post(f"{API}/known", json={"hashes": []}, headers=_h(client, "read:images")).status_code == 403


def test_the_phone_asks_first_then_sends_once_and_can_resume(client, tmp_path):
    h = _h(client)
    data = _jpeg()
    digest = hashlib.sha256(data).hexdigest()
    assert client.post(f"{API}/known", json={"hashes": [digest]}, headers=h).json() == {"known": {}}
    cut = _send(client, h, "IMG_1.jpg", data, cut=50_000 if len(data) > 50_000 else len(data) // 2)
    again = client.post(f"{API}/uploads", json={"name": "IMG_1.jpg", "size": len(data), "sha256": digest}, headers=h).json()
    assert again["id"] == cut["id"] and again["received"] == (50_000 if len(data) > 50_000 else len(data) // 2)
    wrong = client.put(f"{API}/uploads/{again['id']}", params={"offset": 0}, content=data[:10], headers=h)
    assert wrong.status_code == 409 and wrong.json()["received"] == again["received"]
    for i in range(again["received"], len(data), 40_000):
        assert client.put(f"{API}/uploads/{again['id']}", params={"offset": i}, content=data[i:i + 40_000], headers=h).status_code == 200
    done = client.post(f"{API}/uploads/{again['id']}/finish", headers=h)
    assert done.status_code == 201 and done.json()["new"]
    assert client.post(f"{API}/known", json={"hashes": [digest]}, headers=h).json()["known"] == {digest: done.json()["uid"]}
    assert client.post(f"{API}/uploads", json={"name": "IMG_1.jpg", "size": len(data), "sha256": digest}, headers=h).json() == {"duplicate": done.json()["uid"]}


def test_the_timeline_counts_places_and_the_smaller_copy_has_no_position(client, tmp_path):
    h = _h(client)
    _send(client, h, "a.jpg", _jpeg("red", "2026:05:04 10:00:00"))
    _send(client, h, "b.jpg", _jpeg("blue", "2026:05:04 11:00:00", gps=False))
    video = _send(client, h, "clip.mp4", _video(tmp_path))
    got = client.get(f"{API}/days", headers=h).json()
    assert got["days"] == [{"day": "2026-05-04", "count": 3, "photos": 2, "videos": 1}] and (got["total"], got["videos"]) == (3, 1)
    assert client.get(f"{API}/months", headers=h).json() == {"months": [{"month": "2026-05", "count": 3}]}
    assert client.get(f"{API}/places", headers=h).json()["places"] == [{"place": "Bucharest, Romania", "count": 1, "latest": "2026-05-04"}]
    items = client.get(API, headers=h).json()["items"]
    photo = next(i for i in items if i["kind"] == "photo" and i["place"])
    small = client.get(f"{API}/{photo['uid']}/rendition", params={"w": 300}, headers=h)
    with Image.open(io.BytesIO(small.content)) as img:
        assert img.format == "WEBP" and not img.getexif()
    assert client.get(f"{API}/{video['uid']}/rendition", headers=h).status_code == 200  # the poster frame
    assert client.get(f"{API}/nope/file", headers=h).status_code == 404


def test_a_video_plays_and_seeks_with_range_requests(client, tmp_path):
    h = _h(client)
    data = _video(tmp_path)
    uid = _send(client, h, "clip.mp4", data)["uid"]
    part = client.get(f"{API}/{uid}/file", headers={**h, "Range": "bytes=0-99"})
    assert part.status_code == 206 and part.content == data[:100] and part.headers["content-type"].startswith("video/mp4")
    assert re.match(r"bytes 0-99/\d+", part.headers["content-range"])


def test_files_that_arrive_by_themselves_are_kept_and_the_folder_shows_in_collections(client):
    h = _h(client)
    root = captures.folder(_db_path(client))
    (root / "2025" / "12").mkdir(parents=True)
    (root / "2025" / "12" / "synced.jpg").write_bytes(_jpeg("green", "2025:12:24 20:00:00"))
    assert client.post(f"{API}/scan", headers=h).json() == {"added": 1, "known": 0, "moved": 0, "gone": 0, "skipped": 0}
    assert client.get(f"{API}/months", headers=h).json()["months"] == [{"month": "2025-12", "count": 1}]
    with _conn(client) as conn:
        files_tree.sync(conn)
    client.post("/login", data={"username": "alice", "password": "s3cret-pass"}, headers={"Origin": "http://testserver"})
    page = client.get("/explorer", params={"folder": "files:Collections"})
    assert page.status_code == 200 and "data-title=\"Photos\"" in page.text
    with _conn(client) as conn:
        assert "Collections/Photos" in {e.path for e in files_tree._links(conn)}


def test_a_file_that_is_not_a_picture_or_video_is_refused(client):
    h = _h(client)
    bad = client.post(f"{API}/uploads", json={"name": "notes.txt", "size": 5, "sha256": "a" * 64}, headers=h)
    assert bad.status_code == 422


def test_the_phone_marks_bins_and_reads_one_item_with_its_albums(client):
    h = _h(client)
    a = _send(client, h, "IMG_A.jpg", _jpeg("red"))["uid"]
    b = _send(client, h, "IMG_B.jpg", _jpeg("blue", taken="2026:05:05 09:00:00"))["uid"]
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
    with _conn(client) as conn:
        assert captures.file_of(conn, _db_path(client), a).is_file()  # the bin never removed the file
    assert client.post(f"{API}/items", json={"uids": [a]}, headers=h).status_code == 422
    assert client.get(API, params={"state": "gone"}, headers=h).status_code == 422
    assert client.post(f"{API}/items", json={"uids": [a], "favourite": False}, headers=_h(client, "read:images")).status_code == 403



def test_the_main_app_finds_photos_and_links_them_from_its_sidebar(client):
    h = _h(client)
    _send(client, h, "IMG_Sea.jpg", _jpeg("red"))
    client.post(f"{API}/albums", json={"name": "Seaside", "kind": "manual"}, headers=h)
    hits = client.get("/api/v1/search", params={"q": "bucharest", "kinds": "photo"}, headers=_h(client, "read:notes read:images")).json()["results"]
    assert [x["kind"] for x in hits] == ["photo"] and hits[0]["url"].startswith("/captures#/?place=")
    client.post("/login", data={"username": "alice", "password": "s3cret-pass"}, headers={"Origin": "http://testserver"})
    found = client.get("/api/search", params={"q": "bucharest"}).json()["results"]
    place = next(r for r in found if r["title"] == "Bucharest, Romania")
    assert place["url"] == "/captures#/?place=Bucharest%2C+Romania" and place["subtitle"].startswith("Captures · Place")
    urls = [r["url"] for r in client.get("/api/search", params={"q": "sea"}).json()["results"]]
    assert any(u.startswith("/captures#/album/") for u in urls) and "/captures#/?name=IMG_Sea.jpg" in urls
    assert "/captures#/?place=Bucharest%2C+Romania" in client.get("/quick/next", params={"q": "bucharest"}).text  # the New window's search
    assert 'href="/captures"' in client.get("/calendar/fourweek", follow_redirects=True).text
