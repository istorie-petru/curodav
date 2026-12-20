"""Backups that are known to restore (a weekly rehearsal), watched (old ones are a problem in the bell), copied to a second disk,
and a whole restore that really brings the notes back, files included."""

from __future__ import annotations

import gzip
import json
import os
import time
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from src import auto_backups, backup_watch, clock, db, main, notes_files, notifications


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
    conn.commit()


def _change(db_path, n):
    with db.connect(db_path) as conn:
        _note(conn, f"c{n}", f"Change {n}")


def _keys(found):
    return [w["key"] for w in found]


def test_a_rehearsal_restores_the_newest_backup_into_a_copy_and_counts_it(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    auto_backups.make(db_path, backups, "morning")
    with db.connect(db_path) as conn:
        _note(conn, "n2", "Hegel")
    result = backup_watch.rehearse(db_path, backups)
    assert result["ok"] and result["backup"] == "curodav-20261102-1005-morning.sqlite.gz"
    assert result["counts"]["Notes"] == {"then": 1, "now": 2}
    assert result["migrations"] == []
    assert backup_watch.state(backups)["rehearsal"]["ok"]


def test_a_damaged_backup_fails_its_rehearsal_and_says_so(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    path = auto_backups.make(db_path, backups, "morning")
    path.write_bytes(gzip.compress(b"SQLite format 3\x00" + b"\x00" * 300))
    result = backup_watch.rehearse(db_path, backups)
    assert not result["ok"] and result["detail"]
    assert "rehearsal" in _keys(backup_watch.warnings(backups))


def test_rehearsals_are_due_weekly_and_after_a_failure(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    assert not backup_watch.rehearsal_due(backups)  # nothing to rehearse yet
    auto_backups.make(db_path, backups, "morning")
    assert backup_watch.rehearsal_due(backups)
    backup_watch.rehearse(db_path, backups)
    _at("2026-11-04T18:00")
    _change(db_path, 1)
    auto_backups.make(db_path, backups, "evening")
    assert not backup_watch.rehearsal_due(backups)
    _at("2026-11-09T18:00")
    _change(db_path, 2)
    auto_backups.make(db_path, backups, "evening")
    assert backup_watch.rehearsal_due(backups)


def test_an_old_newest_backup_and_a_missed_rehearsal_are_warned_about_once_a_day(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    auto_backups.make(db_path, backups, "morning")
    assert backup_watch.warnings(backups) == []  # a fresh install has a day for its first rehearsal
    backup_watch.rehearse(db_path, backups)
    _at("2026-11-03T13:00")
    assert _keys(backup_watch.warnings(backups)) == ["old"]
    assert backup_watch.report_warnings(db_path, backups) == 1
    backup_watch.report_warnings(db_path, backups)
    with db.connect(db_path) as conn:
        titles = [r[0] for r in conn.execute("SELECT title FROM notifications WHERE kind = 'problem'")]
    assert titles == ["The newest backup is old"]
    _at("2026-11-11T09:00")
    assert _keys(backup_watch.warnings(backups)) == ["old", "unrehearsed"]


def test_the_second_disk_needs_its_marker_and_another_disk(paths, tmp_path, monkeypatch):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    auto_backups.make(db_path, backups, "morning")
    disk = tmp_path / "disk" / "curodav-backups"
    disk.mkdir(parents=True)
    assert "mounted" in backup_watch.disk_problem(backups, disk)
    (disk / backup_watch.MARKER).write_text("")
    assert "same disk" in backup_watch.disk_problem(backups, disk)
    monkeypatch.setattr(backup_watch, "_same_disk", lambda a, b: False)
    assert backup_watch.disk_problem(backups, disk) == ""


def test_backups_and_picture_files_are_copied_to_the_second_disk_and_kept_a_month(paths, tmp_path, monkeypatch):
    db_path, backups = paths
    monkeypatch.setattr(backup_watch, "_same_disk", lambda a, b: False)
    disk = tmp_path / "disk"
    disk.mkdir()
    (disk / backup_watch.MARKER).write_text("")
    backup_watch.set_disk(backups, disk)
    (backups / "files" / "Art").mkdir(parents=True)
    (backups / "files" / "Art" / "a.jpg").write_bytes(b"jpg")
    for day in range(1, 21):
        for hour in ("10:00", "18:00"):
            _at(f"2026-11-{day:02d}T{hour}")
            _change(db_path, f"{day}{hour}")
            auto_backups.make(db_path, backups, "morning" if hour == "10:00" else "evening")
            result = backup_watch.copy_to_disk(db_path, backups)
            assert result["ok"]
    assert (disk / "files" / "Art" / "a.jpg").read_bytes() == b"jpg"
    kept = {p.name for p in (disk / "snapshots").glob("*.gz")}
    main = {e["name"] for e in auto_backups.list_backups(backups)}
    assert main <= kept and len(kept) == 7 * 2 + 13  # the second disk: all of the last week, then one a day
    assert len(main) == 4 + 13 + 1  # the data's disk: all of the last two days, one a day for two weeks, then the week before
    _at("2026-11-20T19:00")
    assert "disk" not in _keys(backup_watch.warnings(backups))
    _at("2026-11-23T19:00")
    assert "disk" in _keys(backup_watch.warnings(backups))


def test_an_unmounted_second_disk_gets_nothing_written(paths, tmp_path):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    auto_backups.make(db_path, backups, "morning")
    disk = tmp_path / "mnt" / "usb" / "curodav-backups"
    backup_watch.set_disk(backups, disk)
    result = backup_watch.copy_to_disk(db_path, backups)
    assert not result["ok"] and "mounted" in result["detail"]
    assert not disk.exists()


def test_the_state_outlives_a_restore(paths):
    db_path, backups = paths
    _at("2026-11-02T10:05")
    name = auto_backups.make(db_path, backups, "morning").name
    backup_watch.rehearse(db_path, backups)
    auto_backups.restore_all(db_path, backups, name)
    assert json.loads((backups / backup_watch.STATE).read_text())["rehearsal"]["ok"]


# A whole restore with notes as files

@pytest.fixture
def client(monkeypatch, tmp_path):
    for name, value in {"CC_DB_PATH": str(tmp_path / "c.sqlite"), "CC_BACKUP_DIR": str(tmp_path / "bk"), "CC_SKIP_AUTH": "1",
                        "CC_FILES_DIR": str(tmp_path / "files")}.items():
        monkeypatch.setenv(name, value)
    with TestClient(main.create_app()) as c:
        c.notes = tmp_path / "files" / "Collections" / "Notes"
        c.db, c.backups = tmp_path / "c.sqlite", tmp_path / "bk"
        yield c


def _text(client, uid):
    with db.connect(client.db) as conn:
        content = db.get_notebook_document_content(conn, uid)
    return content and content["blocks"][0]["data"]["text"]


def test_restoring_everything_brings_the_notes_back_into_their_files(client):
    with db.connect(client.db) as conn:
        _note(conn, "n1", "Plato", "Old words")
        _note(conn, "n2", "Aristotle", "Kept words")
        notes_files.sync(conn)
    plato, aristotle = client.notes / "Unfiled" / "Plato.md", client.notes / "Unfiled" / "Aristotle.md"
    assert "Old words" in plato.read_text()
    name = auto_backups.make(client.db, client.backups, "manual").name
    plato.write_text(plato.read_text().replace("Old words", "New words"), encoding="utf-8")
    later = time.time() + 5
    os.utime(plato, (later, later))
    aristotle.unlink()
    with db.connect(client.db) as conn:
        notes_files.sync(conn)
        assert notes_files._note_row(conn, "n2") is None
    assert _text(client, "n1") == "New words"

    auto_backups.restore_all(client.db, client.backups, name)

    assert _text(client, "n1") == "Old words" and "Old words" in plato.read_text()
    assert _text(client, "n2") == "Kept words" and aristotle.is_file()
    with db.connect(client.db) as conn:
        assert notes_files.sync(conn).get("read", 0) == 0  # the next pass leaves the restored notes alone


def test_settings_show_the_restore_check_and_rehearse_now_runs_it(client):
    auto_backups.make(client.db, client.backups, "manual")
    page = client.get("/settings/data-maintenance").text
    assert "Restore check" in page and "Second disk" in page and "curodav-ctl backup disk" in page
    resp = client.post("/settings/backups/rehearse", follow_redirects=False)
    assert resp.status_code == 303
    for _ in range(100):
        if backup_watch.state(client.backups).get("rehearsal") and not backup_watch.status(client.backups)["running"]:
            break
        time.sleep(0.05)
    assert backup_watch.state(client.backups)["rehearsal"]["ok"]
    with db.connect(client.db) as conn:
        assert notifications.summary(conn) is not None


# The server side

def test_curodav_ctl_has_the_backup_commands():
    import subprocess
    from pathlib import Path

    ctl = Path(__file__).resolve().parents[2] / "scripts" / "curodav-ctl"
    done = subprocess.run(["bash", str(ctl), "help"], capture_output=True, text=True, timeout=60)
    assert "backup rehearse" in done.stdout and "backup disk MOUNT_POINT" in done.stdout
    done = subprocess.run(["bash", str(ctl), "backup"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 2 and "backup rehearse" in done.stderr


def test_the_command_line_rehearses_and_reports(paths, monkeypatch, capsys):
    db_path, backups = paths
    monkeypatch.setenv("CC_DB_PATH", str(db_path))
    monkeypatch.setenv("CC_BACKUP_DIR", str(backups))
    _at("2026-11-02T10:05")
    auto_backups.make(db_path, backups, "morning")
    assert backup_watch.main(["rehearse"]) == 0
    assert "Rehearsal passed" in capsys.readouterr().out
    assert backup_watch.main(["copy"]) == 1  # no second disk yet
    assert backup_watch.main(["disk", str(backups.parent / "nowhere")]) == 1
    assert backup_watch.main(["status"]) == 0
    assert "Second disk: not set up" in capsys.readouterr().out


def test_a_deleted_pictures_copy_goes_once_no_kept_backup_can_name_it(tmp_path):
    from src import picture_backups

    db_path, backups = tmp_path / "cache.sqlite", tmp_path / "backups"
    art = tmp_path / "libraries" / "Art"
    art.mkdir(parents=True)
    for n in range(4):
        (art / f"p{n}.jpg").write_bytes(b"x" * (n + 1))
    picture_backups.mirror(db_path, backups, "mirror")
    (art / "p0.jpg").unlink()
    _at("2026-11-02T10:00")
    assert picture_backups.tidy(db_path, backups, "mirror", "2026-10-01") == 0  # older backups may still name it
    _at("2026-11-20T10:00")
    assert picture_backups.tidy(db_path, backups, "mirror", "2026-11-02") == 0
    assert picture_backups.tidy(db_path, backups, "mirror", "2026-11-03") == 1
    assert not (backups / "files" / "Art" / "p0.jpg").exists() and (backups / "files" / "Art" / "p1.jpg").exists()
    for n in range(1, 4):
        (art / f"p{n}.jpg").unlink()
    (art / "x.jpg").write_bytes(b"x")
    for n in range(4, 12):
        (backups / "files" / "Art" / f"p{n}.jpg").write_bytes(b"y")
    assert picture_backups.tidy(db_path, backups, "mirror", "2026-12-30") == 0  # most of a folder gone at once: left alone


# Storage

def test_storage_is_counted_by_part_with_hard_links_once(tmp_path):
    from src import storage_use

    base = tmp_path / "data"
    (base / "files" / "Collections" / "Music").mkdir(parents=True)
    (base / "files" / "Collections" / "Books" / ".stversions").mkdir(parents=True)
    (base / "libraries" / "Music").mkdir(parents=True)
    (base / "backups" / "snapshots").mkdir(parents=True)
    (base / "curodav.sqlite").write_bytes(b"d" * 10_000)
    (base / "files" / "Collections" / "Music" / "a.flac").write_bytes(b"m" * 50_000)
    os.link(base / "files" / "Collections" / "Music" / "a.flac", base / "libraries" / "Music" / "a.flac")
    (base / "files" / "Collections" / "Books" / ".stversions" / "old.pdf").write_bytes(b"t" * 20_000)
    (base / "backups" / "snapshots" / "curodav-20261101-1000-morning.sqlite.gz").write_bytes(b"b" * 30_000)
    (base / "backups" / "pre-update-5.7.0.sqlite").write_bytes(b"u" * 40_000)
    result = storage_use.count(base / "curodav.sqlite", base / "backups", base / "photo_cache")
    sizes = {p["key"]: p["files"] for p in result["parts"]}
    assert sizes["music"] == 1 and sizes["database"] == 1 and sizes["trash"] == 1 and sizes["backups"] == 2
    assert result["backups"]["copies"] > 0 and result["backups"]["updates"] > 0
    view = storage_use.view(result)
    slices = {s["key"]: s for s in view["slices"]}
    assert list(slices)[-1] == "free"  # one slice per app, biggest first, then other programs and free room
    apps = [s["bytes"] for s in view["slices"] if s["key"] not in ("others", "free")]
    assert apps == sorted(apps, reverse=True)
    assert "sound" in slices and "plack" not in slices and [b[0] for b in slices["backups"]["bits"]][:1] == ["database copies"]


def test_small_slices_stay_visible_and_big_ones_are_capped():
    from src import storage_use

    drawn = storage_use._drawn([1, 4_000, 900_000, 2_000])  # a tiny part, a big one, and 2 GB free of about a TB
    assert abs(sum(drawn) - 1) < 1e-9
    assert min(drawn) >= storage_use.SLICE_MIN - 1e-9 and max(drawn) <= storage_use.SLICE_MAX + 1e-9
    assert drawn[0] < drawn[3] < drawn[1] < drawn[2]  # still in order of size, and not all alike


def test_settings_show_the_storage_section(client):
    from src import storage_use

    storage_use.refresh(client.db, client.backups, client.db.parent / "photo_cache")
    page = client.get("/settings/data-maintenance").text
    assert 'id="storage"' in page and "storage-donut" in page and "storage-hatch" in page and "Database" in page
    assert client.post("/settings/storage/count", follow_redirects=False).status_code == 303
