"""The promise: nothing Curodav does by itself signs the user out. No start, update, migration, backup or restore changes the
session secret or anything else in secrets.json, and a browser that is signed in stays signed in."""

from __future__ import annotations

import sqlite3

from src import auth, auto_backups, backup_watch, db, main, migrations
from tests.trust.conftest import at, secrets_of, sign_in, signed_in


def test_a_backup_and_its_rehearsal_leave_the_secrets_alone(data):
    before = data.secrets.read_bytes()
    assert secrets_of(data)["auth_session_secret"]
    at("2026-11-02T10:00")
    auto_backups.make(data.db, data.backups, "morning")
    assert backup_watch.rehearse(data.db, data.backups)["ok"]
    assert data.secrets.read_bytes() == before


def test_a_backup_never_carries_the_secrets(data):
    path = auto_backups.make(data.db, data.backups, "manual")
    with auto_backups.opened(data.backups, path.name) as copy:
        text = "\n".join(copy.iterdump())
    for name, value in secrets_of(data).items():
        assert value not in text, name


def test_running_every_migration_again_leaves_the_secrets_alone(data):
    before = data.secrets.read_bytes()
    with sqlite3.connect(data.db) as conn:
        conn.execute("DELETE FROM schema_migrations")
    conn.close()
    migrations.dry_run(data.db)
    assert data.secrets.read_bytes() == before
    with db.connect(data.db) as conn:
        assert migrations.applied_numbers(conn) == migrations.known_numbers()
    assert data.secrets.read_bytes() == before


def test_a_restore_leaves_the_secrets_alone(data):
    before = data.secrets.read_bytes()
    name = auto_backups.make(data.db, data.backups, "manual").name
    auto_backups.restore_all(data.db, data.backups, name)
    assert data.secrets.read_bytes() == before


def test_a_backup_from_before_the_secrets_file_does_not_bring_its_old_secret_back(data):
    before = secrets_of(data)
    with data.conn() as conn:  # as a database of 4.x kept it
        db.set_app_meta(conn, auth.AUTH_SECRET_KEY, "an-old-secret")
        conn.execute("DELETE FROM schema_migrations WHERE number IN (31, 100)")
        conn.commit()
    name = auto_backups.make(data.db, data.backups, "manual").name
    auto_backups.restore_all(data.db, data.backups, name)
    assert secrets_of(data) == before


def test_a_browser_signed_in_before_the_backup_stays_signed_in_after_the_restore(app, data):
    sign_in(app)
    name = auto_backups.make(data.db, data.backups, "manual").name
    assert app.post(f"/settings/backups/{name}/restore").status_code == 303
    assert signed_in(app)


def test_a_browser_signed_in_after_the_backup_stays_signed_in_after_the_restore(app, data):
    name = auto_backups.make(data.db, data.backups, "manual").name
    sign_in(app)
    assert signed_in(app)
    assert app.post(f"/settings/backups/{name}/restore").status_code == 303
    assert signed_in(app)


def test_a_browser_signed_out_after_the_backup_stays_out_after_the_restore(app, data):
    sign_in(app)
    cookie = app.cookies.get(auth.SESSION_COOKIE)
    name = auto_backups.make(data.db, data.backups, "manual").name
    app.post("/logout")
    auto_backups.restore_all(data.db, data.backups, name)
    app.cookies.set(auth.SESSION_COOKIE, cookie)
    assert not signed_in(app)


def test_a_restart_keeps_the_browser_signed_in(app, data):
    from starlette.testclient import TestClient

    from tests.trust.conftest import BASE

    sign_in(app)
    with TestClient(main.create_app(), base_url=BASE, follow_redirects=False) as again:
        again.cookies.set(auth.SESSION_COOKIE, app.cookies.get(auth.SESSION_COOKIE))
        assert signed_in(again)
