"""Sound's Library care on real (silent, generated) files: every change is in the file, listed and undone."""

import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from src import main, music_care

ORIGIN = {"Origin": "http://testserver"}
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg makes the test files")


def _song(path, **tags):
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [x for k, v in tags.items() for x in ("-metadata", f"{k}={v}")]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", *args, str(path)], check=True)


@pytest.fixture
def client(monkeypatch, tmp_path):
    root = tmp_path / "music"
    _song(root / "in" / "a.mp3", title="Aria", artist="Mira", album="Trains", genre="Synth Pop", track="1")
    _song(root / "in" / "a copy.flac", title="Aria", artist="Mira", album="Trains", genre="synth-pop", track="1")
    _song(root / "in" / "b.mp3", title="Bay", artist="Mira feat. Lou", album_artist="Mira", album="Trains", genre="Pop", track="2")
    (root / "in" / "b.lrc").write_text("[00:00.00] words")
    for name, value in {"CC_DB_PATH": str(tmp_path / "c.sqlite"), "CC_BACKUP_DIR": str(tmp_path / "bk"), "CC_SKIP_AUTH": "1",
                        "CC_MODULES": "library", "CC_MUSIC_DIR": str(root)}.items():
        monkeypatch.setenv(name, value)
    with TestClient(main.create_app()) as c:
        c.get("/sound/data/library")
        c.root = root
        yield c


def _tracks(client):
    return {t["path"]: t for t in client.get("/sound/data/library").json()["tracks"]}


def _post(client, url, **body):
    got = client.post("/sound/care" + url, json=body, headers=ORIGIN)
    assert got.status_code == 200, got.text
    return got.json()


def _undo_last(client):
    batch = client.get("/sound/care/changes").json()["changes"][0]["batch"]
    return _post(client, f"/changes/{batch}/undo")


def test_a_duplicate_goes_to_the_bin_with_its_playlists_moved_and_comes_back(client):
    group = client.get("/sound/care/duplicates").json()["groups"][0]
    assert [g["format"] for g in group] == ["FLAC", "MP3"]  # the lossless one is offered to keep
    keep, gone = group
    client.post("/sound/data/favourite", json={"path": gone["path"], "on": True}, headers=ORIGIN)
    assert _post(client, "/trash", ids=[gone["id"]], keep=keep["id"]) == {"removed": 1}
    assert not (client.root / gone["path"]).exists() and _tracks(client)[keep["path"]]["favourite"]
    assert _undo_last(client) == {"undone": 1, "failed": 0}
    assert (client.root / gone["path"]).is_file() and _tracks(client)[gone["path"]]["favourite"]


def test_genres_are_proposed_merged_in_the_files_and_undone(client):
    suggestion = client.get("/sound/care/genres").json()["suggestions"][0]
    assert (suggestion["to"], suggestion["songs"]) == ("Synth-Pop", 2)
    assert _post(client, "/genres", **{"from": ["Synth Pop", "synth-pop"], "to": "Synth-Pop"}) == {"changed": 2}
    assert sorted(t["genre"] for t in _tracks(client).values()) == ["Pop", "Synth-Pop", "Synth-Pop"]
    _undo_last(client)
    assert sorted(t["genre"] for t in _tracks(client).values()) == ["Pop", "Synth Pop", "synth-pop"]


def test_a_guest_is_moved_out_of_the_artist(client):
    suggestion = [s for s in client.get("/sound/care/artists").json()["suggestions"] if s["kind"] == "guests"][0]
    _post(client, "/artists", kind="guests", to=suggestion["to"], **{"from": suggestion["from"]})
    assert _tracks(client)["in/b.mp3"]["artist"] == "Mira"
    _undo_last(client)
    assert _tracks(client)["in/b.mp3"]["artist"] == "Mira feat. Lou"


def test_lyrics_are_counted_written_into_the_file_and_undone(client):
    seen = client.get("/sound/care/lyrics").json()
    assert seen["counts"] == {"synced": 1, "plain": 0, "none": 2}
    song = _tracks(client)["in/b.mp3"]["id"]
    _post(client, f"/lyrics/{song}", text="plain words")
    assert not (client.root / "in" / "b.lrc").exists()
    assert client.get(f"/sound/care/lyrics/{song}").json() == {"synced": "", "plain": "plain words"}
    assert _undo_last(client)["failed"] == 0
    assert (client.root / "in" / "b.lrc").is_file()
    assert "words" in client.get(f"/sound/care/lyrics/{song}").json()["synced"]


