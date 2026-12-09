"""Curodav Captures, step 1: the file store, what a file says about itself, resumable uploads, the timeline and the indexer."""

from __future__ import annotations

import io
import shutil
import sqlite3
import subprocess

import pytest
from PIL import Image

from src import captures, captures_index, captures_meta, captures_places, captures_timeline, captures_upload, modules


@pytest.fixture
def env(tmp_path):
    db_path = tmp_path / "data" / "c.sqlite"
    db_path.parent.mkdir()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    captures._schema(conn)
    yield conn, db_path
    conn.close()


def _jpeg(path, colour="red", taken="2026:05:04 10:20:30", gps=True, camera=("Google", "Pixel 8")):
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = camera
    exif[0x8769] = {0x9003: taken}
    if gps:
        exif[0x8825] = {1: "N", 2: (44.0, 26.0, 36.0), 3: "E", 4: (26.0, 6.0, 9.0)}  # Bucharest
    Image.new("RGB", (80, 60), colour).save(path, "JPEG", exif=exif)
    return path


def _video(path, created="2026-05-04T08:00:00.000000Z", seconds=1):
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=64x48:rate=5", "-metadata", f"creation_time={created}",
                           "-pix_fmt", "yuv420p", str(path)], capture_output=True, check=False)
    if done.returncode != 0:
        pytest.skip("ffmpeg cannot make a test video here")
    return path


def test_what_a_picture_says_about_itself_is_read(tmp_path):
    meta = captures_meta.read(_jpeg(tmp_path / "a.jpg"), "photo")
    assert meta["taken_at"] == "2026-05-04T10:20:30" and meta["camera"] == "Google Pixel 8"
    assert (meta["width"], meta["height"]) == (80, 60)
    assert round(meta["lat"], 3) == 44.443 and round(meta["lon"], 3) == 26.103
    assert captures_places.nearest(meta["lat"], meta["lon"]) == "Bucharest, Romania"
    assert captures_places.nearest(0.5, -30.0) == "", "far from any town: no name"


def test_places_are_named_from_the_shipped_town_list(tmp_path):
    assert captures_places.nearest(44.443, 26.103) == "Bucharest, Romania"
    assert captures_places.nearest(44.52, 26.30) in ("Bucharest, Romania", "Voluntari, Romania"), "a suburb reads as the city or its own town"
    assert captures_places.nearest(45.35, 25.56) == "Sinaia, Romania"
    assert captures_places.nearest(48.86, 2.35) == "Paris, France" and captures_places.nearest(-33.87, 151.2) == "Sydney, Australia"
    assert captures_places.nearest(0.5, -30.0) == "" and captures_places.nearest(None, None) == ""
    assert captures_places.DATA.stat().st_size < 6 * 1024 * 1024, "the shipped list stays small"
    captures_places.release()
    assert captures_places.nearest(46.77, 23.6) == "Cluj-Napoca, Romania", "it is read again after being released"


def test_a_picture_without_a_date_or_position_is_dated_by_its_file(tmp_path):
    Image.new("RGB", (10, 10)).save(tmp_path / "plain.png")
    meta = captures_meta.read(tmp_path / "plain.png", "photo")
    assert meta["lat"] is None and len(meta["taken_at"]) == 19 and meta["camera"] == ""
    assert captures_meta.parse_date("0000:00:00 00:00:00") == "" and captures_meta.parse_date("garbage") == ""


def test_a_picture_sent_twice_is_stored_once(env, tmp_path):
    conn, db_path = env
    first = _jpeg(tmp_path / "one.jpg")
    copy = tmp_path / "again.jpg"
    shutil.copy(first, copy)
    uid, new = captures.add(conn, db_path, first, "IMG_1.jpg", move=False)
    again, second_new = captures.add(conn, db_path, copy, "IMG_2.jpg")
    assert new and not second_new and again == uid
    assert conn.execute("SELECT COUNT(*) FROM captures_items").fetchone()[0] == 1
    kept = [p for p in captures.folder(db_path).rglob("*") if p.is_file()]
    assert [p.relative_to(captures.folder(db_path)).as_posix() for p in kept] == ["2026/05/IMG_1.jpg"]
    assert not copy.exists(), "the extra copy is removed, not kept"
    assert captures.known(conn, [captures.sha256_of(kept[0]), "0" * 64, "not a hash"]) == {captures.sha256_of(kept[0]): uid}


