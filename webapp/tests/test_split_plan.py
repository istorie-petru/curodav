"""The dry run of a split for Sound, Plack and Pineart (src/apps/split_plan.py): rows copied and compared, files counted and
planned as renames, the hub's joints listed, and nothing changed."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest

from src import db
from src.apps import split_plan


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def hub(tmp_path):
    path = tmp_path / "curodav.sqlite"
    with db.connect(path) as conn:
        conn.executemany("INSERT INTO music_tracks (path, added_at) VALUES (?, '2026-12-01')", [("A/one.flac",), ("A/two.flac",)])
        conn.execute("INSERT INTO art_items (hash, file, added_at, updated_at) VALUES ('h1', 'h1.jpg', '2026-12-01', '2026-12-01')")
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    music = tmp_path / "libraries" / "Music" / "A"
    music.mkdir(parents=True)
    (music / "one.flac").write_bytes(b"one")
    (music / "two.flac").write_bytes(b"second")
    return path


def test_sound_rows_and_files_are_planned_and_nothing_changes(hub):
    before = _digest(hub)
    result = split_plan.dry_run(hub, "sound", checksums=True, progress=lambda _: None)
    assert result["ok"], result["problems"]
    tracks = result["tables"]["music_tracks"]
    assert (tracks["rows"], tracks["copied"], tracks["same"]) == (2, 2, True) and len(tracks["checksum"]) == 64
    music = result["files"][str(hub.parent / "libraries" / "Music")]
    assert (music["files"], music["bytes"]) == (2, 9) and len(music["checksum"]) == 64
    assert result["moves"] == [(str(hub.parent / "libraries" / "Music"), str(hub.parent / "apps" / "sound" / "files" / "admin"))]
    assert "explorer_music.py" in result["joints"]
    assert _digest(hub) == before and not (hub.parent / "apps").exists(), "a dry run changes nothing"
    assert (hub.parent / "libraries" / "Music" / "A" / "one.flac").read_bytes() == b"one"


def test_every_app_has_a_dry_run(hub):
    for name in split_plan.APPS:
        result = split_plan.dry_run(hub, name, progress=lambda _: None)
        assert result["app"] == name and result["tables"], name
        assert all(v["same"] for v in result["tables"].values()), name
    assert split_plan.dry_run(hub, "pineart", progress=lambda _: None)["tables"]["art_items"]["rows"] == 1


def test_a_full_place_or_a_finished_split_is_a_problem(hub):
    target = hub.parent / "apps" / "sound" / "files" / "admin"
    target.mkdir(parents=True)
    (target / "left.flac").write_bytes(b"x")
    (hub.parent / "apps" / "sound" / "split.json").write_text("{}")
    result = split_plan.dry_run(hub, "sound", progress=lambda _: None)
    assert not result["ok"] and any("not empty" in p for p in result["problems"]) and any("split already" in p for p in result["problems"])


def test_the_checksum_follows_the_rows_not_their_order(tmp_path):
    a, b = sqlite3.connect(tmp_path / "a.sqlite"), sqlite3.connect(tmp_path / "b.sqlite")
    for conn, rows in ((a, [(1, "x"), (2, "y")]), (b, [(2, "y"), (1, "x")])):
        conn.execute("CREATE TABLE t (id INTEGER, v TEXT)")
        conn.executemany("INSERT INTO t VALUES (?, ?)", rows)
    assert split_plan.table_checksum(a, "t") == split_plan.table_checksum(b, "t")
    b.execute("UPDATE t SET v = 'z' WHERE id = 1")
    assert split_plan.table_checksum(a, "t") != split_plan.table_checksum(b, "t")


def test_the_command_runs_only_as_a_dry_run(hub, capsys):
    assert split_plan.main(["sound", "--db", str(hub)]) == 2
    assert split_plan.main(["sound", "--dry-run", "--db", str(hub)]) == 0
    assert '"music_tracks"' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        split_plan.main(["captures", "--dry-run", "--db", str(hub)])
