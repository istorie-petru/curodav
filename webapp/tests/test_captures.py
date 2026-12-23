"""Curodav Captures, step 1: the file store, what a file says about itself, resumable uploads, the timeline and the indexer, each
for one account (an Owner) of the worker's own database."""

from __future__ import annotations

import shutil

import pytest
from PIL import Image

from src.apps.captures import index as captures_index, meta as captures_meta, places as captures_places, server, store as captures
from src.apps.captures import timeline as captures_timeline, upload as captures_upload
from src.apps.captures.store import Owner
from tests.captures_helpers import cap, jpeg as _jpeg, video as _video  # noqa: F401


@pytest.fixture
def env(cap):  # noqa: F811
    conn = cap.conn()
    who = cap.owner(cap.make("ana"))
    yield conn, who
    conn.close()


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
    conn, who = env
    first = _jpeg(tmp_path / "one.jpg")
    copy = tmp_path / "again.jpg"
    shutil.copy(first, copy)
    uid, new = captures.add(conn, who, first, "IMG_1.jpg", move=False)
    again, second_new = captures.add(conn, who, copy, "IMG_2.jpg")
    assert new and not second_new and again == uid
    assert conn.execute("SELECT COUNT(*) FROM captures_items").fetchone()[0] == 1
    kept = [p for p in who.root.rglob("*") if p.is_file()]
    assert [p.relative_to(who.root).as_posix() for p in kept] == ["2026/05/IMG_1.jpg"]
    assert not copy.exists(), "the extra copy is removed, not kept"
    assert captures.known(conn, who, [captures.sha256_of(kept[0]), "0" * 64, "not a hash"]) == {captures.sha256_of(kept[0]): uid}


def test_two_pictures_with_one_name_keep_their_own_files(env, tmp_path):
    conn, who = env
    a = _jpeg(tmp_path / "x.jpg", "red")
    b = _jpeg(tmp_path / "y.jpg", "blue")
    captures.add(conn, who, a, "IMG.jpg")
    captures.add(conn, who, b, "IMG.jpg")
    names = sorted(p.name for p in who.root.rglob("*.jpg"))
    assert len(names) == 2 and names[0] == "IMG-" + names[0][4:] or "IMG.jpg" in names


def test_the_smaller_copies_carry_no_position_and_no_camera(env, tmp_path):
    conn, who = env
    uid, _ = captures.add(conn, who, _jpeg(tmp_path / "gps.jpg"), "gps.jpg")
    original = Image.open(captures.file_of(conn, who, uid))
    assert original.getexif().get_ifd(0x8825), "the original keeps its GPS"
    for width in (160, 480, 1600):
        with Image.open(captures_index.rendition(conn, who, uid, width)) as small:
            assert small.format == "WEBP"
            assert not small.getexif() and "exif" not in small.info and "xmp" not in small.info
    assert captures_index.rendition(conn, who, uid, 100).parent.name == "160"
    copy = captures_index.rendition(conn, who, uid, 480)
    assert copy.relative_to(who.data).parts[0] == "thumbs" and not copy.is_relative_to(who.data / "files"), "copies live outside every synced folder"


def test_an_interrupted_upload_resumes_where_it_stopped(env, tmp_path):
    conn, who = env
    source = _jpeg(tmp_path / "big.jpg")
    data = source.read_bytes()
    digest = captures.sha256_of(source)
    made = captures_upload.start(conn, who, "big.jpg", len(data), digest)
    assert made["received"] == 0
    cut = len(data) // 3
    assert captures_upload.append(conn, who, made["id"], 0, data[:cut]) == cut
    # the connection drops; the phone starts again and is told where to carry on
    resumed = captures_upload.start(conn, who, "big.jpg", len(data), digest)
    assert resumed == {"id": made["id"], "received": cut}
    with pytest.raises(captures_upload.OffsetMismatch) as wrong:
        captures_upload.append(conn, who, made["id"], 0, data[:cut])
    assert wrong.value.received == cut
    with pytest.raises(ValueError):
        captures_upload.finish(conn, who, made["id"])  # not complete yet
    captures_upload.append(conn, who, made["id"], cut, data[cut:])
    uid, new = captures_upload.finish(conn, who, made["id"])
    assert new and captures.file_of(conn, who, uid).read_bytes() == data
    assert captures_upload.start(conn, who, "big.jpg", len(data), digest) == {"duplicate": uid}
    assert conn.execute("SELECT COUNT(*) FROM captures_uploads").fetchone()[0] == 0


