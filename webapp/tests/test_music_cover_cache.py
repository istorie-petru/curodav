"""Scaled music covers are made once per file version and kept beside the music folder, never inside it."""

import io

from PIL import Image

from src import music


def _song(tmp_path, monkeypatch, with_cover=True):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "curodav.sqlite"))
    album = music.place() / "Band" / "Record"
    album.mkdir(parents=True)
    song = album / "one.mp3"
    song.write_bytes(b"y" * 10)
    if with_cover:
        picture = io.BytesIO()
        Image.new("RGB", (800, 800), "red").save(picture, "JPEG")
        (album / "cover.jpg").write_bytes(picture.getvalue())
    return song


def test_a_cover_is_scaled_once_and_then_read_from_the_cache(tmp_path, monkeypatch):
    song = _song(tmp_path, monkeypatch)
    first = music.cover_scaled(song, 300)
    with Image.open(io.BytesIO(first)) as img:
        assert img.size == (300, 300)
    kept = list((tmp_path / "libraries" / "MusicCache").rglob("*.jpg"))
    assert len(kept) == 1 and not list(music.place().rglob("*MusicCache*"))
    monkeypatch.setattr(music, "cover", lambda path: (_ for _ in ()).throw(AssertionError("read the file again")))
    assert music.cover_scaled(song, 300) == first


def test_a_new_cover_in_the_folder_is_picked_up(tmp_path, monkeypatch):
    song = _song(tmp_path, monkeypatch, with_cover=False)
    assert music.cover_scaled(song, 300) is None
    assert music.cover_scaled(song, 300) is None  # remembered: no tags read again
    picture = io.BytesIO()
    Image.new("RGB", (600, 600), "blue").save(picture, "JPEG")
    (song.parent / "cover.jpg").write_bytes(picture.getvalue())
    assert music.cover_scaled(song, 96) is not None


def test_songs_of_an_album_share_one_scaled_cover(tmp_path, monkeypatch):
    song = _song(tmp_path, monkeypatch)
    other = song.parent / "two.mp3"
    other.write_bytes(b"z" * 12)
    first = music.cover_scaled(song, 200)
    made = []
    real = music.cover_jpeg
    monkeypatch.setattr(music, "cover_jpeg", lambda found, size: made.append(size) or real(found, size))
    assert music.cover_scaled(other, 200) == first and made == []  # the album's picture was not decoded again
    assert len(list((tmp_path / "libraries" / "MusicCache").rglob("*.jpg"))) == 1


def test_every_albums_cover_is_made_ahead_on_a_low_priority_thread(tmp_path, monkeypatch):
    """After a scan the albums' tile covers are made in the background, so a first look reads them instead of scaling 25 at once."""
    from src import db

    song = _song(tmp_path, monkeypatch)
    with db.connect(tmp_path / "curodav.sqlite") as conn:
        music.scan(conn, music.folder(), lambda path: {"title": "One", "artist": "Band", "album": "Record"})
        conn.execute("UPDATE music_tracks SET has_cover = 1")
        conn.commit()
        warm = music.warm_covers(conn)
        assert warm is not None
        warm.join(10)
    monkeypatch.setattr(music, "cover", lambda path: (_ for _ in ()).throw(AssertionError("made again")))
    with Image.open(io.BytesIO(music.cover_scaled(song, music.WARM_SIZE))) as img:
        assert img.size == (300, 300)


def test_a_cover_the_browser_has_is_answered_304_without_reading_it(tmp_path, monkeypatch):
    song = _song(tmp_path, monkeypatch)
    tag = music.cover_etag(song, 300)
    assert tag and tag != music.cover_etag(song, 600) and tag == music.cover_etag(song, 300)
    (song.parent / "cover.jpg").write_bytes(b"\xff\xd8new")  # a new cover in the folder changes the folder's time
    import os
    os.utime(song.parent, ns=(1, 1))
    assert music.cover_etag(song, 300) != tag
