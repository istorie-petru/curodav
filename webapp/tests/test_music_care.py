"""Sound's Library care on real (silent, generated) files: every change is in the file, listed and undone."""

import shutil
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from src import api_contract, main, media_metadata, music, music_brainz, music_care
from tests.web_api import as_web_app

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
        as_web_app(c, "sound").get("/api/v1/media/music/library")
        c.root = root
        yield c


def _tracks(client):
    return {t["path"]: t for t in client.get("/api/v1/media/music/library").json()["tracks"]}


def _post(client, url, **body):
    got = client.post("/api/v1/media/music/care" + url, json=body, headers=ORIGIN)
    assert got.status_code == 200, got.text
    return got.json()


def _undo_last(client):
    batch = client.get("/api/v1/media/music/care/changes").json()["changes"][0]["batch"]
    return _post(client, f"/changes/{batch}/undo")


def test_a_duplicate_goes_to_the_bin_with_its_playlists_moved_and_comes_back(client):
    group = client.get("/api/v1/media/music/care/duplicates").json()["groups"][0]
    assert [g["format"] for g in group] == ["FLAC", "MP3"]  # the lossless one is offered to keep
    keep, gone = group
    client.put("/api/v1/media/music/favourites", json={"path": gone["path"], "on": True}, headers=ORIGIN)
    assert _post(client, "/trash", ids=[gone["id"]], keep=keep["id"]) == {"removed": 1}
    assert not (client.root / gone["path"]).exists() and _tracks(client)[keep["path"]]["favourite"]
    assert _undo_last(client) == {"undone": 1, "failed": 0}
    assert (client.root / gone["path"]).is_file() and _tracks(client)[gone["path"]]["favourite"]


def test_genres_are_proposed_merged_in_the_files_and_undone(client):
    suggestion = client.get("/api/v1/media/music/care/genres").json()["suggestions"][0]
    assert (suggestion["to"], suggestion["songs"]) == ("Synth-Pop", 2)
    assert _post(client, "/genres", **{"from": ["Synth Pop", "synth-pop"], "to": "Synth-Pop"}) == {"changed": 2}
    assert sorted(t["genre"] for t in _tracks(client).values()) == ["Pop", "Synth-Pop", "Synth-Pop"]
    _undo_last(client)
    assert sorted(t["genre"] for t in _tracks(client).values()) == ["Pop", "Synth Pop", "synth-pop"]


def test_a_guest_is_moved_out_of_the_artist(client):
    suggestion = [s for s in client.get("/api/v1/media/music/care/artists").json()["suggestions"] if s["kind"] == "guests"][0]
    _post(client, "/artists", kind="guests", to=suggestion["to"], **{"from": suggestion["from"]})
    assert _tracks(client)["in/b.mp3"]["artist"] == "Mira"
    _undo_last(client)
    assert _tracks(client)["in/b.mp3"]["artist"] == "Mira feat. Lou"


def test_lyrics_are_counted_written_into_the_file_and_undone(client):
    seen = client.get("/api/v1/media/music/care/lyrics").json()
    assert seen["counts"] == {"synced": 1, "plain": 0, "none": 2}
    song = _tracks(client)["in/b.mp3"]["id"]
    _post(client, f"/lyrics/{song}", text="plain words")
    assert not (client.root / "in" / "b.lrc").exists()
    assert client.get(f"/api/v1/media/music/care/lyrics/{song}").json() == {"synced": "", "plain": "plain words"}
    assert _undo_last(client)["failed"] == 0
    assert (client.root / "in" / "b.lrc").is_file()
    assert "words" in client.get(f"/api/v1/media/music/care/lyrics/{song}").json()["synced"]


def test_files_are_renamed_with_their_lyrics_and_playlists_and_put_back(client):
    uid = client.post("/api/v1/media/music/playlists", json={"name": "Mine"}, headers=ORIGIN).json()["uid"]
    client.patch(f"/api/v1/media/music/playlists/{uid}", json={"tracks": ["in/b.mp3"]}, headers=ORIGIN)
    plan = client.get("/api/v1/media/music/care/names").json()
    moves = {m["from"]: m for m in plan["moves"]}
    assert moves["in/b.mp3"]["to"] == "Mira/Trains/02 - Bay.mp3"
    before = _tracks(client)["in/b.mp3"]["id"]
    assert _post(client, "/names", folder=plan["folder"], file=plan["file"], ids=[before]) == {"moved": 1}
    assert (client.root / "Mira" / "Trains" / "02 - Bay.lrc").is_file()
    assert _tracks(client)["Mira/Trains/02 - Bay.mp3"]["id"] == before
    assert client.get("/api/v1/media/music/library").json()["playlists"][0]["tracks"] == ["Mira/Trains/02 - Bay.mp3"]
    _undo_last(client)
    assert (client.root / "in" / "b.lrc").is_file() and not (client.root / "Mira").exists()


