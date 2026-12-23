"""The promise: an update tries its migrations on a copy first, and one that fails leaves the real data as it was."""

from __future__ import annotations

import sqlite3

import pytest

from src import db, migrations
from tests.trust.conftest import Data


def _everything(data: Data) -> dict[str, bytes]:
    """Every file of the install but SQLite's own scratch files."""
    return {p.relative_to(data.base).as_posix(): p.read_bytes() for p in sorted(data.base.rglob("*"))
            if p.is_file() and not p.name.endswith(("-wal", "-shm"))}


def _rows(data: Data) -> list[str]:
    conn = sqlite3.connect(data.db)
    try:
        return list(conn.iterdump())
    finally:
        conn.close()


def _with(monkeypatch, *extra: migrations.Migration) -> None:
    monkeypatch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS, *extra])


def _wipes_then_fails(conn) -> None:
    conn.execute("DELETE FROM tasks")
    conn.execute("DROP TABLE finance_accounts")
    raise ValueError("disk on fire")


def test_trying_an_update_changes_no_file_of_the_install(data):
    with sqlite3.connect(data.db) as conn:  # every migration is pending again, the ones that move files too
        conn.execute("DELETE FROM schema_migrations")
    conn.close()
    before = _everything(data)
    tried = migrations.dry_run(data.db)
    assert tried == [m.number for m in migrations.MIGRATIONS]
    assert _everything(data) == before


def test_a_failing_migration_is_found_on_the_copy_and_the_data_stays(data, monkeypatch, capsys):
    _with(monkeypatch, migrations.Migration(9000, "wipes and fails", _wipes_then_fails, destructive=True))
    before = _everything(data)
    with pytest.raises(migrations.MigrationError, match="disk on fire"):
        migrations.dry_run(data.db)
    assert migrations.main(["check", str(data.db)]) == 1, "curodav-ctl stops the update on this exit code"
    assert "disk on fire" in capsys.readouterr().err
    assert _everything(data) == before


def test_a_migration_that_fails_on_the_real_data_is_undone_and_a_copy_is_kept(data, monkeypatch):
    before = _rows(data)
    _with(monkeypatch, migrations.Migration(9000, "wipes and fails", _wipes_then_fails, destructive=True))
    with pytest.raises(migrations.MigrationError, match="disk on fire"):
        with db.connect(data.db):
            pass
    assert _rows(data) == before
    copies = [p for p in data.base.iterdir() if ".before-migration-9000-" in p.name]
    assert len(copies) == 1
    with sqlite3.connect(copies[0]) as kept:
        assert kept.execute("SELECT count(*) FROM tasks").fetchone()[0] == 3
    kept.close()


def test_an_older_version_refuses_newer_data_instead_of_changing_it(data):
    with sqlite3.connect(data.db) as conn:
        conn.execute("INSERT INTO schema_migrations (number, name, applied_at) VALUES (9999, 'from the future', 'x')")
    conn.close()
    before = _rows(data)
    with pytest.raises(migrations.MigrationError):
        migrations.dry_run(data.db)
    with pytest.raises(migrations.MigrationError):
        with db.connect(data.db):
            pass
    assert _rows(data) == before
