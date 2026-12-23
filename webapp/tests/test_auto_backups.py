"""Automatic backups: made twice a day and at start, kept a week, compared with now, restored whole or one thing at a time."""

from __future__ import annotations

import gzip
import os
from datetime import datetime, timedelta, timezone

import pytest

from src import api_history, auto_backups, clock, db


@pytest.fixture()
def paths(tmp_path):
    db_path, backups = tmp_path / "cache.sqlite", tmp_path / "backups"
    with db.connect(db_path) as conn:
        _note(conn, "n1", "Kant")
    yield db_path, backups
    clock.set_override(None)


def _at(text: str) -> None:
    clock.set_override(datetime.fromisoformat(text).astimezone().astimezone(timezone.utc))


def _note(conn, uid, title, text="First"):
    db.upsert_notebook_document(conn, {"uid": uid, "title": title, "blocks": [
        {"id": "p1", "type": "paragraph", "data": {"text": text}}], "document_type": "full", "note_type": "",
        "created_at": "2026-10-01T10:00:00+00:00", "updated_at": clock.now().isoformat()})


def test_a_backup_is_a_complete_compressed_copy(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    path = auto_backups.make(db_path, backups, "morning")
    assert path.name == "curodav-20261102-1005-morning.sqlite.gz"
    with gzip.open(path) as f:
        assert f.read(16) == b"SQLite format 3\x00"


def test_daily_backups_are_due_after_their_time_and_only_once(paths):
    db_path, backups = paths
    _at("2026-11-02T09:59")
    assert auto_backups.due(backups) == []
    _at("2026-11-02T18:30")
    assert auto_backups.due(backups) == ["morning", "evening"]
    auto_backups.run_due(db_path, backups)
    assert auto_backups.due(backups) == []


def test_backups_are_kept_in_tiers_and_extra_start_backups_go(paths):
    db_path, backups = paths
    now = datetime(2026, 12, 20, 19, 0)
    entries = []
    for days in range(0, 400):  # two a day for 400 days
        for hour in (10, 18):
            at = now - timedelta(days=days)
            at = at.replace(hour=hour)
            entries.append({"name": f"{at:%Y%m%d-%H}", "kind": "morning", "at": at})
    entries += [{"name": f"s{i}", "kind": "start", "at": now - timedelta(minutes=i)} for i in range(7)]
    kept = auto_backups.keep(entries, now)
    recent = [e for e in entries if now - e["at"] < timedelta(days=2)]
    assert sum(1 for e in recent if e["name"] in kept and e["kind"] == "start") == auto_backups.KEEP_START
    assert all(e["name"] in kept for e in recent if e["kind"] != "start")
    days = {e["at"].date() for e in entries if e["name"] in kept and timedelta(days=2) <= now - e["at"] < timedelta(days=14)}
    assert len(days) == 12  # one a day
    assert len([e for e in entries if e["name"] in kept and now - e["at"] >= timedelta(days=365)]) == 0
    assert 35 < len(kept) < 42  # recent 4 + 5 starts, 12 daily, about 7 weekly, about 10 monthly


def test_an_unchanged_database_is_not_copied_again_but_counts_as_made(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    first = auto_backups.make(db_path, backups, "start")
    _at("2026-11-02T18:30")
    auto_backups.run_due(db_path, backups)
    assert [e["name"] for e in auto_backups.list_backups(backups)] == [first.name]
    assert auto_backups.due(backups) == []
    with db.connect(db_path) as conn:
        _note(conn, "n2", "Hegel")
    _at("2026-11-03T10:05")
    auto_backups.run_due(db_path, backups)
    assert len(auto_backups.list_backups(backups)) == 2
    assert auto_backups.make(db_path, backups, "manual").name.endswith("-manual.sqlite.gz")  # by hand: always made


def test_backups_that_take_too_much_room_are_thinned_oldest_first(paths, monkeypatch):
    db_path, backups = paths
    for day in range(1, 8):
        _at(f"2026-11-{day:02d}T10:00")
        with db.connect(db_path) as conn:
            _note(conn, f"d{day}", f"Day {day}")
        auto_backups.make(db_path, backups, "morning")
    names = [e["name"] for e in auto_backups.list_backups(backups)]
    monkeypatch.setattr(auto_backups, "space", lambda d: {"total": 100, "free": 100, "backups": 50 * len(auto_backups.list_backups(d)) // 7})
    removed = auto_backups.thin_for_space(backups)
    assert removed and removed[0] == names[-1]
    assert names[0] in [e["name"] for e in auto_backups.list_backups(backups)]  # the last two days stay


def test_a_disk_full_of_other_things_keeps_the_old_backups(paths, monkeypatch):
    db_path, backups = paths
    for day in range(1, 8):
        _at(f"2026-11-{day:02d}T10:00")
        auto_backups.make(db_path, backups, "manual")
    count = len(auto_backups.list_backups(backups))
    monkeypatch.setattr(auto_backups, "space", lambda d: {"total": 10 ** 12, "free": 10 ** 9, "backups": 10 ** 6})
    assert auto_backups.thin_for_space(backups) == [] and len(auto_backups.list_backups(backups)) == count


def test_the_timeline_shows_the_last_seven_days(paths):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    auto_backups.make(db_path, backups, "morning")
    days = auto_backups.timeline(backups)
    assert len(days) == 7 and days[0]["day"] == "2026-11-02" and days[0]["backups"][0]["kind"] == "morning"


def test_the_comparison_lists_notes_changed_since(paths):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    name = auto_backups.make(db_path, backups, "morning").name
    _at("2026-11-02T11:00")
    with db.connect(db_path) as conn:
        _note(conn, "n1", "Kant renamed")
        _note(conn, "n2", "New one")
        diff = auto_backups.compare(conn, backups, name)
    assert [n["title"] for n in diff["notes"]] == ["Kant"]
    notes = next(a for a in diff["areas"] if a["area"] == "Notes")
    assert (notes["then"], notes["now"]) == (1, 2)


def test_one_note_is_restored_and_that_can_be_undone(paths):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    name = auto_backups.make(db_path, backups, "morning").name
    with db.connect(db_path) as conn:
        _note(conn, "n1", "Kant renamed", "Second")
        _note(conn, "n2", "Kept")
        change = auto_backups.restore_one(conn, backups, name, "note", "n1")
        assert db.get_notebook_document(conn, "n1")["title"] == "Kant"
        assert db.get_notebook_document(conn, "n2") is not None
        api_history.undo(conn, change)
        assert db.get_notebook_document(conn, "n1")["title"] == "Kant renamed"


def test_restoring_everything_keeps_the_state_before(paths):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    name = auto_backups.make(db_path, backups, "morning").name
    with db.connect(db_path) as conn:
        _note(conn, "n2", "Written after")
    _at("2026-11-02T12:00")
    safety = auto_backups.restore_all(db_path, backups, name)
    with db.connect(db_path) as conn:
        assert db.get_notebook_document(conn, "n2") is None
    assert safety.name.endswith("-restore.sqlite.gz")


def test_a_name_that_is_not_a_backup_is_refused(paths):
    _db_path, backups = paths
    with pytest.raises(FileNotFoundError):
        with auto_backups.opened(backups, "../cache.sqlite"):
            pass


def test_a_backup_opened_again_is_not_unpacked_again(paths, monkeypatch):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    name = auto_backups.make(db_path, backups, "morning").name
    unpacked = []
    real = auto_backups.gzip.open
    monkeypatch.setattr(auto_backups.gzip, "open", lambda *a, **k: unpacked.append(a[0]) or real(*a, **k))
    for _ in range(2):
        with auto_backups.opened(backups, name) as old:
            assert old.execute("SELECT count(*) FROM notebook_documents").fetchone()[0] >= 0
    assert len(unpacked) == 1


def test_opened_backups_stay_unpacked_read_only_beside_the_backups_and_the_least_recent_goes(paths, monkeypatch):
    db_path, backups = paths
    names = []
    for i in range(3):
        _at(f"2026-11-0{i + 2}T10:00")
        with db.connect(db_path) as conn:
            _note(conn, f"m{i}", f"Kant {i}")
        names.append(auto_backups.make(db_path, backups, "morning").name)
    monkeypatch.setattr(auto_backups, "OPENED_KEEP", 2)
    for name in names:
        with auto_backups.opened(backups, name):
            pass
    kept = sorted((backups / f".opened-{os.getpid()}").glob("*.sqlite"))
    assert [k.name.split("-morning")[0] for k in kept] == [n.split("-morning")[0] for n in names[1:]]
    assert all(oct(k.stat().st_mode & 0o777) == "0o400" for k in kept)


def test_unpacked_backups_left_by_a_stopped_server_are_removed(paths):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    name = auto_backups.make(db_path, backups, "morning").name
    left = backups / ".opened-999999999"
    left.mkdir(parents=True)
    (left / "old.sqlite").write_bytes(b"x")
    (left / "old.sqlite").chmod(0o400)
    auto_backups._unpack_dirs.pop(backups, None)
    with auto_backups.opened(backups, name):
        pass
    assert not left.exists()


def test_a_new_scheduled_backup_is_unpacked_ahead(paths):
    db_path, backups = paths
    _at("2026-11-02T10:00")
    made = auto_backups.make(db_path, backups, "morning")
    auto_backups.unpack_ahead(made).join(10)
    assert list((backups / f".opened-{os.getpid()}").glob(made.name + "-*.sqlite"))