def test_a_pattern_cannot_leave_the_music_folder(client):
    got = client.get("/api/v1/media/music/care/names", params={"folder": "../..", "file": "{title}"}).json()
    assert all(not m["to"].startswith("..") and "/../" not in m["to"] for m in got["moves"])
    assert client.get("/api/v1/media/music/care/names", params={"folder": "x", "file": "{nope}"}).status_code == 422
    assert client.get("/api/v1/media/music/care/names", params={"folder": "x", "file": "{title.__class__}"}).status_code == 422


def test_finding_lyrics_writes_what_the_service_has(client, monkeypatch):
    monkeypatch.setattr(music_care.music_lyrics, "_ask", lambda track: ("[00:01.00] found", ""))
    assert client.post("/api/v1/media/music/care/fetch-lyrics", json={"ids": [1]}, headers=ORIGIN).status_code == 422  # the switch is off
    client.put("/api/v1/media/music/lyrics-online", json={"on": True}, headers=ORIGIN)
    ids = [t["id"] for t in _tracks(client).values()]
    _post(client, "/fetch-lyrics", ids=ids)
    for _ in range(200):
        state = client.get("/api/v1/media/music/care/job").json()
        if not state["running"]:
            break
        __import__("time").sleep(0.05)
    assert state["message"] == "2 written, 0 not found"
    assert client.get("/api/v1/media/music/care/lyrics").json()["counts"]["synced"] == 3


def test_a_musicbrainz_release_is_written_with_its_cover_and_undone(client, monkeypatch):
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, "JPEG")
    release = {"id": "r1", "title": "Night Trains (Deluxe)", "artist": "Mira Vale", "artist_id": "a1", "date": "2021-03-01", "group": "g1", "discs": 1,
               "tracks": [{"disc": 1, "number": n, "title": title, "artist": "", "recording": f"rec{n}", "id": f"t{n}"} for n, title in ((1, "ARIA"), (2, "Bay!"), (3, "Aria"))]}
    monkeypatch.setattr(music_care.music_brainz, "release", lambda uid: release)
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: out.getvalue())
    album = client.get("/api/v1/media/music/care/albums").json()["albums"][0]
    before = _tracks(client)
    assert _post(client, "/match", ids=album["ids"], release="r1") == {"changed": 3}
    after = _tracks(client)
    assert sorted(t["title"] for t in after.values()) == ["ARIA", "Aria", "Bay!"] and all(t["has_cover"] for t in after.values())
    assert {t["album"] for t in after.values()} == {"Night Trains (Deluxe)"}
    assert client.get("/api/v1/media/music/care/albums").json()["albums"][0]["matched"]
    assert _undo_last(client) == {"undone": 3, "failed": 0}
    undone = _tracks(client)
    assert {p: (t["title"], t["album"], bool(t["has_cover"])) for p, t in undone.items()} == {p: (t["title"], t["album"], bool(t["has_cover"])) for p, t in before.items()}


def test_a_songs_details_are_edited_in_the_file_with_a_listed_genre_only(client):
    song = _tracks(client)["in/b.mp3"]
    have = client.get(f"/api/v1/media/music/care/songs/{song['id']}").json()
    assert have["tags"]["title"] == "Bay" and "Synth-Pop" in have["genres"]
    refused = client.post(f"/api/v1/media/music/care/songs/{song['id']}", json={"genre": "Vaporwave"}, headers=ORIGIN)
    assert refused.status_code == 422 and _tracks(client)["in/b.mp3"]["genre"] == "Pop"
    assert _post(client, f"/songs/{song['id']}", title="Cove", genre="Jazz") == {"changed": 1}
    assert (_tracks(client)["in/b.mp3"]["title"], _tracks(client)["in/b.mp3"]["genre"]) == ("Cove", "Jazz")
    _undo_last(client)
    assert (_tracks(client)["in/b.mp3"]["title"], _tracks(client)["in/b.mp3"]["genre"]) == ("Bay", "Pop")


def test_a_genre_off_the_list_is_kept_until_changed_and_cannot_be_merged_into(client):
    song = _tracks(client)["in/a.mp3"]  # "Synth Pop" is not how the list spells it
    assert _post(client, f"/songs/{song['id']}", genre="Synth Pop", title="Aria two") == {"changed": 1}
    refused = client.post("/api/v1/media/music/care/genres", json={"from": ["Pop"], "to": "Vaporwave"}, headers=ORIGIN)
    assert refused.status_code == 422


