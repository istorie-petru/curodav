"""The background loudness run never holds the database while it measures: other saves go through meanwhile."""

from __future__ import annotations

import sqlite3

from src import music, music_loudness


def test_measuring_leaves_the_database_free_for_other_saves(tmp_path, monkeypatch):
    db = tmp_path / "data.sqlite"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("CREATE TABLE music_tracks (id INTEGER PRIMARY KEY, path TEXT, mtime REAL, loudness REAL, loudness_peak REAL,"
                 " loudness_mtime REAL NOT NULL DEFAULT 0)")
    conn.executemany("INSERT INTO music_tracks (id, path, mtime) VALUES (?, ?, 1)", [(i, f"{i}.mp3") for i in range(1, 25)])
    conn.commit()
    for i in range(1, 25):
        (tmp_path / f"{i}.mp3").write_bytes(b"x")
    monkeypatch.setattr(music, "folder", lambda: tmp_path)
    monkeypatch.setattr(music_loudness, "REST", 0)
    blocked = []

    def measure(path, ffmpeg):
        other = sqlite3.connect(db, timeout=0)
        try:
            other.execute("BEGIN IMMEDIATE")  # what any other save of the app does first
            other.rollback()
        except sqlite3.OperationalError:
            blocked.append(path.name)
        finally:
            other.close()
        return (-10.0, -1.0)

    monkeypatch.setattr(music_loudness, "measure", measure)
    assert music_loudness.run(conn) == 24
    assert blocked == []
    assert conn.execute("SELECT count(*) FROM music_tracks WHERE loudness_mtime = mtime").fetchone()[0] == 24