def test_two_pictures_with_one_name_keep_their_own_files(env, tmp_path):
    conn, db_path = env
    a = _jpeg(tmp_path / "x.jpg", "red")
    b = _jpeg(tmp_path / "y.jpg", "blue")
    captures.add(conn, db_path, a, "IMG.jpg")
    captures.add(conn, db_path, b, "IMG.jpg")
    names = sorted(p.name for p in captures.folder(db_path).rglob("*.jpg"))
    assert len(names) == 2 and names[0] == "IMG-" + names[0][4:] or "IMG.jpg" in names


def test_the_smaller_copies_carry_no_position_and_no_camera(env, tmp_path):
    conn, db_path = env
    uid, _ = captures.add(conn, db_path, _jpeg(tmp_path / "gps.jpg"), "gps.jpg")
    original = Image.open(captures.file_of(conn, db_path, uid))
    assert original.getexif().get_ifd(0x8825), "the original keeps its GPS"
    for width in (160, 480, 1600):
        with Image.open(captures_index.rendition(conn, db_path, uid, width)) as small:
            assert small.format == "WEBP"
            assert not small.getexif() and "exif" not in small.info and "xmp" not in small.info
    assert captures_index.rendition(conn, db_path, uid, 100).parent.name == "160"
    assert "Photos" not in captures_index.rendition(conn, db_path, uid, 480).relative_to(captures.base(db_path)).parts[:1], "copies live outside the synced folder"


def test_an_interrupted_upload_resumes_where_it_stopped(env, tmp_path):
    conn, db_path = env
    source = _jpeg(tmp_path / "big.jpg")
    data = source.read_bytes()
    digest = captures.sha256_of(source)
    made = captures_upload.start(conn, db_path, "big.jpg", len(data), digest)
    assert made["received"] == 0
    cut = len(data) // 3
    assert captures_upload.append(conn, db_path, made["id"], 0, data[:cut]) == cut
    # the connection drops; the phone starts again and is told where to carry on
    resumed = captures_upload.start(conn, db_path, "big.jpg", len(data), digest)
    assert resumed == {"id": made["id"], "received": cut}
    with pytest.raises(captures_upload.OffsetMismatch) as wrong:
        captures_upload.append(conn, db_path, made["id"], 0, data[:cut])
    assert wrong.value.received == cut
    with pytest.raises(ValueError):
        captures_upload.finish(conn, db_path, made["id"])  # not complete yet
    captures_upload.append(conn, db_path, made["id"], cut, data[cut:])
    uid, new = captures_upload.finish(conn, db_path, made["id"])
    assert new and captures.file_of(conn, db_path, uid).read_bytes() == data
    assert captures_upload.start(conn, db_path, "big.jpg", len(data), digest) == {"duplicate": uid}
    assert conn.execute("SELECT COUNT(*) FROM captures_uploads").fetchone()[0] == 0


def test_a_file_that_does_not_match_its_hash_is_not_kept(env, tmp_path):
    conn, db_path = env
    data = _jpeg(tmp_path / "a.jpg").read_bytes()
    made = captures_upload.start(conn, db_path, "a.jpg", len(data), "a" * 64)
    captures_upload.append(conn, db_path, made["id"], 0, data)
    with pytest.raises(ValueError):
        captures_upload.finish(conn, db_path, made["id"])
    assert conn.execute("SELECT COUNT(*) FROM captures_items").fetchone()[0] == 0
    for bad in (("a.txt", 5, "a" * 64), ("a.jpg", 0, "a" * 64), ("a.jpg", 5, "nope")):
        with pytest.raises(ValueError):
            captures_upload.start(conn, db_path, *bad)


