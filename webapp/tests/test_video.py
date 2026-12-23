"""Films and series: what a file is told from its path, whether a browser can open it, and Sound's video routes."""

import shutil
import subprocess
import time

import pytest

from src import video
from tests.test_music import client  # noqa: F401
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture(autouse=True)
def _token(request):
    if "client" in request.fixturenames:
        as_web_app(request.getfixturevalue("client"), "plack")


@pytest.mark.parametrize("path,expected", [
    ("Northern Line S01E04 - Points Failure.mkv", ("episode", "Northern Line", 1, 4, "Points Failure", "")),
    ("northern.line.2x05.1080p.WEB.mkv", ("episode", "northern line", 2, 5, "", "")),
    ("Northern Line/Season 2/S02E01.mp4", ("episode", "Northern Line", 2, 1, "", "")),
    ("Northern Line/Season 1/03 - Night Service.mp4", ("episode", "Northern Line", 1, 3, "Night Service", "")),
    ("A.Quiet.Orchard.2019.1080p.BluRay.x264.mkv", ("film", "", 0, 0, "A Quiet Orchard", "2019")),
    ("Films/Salt Roads (2001).mp4", ("film", "", 0, 0, "Salt Roads", "2001")),
    ("2012.mp4", ("film", "", 0, 0, "2012", "")),
])
def test_a_video_is_told_from_its_path(path, expected):
    d = video.describe(path)
    assert (d["kind"], d["show"], d["season"], d["episode"], d["title"], d["year"]) == expected


@pytest.mark.parametrize("name,found,expected", [
    ("a.mp4", {"video": "h264", "audio": "aac"}, "direct"),
    ("a.mkv", {"video": "h264", "audio": "aac"}, "repack"),
    ("a.mp4", {"video": "h264", "audio": "ac3"}, "repack"),
    ("a.mkv", {"video": "hevc", "audio": "eac3"}, "repack"),
    ("a.avi", {"video": "mpeg4", "audio": "mp3"}, "unsupported"),
    ("a.webm", {}, "direct"),
])
def test_what_a_browser_can_open(name, found, expected):
    assert video.playable(name, found) == expected


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")
def test_an_mkv_is_listed_repackaged_streamed_and_resumed(client, tmp_path, monkeypatch):
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    folder = tmp_path / "files" / "Collections" / "Videos"
    folder.mkdir(parents=True)
    (tmp_path / "sub.srt").write_text("1\n00:00:00,100 --> 00:00:00,900\nHello\n")
    made = folder / "Orchard (2019).mkv"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=64x64:d=1", "-f", "lavfi", "-i", "sine=d=1", "-i", str(tmp_path / "sub.srt"),
                    "-c:v", "libx264", "-c:a", "ac3", "-c:s", "srt", "-shortest", str(made)], check=True)
    shutil.copy(tmp_path / "sub.srt", folder / "Orchard (2019).en.srt")
    client.get("/api/v1/media/videos")  # indexes; the files are read in the background
    item = client.get("/api/v1/media/videos").json()["items"][0]
    assert (item["title"], item["year"], item["play"]) == ("Orchard", "2019", "repack")
    assert [s["id"] for s in item["subtitles"]] == ["file-0", "track-0"]
    url = f"/api/v1/media/videos/{item['id']}"
    assert client.get(url + "/file").status_code == 409
    assert client.post(url + "/prepare", headers=ORIGIN).json()["state"] in ("running", "ready")
    for _ in range(200):
        if client.get(url).json()["state"] != "running":
            break
        time.sleep(0.05)
    part = client.get(url + "/file", headers={"Range": "bytes=0-9"})
    assert part.status_code == 206 and part.headers["content-type"] == "video/mp4"
    for which in ("file-0", "track-0"):
        text = client.get(f"{url}/subtitles/{which}").text
        assert text.startswith("WEBVTT") and "Hello" in text
    assert client.get(url + "/poster").status_code == 200
    client.put(url + "/place", json={"position": 0.4, "duration": 1}, headers=ORIGIN)
    assert client.get("/api/v1/media/videos").json()["items"][0]["position"] == 0.4
    client.put(url + "/place", json={"position": 0.95, "duration": 1}, headers=ORIGIN)
    after = client.get("/api/v1/media/videos").json()["items"][0]
    assert after["watched"] and after["position"] == 0
    assert client.get("/api/v1/media/videos/999/file").status_code == 404
    assert client.get(url + "/subtitles/file-9").status_code == 404


def test_a_video_renamed_outside_curodav_keeps_its_number_and_place(tmp_path, monkeypatch):
    from src import db
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    with db.connect(tmp_path / "c.sqlite") as conn:
        folder = video.folder(conn)
        folder.mkdir(parents=True)
        (folder / "Orchard.2019.mkv").write_bytes(b"v" * 500)
        (folder / "Other.mkv").write_bytes(b"w" * 400)
        video.scan(conn)
        number = conn.execute("SELECT id FROM video_files WHERE path = 'Orchard.2019.mkv'").fetchone()[0]
        video.save_place(conn, number, 120, 600)
        (folder / "Films").mkdir()
        (folder / "Orchard.2019.mkv").rename(folder / "Films" / "Orchard (2019).mkv")
        video.scan(conn)
        row = conn.execute("SELECT id, title FROM video_files WHERE path = 'Films/Orchard (2019).mkv'").fetchone()
        assert tuple(row) == (number, "Orchard")
        assert conn.execute("SELECT position FROM video_places WHERE path = 'Films/Orchard (2019).mkv'").fetchone()[0] == 120
        assert conn.execute("SELECT COUNT(*) FROM video_files").fetchone()[0] == 2
