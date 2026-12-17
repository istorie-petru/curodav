"""MusicBrainz and LRCLIB searches for Sound's Library care: the retry without marks, the release written without asking,
pairing files to a release's tracks, and a bulk run that remembers misses and stops when the service is silent."""

import sqlite3

import pytest

from src import media_metadata, music_brainz, music_care, music_lyrics


@pytest.mark.parametrize("text, bare", [("What's Up?!", "Whats Up"), ("Don’t Stop", "Dont Stop"), ("AC/DC", "AC DC"),
                                        ("Smells.Like.Teen.Spirit", "Smells Like Teen Spirit"), ("  Café –  Ñandú ", "Café Ñandú"),
                                        ("नमस्ते!", "नमस्ते"), ("Song 2", "Song 2")])
def test_stripping_drops_apostrophes_and_turns_other_marks_into_single_spaces(text, bare):
    assert music_brainz.stripped(text) == bare


def test_a_search_is_retried_without_marks_only_when_it_found_nothing():
    asked = []

    def ask(*words):
        asked.append(words)
        return ["hit"] if words == ("Whats Up",) else []

    assert music_brainz.retried(ask, "What's Up?!") == (["hit"], ("Whats Up",)) and len(asked) == 2
    asked.clear()
    assert music_brainz.retried(ask, "Whats Up") == (["hit"], None) and len(asked) == 1  # found at once
    asked.clear()
    assert music_brainz.retried(ask, "Plain words") == ([], None) and len(asked) == 1  # nothing to strip
    asked.clear()
    assert music_brainz.retried(ask, "?!") == ([], None) and len(asked) == 1  # stripping leaves nothing


def test_the_lyrics_search_is_retried_without_marks(monkeypatch):
    asked = []
    hit = {"trackName": "Whats Up", "plainLyrics": "words"}
    monkeypatch.setattr(music_lyrics, "_call", lambda path, query: asked.append(query["track_name"]) or ([hit] if query["track_name"] == "Whats Up" else []))
    assert music_lyrics.search("4 Non Blondes", "What's Up?!") == ([hit], ("4 Non Blondes", "Whats Up"))
    assert asked == ["What's Up?!", "Whats Up"]
    monkeypatch.setattr(music_lyrics, "_call", lambda path, query: None)
    assert music_lyrics.search("a", "b?") == (None, None)


def _candidate(id_, score, tracks=10, group="g1"):
    return {"id": id_, "score": score, "tracks": tracks, "group": group}


def test_a_release_is_sure_only_with_the_same_track_count_a_high_score_and_no_close_other_album():
    assert music_brainz and music_care.sure_release([_candidate("a", 100)], 10)["id"] == "a"
    assert music_care.sure_release([_candidate("a", 100, tracks=12)], 10) is None
    assert music_care.sure_release([_candidate("a", 85)], 10) is None
    assert music_care.sure_release([_candidate("a", 100), _candidate("b", 97, group="g2")], 10) is None
    assert music_care.sure_release([_candidate("a", 100), _candidate("b", 80, group="g2")], 10)["id"] == "a"
    assert music_care.sure_release([_candidate("a", 100), _candidate("b", 100)], 10)["id"] == "a"  # two editions of one album
    assert music_care.sure_release([_candidate("a", 100), _candidate("b", 100, tracks=12, group="g2")], 10)["id"] == "a"


def _track(n, title, disc=1):
    return {"disc": disc, "number": n, "title": title}


def test_files_pair_to_tracks_by_title_with_the_number_deciding_between_equals():
    tracks = [_track(1, "Intro"), _track(2, "What's Up? (Remastered 2011)"), _track(3, "Colour"), _track(4, "Intro")]
    files = [{"title": "Color", "tracknumber": 9}, {"title": "whats up", "tracknumber": 0}, {"title": "Intro", "tracknumber": 4}]
    assert music_care.pair(files, tracks) == [2, 1, 3]


def test_a_file_without_a_fitting_track_keeps_its_tags_unless_the_counts_are_equal():
    tracks = [_track(1, "Alpha"), _track(2, "Beta"), _track(3, "Gamma")]
    assert music_care.pair([{"title": "Beta"}, {"title": "Track 07"}], tracks) == [1, None]
    assert music_care.pair([{"title": "Track 01"}, {"title": "Gamma"}, {"title": "Track 03"}], tracks) == [0, 2, 1]


