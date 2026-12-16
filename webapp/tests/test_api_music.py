"""The phone's music API: scopes, streaming, plays that count once, playlists by hand and by rules, collections, lyrics."""

from __future__ import annotations

from datetime import date

import pytest

from src import db, music, music_listening, music_lyrics
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


@pytest.fixture
def library(app_client, tmp_path, monkeypatch):
    root = tmp_path / "Music"
    (root / "A").mkdir(parents=True)
    for name in ("one", "two"):
        (root / "A" / f"{name}.flac").write_bytes(b"fLaC" + name.encode() * 10)
    (root / "A" / "one.lrc").write_text("[00:01.00]first line\n[00:02.50]second line", encoding="utf-8")
    monkeypatch.setattr(music, "folder", lambda: root)

    def read(path):
        return {"title": path.stem.title(), "artist": "Band", "albumartist": "Band", "album": "Record", "tracknumber": "1" if path.stem == "one" else "2",
                "date": "1999" if path.stem == "one" else "2005", "genre": "Folk", "duration": 200}

    with db.connect(app_client.app.state.settings.db_path, reuse_schema=True) as conn:
        music.scan(conn, root, read)
    return app_client


def _h(client, scopes="write:media"):
    return _bearer(_personal_token(client, scopes)[1])


def _url(tail):
    return "/api/v1/media/music/" + tail


def test_tracks_stream_with_seeking_and_scopes_hold(library):
    assert library.get(_url("tracks"), headers=_h(library, "read:notes")).status_code == 403
    h = _h(library, "read:media")
    items = library.get(_url("tracks"), headers=h).json()["items"]
    assert [(t["path"], t["title"], t["plays"]) for t in items] == [("A/one.flac", "One", 0), ("A/two.flac", "Two", 0)]
    got = library.get(_url(f"tracks/{items[0]['id']}/stream"), headers={**h, "Range": "bytes=0-3"})
    assert got.status_code == 206 and got.content == b"fLaC" and got.headers["content-type"] == "audio/flac"
    assert library.get(_url("tracks/999/stream"), headers=h).status_code == 404
    assert library.post(_url("plays"), json={"plays": []}, headers=h).status_code == 403


def test_a_play_sent_twice_counts_once_and_makes_collections_and_figures(library):
    h = _h(library)
    year = date.today().year
    plays = [{"uid": f"p{i}", "path": "A/two.flac", "seconds": 150} for i in range(3)] + [{"uid": "q", "path": "A/one.flac", "seconds": 100}]
    assert library.post(_url("plays"), json={"plays": plays}, headers=h).json() == {"added": 4}
    assert library.post(_url("plays"), json={"plays": plays}, headers=h).json() == {"added": 0}
    found = {c["key"]: c for c in library.get(_url("playlists"), headers=h).json()["collections"]}
    assert found[f"top-{year}"]["tracks"] == ["A/two.flac", "A/one.flac"] and found["on-repeat"]["tracks"] == ["A/two.flac"]
    stats = library.get(_url("stats"), params={"range": "all"}, headers=h).json()
    assert stats["plays"] == 4 and stats["seconds"] == 550 and stats["songs"][0]["title"] == "Two" and stats["artists"][0]["artist"] == "Band"
    assert library.post(_url("plays"), json={"plays": [{"uid": "z"}]}, headers=h).status_code == 422


def test_playlists_by_hand_and_by_rules_with_picture_and_undo(library):
    h = _h(library)
    assert library.post(_url("playlists"), json={"uid": "mine", "name": " "}, headers=h).status_code == 422
    for _ in range(2):
        assert library.post(_url("playlists"), json={"uid": "mine", "name": "Mine"}, headers=h).status_code == 201
    library.patch(_url("playlists/mine"), json={"description": "Evenings", "tracks": ["A/two.flac", "gone.flac", "A/one.flac"]}, headers=h)
    library.post(_url("playlists"), json={"uid": "old", "name": "Old", "rules": {"year_to": 2000, "genre": "folk", "order": "title"}}, headers=h)
    got = {p["uid"]: p for p in library.get(_url("playlists"), headers=h).json()["items"]}
    assert got["mine"]["tracks"] == ["A/two.flac", "gone.flac", "A/one.flac"] and got["mine"]["description"] == "Evenings"
    assert got["old"]["tracks"] == ["A/one.flac"] and got["old"]["rules"]["year_to"] == 2000
    assert library.patch(_url("playlists/old"), json={"rules": {"nope": 1}}, headers=h).status_code == 422
    import io

    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (1200, 900), "red").save(png, format="PNG")
    assert library.put(_url("playlists/mine/picture"), files={"file": ("a.png", png.getvalue(), "image/png")}, headers=h).status_code == 200
    assert library.get(_url("playlists/mine/picture"), headers=h).content[:2] == b"\xff\xd8"
    assert library.put(_url("playlists/mine/picture"), files={"file": ("a.png", b"no", "image/png")}, headers=h).status_code == 422
    assert library.delete(_url("playlists/mine"), headers=h).status_code == 204
    assert [p["uid"] for p in library.get(_url("playlists"), headers=h).json()["items"]] == ["old"]
    library.post(_url("playlists/mine/restore"), headers=h)
    assert len(library.get(_url("playlists"), headers=h).json()["items"]) == 2
    library.put(_url("favourites"), json={"path": "A/one.flac"}, headers=h)
    assert library.get(_url("tracks"), headers=h).json()["items"][0]["favourite"]


