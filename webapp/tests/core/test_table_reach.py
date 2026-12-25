"""Core rule (SP-1): a file never starts reading another app's tables by SQL. Today's joints are in table_reach.json; the list may
only shrink, so each app can leave the hub once its joints have become /api/v1 calls."""

from __future__ import annotations

import json
from pathlib import Path

from src import table_owners

KNOWN = Path(__file__).with_name("table_reach.json")


def test_no_file_reads_another_apps_tables_beyond_todays_joints():
    known = json.loads(KNOWN.read_text(encoding="utf-8"))
    new = {f: [t for t in tables if t not in known.get(f, [])] for f, tables in table_owners.reach().items()}
    new = {f: tables for f, tables in new.items() if tables}
    assert not new, f"these files read another app's tables; ask that app through /api/v1 instead: {new}"


def test_the_list_of_joints_only_shrinks():
    """A joint that is gone leaves the list, so it cannot come back unnoticed."""
    known, now = json.loads(KNOWN.read_text(encoding="utf-8")), table_owners.reach()
    gone = {f: [t for t in tables if t not in now.get(f, [])] for f, tables in known.items()}
    gone = {f: tables for f, tables in gone.items() if tables}
    assert not gone, f"take these out of {KNOWN.name}, they no longer read another app's tables: {gone}"


def test_the_scan_finds_sql_and_not_sentences(tmp_path):
    (tmp_path / "routers").mkdir()
    (tmp_path / "notes.py").write_text('"""Plays music_tracks from a list."""\nq = "SELECT path FROM music_tracks WHERE id = ?"\n')
    (tmp_path / "music_more.py").write_text('q = "SELECT path FROM music_tracks"\n')
    (tmp_path / "migrations_x.py").write_text('q = "ALTER TABLE art_items ADD COLUMN x"\nr = "CREATE TABLE IF NOT EXISTS art_tags (x)"\n')
    (tmp_path / "routers" / "pineart.py").write_text('q = "UPDATE music_plays SET n = 1"\n')
    assert table_owners.reach(tmp_path) == {"notes.py": ["music_tracks"], "routers/pineart.py": ["music_plays"]}
    assert table_owners.joints_of("sound", tmp_path) == {"notes.py": ["music_tracks"], "routers/pineart.py": ["music_plays"]}
    assert table_owners.joints_of("pineart", tmp_path) == {}


def test_every_app_with_files_owns_tables():
    assert set(table_owners.FILES) == set(table_owners.OWNERS) - {"hub"}