def test_lyrics_misses_are_kept_and_a_silent_service_stops_the_run(client, monkeypatch):
    asked = []
    monkeypatch.setattr(music_care.music_lyrics, "_ask", lambda track: asked.append(1) or ("", ""))
    client.put("/api/v1/media/music/lyrics-online", json={"on": True}, headers=ORIGIN)
    ids = [s["id"] for s in client.get("/api/v1/media/music/care/lyrics").json()["songs"]]

    def run():
        _post(client, "/fetch-lyrics", ids=ids)
        for _ in range(100):
            job = client.get("/api/v1/media/music/care/job").json()
            if not job["running"]:
                return job["message"]
            time.sleep(0.05)

    first = run()
    again = run()
    assert len(asked) == int(first.split(", ")[1].split()[0]) and "not asked again" in again
    monkeypatch.setattr(music_care, "MISS_DAYS", -1)
    monkeypatch.setattr(music_care, "GIVE_UP_AFTER", 1)
    monkeypatch.setattr(music_care.music_lyrics, "_ask", lambda track: None)
    assert run().startswith("The lyrics service is not answering")


def test_busy_services_are_asked_again_and_refusals_are_not(monkeypatch):
    monkeypatch.setattr(media_metadata.time, "sleep", lambda s: None)
    replies = [media_metadata.LookupError_("busy", 503, 1), {"releases": []}]

    def answer(url, **kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(media_metadata, "_json", answer)
    music_brainz._kept.clear()
    assert music_brainz.search("a", "b") == [] and replies == []
    assert music_brainz.search("a", "b") == []  # kept, not asked again
    replies.append(media_metadata.LookupError_("bad", 400))
    assert music_care.music_lyrics._call("get", {}) == [] and replies == []
    asked = []
    monkeypatch.setattr(music_care.music_lyrics, "_call", lambda path, query: asked.append(path) or [])
    assert music_care.music_lyrics._ask({"artist": "a", "title": "t", "album": "", "duration": 0}) == ("", "") and asked == ["search"]


def test_a_songs_cover_and_words_are_saved_with_its_tags_and_undone_together(client):
    import base64
    import io

    from PIL import Image

    song = _tracks(client)["in/a.mp3"]["id"]
    png = io.BytesIO()
    Image.new("RGB", (4, 4), "red").save(png, format="PNG")
    _post(client, f"/songs/{song}", title="Air", lyrics="new words", cover=base64.b64encode(png.getvalue()).decode())
    got = client.get(f"/api/v1/media/music/care/songs/{song}").json()
    assert got["cover"] and got["tags"]["title"] == "Air"
    assert client.get(f"/api/v1/media/music/care/lyrics/{song}").json()["plain"] == "new words"
    _undo_last(client)
    got = client.get(f"/api/v1/media/music/care/songs/{song}").json()
    assert not got["cover"] and got["tags"]["title"] == "Aria"
    assert client.get(f"/api/v1/media/music/care/lyrics/{song}").json() == {"synced": "", "plain": ""}
    bad = client.post(f"/api/v1/media/music/care/songs/{song}", json={"cover": base64.b64encode(b"no").decode()}, headers=ORIGIN)
    assert bad.status_code == 422


def test_a_songs_details_come_from_the_release_that_fits_best(client, monkeypatch):
    def release(title, date, kinds=(), number="3"):
        return {"title": title, "date": date, "status": "Official", "release-group": {"primary-type": "Album", "secondary-types": list(kinds)},
                "media": [{"position": 1, "track": [{"number": number}]}]}

    recording = {"score": 100, "title": "Bay", "artist-credit": [{"name": "Mira"}],
                 "releases": [release("Hits", "1990", ["Compilation"]), release("Trains", "2001-05-01")]}
    monkeypatch.setattr(music_brainz, "_get", lambda path, params: {"recordings": [recording]})
    got = client.get("/api/v1/media/music/care/match-songs", params={"title": "Bay", "artist": "Mira"}).json()["songs"]
    assert [(s["album"], s["albumartist"], s["tracknumber"], s["date"]) for s in got] == [("Trains", "Mira", "3", "2001-05-01"), ("Hits", "Mira", "3", "1990")]
    assert client.get("/api/v1/media/music/care/match-songs", params={"title": "Bay", "album": "Hits"}).json()["songs"][0]["album"] == "Hits"
    monkeypatch.setattr(music_brainz, "_get", lambda path, params: {})
    assert client.get("/api/v1/media/music/care/match-songs", params={"title": "Bay"}).json()["songs"] == []


def test_each_artist_is_told_apart_and_several_are_kept_one_by_one(client):
    def song(path):
        return _tracks(client)[path]

    assert song("in/b.mp3")["artists"] == ["Mira", "Lou"] and song("in/b.mp3")["album_artists"] == ["Mira"]
    track = song("in/a.mp3")["id"]
    _post(client, f"/songs/{track}", artists=["Mira", "Simon & Garfunkel", "Lou"])
    got = song("in/a.mp3")
    assert got["artist"] == "Mira, Simon & Garfunkel & Lou" and got["artists"] == ["Mira", "Simon & Garfunkel", "Lou"]
    assert client.get(f"/api/v1/media/music/care/songs/{track}").json()["artists"] == got["artists"]
    _post(client, f"/songs/{track}", artist="Other")  # a list that no longer agrees with the credit is not believed
    assert song("in/a.mp3")["artists"] == ["Other"]


def test_a_joined_credit_is_split_only_when_a_name_is_known_alone():
    def names(*credits):
        rows = [{"artist": c, "albumartist": "", "artists": ""} for c in credits]
        return [song for song, _album in music.artist_lists(rows)]

    assert names("Simon & Garfunkel", "Earth, Wind & Fire") == [["Simon & Garfunkel"], ["Earth, Wind & Fire"]]
    assert names("Queen & David Bowie", "Queen")[0] == ["Queen", "David Bowie"]
    assert names("A (feat. B)", "C ft. D; E") == [["A", "B"], ["C", "D", "E"]]


def test_several_songs_take_the_same_details_and_are_put_back_together(client, monkeypatch):
    monkeypatch.delenv(api_contract.STRICT, raising=False)  # sends a field the server passes over
    ids = [t["id"] for t in _tracks(client).values()]
    assert _post(client, "/bulk", ids=ids, changes={"album": "Night", "date": "1999", "title": "no", "albumartist": ""},
                 artists=["Mira", "Lou"]) == {"changed": len(ids)}
    for t in _tracks(client).values():
        assert (t["album"], t["date"], t["artists"]) == ("Night", "1999", ["Mira", "Lou"]) and t["title"] != "no"
    _undo_last(client)
    assert {t["album"] for t in _tracks(client).values()} == {"Trains"}
    assert client.post("/api/v1/media/music/care/bulk", json={"ids": ids, "changes": {}}, headers=ORIGIN).status_code == 422


def test_several_songs_take_one_cover_and_lose_it_together_on_undo(client):
    import base64
    import io

    from PIL import Image

    ids = [t["id"] for t in _tracks(client).values()]
    png = io.BytesIO()
    Image.new("RGB", (4, 4), "blue").save(png, format="PNG")
    assert _post(client, "/bulk", ids=ids, changes={}, cover=base64.b64encode(png.getvalue()).decode()) == {"changed": len(ids)}
    assert all(client.get(f"/api/v1/media/music/care/songs/{i}").json()["cover"] for i in ids)
    _undo_last(client)
    assert not any(client.get(f"/api/v1/media/music/care/songs/{i}").json()["cover"] for i in ids)


def test_a_release_with_more_tracks_pairs_by_title_and_leaves_the_rest(client, monkeypatch):
    release = {"id": "r2", "title": "Trains", "artist": "Mira", "artist_id": "a1", "date": "2001", "group": "g1", "discs": 1,
               "tracks": [{"disc": 1, "number": n, "title": t, "artist": "", "recording": f"rec{n}", "id": f"t{n}"}
                          for n, t in enumerate(["Intro", "Bay (Remastered)", "Outro", "Aria"], 1)]}
    monkeypatch.setattr(music_care.music_brainz, "release", lambda uid: release)
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: None)
    album = client.get("/api/v1/media/music/care/albums").json()["albums"][0]
    pairs = _post(client, "/match/pairs", ids=album["ids"], release="r2")
    assert (pairs["tracks"], pairs["files"], pairs["by_title"], pairs["kept"]) == (4, 3, 2, 1)  # one "Aria" track for two copies
    assert _post(client, "/match", ids=album["ids"], release="r2") == {"changed": 2}
    assert sorted((t["title"], t["track"]) for t in _tracks(client).values()) == [("Aria", 1), ("Aria", 4), ("Bay (Remastered)", 2)]


