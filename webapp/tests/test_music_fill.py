"""Sound fills in country and language by itself and shows other scripts in Latin letters (music_fill.py, music_latin.py,
music_language.py). The test songs and words are made up; MusicBrainz is replaced by a stand-in."""

import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from src import db, main, music_brainz, music_fill, music_language, music_latin
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg makes the test files")

ROMANIAN = ("eu sunt aici si tu esti acolo dar nu stiu ce sa fac cu inima mea care bate pentru tine in fiecare noapte "
            "cand luna e sus si eu te astept mereu")
ENGLISH = ("i know you want to go but baby it's not the time so stay with me and we will make it all the way up "
           "when the night is gone and the love is here")
FRENCH = ("je ne sais pas si tu es là mais moi je suis toujours dans la nuit avec mon coeur et tout ce que je veux "
          "c'est encore toi pour la vie")


# ---------------------------------------------------------------- readings

def test_each_script_is_read_in_latin_letters():
    assert music_latin.latin(None, "ゆめのなか") == "Yume no naka"
    assert music_latin.latin(None, "사랑") == "Sarang"
    assert music_latin.latin(None, "Кино") == "Kino"
    assert music_latin.latin(None, "ДДТ") == "DDT"
    assert music_latin.latin(None, "月亮", chinese=True) == "Yue liang"
    assert music_latin.latin(None, "Plain title") == ""  # Latin already: nothing to show


def test_lyrics_keep_their_time_stamps_and_lines_already_in_latin():
    text = "[00:01.00]きみと あるく\n[00:05.00]Just English\n[00:09.00]<00:09.00>ゆめ<00:10.00>の<00:11.00>なか"
    lines = music_latin.lyrics(None, text).split("\n")
    assert lines[0] == "[00:01.00]Kimi to aruku"
    assert lines[1] == "[00:05.00]Just English"
    assert lines[2] == "[00:09.00]<00:09.00>Yume <00:10.00>no <00:11.00>naka"  # words timed one by one keep their own times
    assert music_latin.lyrics(None, "[00:01.00]only latin") == ""


def test_readings_are_kept_and_the_original_is_found_from_one():
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE music_latin (text TEXT NOT NULL, kind TEXT NOT NULL, latin TEXT NOT NULL DEFAULT '', PRIMARY KEY (text, kind))")
    assert music_latin.latin(conn, "ゆめ") == "Yume"
    assert music_latin.kept(conn, [("ゆめ", False), ("Plain", False)]) == {("ゆめ", False): "Yume"}
    assert music_latin.original(conn, "Yume") == "ゆめ" and music_latin.original(conn, "Other") == "Other"


# ---------------------------------------------------------------- languages

def test_a_language_is_told_from_lyrics():
    assert music_language.from_lyrics(ROMANIAN) == "ron"
    assert music_language.from_lyrics(ENGLISH) == "eng"
    assert music_language.from_lyrics(FRENCH) == "fra"
    assert music_language.from_lyrics("[00:01.00]きみと あるく ゆめ の なか で ずっと いっしょ に いたい と おもう よる が くる") == "jpn"
    assert music_language.from_lyrics("우리 는 오늘 밤 함께 걸어요 사랑 해요 영원히 너와 나 함께 있고 싶어요") == "kor"
    assert music_language.from_lyrics("too few words here") == ""


def test_a_title_only_tells_its_script():
    assert music_language.from_title("ゆめのなか") == "jpn"
    assert music_language.from_title("사랑") == "kor"
    assert music_language.from_title("月亮") == ""  # Han alone may be Japanese
    assert music_language.from_title("Ce frumos") == ""  # a few Latin words prove nothing


# ---------------------------------------------------------------- the whole fill, on real files

def _song(path, **tags):
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [x for k, v in tags.items() for x in ("-metadata", f"{k}={v}")]
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", "1", *args, str(path)], check=True)


@pytest.fixture
def client(monkeypatch, tmp_path):
    root = tmp_path / "music"
    _song(root / "Ana" / "Doi" / "01.mp3", title="Unu", artist="Ana", album="Doi", track="1")
    (root / "Ana" / "Doi" / "01.lrc").write_text("[00:00.00]" + ROMANIAN)
    _song(root / "Ana" / "Doi" / "02.mp3", title="Doi", artist="Ana", album="Doi", track="2")  # no words: the album says
    _song(root / "Yume" / "Sora" / "01.mp3", title="ゆめのなか", artist="ゆめ", album="そら", track="1")
    _song(root / "Nobody" / "Album" / "01.mp3", title="Silent", artist="Nobody", album="Album", track="1", releasecountry="XW")
    for name, value in {"CC_DB_PATH": str(tmp_path / "c.sqlite"), "CC_BACKUP_DIR": str(tmp_path / "bk"), "CC_SKIP_AUTH": "1",
                        "CC_MODULES": "library", "CC_MUSIC_DIR": str(root)}.items():
        monkeypatch.setenv(name, value)
    asked = []

    def origin(name, release=""):
        asked.append(name)
        return {"Ana": {"country": "RO", "mbid": "a", "language": ""}, "ゆめ": {"country": "JP", "mbid": "y", "language": ""}}.get(name)

    monkeypatch.setattr(music_brainz, "artist_origin", origin)
    monkeypatch.setattr(music_brainz, "release_language", lambda release: "")
    with TestClient(main.create_app()) as c:
        as_web_app(c, "sound").get("/api/v1/media/music/library")
        c.db_path, c.asked = tmp_path / "c.sqlite", asked
        yield c


