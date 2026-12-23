"""The answers of /api/v1/media/music, as empty and as full as they come: the strict check (src/api_contract.py) does most of the work.
MusicBrainz and LRCLIB are stood in for at the lowest call, so the rows are built as they are for real answers."""

import shutil
import subprocess
import time
import wave

import pytest
from fastapi.testclient import TestClient

from src import db, main, media_metadata, music_acoustid, music_brainz, music_care, music_fill, music_latin, music_lyrics
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}
CARE = "care/"
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg makes the test files")

CREDIT = [{"name": "Mira", "joinphrase": " & ", "artist": {"id": "a1", "name": "Mira"}}, {"name": "Lou", "artist": {"id": "a2", "name": "Lou"}}]
FULL = {"id": "rel1", "title": "Trains", "status": "Official", "date": "2001-05-01", "country": "RO", "artist-credit": CREDIT, "track-count": 2, "score": 100,
        "release-group": {"id": "g1", "primary-type": "Album"},
        "media": [{"position": 1, "track-offset": 0, "track": [{"number": "1"}], "tracks": [
            {"id": "t1", "position": 1, "title": "Aria", "recording": {"id": "rec1", "title": "Aria"}, "artist-credit": CREDIT},
            {"id": "t2", "position": 2, "recording": {"id": "rec2", "title": "Bay"}}]}]}
BARE = {"id": "rel2"}


def _song(path, **tags):
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [x for k, v in tags.items() for x in ("-metadata", f"{k}={v}")]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", *args, str(path)], check=True)


def _start(monkeypatch, tmp_path):
    for name, value in {"CC_DB_PATH": str(tmp_path / "c.sqlite"), "CC_BACKUP_DIR": str(tmp_path / "bk"), "CC_SKIP_AUTH": "1",
                        "CC_MODULES": "library", "CC_MUSIC_DIR": str(tmp_path / "music")}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(media_metadata, "_json", lambda *a, **k: pytest.fail("a test asked the network"))
    monkeypatch.setattr(media_metadata, "_fetch", lambda *a, **k: pytest.fail("a test asked the network"))
    return TestClient(main.create_app(), headers=ORIGIN)


@pytest.fixture
def empty(monkeypatch, tmp_path):
    (tmp_path / "music").mkdir()
    with _start(monkeypatch, tmp_path) as c:
        yield as_web_app(c, "sound")


@pytest.fixture
def client(monkeypatch, tmp_path):
    """Three songs: one with its details, one in Japanese without a genre, date or number, and a WAV, which holds none."""
    root = tmp_path / "music"
    _song(root / "in" / "a.mp3", title="Aria", artist="Mira", album="Trains", genre="Pop", track="1", date="2001")
    _song(root / "in" / "ゆめ.flac", title="ゆめのなか", artist="ゆめ", album="そら")
    with wave.open(str(root / "bare.wav"), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * 8000)
    with _start(monkeypatch, tmp_path) as c:
        _get(as_web_app(c, "sound"), "library")
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


def _get(client, tail, status=200, **params):
    got = client.get("/api/v1/media/music/" + tail, params=params)
    assert got.status_code == status, got.text
    return got.json()


def _post(client, tail, status=200, **body):
    got = client.post("/api/v1/media/music/" + tail, json=body)
    assert got.status_code == status, got.text
    return got.json()


def _ids(client):
    return {t["path"]: t["id"] for t in _get(client, "library")["tracks"]}


def _job(client):
    for _ in range(100):
        job = _get(client, CARE + "job")
        if not job["running"]:
            return job
        time.sleep(0.05)
    raise AssertionError("the job did not end")


READS = ("tracks", "library", "lyrics-online", "genres", "playlists", "stats", "stats?range=all", *(CARE + r for r in (
    "duplicates", "genres", "origins", "artists", "lyrics", "job", "albums", "loose", "wrong-matches", "names", "changes")))


@pytest.mark.parametrize("which", ["empty", "client"])
def test_every_list_answers_with_and_without_music(which, request):
    c = request.getfixturevalue(which)
    for tail in READS:
        assert isinstance(_get(c, tail), dict)
    if which == "empty":
        assert _get(c, "library")["tracks"] == [] and _get(c, "stats")["seconds"] == 0
    assert _post(c, "scan") == {"added": 0, "changed": 0, "moved": 0, "removed": 0, "unreadable": 0}
    assert _post(c, CARE + "bin/empty") == {"freed": 0}


