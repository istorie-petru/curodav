"""Phones signed in to an app account: each gets its own bearer token, kept here only as a hash, for that account and that app's
phone API only (`/api/v1/<app>`). A person signs a phone in with their username and password (and their two-step code when it is
on), sees their phones in Settings and takes any of them off; signing out on the phone takes its own off. The admin, who has no
password here, pairs a phone through the hub as before, and a hub token is the admin's (signin.bearer_scopes).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import secrets
import sqlite3
from typing import Any

from ... import clock
from . import sessions

PREFIX = "cdvd_"  # tells a phone token of this app from the hub's tokens
MAX_DEVICES = 20


def _now() -> str:
    return clock.now().isoformat(timespec="seconds")


def schema(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS devices (id INTEGER PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                    name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, used_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_devices_account ON devices(account)")


def issue(conn: sqlite3.Connection, account_id: int, name: str) -> str:
    """A new phone token for the account; the oldest phones go when it has more than MAX_DEVICES."""
    token = PREFIX + secrets.token_urlsafe(32)
    name = " ".join(str(name or "").split())[:80] or "Phone"
    conn.execute("INSERT INTO devices (account, name, token_hash, created_at, used_at) VALUES (?, ?, ?, ?, ?)",
                 (account_id, name, sessions._hash(token), _now(), _now()))
    conn.execute("DELETE FROM devices WHERE account = ? AND id NOT IN (SELECT id FROM devices WHERE account = ? ORDER BY id DESC LIMIT ?)",
                 (account_id, account_id, MAX_DEVICES))
    conn.commit()
    return token


def account_of(conn: sqlite3.Connection, token: str) -> int | None:
    """The account a phone token opens, when the account is not turned off; notes the day it was last used."""
    if not token.startswith(PREFIX):
        return None
    row = conn.execute("SELECT d.id, d.account, d.used_at FROM devices d JOIN accounts a ON a.id = d.account WHERE d.token_hash = ? AND a.disabled = 0",
                       (sessions._hash(token),)).fetchone()
    if row is None:
        return None
    if row["used_at"][:10] != _now()[:10]:
        conn.execute("UPDATE devices SET used_at = ? WHERE id = ?", (_now(), row["id"]))
        conn.commit()
    return row["account"]


def listing(conn: sqlite3.Connection, account_id: int) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT id, name, created_at, used_at FROM devices WHERE account = ? ORDER BY used_at DESC, id DESC", (account_id,))]


def remove(conn: sqlite3.Connection, account_id: int, device_id: int) -> bool:
    gone = conn.execute("DELETE FROM devices WHERE id = ? AND account = ?", (device_id, account_id)).rowcount
    conn.commit()
    return bool(gone)


def sign_out(conn: sqlite3.Connection, token: str) -> None:
    conn.execute("DELETE FROM devices WHERE token_hash = ?", (sessions._hash(token),))
    conn.commit()


def remove_all(conn: sqlite3.Connection, account_id: int) -> None:
    conn.execute("DELETE FROM devices WHERE account = ?", (account_id,))
    conn.commit()
