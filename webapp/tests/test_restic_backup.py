"""Backups that keep only differences: what goes in, what stays out, when they run, what is said when they cannot, and restoring.
Most run on a stand-in for restic (fake_restic.py); the ones that need restic's own behaviour run where it is installed."""

from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import auto_backups, backup_watch, clock, db, main, restic_backup, storage_use

REAL = shutil.which("restic")


def stand_in(tmp_path: Path) -> str:
    """fake_restic.py as a program."""
    path = tmp_path / "bin" / "restic"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{Path(__file__).with_name("fake_restic.py")}" "$@"\n')
    path.chmod(0o755)
    return str(path)


@pytest.fixture(params=["stand-in", pytest.param("restic", marks=pytest.mark.skipif(not REAL, reason="restic is not installed here"))])
def program(request, tmp_path, monkeypatch) -> str:
    monkeypatch.setenv("CC_RESTIC_BIN", REAL if request.param == "restic" else stand_in(tmp_path))
    return request.param


@pytest.fixture
def place(tmp_path, monkeypatch):
    """A data folder with something of every kind, its backups folder and a second disk."""
    base, disk = tmp_path / "data [1]", tmp_path / "disk"  # a name restic would read as a pattern
    monkeypatch.delenv("CC_FILES_DIR", raising=False)
    monkeypatch.delenv("FAKE_RESTIC_FAIL", raising=False)
    files = {"files/Collections/Notes/Kant.md": "# Kant", "files/Collections/Books/Critique.epub": "book", "files/System/Bin/old.txt": "gone",
             "files/Collections/Notes/.stversions/Kant.md": "older", "libraries/Music/song.flac": "music", "libraries/PhotosCache/s.jpg": "small",
             "accounts.kdbx": "vault", "banners/b.jpg": "banner", "photo_cache/x.jpg": "cache", "secrets.json": json.dumps({"auth_session_secret": "keep me"}),
             "apps/captures/files/admin/p.jpg": "photo", "apps/captures/thumbs/p.jpg": "thumb", "cache.sqlite.before-migration-5-x": "copy",
             "book_search.sqlite": "index"}
    for name, text in files.items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    with db.connect(base / "cache.sqlite") as conn:
        conn.execute("INSERT INTO app_meta (key, value) VALUES ('mark', 'one')")
        conn.commit()
    captures = sqlite3.connect(base / "apps/captures/captures.sqlite")
    captures.execute("CREATE TABLE pictures (name TEXT)")
    captures.execute("INSERT INTO pictures VALUES ('p.jpg')")
    captures.commit()
    captures.close()
    disk.mkdir()
    (disk / backup_watch.MARKER).touch()
    monkeypatch.setattr(backup_watch, "_same_disk", lambda a, b: False)
    backups = base / "backups"
    backups.mkdir()
    yield base / "cache.sqlite", backups, disk
    clock.set_override(None)


def _set_up(place, second=True) -> str:
    db_path, backups, disk = place
    if second:
        backup_watch.set_disk(backups, disk)
    new, _ = restic_backup.set_up(db_path, backups)
    restic_backup.make_repositories(db_path, backups)
    return new


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def _at(text: str) -> None:
    clock.set_override(datetime.fromisoformat(text).astimezone().astimezone(timezone.utc))


def _keys(backups) -> list[str]:
    return [w["key"] for w in restic_backup.warnings(backups)]


def _calls(repo: Path, command: str) -> list[list[str]]:
    return [c for c in map(json.loads, (repo / "calls").read_text().splitlines()) if c[0] == command]


def test_the_second_disk_gets_everything_and_this_disk_what_is_small(program, place, tmp_path):
    db_path, backups, _ = place
    _set_up(place)
    made = restic_backup.snapshot(db_path, backups)
    assert {w: r["ok"] for w, r in made.items()} == {"local": True, "disk": True}, made
    small = {"cache.sqlite", "apps/captures/captures.sqlite", "files/Collections/Notes/Kant.md", "accounts.kdbx", "banners/b.jpg"}
    media = {"files/Collections/Books/Critique.epub", "libraries/Music/song.flac", "apps/captures/files/admin/p.jpg"}
    for where, expected in (("local", small), ("disk", small | media)):
        row = restic_backup.snapshots(db_path, backups, where)[0]
        _, target = restic_backup.restore(db_path, backups, row["id"], tmp_path / f"from {where}")
        assert _tree(target) == expected, where
    assert not (db_path.parent / restic_backup.STAGING).exists()