def _fill(client):
    with db.connect(client.db_path) as conn:
        music_fill.run(conn)


def _tracks(client):
    return {t["path"]: t for t in client.get("/api/v1/media/music/library").json()["tracks"]}


@needs_ffmpeg
def test_country_language_and_latin_letters_are_filled_in_without_touching_the_files(client):
    before = {p: (client.get(f"/api/v1/media/music/care/songs/{t['id']}").json()["tags"]["language"]) for p, t in _tracks(client).items()}
    _fill(client)
    songs = _tracks(client)
    assert songs["Ana/Doi/01.mp3"]["language"] == "ron" and songs["Ana/Doi/01.mp3"]["country"] == "RO"
    assert songs["Ana/Doi/02.mp3"]["language"] == "ron"  # most songs of the album are
    yume = songs["Yume/Sora/01.mp3"]
    assert (yume["language"], yume["country"]) == ("jpn", "JP")
    assert yume["latin"] == {"title": "Yume no naka", "album": "Sora", "artist": "Yume", "artists": ["Yume"], "album_artists": ["Yume"]}
    assert songs["Nobody/Album/01.mp3"]["country"] == ""  # "worldwide" is no country
    assert before == {p: "" for p in songs}  # nothing was written into a file
    # Asked once: a second run asks MusicBrainz about nobody again.
    asked = len(client.asked)
    _fill(client)
    assert len(client.asked) == asked


@needs_ffmpeg
def test_what_nothing_was_found_for_waits_in_library_care_until_chosen(client):
    _fill(client)
    review = client.get("/api/v1/media/music/care/origins").json()
    assert [a["name"] for a in review["artists"]] == ["Nobody"]
    assert [(a["artist"], a["album"]) for a in review["albums"]] == [("Nobody", "Album")]
    assert client.post("/api/v1/media/music/care/origins/artist", json={"name": "Nobody", "country": "fr"}, headers=ORIGIN).status_code == 200
    ids = review["albums"][0]["ids"]
    assert client.post("/api/v1/media/music/care/origins/album", json={"ids": ids, "language": "fra"}, headers=ORIGIN).json() == {"changed": 1}
    song = _tracks(client)["Nobody/Album/01.mp3"]
    assert (song["country"], song["language"]) == ("FR", "fra")
    assert client.get("/api/v1/media/music/care/origins").json() == {"artists": [], "albums": []}
    _fill(client)  # the user's pick is never looked up again
    assert _tracks(client)["Nobody/Album/01.mp3"]["country"] == "FR"


@needs_ffmpeg
def test_a_country_chosen_for_a_song_is_its_artists(client):
    _fill(client)
    one = _tracks(client)["Ana/Doi/01.mp3"]
    assert client.post(f"/api/v1/media/music/care/songs/{one['id']}", json={"releasecountry": "MD"}, headers=ORIGIN).status_code == 200
    songs = _tracks(client)
    assert songs["Ana/Doi/01.mp3"]["country"] == songs["Ana/Doi/02.mp3"]["country"] == "MD"
    details = client.get(f"/api/v1/media/music/care/songs/{songs['Ana/Doi/02.mp3']['id']}").json()["tags"]
    assert (details["releasecountry"], details["language"]) == ("MD", "ron")  # filled-in values show as the song's


@needs_ffmpeg
def test_the_setting_turns_latin_letters_off_for_the_web_and_the_phone(client):
    _fill(client)
    assert client.get("/api/v1/media/music/library").json()["letters"] is True
    assert client.put("/api/v1/media/music/letters", json={"on": False}, headers=ORIGIN).json() == {"on": False}
    library = client.get("/api/v1/media/music/library").json()
    assert library["letters"] is False and not any("latin" in t for t in library["tracks"])


@needs_ffmpeg
def test_lyrics_come_with_their_reading(client):
    path = client.db_path.parent / "music" / "Yume" / "Sora" / "01.lrc"
    path.write_text("[00:01.00]きみと あるく")
    yume = _tracks(client)["Yume/Sora/01.mp3"]
    found = client.get(f"/api/v1/media/music/tracks/{yume['id']}/lyrics?beside=1").json()
    assert found["synced"] == "[00:01.00]きみと あるく" and found["latin"]["synced"] == "[00:01.00]Kimi to aruku"


def test_the_phone_gets_readings_in_place_with_the_originals_beside_them():
    from src import music_listening

    shown = music_listening.in_latin([{"id": 1, "title": "ゆめ", "artist": "x", "latin": {"title": "Yume"}}, {"id": 2, "title": "Plain"}])
    assert shown == [{"id": 1, "title": "Yume", "artist": "x", "original": {"title": "ゆめ"}}, {"id": 2, "title": "Plain"}]
