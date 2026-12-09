"""Migration 174: custom library kinds become the built-in kind their name says; a kind with no clear match is left alone."""

from __future__ import annotations

import json

from src import db, migrations_library


def _kind(conn, uid, name, verb="read"):
    conn.execute("INSERT INTO media_kinds (uid, name, icon, verb, unit, position) VALUES (?, ?, 'folder', ?, 'none', 1)", (uid, name, verb))


def test_clear_kinds_move_and_unclear_ones_stay(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        _kind(conn, "k1", "Movies", "watch")
        _kind(conn, "k2", "Comics")
        _kind(conn, "k3", "Board games", "play")
        _kind(conn, "k4", "Podcasts", "listen")
        _kind(conn, "k5", "Tabletop", "play")
        for uid, kind in (("c1", "k1"), ("c2", "k2"), ("c3", "k3"), ("c4", "k4"), ("c5", "k5")):
            db.upsert_citation(conn, {"uid": uid, "title": uid, "type": "custom:" + kind})
        conn.execute("INSERT INTO rating_criteria (uid, name, weight, kinds_json, position) VALUES ('r1', 'Story', 1, ?, 1)", (json.dumps(["custom:k1", "film", "custom:k4"]),))
        conn.commit()

        migrations_library.custom_kinds_to_builtin(conn)
        migrations_library.custom_kinds_to_builtin(conn)  # safe twice

        types = dict(conn.execute("SELECT uid, type FROM citations WHERE uid IN ('c1','c2','c3','c4','c5')").fetchall())
        assert types == {"c1": "film", "c2": "manga", "c3": "game", "c4": "custom:k4", "c5": "game"}
        assert [r[0] for r in conn.execute("SELECT uid FROM media_kinds ORDER BY uid")] == ["k4"]
        assert sorted(json.loads(conn.execute("SELECT kinds_json FROM rating_criteria WHERE uid = 'r1'").fetchone()[0])) == ["custom:k4", "film"]


def test_names_are_matched_whole_not_guessed():
    assert migrations_library.closest_builtin("TV shows") == "tv"
    assert migrations_library.closest_builtin("light-novels") == "book"
    assert migrations_library.closest_builtin("Music", "listen") == ""
    assert migrations_library.closest_builtin("Book club notes") == ""
