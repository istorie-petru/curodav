"""An app's own database: one SQLite file in its data folder, its numbered migrations and a small key-value table.

The kit's tables (accounts, sessions, meta, the hub's OAuth client) come first in every app's series; the app adds its own after
them. A migration runs once, in order, and is recorded in `app_migrations`; a failing one is rolled back and stops the start.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

from ... import clock

Migration = tuple[str, Callable[[sqlite3.Connection], None]]


def connect(path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def _kit_schema(conn: sqlite3.Connection) -> None:
    for sql in (
        """CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS accounts (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL DEFAULT '',
           folder TEXT NOT NULL UNIQUE, role TEXT NOT NULL DEFAULT 'member', password_hash TEXT NOT NULL DEFAULT '', recovery_hash TEXT NOT NULL DEFAULT '',
           setup_hash TEXT NOT NULL DEFAULT '', setup_expires TEXT NOT NULL DEFAULT '', totp_key TEXT NOT NULL DEFAULT '', totp_pending TEXT NOT NULL DEFAULT '',
           totp_last_step INTEGER NOT NULL DEFAULT 0, storage_limit INTEGER NOT NULL DEFAULT 0, language TEXT NOT NULL DEFAULT '',
           disabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
           created_at TEXT NOT NULL, expires_at TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS hub_clients (redirect_uri TEXT PRIMARY KEY, client_id TEXT NOT NULL)""",
    ):
        conn.execute(sql)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_account ON sessions(account)")


def _devices(conn: sqlite3.Connection) -> None:
    from . import devices

    devices.schema(conn)


KIT: list[Migration] = [("kit_001_accounts", _kit_schema), ("kit_002_devices", _devices)]


def migrate(conn: sqlite3.Connection, series: list[Migration]) -> list[str]:
    """Applies the kit's migrations and then `series`, each once; returns the keys applied now."""
    conn.execute("CREATE TABLE IF NOT EXISTS app_migrations (key TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    done = {r[0] for r in conn.execute("SELECT key FROM app_migrations")}
    applied = []
    for key, apply in [*KIT, *series]:
        if key in done:
            continue
        try:
            apply(conn)
            conn.execute("INSERT INTO app_migrations (key, applied_at) VALUES (?, ?)", (key, clock.now().isoformat()))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        applied.append(key)
    return applied


def get_meta(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    conn.commit()


def hub_client(conn: sqlite3.Connection, redirect_uri: str) -> str:
    """The client id the hub gave this app for "Sign in with Curodav" at this address, or ""."""
    row = conn.execute("SELECT client_id FROM hub_clients WHERE redirect_uri = ?", (redirect_uri,)).fetchone()
    return row[0] if row else ""


def save_hub_client(conn: sqlite3.Connection, redirect_uri: str, client_id: str) -> None:
    conn.execute("INSERT OR REPLACE INTO hub_clients (redirect_uri, client_id) VALUES (?, ?)", (redirect_uri, client_id))
    conn.commit()