def test_a_snapshot_keeps_the_data_as_it_was_then(program, place, tmp_path):
    db_path, backups, _ = place
    _set_up(place, second=False)
    restic_backup.snapshot(db_path, backups)
    first = restic_backup.snapshots(db_path, backups, "local")[0]
    with db.connect(db_path) as conn:
        conn.execute("UPDATE app_meta SET value = 'two' WHERE key = 'mark'")
        conn.commit()
    (db_path.parent / "files/Collections/Notes/Kant.md").unlink()
    restic_backup.snapshot(db_path, backups)
    assert len(restic_backup.snapshots(db_path, backups, "local")) == 2
    _, target = restic_backup.restore(db_path, backups, first["short"], tmp_path / "back")
    old = sqlite3.connect(target / "cache.sqlite")
    assert old.execute("SELECT value FROM app_meta WHERE key = 'mark'").fetchone()[0] == "one"
    old.close()
    assert (target / "files/Collections/Notes/Kant.md").read_text() == "# Kant"


def test_files_kept_outside_the_data_folder_are_in_it_too(program, place, tmp_path, monkeypatch):
    db_path, backups, _ = place
    outside = tmp_path / "elsewhere"
    (outside / "Collections/Notes").mkdir(parents=True)
    (outside / "Collections/Notes/Hegel.md").write_text("# Hegel")
    monkeypatch.setenv("CC_FILES_DIR", str(outside))
    _set_up(place, second=False)
    assert restic_backup.snapshot(db_path, backups)["local"]["ok"]
    _, target = restic_backup.restore(db_path, backups, "latest", tmp_path / "back")
    assert "Hegel.md" in {Path(p).name for p in _tree(target)}


def test_setting_up_keeps_every_other_secret_and_shows_the_password_once(program, place, capsys):
    db_path, backups, _ = place
    secrets = db_path.parent / "secrets.json"
    assert restic_backup._setup_command(db_path, backups, False) == 0
    kept = json.loads(secrets.read_text())
    word = kept.pop(restic_backup.SECRET)
    assert kept == {"auth_session_secret": "keep me"} and secrets.stat().st_mode & 0o777 == 0o600
    assert len(word) > 30 and capsys.readouterr().out.count(word) == 1
    assert restic_backup._setup_command(db_path, backups, False) == 0
    assert word not in capsys.readouterr().out and restic_backup.password(db_path) == word


def test_setting_up_never_writes_over_secrets_it_cannot_read(program, place):
    db_path, backups, _ = place
    secrets = db_path.parent / "secrets.json"
    secrets.write_text("{half a file")
    with pytest.raises(restic_backup.ResticError):
        restic_backup.set_up(db_path, backups)
    assert secrets.read_text() == "{half a file"


def test_a_new_server_opens_the_old_backups_with_the_password_written_down(program, place):
    db_path, backups, _ = place
    word = _set_up(place)
    restic_backup.snapshot(db_path, backups)
    (db_path.parent / "secrets.json").write_text("{}")  # the server was lost and installed again
    with pytest.raises(restic_backup.ResticError, match="--existing"):
        restic_backup.set_up(db_path, backups)
    with pytest.raises(restic_backup.ResticError):
        restic_backup.set_up(db_path, backups, "not the password")
    assert restic_backup.password(db_path) == ""
    restic_backup.set_up(db_path, backups, word)
    assert len(restic_backup.snapshots(db_path, backups, "disk")) == 1


