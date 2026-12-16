"""Curodav Sound in the browser: the page, its data and the sound.<domain> root."""

from tests.test_music import client  # noqa: F401


ORIGIN = {"Origin": "http://testserver"}


def test_the_page_and_its_library_load_and_scan_by_themselves(client):
    assert "data-search" in client.get("/sound").text
    found = client.get("/sound/data/library").json()
    assert sorted(t["title"] for t in found["tracks"]) == ["One", "Two"] and found["playlists"] == []
    # Guess the song leaves out albums MusicBrainz did not match, so every song says whether its album is.
    assert all(t["matched"] is False for t in found["tracks"])
    assert client.get(f"/music/track/{found['tracks'][0]['id']}/stream", headers={"Range": "bytes=0-1"}).status_code == 206


def test_plays_favourites_and_playlists_are_kept(client):
    path = client.get("/sound/data/library").json()["tracks"][0]["path"]
    play = {"uid": "p1", "path": path, "seconds": 40}
    assert client.post("/sound/data/plays", json={"plays": [play]}, headers=ORIGIN).json() == {"added": 1}
    assert client.post("/sound/data/favourite", json={"path": path, "on": True}, headers=ORIGIN).status_code == 200
    uid = client.post("/sound/data/playlists", json={"name": "Mine"}, headers=ORIGIN).json()["uid"]
    assert client.post(f"/sound/data/playlists/{uid}", json={"tracks": [path]}, headers=ORIGIN).status_code == 200
    found = client.get("/sound/data/library").json()
    assert found["playlists"][0]["tracks"] == [path]
    assert any(t["favourite"] and t["plays"] == 1 for t in found["tracks"])
    assert client.post(f"/sound/data/playlists/{uid}/delete", headers=ORIGIN).status_code == 204
    assert client.get("/sound/data/library").json()["playlists"] == []
    assert client.post(f"/sound/data/playlists/{uid}/restore", headers=ORIGIN).status_code == 200
    assert client.post("/sound/data/playlists/nope", json={"name": "x"}, headers=ORIGIN).status_code == 404


def test_a_sound_host_opens_sound_at_its_root(client):
    got = client.get("/", headers={"Host": "sound.example.test"}, follow_redirects=False)
    assert got.status_code == 303 and got.headers["location"] == "/sound"
    assert client.get("/", headers={"Host": "example.test"}, follow_redirects=False).status_code != 303


def test_sound_is_gone_with_the_library_off(client, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "notebook")
    assert client.get("/sound").status_code == 404


def test_a_cover_can_be_asked_smaller(tmp_path):
    from PIL import Image
    import io

    from src import music

    out = io.BytesIO()
    Image.new("RGB", (900, 900), "red").save(out, "PNG")
    small = music.cover_jpeg((out.getvalue(), "image/png"), 100)
    assert Image.open(io.BytesIO(small)).size == (100, 100)
    assert music.cover_jpeg((b"not a picture", "image/png"), 100) is None


def test_settings_lists_the_web_apps_while_the_library_is_on(client, monkeypatch):
    page = client.get("/settings/modules").text
    assert 'href="/sound"' in page and 'href="/pineart"' in page
    monkeypatch.setenv("CC_MODULES", "notebook")
    assert 'href="/sound"' not in client.get("/settings/modules").text


def test_statistics_loudness_rules_and_the_lyrics_switch(client):
    path = client.get("/sound/data/library").json()["tracks"][0]["path"]
    client.post("/sound/data/plays", json={"plays": [{"uid": "p2", "path": path, "seconds": 40}]}, headers=ORIGIN)
    assert client.get("/sound/data/stats?range=all").json()["plays"] == 1
    track = client.get("/sound/data/library").json()["tracks"][0]["id"]
    assert client.get(f"/sound/data/gain/{track}").json() == {"gain": None}
    assert client.get("/sound/data/gain/999999").status_code == 404
    uid = client.post("/sound/data/playlists", json={"name": "Heard"}, headers=ORIGIN).json()["uid"]
    client.post(f"/sound/data/playlists/{uid}", json={"rules": {"min_plays": 1}}, headers=ORIGIN)
    assert client.get("/sound/data/library").json()["playlists"][0]["tracks"] == [path]
    assert client.post("/sound/data/lyrics-online", json={"on": True}, headers=ORIGIN).json() == {"online": True}


