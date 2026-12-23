"""Rows once known only by a number have a uid beside it, and the API takes either."""

from __future__ import annotations

import sqlite3

import pytest

from src import migrations_media, stable_ids


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE music_tracks (id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT)")
    c.executemany("INSERT INTO music_tracks (path) VALUES (?)", [("a.flac",), ("b.flac",)])
    yield c
    c.close()


def _uids(conn):
    return dict(conn.execute("SELECT id, uid FROM music_tracks"))


def test_the_songs_already_there_get_their_ids_once(conn):
    migrations_media.stable_uids(conn)  # a database without video_files too
    first = _uids(conn)
    migrations_media.stable_uids(conn)
    assert _uids(conn) == first and len(set(first.values())) == 2 and all(len(u) == 16 for u in first.values())


def test_a_new_song_gets_one_whoever_adds_it_and_keeps_it(conn):
    stable_ids.give(conn, "music_tracks")
    conn.execute("INSERT INTO music_tracks (path) VALUES ('c.flac')")
    uid = _uids(conn)[3]
    conn.execute("UPDATE music_tracks SET path = 'moved/c.flac' WHERE id = 3")
    assert len(uid) == 16 and _uids(conn)[3] == uid


def test_a_song_is_found_by_its_uid_or_its_number(conn):
    stable_ids.give(conn, "music_tracks")
    uid = _uids(conn)[2]
    assert stable_ids.number(conn, "music_tracks", uid) == stable_ids.number(conn, "music_tracks", 2) == stable_ids.number(conn, "music_tracks", "2") == 2
    conn.execute("UPDATE music_tracks SET uid = '0000000000000001' WHERE id = 2")  # a uid that is all digits is still a uid
    assert stable_ids.number(conn, "music_tracks", "0000000000000001") == 2
    for wrong in ("", "nope", "9", 9, -1, True, None, "²", "9" * 30):
        with pytest.raises(KeyError):
            stable_ids.number(conn, "music_tracks", wrong)


def test_an_answer_names_its_songs_both_ways(conn):
    stable_ids.give(conn, "music_tracks")
    one, two = _uids(conn).values()
    said = stable_ids.named(conn, "music_tracks", {"songs": [{"id": 1}], "albums": [{"ids": [1, 2]}], "release": {"id": "mb-1"}, "new": {"id": None}})
    assert said == {"songs": [{"id": 1, "uid": one}], "albums": [{"ids": [1, 2], "uids": [one, two]}], "release": {"id": "mb-1"}, "new": {"id": None, "uid": None}}
