"""What came from Forgesmith into Sound: playlists in and out as M3U, songs recognised by their sound (AcoustID), and the
search language (sound/query.js, run with node)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src import db, media_metadata, music_acoustid, music_m3u
from tests.test_music import client  # noqa: F401
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}
STATIC = Path(__file__).resolve().parents[1] / "src" / "static"
TRACKS = [{"path": "Band/Record/one.flac", "title": "One", "artist": "Band"}, {"path": "Band/Record/two.mp3", "title": "Two", "artist": "Band"},
          {"path": "Other/Live/two.mp3", "title": "Two", "artist": "Other"}]


@pytest.fixture(autouse=True)
def _token(request):
    if "client" in request.fixturenames:
        as_web_app(request.getfixturevalue("client"), "sound")


def test_any_players_paths_find_their_songs():
    name, entries = music_m3u.parse("\ufeff#EXTM3U\n#PLAYLIST:Road\n#EXTINF:61,Band - One\nC:\\Users\\me\\Music\\Band\\Record\\one.flac\n"
                                    "file:///home/me/Music/Band/Record/two%20.mp3\n#EXTINF:3,Other - Two\n/gone/two.mp3\n./Other/Live/two.mp3\nnowhere.ogg\n")
    assert name == "Road" and entries[0] == ("C:/Users/me/Music/Band/Record/one.flac", "Band - One")
    found = music_m3u.match(entries, TRACKS)
    # a whole path's end, the artist and title when the path says nothing, a relative path; a name two songs share is not guessed
    assert found == ["Band/Record/one.flac", None, "Other/Live/two.mp3", "Other/Live/two.mp3", None]


def test_a_playlist_goes_out_and_comes_back_as_m3u(client):
    paths = [t["path"] for t in client.get("/api/v1/media/music/library").json()["tracks"]]
    uid = client.post("/api/v1/media/music/playlists", json={"name": "Road: trip", "tracks": paths[::-1]}, headers=ORIGIN).json()["uid"]
    got = client.get(f"/api/v1/media/music/playlists/{uid}/m3u")
    assert got.status_code == 200 and "Road%20%20trip.m3u" in got.headers["content-disposition"]
    assert got.text.splitlines() == ["#EXTM3U", "#PLAYLIST:Road: trip", "#EXTINF:61,Band - Two", paths[1], "#EXTINF:61,Band - One", paths[0]]
    text = got.text.replace(paths[0], "/somewhere/else/" + paths[0]) + "#EXTINF:1,Nobody - Nothing\nmissing.mp3\n"
    back = client.post("/api/v1/media/music/playlists/import", files={"file": ("road.m3u", text.encode())}, headers=ORIGIN)
    assert back.status_code == 201
    body = back.json()
    assert (body["name"], body["found"], body["missing_count"], body["missing"]) == ("Road: trip", 2, 1, ["Nobody - Nothing"])
    kept = next(p for p in client.get("/api/v1/media/music/library").json()["playlists"] if p["uid"] == body["uid"])
    assert kept["tracks"] == paths[::-1]
    nothing = client.post("/api/v1/media/music/playlists/import", files={"file": ("x.m3u", b"#EXTM3U\nnone.mp3\n")}, headers=ORIGIN)
    assert nothing.status_code == 422 and "None of" in nothing.json()["detail"]["message"]
    assert client.get("/api/v1/media/music/playlists/nope/m3u").status_code == 404


def test_a_song_is_recognised_by_its_sound(client, tmp_path, monkeypatch):
    track = client.get("/api/v1/media/music/library").json()["tracks"][0]
    need = client.get(f"/api/v1/media/music/care/identify/{track['id']}")
    assert need.status_code == 422 and "AcoustID key" in need.json()["detail"]["message"]
    with db.connect(tmp_path / "c.sqlite") as conn:
        db.set_acoustid_key(conn, "k3y")
    monkeypatch.setattr(music_acoustid.shutil, "which", lambda name: "/usr/bin/fpcalc")
    monkeypatch.setattr(music_acoustid.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps({"duration": 61.4, "fingerprint": "AQAA"}).encode()))
    sent = {}

    def answer(url, data=None, headers=None, timeout=None):
        sent["body"] = data.decode()
        return {"status": "ok", "results": [{"score": 0.93, "recordings": [{"id": "rec-1"}]}, {"score": 0.2, "recordings": [{"id": "rec-2"}]}]}

    monkeypatch.setattr(media_metadata, "_json", answer)
    asked = []
    found = dict.fromkeys(("artist", "albumartist", "tracknumber", "discnumber", "date", "country", "release", "recording", "group", "albumartist_id"), "") | {
        "title": "One", "album": "Record", "artists": []}
    monkeypatch.setattr(music_acoustid.music_brainz, "recordings", lambda ids, album="": asked.append((ids, album)) or [found])
    got = client.get(f"/api/v1/media/music/care/identify/{track['id']}").json()
    assert got["songs"] == [found] and asked == [(["rec-1"], "Record")]
    assert "client=k3y" in sent["body"] and "duration=61" in sent["body"]


def test_a_wrong_key_and_a_missing_fpcalc_are_said_plainly(monkeypatch, tmp_path):
    monkeypatch.setattr(music_acoustid.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="fpcalc"):
        music_acoustid.fingerprint(tmp_path / "x.flac")

    def refuse(*a, **k):
        raise media_metadata.LookupError_("bad", status=400)

    monkeypatch.setattr(media_metadata, "_json", refuse)
    with pytest.raises(ValueError, match="refused the key"):
        music_acoustid.lookup("bad", 10, "AQAA")


def test_the_acoustid_key_is_set_where_the_other_sources_are(client, tmp_path):
    page = client.get("/settings/library?view=find").text
    assert "AcoustID" in page and "acoustid.org" in page
    assert client.post("/settings/library/sources/acoustid", data={"on": "1", "api_key": " abc "}, headers=ORIGIN, follow_redirects=False).status_code in (200, 303)
    with db.connect(tmp_path / "c.sqlite") as conn:
        assert db.acoustid_key(conn) == "abc"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_search_language():
    script = """