def test_lyrics_come_from_the_file_and_the_online_source_only_when_allowed(library, monkeypatch):
    h = _h(library)
    one, two = (t["id"] for t in library.get(_url("tracks"), headers=h).json()["items"])
    assert library.get(_url(f"tracks/{one}/lyrics"), headers=h).json()["source"] == "file"
    asked = []
    monkeypatch.setattr(music_lyrics, "_ask", lambda t: asked.append(t["title"]) or ("[00:01.00]found", ""))
    assert library.get(_url(f"tracks/{two}/lyrics"), headers=h).json()["synced"] == "" and asked == []
    assert library.get(_url("lyrics-online"), headers=h).json() == {"online": False}
    assert library.put(_url("lyrics-online"), json={"on": True}, headers=h).json() == {"online": True}
    assert library.get(_url("lyrics-online"), headers=h).json() == {"online": True}
    for _ in range(2):
        assert library.get(_url(f"tracks/{two}/lyrics"), headers=h).json()["source"] == "LRCLIB"
    assert asked == ["Two"]


def test_rules_pick_recent_and_favourite_tracks():
    base = {"artist": "A", "albumartist": "", "genre": "", "date": "", "favourite": False, "plays": 0, "added_at": "2026-01-01", "title": "x"}
    tracks = [{**base, "path": "old"}, {**base, "path": "new", "added_at": "2026-10-01", "favourite": True}]
    assert music_listening.matching(tracks, {"added_days": 30}, date(2026, 10, 10)) == ["new"]
    assert music_listening.matching(tracks, {"favourite": True}) == ["new"]


def test_a_folder_never_scanned_is_read_on_the_first_ask(app_client, tmp_path, monkeypatch):
    root = tmp_path / "Music"
    root.mkdir()
    (root / "one.flac").write_bytes(b"fLaC" * 4)
    monkeypatch.setattr(music, "folder", lambda: root)
    monkeypatch.setattr(music, "reader", lambda: lambda path: {"title": "One"})
    items = app_client.get(_url("tracks"), headers=_h(app_client, "read:media")).json()["items"]
    assert [t["title"] for t in items] == ["One"]


def test_online_lyrics_fall_back_to_a_search_by_artist_and_title(monkeypatch):
    track = {"artist": "Band", "title": "Song (Remastered 2011)", "album": "Best of", "duration": 200.0}
    asked = []
    results = [{"duration": 260, "syncedLyrics": "[00:01.00] long cut"}, {"duration": 203, "syncedLyrics": "[00:02.00] close cut", "plainLyrics": "close cut"}]

    def answer(path, query):
        asked.append((path, query["track_name"]))
        return [] if path == "get" else results

    monkeypatch.setattr(music_lyrics, "_call", answer)
    assert music_lyrics._ask(track) == ("[00:02.00] close cut", "close cut")
    assert asked == [("get", "Song (Remastered 2011)"), ("search", "Song")]
    # Another length: only the words are taken.
    results[:] = results[:1]
    assert music_lyrics._ask(track) == ("", "long cut")
    results[:] = []
    assert music_lyrics._ask(track) == ("", "")
    monkeypatch.setattr(music_lyrics, "_call", lambda path, query: None)
    assert music_lyrics._ask(track) is None


def test_a_phone_that_kept_an_old_path_reaches_the_renamed_song(library, tmp_path):
    root = tmp_path / "Music"
    (root / "A" / "one.flac").rename(root / "A" / "first.flac")
    with db.connect(library.app.state.settings.db_path, reuse_schema=True) as conn:
        found = music.scan(conn, root, lambda p: {"title": "One", "artist": "Band", "duration": 200})
    assert (found["moved"], found["added"]) == (1, 0)
    h = _h(library)
    assert library.put(_url("favourites"), headers=h, json={"path": "A/one.flac", "on": True}).json() == {"path": "A/first.flac"}
    library.post(_url("plays"), headers=h, json={"plays": [{"uid": "old-1", "path": "A/one.flac", "at": "2026-12-01T10:00:00+00:00", "seconds": 30}]})
    listing = library.get(_url("tracks"), headers=h).json()
    first = next(t for t in listing["items"] if t["path"] == "A/first.flac")
    assert (first["favourite"], first["plays"], listing["moved"]) == (True, 1, {"A/one.flac": "A/first.flac"})


def test_an_artist_s_own_picture_reaches_the_phone(library, tmp_path):
    h = _h(library, "read:media")
    assert library.get(_url("tracks"), headers=h).json()["artist_pictures"] == {}
    assert library.get(_url("artists/picture"), params={"name": "Band"}, headers=h).status_code == 404
    (tmp_path / "Music" / "Band").mkdir()
    (tmp_path / "Music" / "Band" / "artist.jpg").write_bytes(b"\xff\xd8picture")
    assert set(library.get(_url("tracks"), headers=h).json()["artist_pictures"]) == {"Band"}
    got = library.get(_url("artists/picture"), params={"name": "Band"}, headers=h)
    assert got.status_code == 200 and got.content == b"\xff\xd8picture"
    assert library.get(_url("artists/picture"), params={"name": "../Band"}, headers=h).status_code in (404, 422)
    assert library.get(_url("artists/picture"), params={"name": "Band"}, headers=_h(library, "read:notes")).status_code == 403