def test_matching_albums_in_bulk_writes_only_a_sure_release(client, monkeypatch):
    release = {"id": "r1", "title": "Trains", "artist": "Mira", "artist_id": "a1", "date": "2001", "group": "g1", "discs": 1,
               "tracks": [{"disc": 1, "number": n, "title": t, "artist": "", "recording": f"rec{n}", "id": f"t{n}"} for n, t in enumerate(["Aria", "Aria", "Bay"], 1)]}
    monkeypatch.setattr(music_care.music_brainz, "release", lambda uid: release)
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: None)
    candidates = [{"id": "r1", "title": "Trains", "artist": "Mira", "date": "2001", "country": "", "tracks": 3, "score": 100, "group": "g1"}]
    monkeypatch.setattr(music_care.music_brainz, "search", lambda artist, album, tracks: list(candidates))

    def run(**body):
        _post(client, "/match-albums", **body)
        for _ in range(100):
            job = client.get("/api/v1/media/music/care/job").json()
            if not job["running"]:
                return job["message"]
            time.sleep(0.05)

    candidates.append({**candidates[0], "id": "r9", "group": "g9", "score": 97})  # another album, as likely
    assert run() == "0 matched, 1 need a choice, 0 not found"
    assert client.get("/api/v1/media/music/care/albums").json()["albums"][0]["state"] == "choice"
    candidates.pop()
    assert run(albums=[["Mira", "Trains"]]) == "1 matched, 0 need a choice, 0 not found"
    assert client.get("/api/v1/media/music/care/albums").json()["albums"][0]["matched"]
    assert _undo_last(client) == {"undone": 3, "failed": 0}