def test_files_are_renamed_with_their_lyrics_and_playlists_and_put_back(client):
    uid = client.post("/sound/data/playlists", json={"name": "Mine"}, headers=ORIGIN).json()["uid"]
    client.post(f"/sound/data/playlists/{uid}", json={"tracks": ["in/b.mp3"]}, headers=ORIGIN)
    plan = client.get("/sound/care/names").json()
    moves = {m["from"]: m for m in plan["moves"]}
    assert moves["in/b.mp3"]["to"] == "Mira/Trains/02 - Bay.mp3"
    before = _tracks(client)["in/b.mp3"]["id"]
    assert _post(client, "/names", folder=plan["folder"], file=plan["file"], ids=[before]) == {"moved": 1}
    assert (client.root / "Mira" / "Trains" / "02 - Bay.lrc").is_file()
    assert _tracks(client)["Mira/Trains/02 - Bay.mp3"]["id"] == before
    assert client.get("/sound/data/library").json()["playlists"][0]["tracks"] == ["Mira/Trains/02 - Bay.mp3"]
    _undo_last(client)
    assert (client.root / "in" / "b.lrc").is_file() and not (client.root / "Mira").exists()


def test_a_pattern_cannot_leave_the_music_folder(client):
    got = client.get("/sound/care/names", params={"folder": "../..", "file": "{title}"}).json()
    assert all(not m["to"].startswith("..") and "/../" not in m["to"] for m in got["moves"])
    assert client.get("/sound/care/names", params={"folder": "x", "file": "{nope}"}).status_code == 422
    assert client.get("/sound/care/names", params={"folder": "x", "file": "{title.__class__}"}).status_code == 422


def test_finding_lyrics_writes_what_the_service_has(client, monkeypatch):
    monkeypatch.setattr(music_care.music_lyrics, "_ask", lambda track: ("[00:01.00] found", ""))
    assert client.post("/sound/care/fetch-lyrics", json={"ids": [1]}, headers=ORIGIN).status_code == 422  # the switch is off
    client.post("/sound/data/lyrics-online", json={"on": True}, headers=ORIGIN)
    ids = [t["id"] for t in _tracks(client).values()]
    _post(client, "/fetch-lyrics", ids=ids)
    for _ in range(200):
        state = client.get("/sound/care/job").json()
        if not state["running"]:
            break
        __import__("time").sleep(0.05)
    assert state["message"] == "2 written, 0 not found"
    assert client.get("/sound/care/lyrics").json()["counts"]["synced"] == 3


def test_a_musicbrainz_release_is_written_with_its_cover_and_undone(client, monkeypatch):
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, "JPEG")
    release = {"id": "r1", "title": "Night Trains (Deluxe)", "artist": "Mira Vale", "artist_id": "a1", "date": "2021-03-01", "group": "g1", "discs": 1,
               "tracks": [{"disc": 1, "number": n, "title": f"New {n}", "artist": "", "recording": f"rec{n}", "id": f"t{n}"} for n in (1, 2, 3)]}
    monkeypatch.setattr(music_care.music_brainz, "release", lambda uid: release)
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: out.getvalue())
    album = client.get("/sound/care/albums").json()["albums"][0]
    before = _tracks(client)
    assert _post(client, "/match", ids=album["ids"], release="r1") == {"changed": 3}
    after = _tracks(client)
    assert sorted(t["title"] for t in after.values()) == ["New 1", "New 2", "New 3"] and all(t["has_cover"] for t in after.values())
    assert client.get("/sound/care/albums").json()["albums"][0]["matched"]
    assert _undo_last(client) == {"undone": 3, "failed": 0}
    undone = _tracks(client)
    assert {p: (t["title"], t["album"], bool(t["has_cover"])) for p, t in undone.items()} == {p: (t["title"], t["album"], bool(t["has_cover"])) for p, t in before.items()}


def test_a_songs_details_are_edited_in_the_file_with_a_listed_genre_only(client):
    song = _tracks(client)["in/b.mp3"]
    have = client.get(f"/sound/care/songs/{song['id']}").json()
    assert have["tags"]["title"] == "Bay" and "Synth-Pop" in have["genres"]
    refused = client.post(f"/sound/care/songs/{song['id']}", json={"genre": "Vaporwave"}, headers=ORIGIN)
    assert refused.status_code == 422 and _tracks(client)["in/b.mp3"]["genre"] == "Pop"
    assert _post(client, f"/songs/{song['id']}", title="Cove", genre="Jazz") == {"changed": 1}
    assert (_tracks(client)["in/b.mp3"]["title"], _tracks(client)["in/b.mp3"]["genre"]) == ("Cove", "Jazz")
    _undo_last(client)
    assert (_tracks(client)["in/b.mp3"]["title"], _tracks(client)["in/b.mp3"]["genre"]) == ("Bay", "Pop")


def test_a_genre_off_the_list_is_kept_until_changed_and_cannot_be_merged_into(client):
    song = _tracks(client)["in/a.mp3"]  # "Synth Pop" is not how the list spells it
    assert _post(client, f"/songs/{song['id']}", genre="Synth Pop", title="Aria two") == {"changed": 1}
    refused = client.post("/sound/care/genres", json={"from": ["Pop"], "to": "Vaporwave"}, headers=ORIGIN)
    assert refused.status_code == 422
