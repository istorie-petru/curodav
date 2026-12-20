"""Two-step sign-in: a one-time code from an authenticator app (TOTP, RFC 6238) after the password.

The key, the hashes of the ten backup codes and the last time step used live in secrets.json beside the database
(secret_store), so a backup or export of the database never carries them. The key is kept readable because the code is
worked out from it; a backup code is kept only as a hash and works once.

Turning it on is two calls: `start` makes a key that waits until `confirm` sees a correct code from it, so a mistyped QR
scan can never lock the owner out. Turning it on or off never ends a session.

Between the password and the code, the login page keeps a short-lived signed note (`pending_token`) in its own cookie.
It is signed with a key derived from the session secret, so it can never pass as a session cookie.
Feature document: curodav-notes/documentation/canon.md (Sign-in).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from . import auth, secret_store

KEY = "auth_totp_secret"
PENDING_KEY = "auth_totp_pending"
BACKUP_KEY = "auth_totp_backup"
LAST_STEP_KEY = "auth_totp_last_step"
KEYS = (KEY, PENDING_KEY, BACKUP_KEY, LAST_STEP_KEY)

PERIOD = 30
DIGITS = 6
DRIFT_STEPS = 1  # one step either side: a phone clock 30 seconds off still signs in
BACKUP_COUNT = 10
ISSUER = "Curodav"

PENDING_COOKIE = "curodav_two_step"
PENDING_MAX_AGE_SECONDS = 5 * 60

_BACKUP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def is_on(conn) -> bool:
    return bool(secret_store.get(conn, KEY))


def _code_at(key: bytes, step: int) -> str:
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(value).zfill(DIGITS)


def _key_bytes(encoded: str) -> bytes:
    return base64.b32decode(encoded + "=" * (-len(encoded) % 8))


def code_now(encoded_key: str, at: float | None = None) -> str:
    """The code an authenticator shows for this key now (tests and the setup window use it)."""
    return _code_at(_key_bytes(encoded_key), int((time.time() if at is None else at) // PERIOD))


def _matching_step(encoded_key: str, code: str, at: float | None = None) -> int | None:
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    key = _key_bytes(encoded_key)
    now_step = int((time.time() if at is None else at) // PERIOD)
    found = None
    for step in range(now_step - DRIFT_STEPS, now_step + DRIFT_STEPS + 1):
        if hmac.compare_digest(_code_at(key, step), code):
            found = step
    return found


def _normal_backup(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch.isalnum())


def _hash_backup(code: str) -> str:
    return hashlib.sha256(_normal_backup(code).encode("ascii")).hexdigest()


def new_backup_codes(conn) -> list[str]:
    """Ten fresh backup codes (the old ones stop working); returned once, stored only as hashes."""
    codes = ["".join(secrets.choice(_BACKUP_ALPHABET) for _ in range(10)) for _ in range(BACKUP_COUNT)]
    secret_store.put(conn, BACKUP_KEY, json.dumps([_hash_backup(c) for c in codes]))
    return [f"{c[:5]}-{c[5:]}" for c in codes]


SHOW_CODES_FOR_SECONDS = 5 * 60
_shown: dict[str, object] = {}


def keep_shown_codes(codes: list[str]) -> None:
    """Holds freshly made backup codes in memory until the window that shows them once takes them."""
    _shown.clear()
    _shown.update({"codes": codes, "at": time.time()})


def take_shown_codes() -> list[str] | None:
    codes, at = _shown.pop("codes", None), _shown.pop("at", 0.0)
    return codes if codes and time.time() - at <= SHOW_CODES_FOR_SECONDS else None


def backup_codes_left(conn) -> int:
    try:
        return len(json.loads(secret_store.get(conn, BACKUP_KEY) or "[]"))
    except ValueError:
        return 0


def start(conn) -> str:
    """A new key waiting for its first correct code; replaces any earlier one still waiting."""
    key = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
    secret_store.put(conn, PENDING_KEY, key)
    return key


def pending_key(conn) -> str | None:
    return secret_store.get(conn, PENDING_KEY)


def otpauth_link(key: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account or 'Curodav'}", safe=":@")
    query = urlencode({"secret": key, "issuer": ISSUER, "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD})
    return f"otpauth://totp/{label}?{query}"


def confirm(conn, code: str, at: float | None = None) -> list[str] | None:
    """Turns two-step sign-in on when `code` matches the waiting key; returns the backup codes, or None for a wrong code."""
    key = pending_key(conn)
    if not key:
        return None
    step = _matching_step(key, code, at)
    if step is None:
        return None
    secret_store.put(conn, KEY, key)
    secret_store.put(conn, LAST_STEP_KEY, str(step))
    secret_store.remove(conn, PENDING_KEY)
    return new_backup_codes(conn)


def turn_off(conn) -> None:
    for key in KEYS:
        secret_store.remove(conn, key)


def check(conn, code: str, at: float | None = None) -> bool:
    """Whether `code` is a current authenticator code not used before, or an unused backup code (which is then spent)."""
    key = secret_store.get(conn, KEY)
    if not key:
        return True
    step = _matching_step(key, code, at)
    if step is not None:
        last = secret_store.get(conn, LAST_STEP_KEY)
        if last and last.lstrip("-").isdigit() and step <= int(last):
            return False  # each code signs in once, even within its 30 seconds
        secret_store.put(conn, LAST_STEP_KEY, str(step))
        return True
    return _spend_backup(conn, code)


def _spend_backup(conn, code: str) -> bool:
    normal = _normal_backup(code)
    if len(normal) != 10:
        return False
    try:
        hashes = json.loads(secret_store.get(conn, BACKUP_KEY) or "[]")
    except ValueError:
        return False
    wanted = _hash_backup(normal)
    match = next((h for h in hashes if hmac.compare_digest(h, wanted)), None)
    if match is None:
        return False
    hashes.remove(match)
    secret_store.put(conn, BACKUP_KEY, json.dumps(hashes))
    return True


def _pending_secret(session_secret: str) -> str:
    return hmac.new(session_secret.encode("utf-8"), b"curodav two-step pending", hashlib.sha256).hexdigest()


def pending_token(session_secret: str, username: str) -> str:
    """The cookie value that carries a correct password over to the code page for five minutes."""
    return auth.make_session_token(_pending_secret(session_secret), username, max_age=PENDING_MAX_AGE_SECONDS)


def read_pending(session_secret: str, token: str | None) -> str | None:
    return auth.read_session_token(_pending_secret(session_secret), token)
