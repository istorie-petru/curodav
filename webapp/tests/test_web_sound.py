"""Curodav Sound in the browser: the page, its data and the sound.<domain> root."""

from tests.test_music import client  # noqa: F401


ORIGIN = {"Origin": "http://testserver"}


def test_the_page_and_its_library_load_and_scan_by_themselves(client):
    assert "data-search" in client.get("/sound").text
    found = client.get("/sound/data/library").json()
    assert sorted(t["title"] for t in found["tracks"]) == ["One", "Two"] and found["playlists"] == []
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