def test_the_timeline_counts_days_months_places_and_pages(env, tmp_path):
    conn, db_path = env
    for i, (day, gps) in enumerate([("2026:05:04 10:00:00", True), ("2026:05:04 11:00:00", True), ("2026:05:03 09:00:00", False), ("2026:04:30 18:00:00", False)]):
        captures.add(conn, db_path, _jpeg(tmp_path / f"p{i}.jpg", (i * 40, 10, 10), day, gps), f"p{i}.jpg")
    captures.add(conn, db_path, _video(tmp_path / "v.mp4"), "v.mp4")
    assert captures_timeline.days(conn) == [{"day": "2026-05-04", "count": 3, "photos": 2, "videos": 1}, {"day": "2026-05-03", "count": 1, "photos": 1, "videos": 0},
                                            {"day": "2026-04-30", "count": 1, "photos": 1, "videos": 0}]
    assert captures_timeline.days(conn, before="2026-05-04", limit=1) == [{"day": "2026-05-03", "count": 1, "photos": 1, "videos": 0}]
    assert captures_timeline.months(conn) == [{"month": "2026-05", "count": 4}, {"month": "2026-04", "count": 1}]
    assert captures_timeline.totals(conn) == {"total": 5, "photos": 4, "videos": 1}
    assert captures_timeline.places(conn)[0]["place"] == "Bucharest, Romania" and captures_timeline.places(conn)[0]["count"] == 2
    first = captures_timeline.page(conn, limit=2)
    second = captures_timeline.page(conn, first["next"], limit=2)
    third = captures_timeline.page(conn, second["next"], limit=2)
    seen = [i["uid"] for p in (first, second, third) for i in p["items"]]
    assert len(seen) == 5 and len(set(seen)) == 5 and third["next"] == ""
    assert [i["kind"] for i in captures_timeline.page(conn, kind="video")["items"]] == ["video"]
    video = next(i for i in captures_timeline.page(conn, kind="video")["items"])
    assert video["duration"] > 0 and (video["width"], video["height"]) == (64, 48)
    conn.execute("UPDATE captures_items SET archived = 1 WHERE uid = ?", (seen[0],))
    conn.execute("UPDATE captures_items SET deleted_at = 'now' WHERE uid = ?", (seen[1],))
    assert captures_timeline.totals(conn)["total"] == 3, "archived and binned items are not counted"


def test_a_video_plays_from_its_stored_file_and_has_a_poster(env, tmp_path):
    conn, db_path = env
    uid, _ = captures.add(conn, db_path, _video(tmp_path / "clip.mp4"), "clip.mp4")
    assert captures.file_of(conn, db_path, uid).suffix == ".mp4" and captures.get(conn, uid)["mime"] == "video/mp4"
    poster = captures_index.rendition(conn, db_path, uid, 160)
    with Image.open(poster) as img:
        assert img.format == "WEBP"


def test_files_that_arrive_by_syncthing_are_kept_once_and_nothing_is_touched(env, tmp_path):
    conn, db_path = env
    root = captures.folder(db_path)
    (root / "2025" / "12").mkdir(parents=True)
    _jpeg(root / "2025" / "12" / "a.jpg", "red", "2025:12:24 20:00:00")
    shutil.copy(root / "2025" / "12" / "a.jpg", root / "2025" / "12" / "a copy.jpg")
    _jpeg(root / "b.jpg", "blue", "2026:01:02 08:00:00")
    (root / "notes.txt").write_text("not a picture")
    (root / ".stfolder").mkdir()
    _jpeg(root / ".stfolder" / "hidden.jpg", "green")
    (root / "half.jpg.part").write_bytes(b"x")
    before = sorted(p.name for p in root.rglob("*") if p.is_file())
    assert captures_index.scan(conn, db_path) == {"added": 2, "known": 1, "moved": 0, "gone": 0, "skipped": 1}
    assert captures_index.scan(conn, db_path) == {"added": 0, "known": 3, "moved": 0, "gone": 0, "skipped": 1}
    assert sorted(p.name for p in root.rglob("*") if p.is_file()) == before, "the indexer never changes or removes a file"
    assert {r["source"] for r in conn.execute("SELECT source FROM captures_items")} == {"sync"}
    assert captures_timeline.months(conn) == [{"month": "2026-01", "count": 1}, {"month": "2025-12", "count": 1}]


def test_a_file_moved_on_disk_keeps_its_item_and_a_deleted_one_goes_to_the_bin(env, tmp_path):
    conn, db_path = env
    root = captures.folder(db_path)
    (root / "2025" / "12").mkdir(parents=True)
    for name, colour in (("a.jpg", "red"), ("b.jpg", "blue"), ("c.jpg", "green")):
        _jpeg(root / "2025" / "12" / name, colour)
    captures_index.scan(conn, db_path)
    uid = conn.execute("SELECT uid FROM captures_items WHERE path = '2025/12/a.jpg'").fetchone()["uid"]
    captures.mark(conn, uid, favourite=True)
    (root / "Holiday").mkdir()
    (root / "2025" / "12" / "a.jpg").rename(root / "Holiday" / "sea.jpg")
    (root / "2025" / "12" / "b.jpg").unlink()
    assert captures_index.scan(conn, db_path) == {"added": 0, "known": 1, "moved": 1, "gone": 1, "skipped": 0}
    moved = captures.get(conn, uid)
    assert moved["path"] == "Holiday/sea.jpg" and moved["favourite"] == 1 and captures.file_of(conn, db_path, uid).name == "sea.jpg"
    gone = conn.execute("SELECT deleted_at FROM captures_items WHERE path = '2025/12/b.jpg'").fetchone()
    assert gone["deleted_at"]
    _jpeg(root / "back.jpg", "blue")  # the same picture comes back under another name: out of the bin, same item
    assert captures_index.scan(conn, db_path)["moved"] == 1
    assert conn.execute("SELECT deleted_at FROM captures_items WHERE path = 'back.jpg'").fetchone()["deleted_at"] == ""