def _send(client, tmp_path, name, **tags):
    _song(tmp_path / "out" / name, **tags)
    got = client.post("/api/v1/media/music/care/incoming", files={"file": (name, (tmp_path / "out" / name).read_bytes(), "audio/mpeg")}, headers=ORIGIN)
    assert got.status_code == 201, got.text
    return got.json()


def test_a_song_is_added_with_its_details_into_its_place_and_a_playlist(client, tmp_path):
    read = _send(client, tmp_path, "Lou - Gone.mp3", title="Gone", artist="Lou")
    assert read["tags"]["title"] == "Gone" and read["artists"] == ["Lou"] and read["same"] is None
    assert not any("Gone" in p for p in _tracks(client))  # it waits outside the music until Add
    uid = client.post("/api/v1/media/music/playlists", json={"name": "Mine"}, headers=ORIGIN).json()["uid"]
    added = _post(client, f"/incoming/{read['token']}", tags={"title": "Gone", "album": "Late", "tracknumber": "4", "genre": "Pop", "date": "2024"},
                  artists=["Lou", "Mira"], playlist=uid)
    assert added["path"] == "Lou & Mira/Late/04 - Gone.mp3"
    song = _tracks(client)[added["path"]]
    assert (song["album"], song["genre"], song["artists"]) == ("Late", "Pop", ["Lou", "Mira"])
    assert client.get("/api/v1/media/music/library").json()["playlists"][0]["tracks"] == [added["path"]]
    assert client.post(f"/api/v1/media/music/care/incoming/{read['token']}", json={"tags": {"title": "x"}}, headers=ORIGIN).status_code == 404  # used up


def test_adding_tells_a_song_already_there_and_refuses_what_is_not_a_song(client, tmp_path):
    read = _send(client, tmp_path, "again.mp3", title="Aria", artist="Mira")
    assert read["same"]["title"] == "Aria"
    added = _post(client, f"/incoming/{read['token']}", tags={"title": "Aria", "album": "Trains", "tracknumber": "1"}, artists=["Mira"])
    assert added["path"] == "Mira/Trains/01 - Aria.mp3" and len([t for t in _tracks(client).values() if t["title"] == "Aria"]) == 3
    bad = client.post("/api/v1/media/music/care/incoming", files={"file": ("notes.txt", b"words", "text/plain")}, headers=ORIGIN)
    assert bad.status_code == 422
    assert client.post("/api/v1/media/music/care/incoming/nothex/drop", headers=ORIGIN).status_code == 204


def test_adding_needs_nothing_filled_in(client, tmp_path):
    # István, 2026-12-20: no hard requirements in Add a song, not even a genre from the list or a title.
    read = _send(client, tmp_path, "own.mp3", title="Own", artist="Lou")
    added = _post(client, f"/incoming/{read['token']}", tags={"title": "Own", "genre": "Synthwave; Pop; Rock; Jazz", "tracknumber": "3/12"})
    song = _tracks(client)[added["path"]]
    assert song["genre"] == "Synthwave; Pop; Rock" and added["path"].endswith("/03 - Own.mp3")
    bare = _send(client, tmp_path, "bare.mp3", title="Bare")
    added = _post(client, f"/incoming/{bare['token']}", tags={"title": "", "tracknumber": "one"})
    assert _tracks(client)[added["path"]]["title"] == "Untitled"


def test_the_genre_list_is_the_users_own_and_goes_back_to_the_built_in_one(client):
    song = _tracks(client)["in/b.mp3"]
    built_in = client.get("/api/v1/media/music/genres").json()["built_in"]
    kept = client.put("/api/v1/media/music/genres", json={"genres": ["Manele", " Pop ", "Pop", ""]}, headers=ORIGIN).json()["genres"]
    assert kept == ["Manele", "Pop"] and client.get("/api/v1/media/music/care/genres").json()["allowed"] == ["Manele", "Pop"]
    assert _post(client, f"/songs/{song['id']}", genre="Manele") == {"changed": 1}
    assert client.post(f"/api/v1/media/music/care/songs/{song['id']}", json={"genre": "Jazz"}, headers=ORIGIN).status_code == 422
    assert client.put("/api/v1/media/music/genres", json={"genres": None}, headers=ORIGIN).json()["genres"] == built_in
    assert _tracks(client)["in/b.mp3"]["genre"] == "Manele"  # a song keeps a genre that left the list


def test_a_songs_country_and_language_are_written_into_the_file(client):
    song = _tracks(client)["in/a.mp3"]
    assert _post(client, f"/songs/{song['id']}", releasecountry="RO", language="ron") == {"changed": 1}
    after = _tracks(client)["in/a.mp3"]
    assert (after["country"], after["language"]) == ("RO", "ron")
    assert client.get(f"/api/v1/media/music/care/songs/{song['id']}").json()["tags"]["language"] == "ron"
    ids = [t["id"] for t in _tracks(client).values()]
    assert _post(client, "/bulk", ids=ids, changes={"language": "eng"})["changed"] == len(ids)
    assert {t["language"] for t in _tracks(client).values()} == {"eng"}