global.window = {}; require(process.argv[1]); const q = window.ccSoundQuery.compile;
const T = [{title:"Bohemian Rhapsody",artist:"Queen",album:"Opera",genre:"Rock",date:"1975",plays:3,duration:355,favourite:true,path:"Queen/x.flac"},
 {title:"Take On Me",artist:"a-ha",album:"Hunting",genre:"Synth Pop",date:"1985-06",plays:0,duration:225,path:"a-ha/y.mp3"},
 {title:"Bohemian Like You (Live)",artist:"The Dandy Warhols",album:"Live",genre:"Rock",date:"2000",plays:12,duration:211,path:"d/z.mp3"}];
const out = {};
for (const s of JSON.parse(process.argv[2])) out[s] = T.filter(q(s).test).map((t) => t.title[0]).join("");
console.log(JSON.stringify(out));
"""
    want = {"bohemian": "BB", "bohemian -live": "B", "bohemian not live": "B", "artist:queen": "B", 'genre:"synth pop"': "T",
            "year:>1980": "TB", "year:1980-1989": "T", "plays:0": "T", "plays:>10": "B", "is:liked": "B", "length:>5": "B",
            "queen or a-ha": "BT", '"take on"': "T", "rhapsody artist:": "B", "bohémian rhapsody": "B"}
    done = subprocess.run(["node", "-e", script, str(STATIC / "sound" / "query.js"), json.dumps(list(want))], capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == want


def test_recordings_by_id_give_one_row_per_release_best_first(monkeypatch):
    from src import music_brainz

    rec = {"id": "rec-1", "title": "One", "artist-credit": [{"name": "Band", "artist": {"name": "Band"}}], "releases": [
        {"title": "Hits", "status": "Official", "date": "2001", "release-group": {"primary-type": "Album", "secondary-types": ["Compilation"]},
         "media": [{"position": 1, "track-offset": 4, "track": [{"number": "5"}]}]},
        {"title": "Record", "status": "Official", "date": "1999", "release-group": {"primary-type": "Album"},
         "media": [{"position": 1, "track-offset": 1, "track": [{"number": "2"}]}]}]}
    monkeypatch.setattr(music_brainz, "_get", lambda path, params: rec if path == "/recording/rec-1" else {})
    rows = music_brainz.recordings(["rec-1", "rec-x"])
    assert [(r["album"], r["tracknumber"], r["artist"]) for r in rows] == [("Record", "2", "Band"), ("Hits", "5", "Band")]