def test_a_restore_never_writes_into_live_data_or_over_anything(program, place, tmp_path):
    db_path, backups, _ = place
    _set_up(place, second=False)
    restic_backup.snapshot(db_path, backups)
    full = tmp_path / "full"
    full.mkdir()
    (full / "mine.txt").write_text("mine")
    before = _tree(db_path.parent / "files")
    for target in (db_path.parent, db_path.parent / "new", db_path.parent / "files", tmp_path, backups, full):
        with pytest.raises(restic_backup.ResticError):
            restic_backup.restore(db_path, backups, "latest", target)
    assert _tree(full) == {"mine.txt"} and _tree(db_path.parent / "files") == before and not (db_path.parent / "new").exists()
    row, target = restic_backup.restore(db_path, backups, "latest")
    assert target == backups / "restored" / row["short"] and (target / "cache.sqlite").is_file()
    with pytest.raises(restic_backup.ResticError):
        restic_backup.restore(db_path, backups, "--target=/", tmp_path / "x")


def test_the_rehearsal_tries_the_newest_snapshot_too_and_a_broken_one_fails_it(program, place):
    db_path, backups, disk = place
    _set_up(place)
    _at("2026-11-02T10:05")
    auto_backups.make(db_path, backups, "morning")
    assert "snapshots" not in backup_watch.rehearse(db_path, backups), "none was made yet"
    restic_backup.snapshot(db_path, backups)
    good = backup_watch.rehearse(db_path, backups)
    assert good["ok"] and [(s["where"], s["ok"]) for s in good["snapshots"]] == [("local", True), ("disk", True)], good
    broken = (disk / "restic").glob("snapshots/*/tree/database-copy/cache.sqlite" if program == "stand-in" else "data/*/*")
    for path in broken:
        path.chmod(0o600)
        path.write_bytes(b"\x55" * path.stat().st_size)
    bad = backup_watch.rehearse(db_path, backups)
    assert not bad["ok"] and "second disk" in bad["detail"], bad
    assert "rehearsal" in [w["key"] for w in backup_watch.warnings(backups)]


# On the stand-in alone: what is asked of restic, and what happens when it fails

@pytest.fixture
def fake(tmp_path, monkeypatch) -> str:
    monkeypatch.setenv("CC_RESTIC_BIN", stand_in(tmp_path))
    return "stand-in"


def test_old_snapshots_go_by_the_tiers_of_the_database_copies_and_room_is_given_back_weekly(fake, place):
    db_path, backups, disk = place
    _set_up(place)
    for day in ("02", "03", "09"):
        _at(f"2026-11-{day}T10:05")
        restic_backup.snapshot(db_path, backups)
    local, second = _calls(backups / "restic", "forget"), _calls(disk / "restic", "forget")
    assert local[0][-9:] == ["--keep-within", "2d", "--keep-daily", "14", "--keep-weekly", "9", "--keep-monthly", "12", "--prune"]
    assert second[0][-9:] == ["--keep-within", "7d", "--keep-daily", "30", "--keep-weekly", "9", "--keep-monthly", "24", "--prune"]
    assert ["--prune" in c for c in local] == [True, False, True]
    assert len(_calls(disk / "restic", "check")) == 2


def test_without_restic_or_a_password_the_other_backups_go_on(place, monkeypatch):
    db_path, backups, _ = place
    monkeypatch.setenv("CC_RESTIC_BIN", "")
    assert restic_backup.snapshot(db_path, backups) == {} and restic_backup.after_backup(db_path, backups) is None
    auto_backups.make(db_path, backups, "manual")
    backup_watch.after_backup(db_path, backups, "morning")
    assert backup_watch.state(backups)["rehearsal"]["ok"]
    status = backup_watch.status(backups)
    assert status["restic"] == {"installed": False, "set_up": False, "repos": [], "written_down": False} and status["warnings"] == []


def test_restic_gone_after_it_was_set_up_reaches_the_bell(fake, place, monkeypatch):
    db_path, backups, _ = place
    _at("2026-11-02T10:05")
    _set_up(place, second=False)
    restic_backup.snapshot(db_path, backups)
    monkeypatch.setattr(restic_backup, "binary", lambda: None)
    _at("2026-11-04T10:05")
    restic_backup.snapshot(db_path, backups)
    assert [(w["key"], w["body"]) for w in restic_backup.warnings(backups)] == [("restic-old-local", "restic is not installed any more")]