def test_a_song_without_details_and_one_with_latin_readings(client):
    ids = _ids(client)
    with _conn(client) as conn:
        music_fill.run(conn, online=False)
    songs = {t["path"]: t for t in _get(client, "library")["tracks"]}
    assert (songs["bare.wav"]["artist"], songs["bare.wav"]["album"], songs["bare.wav"]["date"]) == ("", "", "")
    assert songs["in/ゆめ.flac"]["latin"]["artists"] and "latin" not in songs["in/a.mp3"]
    shown = {t["path"]: t for t in _get(client, "tracks")["items"]}
    assert shown["in/ゆめ.flac"]["original"]["title"] == "ゆめのなか" and shown["in/ゆめ.flac"]["title"].isascii()
    for track_id in ids.values():
        assert _get(client, f"tracks/{track_id}/gain") == {"gain": None}
        assert _get(client, f"tracks/{track_id}/lyrics")["source"] == ""
        assert _get(client, f"{CARE}lyrics/{track_id}") == {"synced": "", "plain": ""}
    assert _get(client, f"{CARE}songs/{ids['in/a.mp3']}")["tags"]["title"] == "Aria"
    assert client.put("/api/v1/media/music/letters", json={"on": False}).json() == {"on": False}
    assert not any("original" in t for t in _get(client, "tracks")["items"])


def test_lyrics_in_both_writings(client):
    song = _ids(client)["in/ゆめ.flac"]
    _post(client, f"{CARE}lyrics/{song}", text="[00:01.00]きみと あるく")
    got = _get(client, f"tracks/{song}/lyrics")
    assert got["source"] == "tags" and "きみと" in got["original"]["synced"] and got["synced"].isascii()
    beside = _get(client, f"tracks/{song}/lyrics", beside=True)
    assert "きみと" in beside["synced"] and beside["latin"]["plain"] == "" and "original" not in beside
    with _conn(client) as conn:
        music_latin.set_shown(conn, False)
    assert "original" not in _get(client, f"tracks/{song}/lyrics")


def test_the_gain_a_file_names(client):
    mutagen = pytest.importorskip("mutagen.flac")
    ids = _ids(client)
    with _conn(client) as conn:
        path = conn.execute("SELECT path FROM music_tracks WHERE id = ?", (ids["in/ゆめ.flac"],)).fetchone()[0]
    audio = mutagen.FLAC(path)
    audio["replaygain_track_gain"] = "-7 dB"
    audio.save()
    # -7 dB from ReplayGain's -18 LUFS means the song plays at -11 LUFS: Sound's -14 takes it down by 3 dB
    assert _get(client, f"tracks/{ids['in/ゆめ.flac']}/gain") == {"gain": -3.0}


def test_playlists_with_every_rule_and_collections_of_favourites_alone(client):
    rules = {"artist": "mira", "genre": "Pop", "year_from": 1990, "year_to": 2010, "favourite": True, "min_plays": 0, "added_days": 30, "order": "random", "limit": 5}
    uid = _post(client, "playlists", 201, name="Rules", rules=rules)["uid"]
    _post(client, "playlists", 201, name="Hand")
    client.put("/api/v1/media/music/favourites", json={"path": "in/a.mp3"})
    got = _get(client, "playlists")
    assert {p["uid"]: p for p in got["items"]}[uid]["rules"] == rules and {p["rules"] is None for p in got["items"]} == {True, False}
    assert [(c["key"], c["since"]) for c in got["collections"]] == [("favourites", "")]
    _post(client, "plays", plays=[{"uid": "p1", "path": "bare.wav", "seconds": 1}, {"uid": "p2", "path": "gone.mp3"}])
    assert {s["path"]: s["artist"] for s in _get(client, "stats")["songs"]} == {"bare.wav": "", "gone.mp3": ""}
    m3u = client.post("/api/v1/media/music/playlists/import", files={"file": ("x.m3u", b"in/a.mp3\nnone.mp3\n")})
    assert m3u.json()["missing"] == ["none.mp3"]
    assert client.put(f"/api/v1/media/music/playlists/{uid}/picture").json() == {"uid": uid}
    assert client.put("/api/v1/media/music/artists/picture", data={"name": "Mira"}).json() == {"kept": False}
    assert client.put("/api/v1/media/music/genres", json={"genres": None}).json()["genres"]


