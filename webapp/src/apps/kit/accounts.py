"""Local accounts of an app (family, students): made by the app's admin, never by the person themself.

The admin makes an account with a username and gets a one-time setup code to hand over (valid SETUP_DAYS days). With it the
person chooses a password and is shown a recovery password once; the recovery password sets a new password when the old one is
forgotten, and is then replaced. Two-step sign-in (TOTP, the same codes as Curodav's own, src/two_step.py) is optional.
Passwords and recovery passwords are kept as Argon2id hashes, setup codes as SHA-256 (they are long and random).

The admin is the hub's owner and signs in only with "Sign in with Curodav" (`admin`); Curodav itself stays single-user.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import timedelta
from typing import Any

from ... import clock, two_step

SETUP_DAYS = 7
MIN_PASSWORD = 10
ADMIN_FOLDER = "admin"
_USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i: read aloud and typed from paper
ARGON = {"memory": 19456, "iterations": 2, "lanes": 1}  # OWASP's lowest Argon2id setting, light enough for a small server


class AccountError(ValueError):
    """A refusal to show the person as it is."""


def _now() -> str:
    return clock.now().isoformat()


def hash_password(password: str) -> str:
    """`argon2id$<memory KiB>$<iterations>$<lanes>$<salt-hex>$<hash-hex>`, the format Curodav's own login reads too."""
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

    salt = secrets.token_bytes(16)
    digest = Argon2id(salt=salt, length=32, iterations=ARGON["iterations"], lanes=ARGON["lanes"], memory_cost=ARGON["memory"]).derive(password.encode("utf-8"))
    return f"argon2id${ARGON['memory']}${ARGON['iterations']}${ARGON['lanes']}${salt.hex()}${digest.hex()}"


def check_password(password: str, encoded: str) -> bool:
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

    try:
        name, memory, iterations, lanes, salt_hex, hash_hex = encoded.split("$")
        if name != "argon2id":
            return False
        expected = bytes.fromhex(hash_hex)
        candidate = Argon2id(salt=bytes.fromhex(salt_hex), length=len(expected), iterations=int(iterations), lanes=int(lanes),
                             memory_cost=int(memory)).derive((password or "").encode("utf-8"))
    except (ValueError, TypeError, OverflowError, MemoryError):
        return False
    return hmac.compare_digest(candidate, expected)


_DUMMY = hash_password(secrets.token_hex(8))  # checked against when the username is unknown, so the answer takes as long


def _code(groups: int) -> str:
    return "-".join("".join(secrets.choice(_ALPHABET) for _ in range(5)) for _ in range(groups))


def _sha(text: str) -> str:
    return hashlib.sha256(re.sub(r"[^a-z0-9]", "", (text or "").lower()).encode()).hexdigest()