@pytest.mark.parametrize("command", ["backup", "forget", "unlock"])
def test_a_run_that_fails_is_told_when_the_last_good_one_gets_old(fake, place, monkeypatch, command):
    db_path, backups, _ = place
    _at("2026-11-02T10:05")
    _set_up(place)
    restic_backup.snapshot(db_path, backups)
    monkeypatch.setenv("FAKE_RESTIC_FAIL", command)
    if command == "forget":  # the snapshot itself was made, so nothing is old
        _at("2026-11-04T18:05")
        assert not restic_backup.snapshot(db_path, backups)["local"]["ok"]
        assert _keys(backups) == []
        return
    _at("2026-11-02T18:05")
    failed = restic_backup.snapshot(db_path, backups)
    assert not failed["local"]["ok"] and "the disk said no" in failed["local"]["detail"]
    assert _keys(backups) == []
    _at("2026-11-04T18:05")
    assert _keys(backups) == ["restic-old-local", "restic-old-disk"]
    assert not (db_path.parent / restic_backup.STAGING).exists()


def test_damage_found_by_the_weekly_check_is_told_at_once_and_looked_for_again_next_time(fake, place, monkeypatch):
    db_path, backups, _ = place
    _set_up(place, second=False)
    monkeypatch.setenv("FAKE_RESTIC_FAIL", "check")
    restic_backup.snapshot(db_path, backups)
    assert _keys(backups) == ["restic-damaged-local"]
    monkeypatch.delenv("FAKE_RESTIC_FAIL")
    restic_backup.snapshot(db_path, backups)
    assert _keys(backups) == []


def test_an_unmounted_second_disk_gets_nothing_and_the_other_still_runs(fake, place):
    db_path, backups, disk = place
    _set_up(place)
    (disk / backup_watch.MARKER).unlink()
    shutil.rmtree(disk / "restic")
    made = restic_backup.snapshot(db_path, backups)
    assert made["local"]["ok"] and not made["disk"]["ok"] and "mounted" in made["disk"]["detail"]
    assert not (disk / "restic").exists()


def test_a_damaged_live_database_makes_no_snapshot(fake, place):
    db_path, backups, _ = place
    _set_up(place, second=False)
    db_path.write_bytes(b"not a database" * 500)
    made = restic_backup.snapshot(db_path, backups)
    assert not made["local"]["ok"] and restic_backup.snapshots(db_path, backups, "local") == []


def test_two_runs_never_overlap(fake, place):
    db_path, backups, _ = place
    _set_up(place, second=False)
    with restic_backup.held(backups) as free:
        assert free and restic_backup.snapshot(db_path, backups) == {}
    assert restic_backup.snapshot(db_path, backups)["local"]["ok"]


def test_the_scheduler_makes_a_snapshot_after_each_of_its_backups(fake, place):
    db_path, backups, _ = place
    _set_up(place, second=False)
    restic_backup.after_backup(db_path, backups).join(60)
    assert len(restic_backup.snapshots(db_path, backups, "local")) == 1


def test_the_password_is_in_no_message_and_no_file_stays_behind(fake, place, monkeypatch, tmp_path):
    db_path, backups, _ = place
    word = _set_up(place, second=False)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(scratch))
    monkeypatch.setenv("FAKE_RESTIC_FAIL", "backup")
    restic_backup.snapshot(db_path, backups)
    assert list(scratch.iterdir()) == []
    assert word not in (backups / "watch.json").read_text() and word not in (backups / "restic" / "calls").read_text()


def test_the_command_line_answers(fake, place, monkeypatch, capsys, tmp_path):
    db_path, backups, _ = place
    monkeypatch.setenv("CC_DB_PATH", str(db_path))
    monkeypatch.setenv("CC_BACKUP_DIR", str(backups))
    assert restic_backup.main(["snapshots"]) == 1 and "backup setup" in capsys.readouterr().out
    assert restic_backup.main(["setup"]) == 0
    restic_backup.snapshot(db_path, backups)
    assert restic_backup.main(["snapshots"]) == 0
    short = restic_backup.snapshots(db_path, backups, "local")[0]["short"]
    assert short in capsys.readouterr().out
    assert restic_backup.main(["restore", short, "--to", str(tmp_path / "back")]) == 0
    assert (tmp_path / "back" / "cache.sqlite").is_file()
    assert restic_backup.main(["restore", "beefbeef"]) == 1 and restic_backup.main(["restore"]) == 2
    capsys.readouterr()
    backup_watch.main(["status"])
    assert "Differences-only backups on this disk: last snapshot" in capsys.readouterr().out