def test_an_artist_gets_a_picture_of_their_own_in_their_folder(client):
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 40), "red").save(out, format="PNG")
    sent = client.put("/api/v1/media/music/artists/picture", data={"name": "Mira"}, files={"file": ("me.png", out.getvalue(), "image/png")}, headers=ORIGIN)
    assert sent.json() == {"kept": True} and (client.root / "Mira" / "artist.jpg").exists()
    assert "Mira" in client.get("/api/v1/media/music/library").json()["artist_pictures"]
    assert client.get("/api/v1/media/music/artists/picture", params={"name": "Mira"}).content[:3] == b"\xff\xd8\xff"
    assert client.put("/api/v1/media/music/artists/picture", data={"name": "../x"}, headers=ORIGIN).status_code in (200, 422)
    assert client.put("/api/v1/media/music/artists/picture", data={"name": "Mira"}, headers=ORIGIN).json() == {"kept": False}
    assert client.get("/api/v1/media/music/artists/picture", params={"name": "Mira"}).status_code == 404


def test_a_song_takes_up_to_three_genres_kept_as_separate_values_in_the_file(client):
    from src import music_tags

    song = _tracks(client)["in/b.mp3"]
    assert _post(client, f"/songs/{song['id']}", genre="Jazz; Pop;Soul") == {"changed": 1}
    assert _tracks(client)["in/b.mp3"]["genre"] == "Jazz; Pop; Soul"
    frame = music_tags.AudioFile(client.root / "in" / "b.mp3")._audio.tags.get("TCON")
    assert list(frame.text) == ["Jazz", "Pop", "Soul"]  # players list each
    refused = client.post(f"/api/v1/media/music/care/songs/{song['id']}", json={"genre": "Jazz; Pop; Soul; Funk"}, headers=ORIGIN)
    assert refused.status_code == 422
    counted = {g["name"]: g["songs"] for g in client.get("/api/v1/media/music/care/genres").json()["genres"]}
    assert counted["Pop"] == 1 and counted["Jazz"] == 1 and counted["Soul"] == 1
    # Merging one genre changes only that one; the song keeps the others.
    assert _post(client, "/genres", **{"from": ["Pop"], "to": "Funk"}) == {"changed": 1}
    assert _tracks(client)["in/b.mp3"]["genre"] == "Jazz; Funk; Soul"
    # One genre can become two; a song keeps its first three.
    assert _post(client, "/genres", **{"from": ["Funk"], "to": "Rock; Pop"}) == {"changed": 1}
    assert _tracks(client)["in/b.mp3"]["genre"] == "Jazz; Rock; Pop"
    assert client.post("/api/v1/media/music/care/genres", json={"from": ["Jazz"], "to": "Rock; Pop; Soul; Funk"}, headers=ORIGIN).status_code == 422


def test_genre_checks_and_smart_playlists_see_each_of_a_songs_genres(client):
    import os
    from pathlib import Path

    from src import db, music_listening

    assert music.split_genres(" Rock ;Pop; Rock;") == ["Rock", "Pop"]
    assert music.join_genres(["Rock", "Pop", "Rock"]) == "Rock; Pop"
    song = _tracks(client)["in/b.mp3"]
    _post(client, f"/songs/{song['id']}", genre="Jazz; Pop")
    with db.connect(Path(os.environ["CC_DB_PATH"])) as conn:
        music.check_genre(conn, "Rock; Pop; Jazz")
        with pytest.raises(ValueError):
            music.check_genre(conn, "Rock; Pop; Jazz; Soul")
        with pytest.raises(ValueError):
            music.check_genre(conn, "Rock; Vaporwave")
        music.check_genre(conn, "Rock; Vaporwave", "Vaporwave")  # a genre the song already has stays
        picked = music_listening.matching(music_listening.tracks(conn), {"genre": "Pop"}, listed=music.genres(conn))
    assert [p for p in picked if p.endswith("b.mp3")]