def test_a_file_that_does_not_match_its_hash_is_not_kept(env, tmp_path):
    conn, who = env
    data = _jpeg(tmp_path / "a.jpg").read_bytes()
    made = captures_upload.start(conn, who, "a.jpg", len(data), "a" * 64)
    captures_upload.append(conn, who, made["id"], 0, data)
    with pytest.raises(ValueError):
        captures_upload.finish(conn, who, made["id"])
    assert conn.execute("SELECT COUNT(*) FROM captures_items").fetchone()[0] == 0
    for bad in (("a.txt", 5, "a" * 64), ("a.jpg", 0, "a" * 64), ("a.jpg", 5, "nope")):
        with pytest.raises(ValueError):
            captures_upload.start(conn, who, *bad)


def test_the_timeline_counts_days_months_places_and_pages(env, tmp_path):
    conn, who = env
    for i, (day, gps) in enumerate([("2026:05:04 10:00:00", True), ("2026:05:04 11:00:00", True), ("2026:05:03 09:00:00", False), ("2026:04:30 18:00:00", False)]):
        captures.add(conn, who, _jpeg(tmp_path / f"p{i}.jpg", (i * 40, 10, 10), day, gps), f"p{i}.jpg")
    captures.add(conn, who, _video(tmp_path / "v.mp4"), "v.mp4")
    assert captures_timeline.days(conn, who) == [{"day": "2026-05-04", "count": 3, "photos": 2, "videos": 1}, {"day": "2026-05-03", "count": 1, "photos": 1, "videos": 0},
                                            {"day": "2026-04-30", "count": 1, "photos": 1, "videos": 0}]
    assert captures_timeline.days(conn, who, before="2026-05-04", limit=1) == [{"day": "2026-05-03", "count": 1, "photos": 1, "videos": 0}]
    assert captures_timeline.months(conn, who) == [{"month": "2026-05", "count": 4}, {"month": "2026-04", "count": 1}]
    assert captures_timeline.totals(conn, who) == {"total": 5, "photos": 4, "videos": 1}
    assert captures_timeline.places(conn, who)[0]["place"] == "Bucharest, Romania" and captures_timeline.places(conn, who)[0]["count"] == 2
    first = captures_timeline.page(conn, who, limit=2)
    second = captures_timeline.page(conn, who, first["next"], limit=2)
    third = captures_timeline.page(conn, who, second["next"], limit=2)
    seen = [i["uid"] for p in (first, second, third) for i in p["items"]]
    assert len(seen) == 5 and len(set(seen)) == 5 and third["next"] == ""
    assert [i["kind"] for i in captures_timeline.page(conn, who, kind="video")["items"]] == ["video"]
    video = next(i for i in captures_timeline.page(conn, who, kind="video")["items"])
    assert video["duration"] > 0 and (video["width"], video["height"]) == (64, 48)
    conn.execute("UPDATE captures_items SET archived = 1 WHERE uid = ?", (seen[0],))
    conn.execute("UPDATE captures_items SET deleted_at = 'now' WHERE uid = ?", (seen[1],))
    assert captures_timeline.totals(conn, who)["total"] == 3, "archived and binned items are not counted"


def test_a_video_plays_from_its_stored_file_and_has_a_poster(env, tmp_path):
    conn, who = env
    uid, _ = captures.add(conn, who, _video(tmp_path / "clip.mp4"), "clip.mp4")
    assert captures.file_of(conn, who, uid).suffix == ".mp4" and captures.get(conn, who, uid)["mime"] == "video/mp4"
    poster = captures_index.rendition(conn, who, uid, 160)
    with Image.open(poster) as img:
        assert img.format == "WEBP"