MEDIA = {"files/Collections/Books/Critique.epub", "libraries/Music/song.flac", "apps/captures/files/admin/p.jpg"}


def _disk_with(monkeypatch, total: int, free: int) -> None:
    monkeypatch.setattr(shutil, "disk_usage", lambda path: shutil._ntuple_diskusage(total, total - free, free))


def test_one_disk_needs_no_setup_and_holds_everything(program, place, tmp_path):
    db_path, backups, _ = place
    made = restic_backup.snapshot(db_path, backups)
    assert list(made) == ["local"] and made["local"]["ok"], made
    kept = json.loads((db_path.parent / "secrets.json").read_text())
    assert kept.pop(restic_backup.SECRET) and kept == {"auth_session_secret": "keep me"}
    _, target = restic_backup.restore(db_path, backups, "latest", tmp_path / "back")
    assert MEDIA < _tree(target)
    auto_backups.make(db_path, backups, "manual")
    assert backup_watch.rehearse(db_path, backups)["ok"]
    assert backup_watch.warnings(backups) == [], "one disk is nothing to warn about"


def test_media_without_room_are_left_out_and_the_rest_is_still_backed_up(program, place, tmp_path, monkeypatch):
    db_path, backups, _ = place
    gb = 1024 ** 3
    monkeypatch.setattr(restic_backup, "media_bytes", lambda path: 30 * gb)
    _disk_with(monkeypatch, 200 * gb, 45 * gb)  # 15 GB would be left, under a tenth of the disk
    made = restic_backup.snapshot(db_path, backups)["local"]
    assert made["ok"] and made["media_left_out"] and _keys(backups) == []
    row, target = restic_backup.restore(db_path, backups, "latest", tmp_path / "without")
    assert not row["media"] and not MEDIA & _tree(target) and "files/Collections/Notes/Kant.md" in _tree(target)
    _disk_with(monkeypatch, 200 * gb, 51 * gb)
    assert restic_backup.snapshot(db_path, backups)["local"]["media"]
    _disk_with(monkeypatch, 200 * gb, 21 * gb)  # they are stored now, so they need no more room
    made = restic_backup.snapshot(db_path, backups)["local"]
    assert made["media"] and not made["media_left_out"]


def test_a_small_disk_keeps_five_gigabytes_free(fake, place, monkeypatch):
    db_path, backups, _ = place
    gb = 1024 ** 3
    monkeypatch.setattr(restic_backup, "media_bytes", lambda path: 4 * gb)
    _disk_with(monkeypatch, 20 * gb, 8 * gb)
    assert restic_backup.snapshot(db_path, backups)["local"]["media_left_out"]


def test_with_a_second_disk_the_media_are_only_there(fake, place):
    db_path, backups, disk = place
    restic_backup.snapshot(db_path, backups)
    backup_watch.set_disk(backups, disk)
    made = restic_backup.snapshot(db_path, backups)
    assert (made["local"]["media"], made["local"]["media_left_out"], made["disk"]["media"]) == (False, False, True)


def test_the_size_of_the_media_counts_no_thumbnails_or_older_versions(place):
    db_path, _, _ = place
    (db_path.parent / "files/Collections/Books/.stversions").mkdir()
    (db_path.parent / "files/Collections/Books/.stversions/old.epub").write_text("x" * 999)
    assert restic_backup.media_bytes(db_path) == len("book" + "music" + "photo")


def test_backups_of_an_earlier_server_are_not_written_over_by_themselves(fake, place):
    db_path, backups, _ = place
    restic_backup.snapshot(db_path, backups)
    (db_path.parent / "secrets.json").write_text("{}")
    made = restic_backup.snapshot(db_path, backups)
    assert not made["local"]["ok"] and "--existing" in made["local"]["detail"]
    assert restic_backup.password(db_path) == ""