def test_a_chosen_artist_and_album_spelling_stays_through_a_match(client, monkeypatch):
    """István 2026-12-13: an artist or album name chosen in Library care flipped back after matching the album."""
    root = client.root
    _song(root / "abba" / "1.mp3", title="One", artist="Abba", album="gold", ARTISTS="Abba", track="1")
    _song(root / "abba" / "2.mp3", title="Two", artist="ABBA", album="gold", track="2")
    _song(root / "abba" / "3.mp3", title="Three", artist="ABBA", album="gold", track="3")
    client.post("/settings/music/scan", headers=ORIGIN)
    import time as _t
    for _ in range(50):
        if len(_tracks(client)) == 6:
            break
        _t.sleep(0.1)
    suggestion = [s for s in client.get("/api/v1/media/music/care/artists").json()["suggestions"] if s["kind"] == "spelling" and "Abba" in s["from"] + [s["to"]]][0]
    assert suggestion["to"] == "ABBA"  # the most common, until one is chosen
    _post(client, "/artists", kind="spelling", **{"from": ["ABBA"]}, to="Abba")  # "Apply with another name"
    mine = [t for p, t in _tracks(client).items() if p.startswith("abba/")]
    assert {t["artist"] for t in mine} == {"Abba"} and all(t["artists"] == ["Abba"] for t in mine)
    assert not [s for s in client.get("/api/v1/media/music/care/artists").json()["suggestions"] if "Abba" in s["from"] + [s["to"]]]
    # The album's spelling chosen by hand: only its case changes.
    ids = [t["id"] for t in mine]
    assert _post(client, "/bulk", ids=ids, changes={"album": "Gold"})["changed"] == 3
    release = {"id": "r9", "title": "GOLD", "artist": "ABBA", "artist_id": "a9", "date": "1992", "group": "g9", "discs": 1,
               "tracks": [{"disc": 1, "number": n, "title": t, "artist": "", "recording": f"rec{n}", "id": f"t{n}"} for n, t in enumerate(["One", "Two", "Three"], 1)]}
    monkeypatch.setattr(music_care.music_brainz, "release", lambda uid: release)
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: None)
    assert _post(client, "/match", ids=sorted(ids, key=lambda i: [t for t in mine if t["id"] == i][0]["track"]), release="r9") == {"changed": 3}
    mine = [t for p, t in _tracks(client).items() if p.startswith("abba/")]
    assert {(t["artist"], t["albumartist"], t["album"]) for t in mine} == {("Abba", "Abba", "Gold")}
    assert all(t["artists"] == ["Abba"] for t in mine)
    assert not [s for s in client.get("/api/v1/media/music/care/artists").json()["suggestions"] if "Abba" in s["from"] + [s["to"]]]


def _scanned(client, count):
    client.post("/settings/music/scan", headers=ORIGIN)
    for _ in range(50):
        if len(_tracks(client)) == count:
            return
        time.sleep(0.1)


def test_two_names_of_one_artist_are_merged_remembered_and_put_back(client, monkeypatch):
    """István 2026-12-16: "3 Sud Est" and "3rei Sud Est" split his listings."""
    root = client.root
    _song(root / "sud" / "1.mp3", title="One", artist="3 Sud Est", album_artist="3 Sud Est", album="Alb", track="1")
    _song(root / "sud" / "2.mp3", title="Two", artist="3rei Sud Est feat. Lou", album_artist="3rei Sud Est", album="Alb 2", track="1")
    _song(root / "sud" / "3.mp3", title="Three", artist="3rei Sud Est", album="Alb 2", track="2")
    _scanned(client, 6)
    alike = [s for s in client.get("/api/v1/media/music/care/artists").json()["suggestions"] if s["kind"] == "alike"]
    assert [(s["from"], s["to"]) for s in alike] == [(["3 Sud Est"], "3rei Sud Est")]  # the name on more songs is offered to keep
    assert _post(client, "/artists", kind="merge", **{"from": ["3rei Sud Est", "3 Sud Est"]}, to="3 Sud Est")["changed"] == 2
    mine = {p: t for p, t in _tracks(client).items() if p.startswith("sud/")}
    assert mine["sud/2.mp3"]["artist"] == "3 Sud Est feat. Lou" and mine["sud/2.mp3"]["albumartist"] == "3 Sud Est"
    assert {n for t in mine.values() for n in t["artists"] + t["album_artists"]} == {"3 Sud Est", "Lou"}
    merges = client.get("/api/v1/media/music/care/artists").json()["merges"]
    assert [(m["from"], m["to"]) for m in merges] == [(["3rei Sud Est"], "3 Sud Est")]
    # A later match that credits the old name writes the kept one.
    release = {"id": "r5", "title": "Alb 2", "artist": "3rei Sud Est", "artist_id": "a5", "date": "2000", "group": "g5", "discs": 1,
               "tracks": [{"disc": 1, "number": n, "title": t, "artist": "", "recording": f"rec{n}", "id": f"t{n}"} for n, t in enumerate(["Two", "Three"], 1)]}
    monkeypatch.setattr(music_care.music_brainz, "release", lambda uid: release)
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: None)
    _post(client, "/match", ids=[mine["sud/2.mp3"]["id"], mine["sud/3.mp3"]["id"]], release="r5")
    assert {_tracks(client)[p]["albumartist"] for p in ("sud/2.mp3", "sud/3.mp3")} == {"3 Sud Est"}
    _undo_last(client)
    assert _post(client, f"/artists/merges/{merges[0]['batch']}/undo")["undone"] == 2
    assert _tracks(client)["sud/3.mp3"]["artists"] == ["3rei Sud Est"] and not client.get("/api/v1/media/music/care/artists").json()["merges"]