def test_musicbrainz_answers_full_and_bare(client, monkeypatch):
    monkeypatch.setattr(music_brainz, "_get", lambda path, params: {
        "/release": {"releases": [FULL, BARE]}, "/release/rel1": FULL, "/release/rel2": BARE,
        "/recording": {"recordings": [{"id": "rec1", "title": "Aria", "score": 100, "artist-credit": CREDIT, "releases": [FULL, BARE]},
                                      {"id": "rec3", "score": "90", "releases": [{}]}]},
        "/recording/rec1": {"id": "rec1", "title": "Aria", "releases": [BARE]}}.get(path, {}))
    monkeypatch.setattr(music_brainz, "cover", lambda release: None)
    song = _ids(client)["in/a.mp3"]
    assert [r["id"] for r in _get(client, CARE + "match", album="Trains", tracks=2)["releases"]] == ["rel1", "rel2"]
    assert len(_get(client, CARE + "match-songs", title="Aria")["songs"]) == 3
    assert _get(client, f"{CARE}loose/{song}/find", title="Aria!")["songs"][0]["artists"] == ["Mira", "Lou"]
    assert _get(client, f"{CARE}loose/{song}/find", sound=True)["asked"] == "the song's sound"
    assert [t["title"] for t in _get(client, CARE + "release/rel1")["tracks"]] == ["Aria", "Bay"]
    assert _get(client, CARE + "release/rel2")["tracks"] == []
    _get(client, CARE + "release/none", 404)
    assert _post(client, CARE + "match/pairs", ids=[song, 999], release="rel1")["kept"] >= 0
    assert _post(client, CARE + "match/pairs", ids=[song], release="rel2")["pairs"] == [{"file": "Aria", "track": ""}]

    monkeypatch.setattr(db, "acoustid_key", lambda conn: "k")
    monkeypatch.setattr(music_acoustid, "fingerprint", lambda path: (61.4, "AQAA"))
    monkeypatch.setattr(music_acoustid, "lookup", lambda key, duration, print_: [(0.95, "rec1")])
    assert _get(client, f"{CARE}identify/{song}")["songs"][0]["artist"] == ""
    monkeypatch.setattr(music_acoustid, "lookup", lambda key, duration, print_: [])
    assert _get(client, f"{CARE}identify/{song}")["songs"] == []

    assert _post(client, CARE + "match", ids=[song], release="rel1") == {"changed": 1}
    assert next(t for t in _get(client, "library")["tracks"] if t["id"] == song)["matched"]


def test_what_was_looked_up_before_shows_in_every_state(client):
    songs = {s["path"]: s["id"] for s in _get(client, CARE + "loose")["songs"]}
    assert _post(client, CARE + "loose-own", ids=[songs["bare.wav"]]) == {"changed": 1}
    with _conn(client) as conn:
        music_care._remember(conn, "Mira", "Trains", "choice")
        music_care._remember(conn, music_care.SONG, "in/a.mp3", "none")
        conn.execute("INSERT INTO music_origins (artist, state) VALUES ('mira', 'none')")
        conn.execute("UPDATE music_tracks SET filled_mtime = mtime")
        conn.commit()
    assert {s["path"]: s["state"] for s in _get(client, CARE + "loose")["songs"]} == {"bare.wav": "own", "in/a.mp3": "none", "in/ゆめ.flac": ""}
    assert {a["state"] for a in _get(client, CARE + "albums")["albums"]} == {"choice", ""}
    review = _get(client, CARE + "origins")
    assert review["artists"] == [{"name": "Mira", "songs": 1}] and ("", "", [songs["bare.wav"]]) in [(a["artist"], a["album"], a["ids"]) for a in review["albums"]]
    assert _post(client, CARE + "origins/artist", name="Mira", country="RO") == {"kept": True}


@pytest.mark.parametrize("found, count", [([], 0), ([{"plainLyrics": "la"}], 1), ([
    {"trackName": "Aria", "artistName": "Mira", "albumName": None, "duration": 61, "syncedLyrics": "[00:01.00]la", "plainLyrics": None},
    {"trackName": "Aria", "duration": 61.5, "plainLyrics": "la"}], 2)])