def _reminders(db_path) -> int:
    with db.connect(db_path, reuse_schema=True) as conn:
        return conn.execute("SELECT count(*) FROM notifications WHERE key LIKE 'backup-password:%'").fetchone()[0]


def test_the_bell_reminds_weekly_until_the_password_is_written_down(fake, place):
    db_path, backups, _ = place
    _at("2026-11-02T10:05")
    restic_backup.remind(db_path, backups)
    assert _reminders(db_path) == 0, "there is no password yet"
    restic_backup.snapshot(db_path, backups)
    for day, expected in (("02", 1), ("04", 1), ("09", 2)):
        _at(f"2026-11-{day}T10:05")
        restic_backup.remind(db_path, backups)
        assert _reminders(db_path) == expected
    with db.connect(db_path, reuse_schema=True) as conn:
        restic_backup.mark_written_down(conn, backups)
    _at("2026-11-23T10:05")
    restic_backup.remind(db_path, backups)
    assert _reminders(db_path) == 0


def test_settings_show_them_and_storage_counts_them_under_backups(place, tmp_path, monkeypatch):
    db_path, backups, _ = place
    for name, value in {"CC_DB_PATH": db_path, "CC_BACKUP_DIR": backups, "CC_SKIP_AUTH": "1"}.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(auto_backups, "start_scheduler", lambda *a: threading.Event())  # the app's own backups would run in between
    with TestClient(main.create_app()) as client:
        page = client.get("/settings/backups").text
        assert "They need restic" in page and "One disk: protects against mistakes" in page and "Backup password" not in page
        monkeypatch.setenv("CC_RESTIC_BIN", stand_in(tmp_path))
        assert "They start with the next backup" in client.get("/settings/backups").text
        restic_backup.snapshot(db_path, backups)
        page = client.get("/settings/backups").text
        assert "last snapshot" in page and "Not written down yet" in page and "not enough room" not in page
        restic_backup._note(backups, "local", media_left_out=True)
        assert "are not in them: not enough room" in client.get("/settings/backups").text
    assert storage_use.count(db_path, backups, db_path.parent / "photo_cache")["backups"]["restic"] > 0


def _note_called(db_path, uid: str, title: str) -> None:
    with db.connect(db_path, reuse_schema=True) as conn:
        db.upsert_notebook_document(conn, {"uid": uid, "title": title, "blocks": [{"id": "p1", "type": "paragraph", "data": {"text": title}}],
                                           "document_type": "full", "note_type": "", "created_at": "2026-10-01T10:00:00+00:00",
                                           "updated_at": clock.now().isoformat()})


def _title(db_path, uid: str):
    with db.connect(db_path, reuse_schema=True) as conn:
        return (db.get_notebook_document(conn, uid) or {}).get("title")


@pytest.fixture
def pages(fake, place, monkeypatch):
    """Settings on the place, the app's own scheduler kept still."""
    db_path, backups, _ = place
    for name, value in {"CC_DB_PATH": db_path, "CC_BACKUP_DIR": backups, "CC_SKIP_AUTH": "1"}.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.setattr(auto_backups, "start_scheduler", lambda *a: threading.Event())
    with TestClient(main.create_app()) as client:
        yield client


def test_settings_list_the_snapshots_and_bring_one_note_back_from_one(pages, place):
    db_path, backups, _ = place
    _note_called(db_path, "n1", "Kant")
    restic_backup.snapshot(db_path, backups)
    _note_called(db_path, "n1", "Kant renamed")
    row = restic_backup.snapshots(db_path, backups, "local")[0]
    listed = pages.get("/settings/backups/snapshots").text
    assert f"/settings/backups/snapshots/{row['id']}" in listed and "On this disk" in listed and row["size"] > 0
    window = pages.get(f"/settings/backups/snapshots/{row['id']}").text
    assert "Kant" in window and "changed since" in window and "Put into a folder" in window
    assert pages.post(f"/settings/backups/snapshots/{row['id']}/note", data={"uid": "n1"}, follow_redirects=False).status_code == 303
    assert _title(db_path, "n1") == "Kant"
    assert pages.get("/settings/backups/snapshots/latest").status_code == 404, "only a snapshot's own id"