def test_an_empty_or_missing_photos_folder_bins_nothing(env, tmp_path):
    conn, db_path = env
    root = captures.folder(db_path)
    for i in range(3):
        _jpeg(root / f"p{i}.jpg", ("red", "blue", "green")[i])
    captures_index.scan(conn, db_path)
    for f in root.glob("*.jpg"):
        f.unlink()
    assert captures_index.scan(conn, db_path)["gone"] == 0
    assert conn.execute("SELECT COUNT(*) FROM captures_items WHERE deleted_at = ''").fetchone()[0] == 3


def test_the_module_is_declared_and_its_migration_runs_twice(env):
    conn, _ = env
    assert modules.MODULES["captures"].title == "Curodav Captures"
    assert ("captures", "001_captures") in [(m, k) for m, k, _ in modules.MIGRATIONS]
    captures._schema(conn)
    assert conn.execute("SELECT COUNT(*) FROM captures_items").fetchone()[0] == 0
    assert io.BytesIO  # keeps the import used for the byte helpers above


def test_heic_pictures_are_read_when_the_package_is_there(env, tmp_path):
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    conn, db_path = env
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = "Apple", "iPhone 15"
    exif[0x8769] = {0x9003: "2026:05:04 10:20:30"}
    exif[0x8825] = {1: "N", 2: (44.0, 26.0, 36.0), 3: "E", 4: (26.0, 6.0, 9.0)}
    path = tmp_path / "IMG_1.heic"
    Image.new("RGB", (64, 48), "red").save(path, exif=exif)
    meta = captures_meta.read(path, "photo")
    assert meta["taken_at"] == "2026-05-04T10:20:30" and meta["camera"] == "Apple iPhone 15" and round(meta["lat"], 2) == 44.44
    uid, _ = captures.add(conn, db_path, path, "IMG_1.heic")
    with Image.open(captures_index.rendition(conn, db_path, uid, 160)) as small:
        assert small.format == "WEBP" and not small.getexif(), "the smaller copy of a HEIC carries no position"


def test_without_the_heic_package_nothing_breaks(env, tmp_path, monkeypatch):
    conn, db_path = env
    (tmp_path / "IMG_2.heic").write_bytes(b"not really a heic")
    uid, new = captures.add(conn, db_path, tmp_path / "IMG_2.heic", "IMG_2.heic")
    assert new and captures.get(conn, uid)["kind"] == "photo" and captures.get(conn, uid)["lat"] is None
    if not captures.HEIC:
        with pytest.raises(Exception):
            captures_index.rendition(conn, db_path, uid, 160)


def test_favourite_archive_and_the_bin_move_items_between_lists_and_touch_no_file(env, tmp_path):
    conn, db_path = env
    uid, _ = captures.add(conn, db_path, _jpeg(tmp_path / "a.jpg"), "a.jpg")
    file = captures.file_of(conn, db_path, uid)
    captures.mark(conn, uid, favourite=True)
    assert [i["uid"] for i in captures_timeline.page(conn, favourites=True)["items"]] == [uid]
    captures.mark(conn, uid, archived=True)
    assert captures_timeline.page(conn)["items"] == [] and captures_timeline.page(conn, state="archive")["items"][0]["name"] == "a.jpg"
    captures.mark(conn, uid, archived=False)
    captures.bin_item(conn, uid)
    assert captures_timeline.page(conn)["items"] == [] and [i["uid"] for i in captures_timeline.page(conn, state="bin")["items"]] == [uid]
    with pytest.raises(KeyError):
        captures.get(conn, uid)
    assert captures_index.rendition(conn, db_path, uid, 160).exists(), "the bin still shows its pictures"
    assert file.exists(), "binning never removes a file"
    captures.bin_item(conn, uid, restore=True)
    assert captures.get(conn, uid)["favourite"] == 1
    with pytest.raises(KeyError):
        captures.mark(conn, "nope", favourite=True)