def test_files_that_arrive_by_syncthing_are_kept_once_and_nothing_is_touched(env, tmp_path):
    conn, who = env
    root = who.root
    (root / "2025" / "12").mkdir(parents=True)
    _jpeg(root / "2025" / "12" / "a.jpg", "red", "2025:12:24 20:00:00")
    shutil.copy(root / "2025" / "12" / "a.jpg", root / "2025" / "12" / "a copy.jpg")
    _jpeg(root / "b.jpg", "blue", "2026:01:02 08:00:00")
    (root / "notes.txt").write_text("not a picture")
    (root / ".stfolder").mkdir()
    _jpeg(root / ".stfolder" / "hidden.jpg", "green")
    (root / "half.jpg.part").write_bytes(b"x")
    before = sorted(p.name for p in root.rglob("*") if p.is_file())
    assert captures_index.scan(conn, who) == {"added": 2, "known": 1, "moved": 0, "gone": 0, "skipped": 1}
    assert captures_index.scan(conn, who) == {"added": 0, "known": 3, "moved": 0, "gone": 0, "skipped": 1}
    assert sorted(p.name for p in root.rglob("*") if p.is_file()) == before, "the indexer never changes or removes a file"
    assert {r["source"] for r in conn.execute("SELECT source FROM captures_items")} == {"sync"}
    assert captures_timeline.months(conn, who) == [{"month": "2026-01", "count": 1}, {"month": "2025-12", "count": 1}]


def test_a_file_moved_on_disk_keeps_its_item_and_a_deleted_one_goes_to_the_bin(env, tmp_path):
    conn, who = env
    root = who.root
    (root / "2025" / "12").mkdir(parents=True)
    for name, colour in (("a.jpg", "red"), ("b.jpg", "blue"), ("c.jpg", "green")):
        _jpeg(root / "2025" / "12" / name, colour)
    captures_index.scan(conn, who)
    uid = conn.execute("SELECT uid FROM captures_items WHERE path = '2025/12/a.jpg'").fetchone()["uid"]
    captures.mark(conn, who, uid, favourite=True)
    (root / "Holiday").mkdir()
    (root / "2025" / "12" / "a.jpg").rename(root / "Holiday" / "sea.jpg")
    (root / "2025" / "12" / "b.jpg").unlink()
    assert captures_index.scan(conn, who) == {"added": 0, "known": 1, "moved": 1, "gone": 1, "skipped": 0}
    moved = captures.get(conn, who, uid)
    assert moved["path"] == "Holiday/sea.jpg" and moved["favourite"] == 1 and captures.file_of(conn, who, uid).name == "sea.jpg"
    gone = conn.execute("SELECT deleted_at FROM captures_items WHERE path = '2025/12/b.jpg'").fetchone()
    assert gone["deleted_at"]
    _jpeg(root / "back.jpg", "blue")  # the same picture comes back under another name: out of the bin, same item
    assert captures_index.scan(conn, who)["moved"] == 1
    assert conn.execute("SELECT deleted_at FROM captures_items WHERE path = 'back.jpg'").fetchone()["deleted_at"] == ""


def test_an_empty_or_missing_account_folder_bins_nothing(env, tmp_path):
    conn, who = env
    root = who.root
    for i in range(3):
        _jpeg(root / f"p{i}.jpg", ("red", "blue", "green")[i])
    captures_index.scan(conn, who)
    for f in root.glob("*.jpg"):
        f.unlink()
    assert captures_index.scan(conn, who)["gone"] == 0
    assert conn.execute("SELECT COUNT(*) FROM captures_items WHERE deleted_at = ''").fetchone()[0] == 3


def test_the_migration_runs_twice(env, cap):  # noqa: F811
    conn, _ = env
    server.prepare(cap.db_path)
    server.prepare(cap.db_path)
    assert conn.execute("SELECT COUNT(*) FROM captures_items").fetchone()[0] == 0