def _public(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {"id": row["id"], "username": row["username"], "name": row["name"] or row["username"], "folder": row["folder"], "role": row["role"],
            "admin": row["role"] == "admin", "two_step": bool(row["totp_key"]), "storage_limit": row["storage_limit"], "language": row["language"],
            "disabled": bool(row["disabled"]), "set_up": bool(row["password_hash"]) or row["role"] == "admin",
            "setup_waiting": bool(row["setup_hash"]), "setup_expires": row["setup_expires"], "created_at": row["created_at"]}


def get(conn: sqlite3.Connection, account_id: int) -> dict[str, Any]:
    found = _public(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())
    if found is None:
        raise KeyError(account_id)
    return found


def listing(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_public(r) for r in conn.execute("SELECT * FROM accounts ORDER BY role = 'admin' DESC, username COLLATE NOCASE")]


def admin(conn: sqlite3.Connection, name: str = "") -> dict[str, Any]:
    """The admin account, made the first time the hub's owner signs in (or by the split). There is exactly one."""
    row = conn.execute("SELECT * FROM accounts WHERE role = 'admin'").fetchone()
    if row is None:
        conn.execute("INSERT INTO accounts (username, name, folder, role, created_at, updated_at) VALUES ('admin', ?, ?, 'admin', ?, ?)",
                     (name[:80], ADMIN_FOLDER, _now(), _now()))
        conn.commit()
        row = conn.execute("SELECT * FROM accounts WHERE role = 'admin'").fetchone()
    elif name and name != row["name"]:
        conn.execute("UPDATE accounts SET name = ?, updated_at = ? WHERE id = ?", (name[:80], _now(), row["id"]))
        conn.commit()
    return _public(conn.execute("SELECT * FROM accounts WHERE id = ?", (row["id"],)).fetchone())


def create(conn: sqlite3.Connection, username: str, name: str = "", storage_limit: int = 0) -> tuple[dict[str, Any], str]:
    """A new account waiting for its person: (account, setup code). The code is shown once and never kept readable."""
    username = (username or "").strip().lower()
    if not _USERNAME.match(username) or username == "admin":
        raise AccountError("A username is 2 to 32 small letters, digits, dots, dashes or underscores")
    if conn.execute("SELECT 1 FROM accounts WHERE username = ? OR folder = ?", (username, username)).fetchone():
        raise AccountError("That username is taken")
    if not isinstance(storage_limit, int) or storage_limit < 0:
        raise AccountError("The storage limit is a number of bytes, or 0 for none")
    code = _code(3)
    expires = (clock.now() + timedelta(days=SETUP_DAYS)).isoformat()
    conn.execute("INSERT INTO accounts (username, name, folder, setup_hash, setup_expires, storage_limit, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (username, (name or "").strip()[:80], username, _sha(code), expires, storage_limit, _now(), _now()))
    conn.commit()
    return get(conn, conn.execute("SELECT id FROM accounts WHERE username = ?", (username,)).fetchone()[0]), code


def new_setup_code(conn: sqlite3.Connection, account_id: int) -> str:
    """A fresh setup code for an account whose person lost theirs or never used it; the old password stops working."""
    if get(conn, account_id)["admin"]:
        raise AccountError("The admin signs in with Curodav")
    code = _code(3)
    conn.execute("UPDATE accounts SET setup_hash = ?, setup_expires = ?, password_hash = '', recovery_hash = '', updated_at = ? WHERE id = ?",
                 (_sha(code), (clock.now() + timedelta(days=SETUP_DAYS)).isoformat(), _now(), account_id))
    conn.execute("DELETE FROM sessions WHERE account = ?", (account_id,))
    conn.commit()
    return code


def _check_new_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AccountError(f"Choose a password of at least {MIN_PASSWORD} characters")


def _set_password(conn: sqlite3.Connection, account_id: int, password: str) -> str:
    """Sets the password and a new recovery password, which is returned to be shown once."""
    _check_new_password(password)
    recovery = _code(4)
    conn.execute("UPDATE accounts SET password_hash = ?, recovery_hash = ?, setup_hash = '', setup_expires = '', updated_at = ? WHERE id = ?",
                 (hash_password(password), hash_password(_normal(recovery)), _now(), account_id))
    conn.commit()
    return recovery


def _normal(code: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (code or "").lower())


def finish_setup(conn: sqlite3.Connection, code: str, password: str) -> tuple[dict[str, Any], str]:
    """The person's first visit: the setup code and a password. Returns (account, recovery password)."""
    row = conn.execute("SELECT * FROM accounts WHERE setup_hash = ? AND setup_hash != '' AND disabled = 0", (_sha(code),)).fetchone()
    if row is None or row["setup_expires"] < _now():
        raise AccountError("This setup code is wrong or too old; ask for a new one")
    recovery = _set_password(conn, row["id"], password)
    return get(conn, row["id"]), recovery


def verify(conn: sqlite3.Connection, username: str, password: str) -> dict[str, Any] | None:
    """The account a username and password open, or None. The admin and accounts not set up yet have no password."""
    row = conn.execute("SELECT * FROM accounts WHERE username = ? AND disabled = 0", ((username or "").strip().lower(),)).fetchone()
    if row is None or not row["password_hash"]:
        check_password(password or "", _DUMMY)
        return None
    return _public(row) if check_password(password or "", row["password_hash"]) else None


def recover(conn: sqlite3.Connection, username: str, recovery: str, password: str) -> str:
    """A forgotten password: the recovery password sets a new one and is replaced; returns the new recovery password."""
    row = conn.execute("SELECT * FROM accounts WHERE username = ? AND disabled = 0", ((username or "").strip().lower(),)).fetchone()
    if row is None or not row["recovery_hash"] or not check_password(_normal(recovery), row["recovery_hash"]):
        if row is None:
            check_password("x", _DUMMY)
        raise AccountError("The username or the recovery password is wrong")
    new = _set_password(conn, row["id"], password)
    conn.execute("DELETE FROM sessions WHERE account = ?", (row["id"],))
    conn.commit()
    return new


def change_password(conn: sqlite3.Connection, account_id: int, current: str, password: str) -> str:
    row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None or not row["password_hash"] or not check_password(current, row["password_hash"]):
        raise AccountError("The current password is wrong")
    return _set_password(conn, account_id, password)


def change(conn: sqlite3.Connection, account_id: int, name: str | None = None, storage_limit: int | None = None, disabled: bool | None = None,
           language: str | None = None) -> dict[str, Any]:
    """What the admin changes about an account (name, storage limit, disabled), or the person about their own (name, language)."""
    account = get(conn, account_id)
    if name is not None:
        conn.execute("UPDATE accounts SET name = ? WHERE id = ?", (name.strip()[:80], account_id))
    if storage_limit is not None:
        if not isinstance(storage_limit, int) or storage_limit < 0:
            raise AccountError("The storage limit is a number of bytes, or 0 for none")
        conn.execute("UPDATE accounts SET storage_limit = ? WHERE id = ?", (storage_limit, account_id))
    if disabled is not None:
        if account["admin"] and disabled:
            raise AccountError("The admin account cannot be turned off")
        conn.execute("UPDATE accounts SET disabled = ? WHERE id = ?", (int(disabled), account_id))
        if disabled:
            conn.execute("DELETE FROM sessions WHERE account = ?", (account_id,))
    if language is not None:
        conn.execute("UPDATE accounts SET language = ? WHERE id = ?", (language if language in ("", "en", "ro") else "", account_id))
    conn.execute("UPDATE accounts SET updated_at = ? WHERE id = ?", (_now(), account_id))
    conn.commit()
    return get(conn, account_id)


# ---------------------------------------------------------------- two-step sign-in

def two_step_start(conn: sqlite3.Connection, account_id: int, issuer: str = "Curodav") -> tuple[str, str]:
    """A key that waits for a correct code before two-step turns on: (key, otpauth link for the QR code). `issuer` is what the
    authenticator app shows above the code, "Curodav Captures" for Captures."""
    account = get(conn, account_id)
    key = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    conn.execute("UPDATE accounts SET totp_pending = ? WHERE id = ?", (key, account_id))
    conn.commit()
    from urllib.parse import quote

    return key, f"otpauth://totp/{quote(issuer)}:{quote(account['username'])}?secret={key}&issuer={quote(issuer)}&digits=6&period=30"


def _step(key: str, code: str) -> int | None:
    return two_step._matching_step(key, code, clock.now().timestamp())


def two_step_confirm(conn: sqlite3.Connection, account_id: int, code: str) -> None:
    row = conn.execute("SELECT totp_pending FROM accounts WHERE id = ?", (account_id,)).fetchone()
    step = _step(row["totp_pending"], code) if row and row["totp_pending"] else None
    if step is None:
        raise AccountError("That code is not right; try the newest one")
    conn.execute("UPDATE accounts SET totp_key = totp_pending, totp_pending = '', totp_last_step = ? WHERE id = ?", (step, account_id))
    conn.commit()


def two_step_off(conn: sqlite3.Connection, account_id: int, code: str) -> None:
    if not check_code(conn, account_id, code):
        raise AccountError("That code is not right; try the newest one")
    conn.execute("UPDATE accounts SET totp_key = '', totp_pending = '', totp_last_step = 0 WHERE id = ?", (account_id,))
    conn.commit()


def check_code(conn: sqlite3.Connection, account_id: int, code: str) -> bool:
    """A code from the authenticator, each used once (a step no earlier than the last one used is refused)."""
    row = conn.execute("SELECT totp_key, totp_last_step FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None or not row["totp_key"]:
        return False
    step = _step(row["totp_key"], code)
    if step is None or step <= row["totp_last_step"]:
        return False
    conn.execute("UPDATE accounts SET totp_last_step = ? WHERE id = ?", (step, account_id))
    conn.commit()
    return True