def test_a_whole_snapshot_restores_the_database_and_keeps_the_state_before(pages, place):
    db_path, backups, _ = place
    restic_backup.snapshot(db_path, backups)
    _note_called(db_path, "n2", "Written after")
    before = len(auto_backups.list_backups(backups))
    sid = restic_backup.snapshots(db_path, backups, "local")[0]["id"]
    answer = pages.post(f"/settings/backups/snapshots/{sid}/restore", follow_redirects=False)
    assert answer.status_code == 303 and "error" not in answer.headers["location"]
    assert _title(db_path, "n2") is None
    assert len(auto_backups.list_backups(backups)) == before + 1 and auto_backups.list_backups(backups)[0]["kind"] == "restore"
    assert json.loads((db_path.parent / "secrets.json").read_text())["auth_session_secret"] == "keep me", "sign-ins stay"


def test_a_snapshot_put_into_a_folder_never_touches_the_live_data(pages, place):
    db_path, backups, _ = place
    restic_backup.snapshot(db_path, backups)
    row = restic_backup.snapshots(db_path, backups, "local")[0]
    _note_called(db_path, "n3", "After")
    assert pages.post(f"/settings/backups/snapshots/{row['id']}/folder", follow_redirects=False).status_code == 303
    for _ in range(200):
        if restic_backup._to_folder.acquire(blocking=False):
            restic_backup._to_folder.release()
            break
        time.sleep(0.05)
    target = backups / "restored" / row["short"]
    assert (target / "cache.sqlite").is_file() and "files/Collections/Notes/Kant.md" in _tree(target)
    assert _title(db_path, "n3") == "After"
    with db.connect(db_path, reuse_schema=True) as conn:
        assert str(target) in conn.execute("SELECT group_concat(message) FROM processes WHERE ref = 'backup:snapshot-folder'").fetchone()[0]


def test_back_up_now_on_the_server_waits_for_the_copy_and_the_snapshot(fake, place, monkeypatch, capsys):
    db_path, backups, _ = place
    monkeypatch.setenv("CC_DB_PATH", str(db_path))
    monkeypatch.setenv("CC_BACKUP_DIR", str(backups))
    assert restic_backup.main(["now"]) == 0
    out = capsys.readouterr().out
    assert "Backed up the database" in out and "Snapshot on this disk" in out
    assert auto_backups.list_backups(backups)[0]["kind"] == "manual" and len(restic_backup.snapshots(db_path, backups, "local")) == 1


def test_storage_backups_and_data_are_three_pages_and_old_links_find_them(pages):
    tabs = pages.get("/settings/backups").text
    for url in ("/settings/storage", "/settings/backups", "/settings/data-maintenance", "/settings/logs"):
        assert f'href="{url}"' in tabs
    storage = pages.get("/settings/storage").text
    assert "/settings/storage/count" in storage and "Restore check" not in storage
    data = pages.get("/settings/data-maintenance").text
    assert "Restore check" not in data and "Export" in data and 'href="/export/data.json"' in data
    assert pages.get("/settings/backups").status_code == 200


def _captures(db_path) -> list[str]:
    conn = sqlite3.connect(db_path.parent / "apps/captures/captures.sqlite")
    try:
        return [r[0] for r in conn.execute("SELECT name FROM pictures ORDER BY name")]
    finally:
        conn.close()


@pytest.fixture
def held_paths(monkeypatch) -> list:
    from contextlib import contextmanager

    from src import syncthing_hold

    seen: list = []

    @contextmanager
    def hold(conn, paths, reason):
        seen.append([Path(p) for p in paths])
        yield None

    monkeypatch.setattr(syncthing_hold, "hold", hold)
    return seen