def test_heic_pictures_are_read_when_the_package_is_there(env, tmp_path):
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    conn, who = env
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = "Apple", "iPhone 15"
    exif[0x8769] = {0x9003: "2026:05:04 10:20:30"}
    exif[0x8825] = {1: "N", 2: (44.0, 26.0, 36.0), 3: "E", 4: (26.0, 6.0, 9.0)}
    path = tmp_path / "IMG_1.heic"
    Image.new("RGB", (64, 48), "red").save(path, exif=exif)
    meta = captures_meta.read(path, "photo")
    assert meta["taken_at"] == "2026-05-04T10:20:30" and meta["camera"] == "Apple iPhone 15" and round(meta["lat"], 2) == 44.44
    uid, _ = captures.add(conn, who, path, "IMG_1.heic")
    with Image.open(captures_index.rendition(conn, who, uid, 160)) as small:
        assert small.format == "WEBP" and not small.getexif(), "the smaller copy of a HEIC carries no position"


def test_without_the_heic_package_nothing_breaks(env, tmp_path, monkeypatch):
    conn, who = env
    (tmp_path / "IMG_2.heic").write_bytes(b"not really a heic")
    uid, new = captures.add(conn, who, tmp_path / "IMG_2.heic", "IMG_2.heic")
    assert new and captures.get(conn, who, uid)["kind"] == "photo" and captures.get(conn, who, uid)["lat"] is None
    if not captures.HEIC:
        with pytest.raises(Exception):
            captures_index.rendition(conn, who, uid, 160)


def test_favourite_archive_and_the_bin_move_items_between_lists_and_touch_no_file(env, tmp_path):
    conn, who = env
    uid, _ = captures.add(conn, who, _jpeg(tmp_path / "a.jpg"), "a.jpg")
    file = captures.file_of(conn, who, uid)
    captures.mark(conn, who, uid, favourite=True)
    assert [i["uid"] for i in captures_timeline.page(conn, who, favourites=True)["items"]] == [uid]
    captures.mark(conn, who, uid, archived=True)
    assert captures_timeline.page(conn, who)["items"] == [] and captures_timeline.page(conn, who, state="archive")["items"][0]["name"] == "a.jpg"
    captures.mark(conn, who, uid, archived=False)
    captures.bin_item(conn, who, uid)
    assert captures_timeline.page(conn, who)["items"] == [] and [i["uid"] for i in captures_timeline.page(conn, who, state="bin")["items"]] == [uid]
    with pytest.raises(KeyError):
        captures.get(conn, who, uid)
    assert captures_index.rendition(conn, who, uid, 160).exists(), "the bin still shows its pictures"
    assert file.exists(), "binning never removes a file"
    captures.bin_item(conn, who, uid, restore=True)
    assert captures.get(conn, who, uid)["favourite"] == 1
    with pytest.raises(KeyError):
        captures.mark(conn, who, "nope", favourite=True)


def test_two_accounts_keep_their_own_copies_and_a_storage_limit_is_kept(cap, tmp_path):  # noqa: F811
    conn = cap.conn()
    ana, bob = cap.owner(cap.make("ana")), cap.owner(cap.make("bob"))
    picture = _jpeg(tmp_path / "same.jpg")
    first, _ = captures.add(conn, ana, picture, "IMG_1.jpg", move=False)
    second, new = captures.add(conn, bob, picture, "IMG_1.jpg", move=False)
    assert new and first != second, "the same picture in another account is that account's own item"
    assert captures.file_of(conn, ana, first) == ana.data / "files" / "ana" / "2026" / "05" / "IMG_1.jpg"
    assert captures.file_of(conn, bob, second) == bob.data / "files" / "bob" / "2026" / "05" / "IMG_1.jpg"
    with pytest.raises(KeyError):
        captures.get(conn, bob, first)
    small = Owner(cap.make("cleo")["id"], cap.data, "cleo", limit=picture.stat().st_size + 10)
    captures.add(conn, small, picture, "IMG_1.jpg", move=False)
    with pytest.raises(ValueError, match="no room"):
        captures.add(conn, small, _jpeg(tmp_path / "other.jpg", "blue"), "IMG_2.jpg")
    with pytest.raises(ValueError, match="no room"):
        captures_upload.start(conn, small, "big.jpg", 1000, "a" * 64)
    assert conn.execute("SELECT COUNT(*) FROM captures_items WHERE owner = ?", (small.id,)).fetchone()[0] == 1
    conn.close()