def test_a_playlist_takes_a_picture_and_gives_it_up(client):
    import io

    from PIL import Image

    uid = client.post("/sound/data/playlists", json={"name": "Pictured"}, headers=ORIGIN).json()["uid"]
    out = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(out, "PNG")
    files = {"file": ("a.png", out.getvalue(), "image/png")}
    assert client.post(f"/sound/data/playlists/{uid}/picture", files=files, headers=ORIGIN).status_code == 200
    assert client.get(f"/music/playlist/{uid}/picture").headers["content-type"] == "image/jpeg"
    assert client.post(f"/sound/data/playlists/{uid}/picture", headers=ORIGIN).status_code == 200
    assert client.get(f"/music/playlist/{uid}/picture").status_code == 404


def test_every_web_app_page_carries_the_accounts_theme_and_mode_for_the_one_loader(client):
    for path in ("/sound", "/pineart", "/"):
        page = client.get(path).text
        assert 'data-palette="fidelity"' in page and 'data-mode="system"' in page, path
        assert "ui/theme.js" in page, path
    assert "sound/favicon.svg" in client.get("/sound").text


def test_the_mode_is_kept_on_the_account_and_shows_on_every_page(client):
    assert client.post("/settings/appearance/mode", data={"mode": "dark"}).status_code == 204
    assert 'data-mode="dark"' in client.get("/pineart").text
    assert client.post("/settings/appearance/mode", data={"mode": "blue"}).status_code == 422
    client.post("/settings/appearance/mode", data={"mode": "system"})


def test_a_genre_rule_from_the_list_means_that_genre_alone():
    from src import music_listening

    songs = [{"path": g, "genre": g, "date": "2020", "added_at": "2026-01-01", "title": g, "plays": 0} for g in ("Pop", "Synth-Pop", "Indie Pop")]
    assert music_listening.matching(songs, {"genre": "Pop", "order": "title"}) == ["Pop"]
    assert music_listening.matching(songs, {"genre": "pop", "order": "title"}) == ["Indie Pop", "Pop", "Synth-Pop"]


def test_sound_and_the_main_music_bar_load_the_one_shared_player_first(client):
    sound = client.get("/sound").text
    assert sound.index("ui/slider.js") < sound.index("ui/player.js") < sound.index("sound/sound.js")
    assert "video.js" not in sound  # films and series are not in Sound on the web (István, 2026-12-12)
    page = client.get("/tasks").text
    assert page.index("ui/slider.js") < page.index("ui/player.js") < page.index("music_player.js")


def test_an_unchanged_library_answers_304_to_its_etag(client):
    first = client.get("/sound/data/library")
    tag = first.headers["etag"]
    assert first.headers["cache-control"] == "private, no-cache" and first.json()["reading"] is False
    assert client.get("/sound/data/library", headers={"If-None-Match": tag}).status_code == 304
    path = first.json()["tracks"][0]["path"]
    client.post("/sound/data/favourite", json={"path": path, "on": True}, headers=ORIGIN)
    assert client.get("/sound/data/library", headers={"If-None-Match": tag}).status_code == 200


def test_songs_waiting_to_be_read_again_do_not_hold_the_page(client, tmp_path):
    import time
    import sqlite3

    assert len(client.get("/sound/data/library").json()["tracks"]) == 2
    with sqlite3.connect(tmp_path / "c.sqlite") as conn:
        conn.execute("UPDATE music_tracks SET mtime = -1, title = 'Old'")
    found = client.get("/sound/data/library").json()
    assert len(found["tracks"]) == 2  # answered from the index as it is; the reading runs in the background
    for _ in range(50):
        if sorted(t["title"] for t in client.get("/sound/data/library").json()["tracks"]) == ["One", "Two"]:
            break
        time.sleep(0.1)
    assert sorted(t["title"] for t in client.get("/sound/data/library").json()["tracks"]) == ["One", "Two"]