def test_a_whole_snapshot_goes_back_over_the_live_data_with_now_kept_first(program, place, held_paths):
    db_path, backups, _ = place
    base = db_path.parent
    _note_called(db_path, "n1", "Kant")
    sid = restic_backup.snapshot(db_path, backups)["local"]["snapshot"]
    (base / "files/Collections/Notes/Kant.md").write_text("# Kant, broken")
    (base / "files/Collections/Notes/New.md").write_text("# Written since")
    (base / "banners/b.jpg").unlink()
    _note_called(db_path, "n2", "Note since")
    conn = sqlite3.connect(base / "apps/captures/captures.sqlite")
    conn.execute("DELETE FROM pictures")
    conn.commit()
    conn.close()
    (base / "secrets.json").write_text(json.dumps({"auth_session_secret": "now", restic_backup.SECRET: restic_backup.password(db_path)}))
    before = len(restic_backup.snapshots(db_path, backups, "local"))

    done = restic_backup.put_back(db_path, backups, sid)

    assert (base / "files/Collections/Notes/Kant.md").read_text() == "# Kant"
    assert (base / "banners/b.jpg").read_text() == "banner"
    assert (base / "files/Collections/Notes/New.md").read_text() == "# Written since", "nothing made since is deleted"
    assert _title(db_path, "n2") is None and _title(db_path, "n1") == "Kant"
    assert _captures(db_path) == ["p.jpg"]
    assert json.loads((base / "secrets.json").read_text())["auth_session_secret"] == "now", "who is signed in stays"
    assert len(restic_backup.snapshots(db_path, backups, "local")) == before + 1, "now was kept as a snapshot first"
    assert done["safety"].endswith("-restore.sqlite.gz") and done["written"] >= 3
    assert held_paths and base.resolve() in held_paths[0], "syncing waits while files go back"
    assert not list((backups / "restored").glob("*-put-back-*")), "the unpacked snapshot is gone afterwards"


def test_nothing_changes_when_the_snapshot_of_now_cannot_be_made(fake, place, monkeypatch, held_paths):
    db_path, backups, _ = place
    sid = restic_backup.snapshot(db_path, backups)["local"]["snapshot"]
    (db_path.parent / "files/Collections/Notes/Kant.md").write_text("# Kant, today")
    monkeypatch.setenv("FAKE_RESTIC_FAIL", "backup")
    with pytest.raises(restic_backup.ResticError, match="Nothing was changed"):
        restic_backup.put_back(db_path, backups, sid)
    assert (db_path.parent / "files/Collections/Notes/Kant.md").read_text() == "# Kant, today" and not held_paths


def test_a_link_in_the_live_tree_is_never_written_through(fake, place, tmp_path, held_paths):
    db_path, backups, _ = place
    sid = restic_backup.snapshot(db_path, backups)["local"]["snapshot"]
    elsewhere = tmp_path / "elsewhere.md"
    elsewhere.write_text("someone else's")
    kant = db_path.parent / "files/Collections/Notes/Kant.md"
    kant.unlink()
    kant.symlink_to(elsewhere)
    restic_backup.put_back(db_path, backups, sid)
    assert elsewhere.read_text() == "someone else's" and kant.is_symlink()


def test_settings_put_a_snapshot_back_in_the_background_and_say_so(pages, place, held_paths):
    db_path, backups, _ = place
    sid = restic_backup.snapshot(db_path, backups)["local"]["snapshot"]
    (db_path.parent / "files/Collections/Notes/Kant.md").write_text("# changed")
    full = restic_backup.snapshots(db_path, backups, "local")[0]["id"]
    window = pages.get(f"/settings/backups/snapshots/{full}").text
    assert f"/settings/backups/snapshots/{full}/put-back" in window and "Only the database" in window
    assert pages.post(f"/settings/backups/snapshots/{full}/put-back", follow_redirects=False).status_code == 303
    for _ in range(400):
        if restic_backup._live.acquire(blocking=False):
            restic_backup._live.release()
            break
        time.sleep(0.05)
    assert (db_path.parent / "files/Collections/Notes/Kant.md").read_text() == "# Kant"
    with db.connect(db_path, reuse_schema=True) as conn:
        assert "is back" in conn.execute("SELECT group_concat(message) FROM processes WHERE ref = 'backup:snapshot-put-back'").fetchone()[0]
    assert sid
