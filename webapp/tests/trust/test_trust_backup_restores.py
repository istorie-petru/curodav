"""The promise: a backup restores to the same data. Database rows, the notes' files, the vault and the pictures all come back as
they were, and a damaged backup never replaces good data. Losing this loses everything Curodav keeps."""

from __future__ import annotations

import gzip
import hashlib
import shutil
import sqlite3

import pytest

from src import auto_backups, backup_watch, captures, db, notes_files, restic_backup, vault_kdbx, vault_session
from tests.test_restic_backup import stand_in
from tests.trust.conftest import Data, at

# Not the user's data: search indexes, and what only says when something last ran or is listed on the disk now.
PASSING = {"perf_daily", "notifications", "processes", "login_sessions", "api_activity", "module_activity", "file_tree", "note_files"}


def rows(path) -> dict[str, list[str]]:
    conn = sqlite3.connect(path)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {t: sorted(repr(r) for r in conn.execute(f'SELECT * FROM "{t}"')) for t in tables
                if t not in PASSING and "_fts" not in t and not t.startswith("sqlite_") and t != "app_meta"}
    finally:
        conn.close()


def ruin(data: Data) -> None:
    """A bad day: rows changed, added and deleted, one note's file rewritten, one renamed and one gone."""
    with data.conn() as conn:
        conn.execute("UPDATE tasks SET title = 'overwritten'")
        for table in ("events", "citations", "finance_accounts"):
            assert conn.execute(f'DELETE FROM "{table}"').rowcount > 0, table
        conn.commit()
    first, second, third = sorted(data.notes.rglob("*.md"))[:3]
    first.write_text(first.read_text(encoding="utf-8") + "\nwritten after the backup\n", encoding="utf-8")
    second.rename(second.with_name("Renamed.md"))
    third.unlink()
    with data.conn() as conn:
        notes_files.sync(conn)


def test_a_restored_backup_holds_the_same_rows_in_every_table(data):
    at("2026-11-02T10:00")
    before = rows(data.db)
    assert all(before[t] for t in ("notebook_documents", "tasks", "events", "citations", "finance_accounts")), "there is data to lose"
    name = auto_backups.make(data.db, data.backups, "morning").name
    ruin(data)
    assert rows(data.db) != before
    auto_backups.restore_all(data.db, data.backups, name)
    after = rows(data.db)
    assert {t for t in before | after if before.get(t) != after.get(t)} == set()


def test_a_restored_backup_brings_every_note_back_into_its_file(data):
    at("2026-11-02T10:00")
    before = data.note_files()
    assert len(before) == 3
    name = auto_backups.make(data.db, data.backups, "morning").name
    ruin(data)
    auto_backups.restore_all(data.db, data.backups, name)
    after = data.note_files()
    assert sorted(after.values()) == sorted(before.values())


def test_a_note_written_after_the_backup_is_still_a_file_after_the_restore(data):
    at("2026-11-02T10:00")
    name = auto_backups.make(data.db, data.backups, "morning").name
    at("2026-11-02T11:00")
    data.note("late", "Written later", "Not in the backup")
    auto_backups.restore_all(data.db, data.backups, name)
    assert any("Not in the backup" in text for text in data.note_files().values())


def test_what_a_restore_replaced_can_itself_be_restored(data):
    at("2026-11-02T10:00")
    name = auto_backups.make(data.db, data.backups, "morning").name
    at("2026-11-02T11:00")
    data.note("late", "Written later", "Not in the backup")
    before = rows(data.db)
    safety = auto_backups.restore_all(data.db, data.backups, name)
    auto_backups.restore_all(data.db, data.backups, safety.name)
    assert rows(data.db)["tasks"] == before["tasks"]
    with data.conn() as conn:
        assert db.get_notebook_document(conn, "late")["title"] == "Written later"


def test_the_vault_is_untouched_by_a_restore_and_its_own_copy_opens(data, monkeypatch):
    monkeypatch.setattr(vault_kdbx, "DEFAULT_KDF", {"iterations": 2, "memory": 8 * 1024 * 1024, "parallelism": 1})
    vault_session.lock_all()
    name = auto_backups.make(data.db, data.backups, "manual").name
    with data.conn() as conn:
        token = vault_session.create(conn, "vault password", None)
        vault = vault_session.vault_path(conn)
        vault_session.save(conn, vault_session.current(conn, token))  # the first save keeps a copy of the file before it
        copies = vault_session.list_snapshots(conn)
        copy = vault_session.snapshot_path(conn, copies[0]["name"])
    kept = vault.read_bytes()
    auto_backups.restore_all(data.db, data.backups, name)
    assert vault.read_bytes() == kept
    key = vault_kdbx.composite_key("vault password")
    assert vault_kdbx.load(copy.read_bytes(), key) and vault_kdbx.load(kept, key)
    vault_session.lock_all()


