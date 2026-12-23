"""The promise: a backup that would not restore is found by the rehearsal, before it is needed, and the user is told."""

from __future__ import annotations

import gzip

import pytest

from src import auto_backups, backup_watch, migrations
from tests.trust.conftest import at


def _cut_short(raw: bytes) -> bytes:
    return raw[:len(raw) // 2]


def _changed_bytes(raw: bytes) -> bytes:
    middle = len(raw) // 2
    return raw[:middle] + bytes(b ^ 0xFF for b in raw[middle:middle + 64]) + raw[middle + 64:]


def _damaged_inside(raw: bytes) -> bytes:
    inside = bytearray(gzip.decompress(raw))
    inside[4096 * 3:4096 * 60] = b"\x55" * (4096 * 57)
    return gzip.compress(bytes(inside))


def _database_cut_short(raw: bytes) -> bytes:
    inside = gzip.decompress(raw)
    return gzip.compress(inside[:len(inside) // 2])


DAMAGE = {"cut short": _cut_short, "changed bytes": _changed_bytes, "damaged inside": _damaged_inside, "database cut short": _database_cut_short,
          "empty": lambda _raw: b"", "not a backup": lambda _raw: b"hello"}


def _problems(data) -> list[tuple[str, str]]:
    with data.conn() as conn:
        return [tuple(r) for r in conn.execute("SELECT title, body FROM notifications WHERE kind = 'problem'")]


def test_a_good_backup_passes_its_rehearsal_without_a_warning(data):
    at("2026-11-02T10:00")
    auto_backups.make(data.db, data.backups, "morning")
    result = backup_watch.rehearse_safely(data.db, data.backups)
    assert result["ok"], result["detail"]
    assert result["counts"]["Notes"]["then"] == 3 and result["counts"]["Tasks"]["then"] == 3
    assert backup_watch.warnings(data.backups) == [] and _problems(data) == []


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_damaged_backup_fails_its_rehearsal_and_the_user_is_told(data, damage):
    at("2026-11-02T10:00")
    path = auto_backups.make(data.db, data.backups, "morning")
    path.write_bytes(DAMAGE[damage](path.read_bytes()))
    result = backup_watch.rehearse(data.db, data.backups)
    assert not result["ok"] and result["detail"]
    assert "rehearsal" in [w["key"] for w in backup_watch.warnings(data.backups)]
    backup_watch.report_warnings(data.db, data.backups)
    assert "A backup did not restore" in [title for title, _ in _problems(data)]


def test_a_backup_this_version_cannot_start_on_fails_its_rehearsal(data, monkeypatch):
    at("2026-11-02T10:00")
    auto_backups.make(data.db, data.backups, "morning")

    def boom(_conn):
        raise ValueError("disk on fire")

    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, migrations.Migration(9000, "boom", boom)])
    result = backup_watch.rehearse(data.db, data.backups)
    assert not result["ok"] and "disk on fire" in result["detail"]


def test_a_rehearsal_leaves_the_backup_and_the_data_as_they_are(data):
    at("2026-11-02T10:00")
    path = auto_backups.make(data.db, data.backups, "morning")
    before = path.read_bytes(), data.db.read_bytes(), data.note_files(), data.secrets.read_bytes()
    backup_watch.rehearse(data.db, data.backups)
    assert (path.read_bytes(), data.db.read_bytes(), data.note_files(), data.secrets.read_bytes()) == before