def test_lyrics_offered_for_a_song(client, monkeypatch, found, count):
    song = _ids(client)["in/a.mp3"]
    client.put("/api/v1/media/music/lyrics-online", json={"on": True})
    monkeypatch.setattr(music_lyrics, "_call", lambda path, query: found)
    got = _get(client, f"{CARE}lyrics/{song}/search")
    assert len(got["results"]) == count and got["asked"] == "Mira · Aria" and got["instead"] == ""


def test_a_failed_job_still_answers(client, monkeypatch):
    client.put("/api/v1/media/music/lyrics-online", json={"on": True})
    monkeypatch.setattr(music_care, "fetch_lyrics", lambda conn, ids, progress: 1 / 0)
    assert _post(client, CARE + "fetch-lyrics", ids=[1])["name"] == "Finding lyrics"
    assert _job(client)["message"].startswith("Finding lyrics failed")


def test_a_wav_and_a_song_already_there_are_received_and_added(client, tmp_path):
    def send(path):
        got = client.post("/api/v1/media/music/care/incoming", files={"file": (path.name, path.read_bytes())})
        assert got.status_code == 201, got.text
        return got.json()

    wav, again = send(tmp_path / "music" / "bare.wav"), send(tmp_path / "music" / "in" / "a.mp3")
    assert wav["tags"] == {"title": "bare"} and not wav["taggable"] and again["same"]["title"] == "Aria"
    added = _post(client, f"{CARE}incoming/{wav['token']}", tags={})
    assert isinstance(added["id"], int) and added["path"].endswith("Untitled.wav")
    assert client.post(f"/api/v1/media/music/care/incoming/{again['token']}/drop").status_code == 204


def test_every_kind_of_change_is_listed_and_the_bin_emptied(client):
    ids = _ids(client)
    song = ids["in/a.mp3"]
    assert _post(client, f"{CARE}songs/{song}", title="Aria 2") == {"changed": 1}
    _post(client, f"{CARE}lyrics/{song}", text="la")
    plan = _get(client, CARE + "names")
    assert _post(client, CARE + "names", folder=plan["folder"], file=plan["file"], ids=[song]) == {"moved": 1}
    assert _post(client, CARE + "trash", ids=[ids["bare.wav"]]) == {"removed": 1}
    listed = _get(client, CARE + "changes")
    assert [c["kind"] for c in listed["changes"]] == ["trash", "move", "lyrics", "tags"] and listed["bin"] > 0
    assert _post(client, CARE + "bin/empty") == {"freed": listed["bin"]}
    assert not _get(client, CARE + "changes")["changes"][0]["undo"]
    assert _post(client, f"{CARE}changes/{listed['changes'][1]['batch']}/undo") == {"undone": 1, "failed": 0}


def test_a_merge_with_no_file_to_write_is_undone(client):
    with _conn(client) as conn:
        music_care._keep_merge(conn, ["Myra"], "Mira", "b1")
    assert _get(client, CARE + "artists")["merges"][0]["from"] == ["Myra"]
    assert _post(client, CARE + "artists/merges/b1/undo") == {"undone": 0, "failed": 0}


def test_a_song_is_called_by_its_uid_or_its_number(client):
    song = next(t for t in _get(client, "library")["tracks"] if t["path"].endswith(".mp3"))
    assert _get(client, f"{CARE}songs/{song['uid']}") == _get(client, f"{CARE}songs/{song['id']}")
    assert _post(client, CARE + "loose-own", ids=[song["uid"]])["changed"] == 1
    wav = next(t for t in _get(client, "library")["tracks"] if t["path"].endswith(".wav"))
    assert "bare.wav" in _get(client, f"{CARE}songs/{wav['uid']}", 422)["detail"]["message"]  # a file whose details cannot be edited says so
    assert client.get(f"/api/v1/media/music/{CARE}songs/0123456789abcdef").status_code == client.get(f"/api/v1/media/music/{CARE}songs/nope").status_code == 404


def test_a_song_put_back_from_the_bin_is_itself_again(client):
    before = {t["path"]: t["uid"] for t in _get(client, "library")["tracks"]}
    path, uid = next(iter(before.items()))
    assert _post(client, CARE + "trash", ids=[uid])["removed"] == 1
    batch = _get(client, CARE + "changes")["changes"][0]["batch"]
    _post(client, f"{CARE}changes/{batch}/undo")
    assert {t["path"]: t["uid"] for t in _get(client, "library")["tracks"]}[path] == uid