def test_an_album_kept_with_its_own_details_is_not_matched_again(client, monkeypatch):
    monkeypatch.setattr(music_care.music_brainz, "search", lambda *a: (_ for _ in ()).throw(AssertionError("asked")))
    _post(client, "/albums/own", albums=[["Mira", "Trains"]])
    assert client.get("/api/v1/media/music/care/albums").json()["albums"][0]["state"] == "own"
    _post(client, "/match-albums")
    for _ in range(100):
        job = client.get("/api/v1/media/music/care/job").json()
        if not job["running"]:
            break
        time.sleep(0.05)
    assert job["message"].startswith("0 matched, 0 need a choice, 0 not found")
    _post(client, "/albums/own", albums=[["Mira", "Trains"]], own=False)
    assert client.get("/api/v1/media/music/care/albums").json()["albums"][0]["state"] == ""


def test_a_loose_song_is_matched_by_its_title_and_artist_only_when_sure(client, monkeypatch):
    root = client.root
    _song(root / "loose" / "x.mp3", title="Lume", artist="3 Sud Est")
    _song(root / "loose" / "y.mp3", title="Intro")
    _scanned(client, 5)
    row = {"title": "Lume", "artist": "3 Sud Est", "artists": ["3 Sud Est"], "albumartist": "3 Sud Est", "album": "Emotii", "tracknumber": "4",
           "discnumber": "1", "date": "2001-05-01", "country": "RO", "release": "rel1", "recording": "rec1", "group": "g1", "albumartist_id": "a1"}
    monkeypatch.setattr(music_care.music_brainz, "songs", lambda title, artist="", album="": [dict(row, title=title)])
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: None)
    monkeypatch.setattr(music_care, "_can_listen", lambda conn: False)
    loose = {s["path"]: s for s in client.get("/api/v1/media/music/care/loose").json()["songs"]}
    assert loose["loose/y.mp3"]["bare"] and "loose/x.mp3" in loose
    _post(client, "/match-loose", ids=[loose["loose/x.mp3"]["id"], loose["loose/y.mp3"]["id"]])
    for _ in range(100):
        job = client.get("/api/v1/media/music/care/job").json()
        if not job["running"]:
            break
        time.sleep(0.05)
    assert job["message"] == "1 matched, 1 need a choice, 0 not found"  # "Intro" with no artist waits for a choice
    got = _tracks(client)["loose/x.mp3"]
    assert (got["album"], got["albumartist"], got["track"], got["matched"]) == ("Emotii", "3 Sud Est", 4, True)
    assert _post(client, f"/loose/{loose['loose/y.mp3']['id']}", row=dict(row, title="Intro"))["changed"] == 1
    assert _tracks(client)["loose/y.mp3"]["album"] == "Emotii"
    assert all(s["path"] not in ("loose/x.mp3", "loose/y.mp3") for s in client.get("/api/v1/media/music/care/loose").json()["songs"])


def test_a_release_writes_the_artists_own_name_not_its_credit():
    data = {"artist-credit": [{"name": "3rei Sud Est", "artist": {"name": "3 Sud Est"}, "joinphrase": " feat. "}, {"name": "Lou"}]}
    assert music_brainz._credit(data) == "3 Sud Est feat. Lou"


def test_a_song_a_match_made_into_another_is_found_and_put_back(client, monkeypatch):
    monkeypatch.setattr(music_care.music_brainz, "cover", lambda uid: None)
    aria = _tracks(client)["in/a.mp3"]
    wrong = {"title": "Ploaia", "artist": "Holograf", "artists": ["Holograf"], "albumartist": "Holograf", "album": "Stand By", "tracknumber": "7",
             "discnumber": "1", "date": "1990", "country": "RO", "release": "rel9", "recording": "rec9", "group": "g9", "albumartist_id": "a9"}
    _post(client, f"/loose/{aria['id']}", row=wrong)
    bay = _tracks(client)["in/b.mp3"]
    _post(client, f"/loose/{bay['id']}", row=dict(wrong, title="Bay", artist="Mira", albumartist="Mira", artists=["Mira"], album="Trains (Deluxe)"))
    found = client.get("/api/v1/media/music/care/wrong-matches").json()["songs"]
    assert [(w["title"], w["was"]["title"], w["was"]["album"]) for w in found] == [("Ploaia", "Aria", "Trains")]  # Bay kept its own song and album
    assert _post(client, "/wrong-matches/put-back", changes=[found[0]["change"]]) == {"changed": 1}
    got = _tracks(client)["in/a.mp3"]
    assert (got["title"], got["artist"], got["album"], got["matched"]) == ("Aria", "Mira", "Trains", False)
    assert client.get("/api/v1/media/music/care/wrong-matches").json()["songs"] == []
    _undo_last(client)  # putting back is itself one change that can be undone
    assert _tracks(client)["in/a.mp3"]["title"] == "Ploaia"
