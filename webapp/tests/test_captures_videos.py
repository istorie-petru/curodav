"""Playable copies of videos (videos.py): off until the admin turns them on; then only the videos a browser cannot play get a 1080p
H.264 copy, the original is never touched, and the player picks the copy. Tiny clips made on the spot; no graphics card needed."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from src.apps.captures import videos
from tests.captures_helpers import cap, upload  # noqa: F401


def _clip(path: Path, *codec: str) -> bytes:
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=1:size=96x64:rate=5", "-f", "lavfi", "-i",
                           "sine=duration=1", "-shortest", *codec, str(path)], capture_output=True, check=False)
    if done.returncode != 0:
        pytest.skip("ffmpeg cannot make this test video here")
    return path.read_bytes()


@pytest.fixture
def cpu(monkeypatch):
    """The processor's encoder, whatever card this machine has."""
    if not videos.tools():
        pytest.skip("no ffmpeg here")
    monkeypatch.setattr(videos, "encoder", lambda: "libx264")


def test_what_needs_a_copy():
    plain = {"codec": "h264", "pixels": "yuv420p", "width": 1920, "height": 1080, "sound": "aac"}
    assert videos.needs_copy(plain, "mp4") == ""
    assert videos.needs_copy({**plain, "width": 1080, "height": 1920}, "mov") == "", "a phone's upright 1080p plays"
    assert videos.needs_copy({**plain, "codec": "hevc"}, "mp4") == "hevc video"
    assert videos.needs_copy({**plain, "width": 3840, "height": 2160}, "mp4") == "3840×2160"
    assert videos.needs_copy({**plain, "pixels": "yuv420p10le"}, "mp4") == "yuv420p10le pixels"
    assert videos.needs_copy({**plain, "sound": "pcm_s16le"}, "mov") == "pcm_s16le sound"
    assert videos.needs_copy(plain, "mkv") == ".mkv file"


def test_copies_are_off_until_the_admin_turns_them_on(cap, cpu, tmp_path):
    admin = cap.admin()
    browser = cap.signed_in(admin)
    uid = upload(browser, _clip(tmp_path / "a.mkv", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"), "a.mkv")["uid"]
    conn = cap.conn()
    try:
        assert videos.settings(conn)["on"] is False
    finally:
        conn.close()
    assert "Playable copies" in browser.get("/captures/settings").text
    assert browser.get("/api/v1/captures/summary").json()["videos_playable"] is False
    ana = cap.signed_in(cap.make("ana"))
    assert ana.post("/captures/settings/videos", data={"on": "1"}, follow_redirects=False).status_code == 403
    assert "Playable copies" not in ana.get("/captures/settings").text
    assert browser.post("/captures/settings/videos", data={"on": "1", "intensity": "light"}, follow_redirects=False).status_code == 303
    conn = cap.conn()
    try:
        assert videos.settings(conn) == {"on": True, "intensity": "light"}
    finally:
        conn.close()
    assert browser.get(f"/api/v1/captures/{uid}/play").headers["content-type"] == "video/x-matroska", "no copy yet: the original"


def test_only_a_video_that_needs_it_gets_a_copy_and_the_original_stays(cap, cpu, tmp_path):
    admin = cap.admin()
    browser = cap.signed_in(admin)
    odd = _clip(tmp_path / "odd.mkv", "-c:v", "libx265", "-pix_fmt", "yuv420p", "-c:a", "flac")
    plain = _clip(tmp_path / "plain.mp4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")
    odd_uid, plain_uid = upload(browser, odd, "odd.mkv")["uid"], upload(browser, plain, "plain.mp4")["uid"]
    conn = cap.conn()
    try:
        assert videos.progress(conn)["waiting"] == 2
        assert videos.one(conn, cap.data) and videos.one(conn, cap.data)
        assert not videos.one(conn, cap.data), "nothing left"
        states = dict(conn.execute("SELECT uid, state FROM captures_playable").fetchall())
        assert states == {odd_uid: "made", plain_uid: "plays"}
        assert videos.progress(conn) == {"made": 1, "plays": 1, "failed": 0, "waiting": 0}
        original = cap.owner(admin).root / conn.execute("SELECT path FROM captures_items WHERE uid = ?", (odd_uid,)).fetchone()[0]
    finally:
        conn.close()
    assert hashlib.sha256(original.read_bytes()).digest() == hashlib.sha256(odd).digest(), "the original is never touched"
    copy = videos.copy_path(cap.data, odd_uid)
    assert not str(copy).startswith(str(cap.owner(admin).root)), "outside the account's folder: nothing syncs it"
    found = videos.probe(copy)
    assert (found["codec"], found["pixels"], found["sound"]) == ("h264", "yuv420p", "aac")
    played = browser.get(f"/api/v1/captures/{odd_uid}/play")
    assert played.status_code == 200 and played.headers["content-type"] == "video/mp4" and played.content == copy.read_bytes()
    assert browser.get(f"/api/v1/captures/{odd_uid}/file").content == odd, "Original in the menu is the file as it came"
    assert browser.get(f"/api/v1/captures/{plain_uid}/play").content == plain
    # Someone else never gets it, not even the copy.
    assert cap.signed_in(cap.make("ana")).get(f"/api/v1/captures/{odd_uid}/play").status_code == 404


def test_without_ffmpeg_the_row_is_greyed_with_how_to_get_it(cap, monkeypatch):
    monkeypatch.setattr(videos, "tools", lambda: False)
    page = cap.signed_in(cap.admin()).get("/captures/settings").text
    assert "ffmpeg is not installed" in page and "sudo curodav-ctl update" in page


def test_a_failed_copy_is_tried_three_times_then_shown(cap, cpu, tmp_path, monkeypatch):
    admin = cap.admin()
    browser = cap.signed_in(admin)
    browser.post("/captures/settings/videos", data={"on": "1", "intensity": "strong"})
    upload(browser, _clip(tmp_path / "b.mkv", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac"), "b.mkv")
    monkeypatch.setattr(videos, "make", lambda *a, **k: (_ for _ in ()).throw(OSError("the encoder stopped")))
    conn = cap.conn()
    try:
        for n in range(1, 4):
            assert videos.one(conn, cap.data), f"try {n}"
            assert videos.progress(conn)["failed"] == (1 if n == 3 else 0)
        assert not videos.one(conn, cap.data), "given up on after three tries"
    finally:
        conn.close()
    assert "could not be copied after three tries" in browser.get("/captures/settings").text