def test_a_file_with_its_own_title_never_takes_a_track_left_over():
    tracks = [_track(1, "Alpha"), _track(2, "Beta"), _track(3, "Gamma")]
    assert music_care.pair([{"title": "Beta"}, {"title": "Nothing Alike"}, {"title": ""}], tracks) == [1, None, 0]


def test_a_row_is_written_by_itself_only_when_it_keeps_the_songs_own_title_artist_and_album():
    row = {"title": "Lume", "artist": "3 Sud Est", "artists": ["3 Sud Est"], "albumartist": "3 Sud Est", "album": "Emotii"}
    assert music_care.agrees({"title": "Lume", "artist": "3rei Sud Est", "album": "Emoții"}, row)
    assert music_care.agrees({"title": "Track 05", "artist": "Unknown artist", "album": ""}, row)  # it only fills what is missing
    assert not music_care.agrees({"title": "Lume", "artist": "3 Sud Est", "album": "Amintiri"}, row)  # another album
    assert not music_care.agrees({"title": "Ploaia", "artist": "", "album": ""}, row)  # another song
    assert not music_care.agrees({"title": "Lume", "artist": "Holograf", "album": ""}, row)  # another artist


def test_a_folder_with_a_song_the_release_lacks_waits_for_a_choice(conn, monkeypatch):
    files = {0: {"title": "Alpha"}, 1: {"title": "Somebody Else's Song"}}
    monkeypatch.setattr(music_care, "albums", lambda c: [{"artist": "A", "album": "B", "ids": [0, 1], "matched": False}])
    monkeypatch.setattr(music_care.music, "track", lambda c, i: files[i])
    monkeypatch.setattr(music_brainz, "search", lambda artist, album, tracks: [{"id": "r", "score": 100, "tracks": 2, "group": "g"}])
    monkeypatch.setattr(music_brainz, "release", lambda rid: {"id": "r", "tracks": [_track(1, "Alpha"), _track(2, "Beta")]})
    monkeypatch.setattr(music_care, "_write_release", lambda *a: (_ for _ in ()).throw(AssertionError("written")))
    assert music_care.match_albums(conn, None, lambda *a: None) == "0 matched, 1 need a choice, 0 not found"


@pytest.fixture
def conn(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    music_care._schema(db)
    music_care._lookups_schema(db)
    shelf = [{"artist": f"A{n}", "album": f"B{n}", "ids": [n], "matched": False} for n in range(6)]
    monkeypatch.setattr(music_care, "albums", lambda c: shelf)
    monkeypatch.setattr(music_care, "rescan", lambda c: None)
    return db


def test_a_bulk_run_skips_albums_recently_not_found_but_one_album_alone_is_asked(conn, monkeypatch):
    asked = []
    monkeypatch.setattr(music_brainz, "search", lambda artist, album, tracks: asked.append(album) or [])
    assert music_care.match_albums(conn, None, lambda *a: None) == "0 matched, 0 need a choice, 6 not found"
    asked.clear()
    assert music_care.match_albums(conn, None, lambda *a: None) == "0 matched, 0 need a choice, 0 not found, 6 not asked again yet"
    assert asked == []
    assert music_care.match_albums(conn, [("A1", "B1")], lambda *a: None) == "0 matched, 0 need a choice, 1 not found"
    assert asked == ["B1"]
    monkeypatch.setattr(music_care, "MISS_DAYS", -1)
    assert music_care.match_albums(conn, None, lambda *a: None).endswith("6 not found")


def test_a_bulk_run_stops_after_unanswered_albums_in_a_row(conn, monkeypatch):
    def silent(artist, album, tracks):
        raise media_metadata.LookupError_("busy", 503)

    monkeypatch.setattr(music_brainz, "search", silent)
    monkeypatch.setattr(music_care, "GIVE_UP_AFTER", 3)
    message = music_care.match_albums(conn, None, lambda *a: None)
    assert message == ("MusicBrainz is not answering, so the matching stopped with 3 albums left. "
                       "0 matched, 0 need a choice, 0 not found, 3 unanswered. Run it again later.")
