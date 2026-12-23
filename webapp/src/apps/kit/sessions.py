"""Who is signed in to an app: a random session token in a cookie scoped to the app's path, kept in the app's database only as a hash.

Between the password and the two-step code the browser holds a short signed note (`pending`) in a second cookie; it is signed with
a key kept in the app's database and can never pass as a session. A signed-in page calls /api/v1/<app> with a short signed token
(`web_token`) that names its session: it is good for WEB_AGE seconds and only while that session lives. Failed sign-ins are counted per address and per username, and
after LIMIT of them in WINDOW seconds every attempt is refused until the oldest ages out.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from datetime import timedelta

from ... import clock
from . import store

MAX_AGE = 60 * 60 * 24 * 30
PENDING_AGE = 5 * 60
LIMIT = 10
WINDOW = 15 * 60
WEB_AGE = 30 * 60
MEDIA_AGE = 2 * 60 * 60
WEB_PREFIX = "cdvw_"  # tells a page's token from a phone's (devices.PREFIX) and from the hub's
_failures: dict[str, list[float]] = {}
_lock = threading.Lock()


def cookie(app: str) -> str:
    return f"cdv_{app}"


def pending_cookie(app: str) -> str:
    return f"cdv_{app}_step"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start(conn: sqlite3.Connection, account_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = clock.now()
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now.isoformat(),))
    conn.execute("INSERT INTO sessions (token_hash, account, created_at, expires_at) VALUES (?, ?, ?, ?)",
                 (_hash(token), account_id, now.isoformat(), (now + timedelta(seconds=MAX_AGE)).isoformat()))
    conn.commit()
    return token


def account_of(conn: sqlite3.Connection, token: str | None) -> int | None:
    """The account a session token belongs to, when the session is live and the account not turned off."""
    if not token:
        return None
    row = conn.execute("SELECT s.account FROM sessions s JOIN accounts a ON a.id = s.account WHERE s.token_hash = ? AND s.expires_at > ? AND a.disabled = 0",
                       (_hash(token), clock.now().isoformat())).fetchone()
    return row[0] if row else None


def end(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))
        conn.commit()


def _key(conn: sqlite3.Connection) -> bytes:
    key = store.get_meta(conn, "pending_key")
    if not key:
        key = secrets.token_hex(32)
        store.set_meta(conn, "pending_key", key)
    return bytes.fromhex(key)


def pending(conn: sqlite3.Connection, account_id: int) -> str:
    """A note saying the password was right, good for PENDING_AGE seconds."""
    body = f"{account_id}.{int(clock.now().timestamp()) + PENDING_AGE}"
    return body + "." + hmac.new(_key(conn), body.encode(), hashlib.sha256).hexdigest()


def read_pending(conn: sqlite3.Connection, note: str | None) -> int | None:
    try:
        account, expires, mac = (note or "").split(".")
        good = hmac.compare_digest(mac, hmac.new(_key(conn), f"{account}.{expires}".encode(), hashlib.sha256).hexdigest())
        return int(account) if good and int(expires) > clock.now().timestamp() else None
    except ValueError:
        return None


def _web_mac(conn: sqlite3.Connection, body: str) -> str:
    return hmac.new(_key(conn), b"web." + body.encode(), hashlib.sha256).hexdigest()


def web_token(conn: sqlite3.Connection, session: str) -> dict[str, object]:
    """`{token, expires_in}` for the page of a live session. Nothing is stored, and the session itself is not touched."""
    body = f"{_hash(session)}.{int(clock.now().timestamp()) + WEB_AGE}"
    return {"token": f"{WEB_PREFIX}{body}.{_web_mac(conn, body)}", "expires_in": WEB_AGE}


def account_of_web(conn: sqlite3.Connection, token: str) -> tuple[int | None, bool]:
    """The account a page's token opens, while its session lives and the account is not turned off, and whether the token was made
    here (one that ran out, or whose session ended, is not a guess)."""
    try:
        session, expires, mac = token.removeprefix(WEB_PREFIX).split(".")
        if not hmac.compare_digest(mac.encode(), _web_mac(conn, f"{session}.{expires}").encode()):
            return None, False
        if int(expires) <= clock.now().timestamp():
            return None, True
    except ValueError:
        return None, False
    return _account_of_hash(conn, session), True


def media_secret(conn: sqlite3.Connection, session: str) -> str:
    """What the media cookie of a signed-in page holds (api_contract.media_cookie): the session's name and an end, signed so that it
    can pass neither as the sign-in nor as the page's token."""
    body = f"{_hash(session)}.{int(clock.now().timestamp()) + MEDIA_AGE}"
    return f"{body}.{_web_mac(conn, 'media.' + body)}"


def account_of_media(conn: sqlite3.Connection, secret: str) -> int | None:
    try:
        session, expires, mac = secret.split(".")
        if not hmac.compare_digest(mac.encode(), _web_mac(conn, f"media.{session}.{expires}").encode()) or int(expires) <= clock.now().timestamp():
            return None
    except ValueError:
        return None
    return _account_of_hash(conn, session)


def _account_of_hash(conn: sqlite3.Connection, session: str) -> int | None:
    row = conn.execute("SELECT s.account FROM sessions s JOIN accounts a ON a.id = s.account WHERE s.token_hash = ? AND s.expires_at > ? AND a.disabled = 0",
                       (session, clock.now().isoformat())).fetchone()
    return row[0] if row else None


def limited(*keys: str) -> bool:
    now = time.monotonic()
    with _lock:
        for key in keys:
            _failures[key] = [t for t in _failures.get(key, []) if now - t < WINDOW]
        return any(len(_failures[key]) >= LIMIT for key in keys)


def failed(*keys: str) -> None:
    now = time.monotonic()
    with _lock:
        for key in keys:
            _failures.setdefault(key, []).append(now)


def clear(*keys: str) -> None:
    with _lock:
        for key in keys:
            _failures.pop(key, None)


def reset_limits() -> None:
    with _lock:
        _failures.clear()