def test_every_picture_has_an_identical_copy_beside_the_database_backup(data):
    for n in range(3):
        for folder in (data.art, data.base / "banners", captures.data_dir(data.db) / "files" / "2026"):
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"p{n}.jpg").write_bytes(bytes([n]) * 5000)
    auto_backups.make(data.db, data.backups, "manual")
    for source, name in ((data.art, "Art"), (data.base / "banners", "banners"), (captures.data_dir(data.db) / "files", "Photos")):
        def sums(root):
            return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}
        assert sums(source) and sums(data.backups / "files" / name) == sums(source), name


@pytest.mark.parametrize("damage", ["cut short", "bytes changed", "a broken database inside"])
def test_a_damaged_backup_never_replaces_good_data(data, damage):
    at("2026-11-02T10:00")
    path = auto_backups.make(data.db, data.backups, "morning")
    raw = path.read_bytes()
    if damage == "cut short":
        path.write_bytes(raw[:len(raw) // 2])
    elif damage == "bytes changed":
        middle = len(raw) // 2
        path.write_bytes(raw[:middle] + bytes(b ^ 0xFF for b in raw[middle:middle + 64]) + raw[middle + 64:])
    else:  # packed whole, but pages of the database inside are gone
        inside = bytearray(gzip.decompress(raw))
        inside[4096 * 3:4096 * 60] = b"\x55" * (4096 * 57)
        path.write_bytes(gzip.compress(bytes(inside)))
    before, notes = rows(data.db), data.note_files()
    with pytest.raises(auto_backups.BackupError):
        auto_backups.restore_all(data.db, data.backups, path.name)
    assert rows(data.db) == before and data.note_files() == notes


@pytest.mark.parametrize("restic", ["stand-in", "restic"])
def test_a_restic_snapshot_restores_the_same_data(data, tmp_path, monkeypatch, restic):
    """The same promise for a differences-only snapshot on the second disk: a whole data folder that is the one of then."""
    if restic == "restic" and not shutil.which("restic"):
        pytest.skip("restic is not installed here")
    monkeypatch.setenv("CC_RESTIC_BIN", shutil.which("restic") if restic == "restic" else stand_in(tmp_path))
    monkeypatch.setattr(backup_watch, "_same_disk", lambda a, b: False)
    monkeypatch.setattr(vault_kdbx, "DEFAULT_KDF", {"iterations": 2, "memory": 8 * 1024 * 1024, "parallelism": 1})
    vault_session.lock_all()
    with data.conn() as conn:
        vault_session.create(conn, "vault password", None)
        vault = vault_session.vault_path(conn)
    for folder in (data.art, data.base / "banners", captures.data_dir(data.db) / "files" / "admin"):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "p.jpg").write_bytes(b"picture" * 3000)
    disk = tmp_path / "disk"
    disk.mkdir()
    (disk / backup_watch.MARKER).touch()
    data.backups.mkdir(exist_ok=True)
    backup_watch.set_disk(data.backups, disk)
    restic_backup.set_up(data.db, data.backups)
    made = restic_backup.snapshot(data.db, data.backups)
    assert made["disk"]["ok"], made
    before, notes, kept = rows(data.db), data.note_files(), vault.read_bytes()
    pictures = {p.relative_to(data.base) for p in data.base.rglob("p.jpg") if not p.is_relative_to(data.backups)}
    assert len(notes) == 3 and len(pictures) == 3
    ruin(data)
    vault.write_bytes(b"ruined")
    snapshot = restic_backup.snapshots(data.db, data.backups, "disk")[0]["id"]
    _, target = restic_backup.restore(data.db, data.backups, snapshot, tmp_path / "back")
    assert rows(target / data.db.name) == before
    back = Data(target)
    assert back.note_files() == notes
    assert (target / vault.relative_to(data.base)).read_bytes() == kept
    assert all((target / p).read_bytes() == b"picture" * 3000 for p in pictures)
    assert not (target / "secrets.json").exists(), "a backup never carries the secrets"
    vault_session.lock_all()
