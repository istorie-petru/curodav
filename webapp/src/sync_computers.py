"""Computers paired in person for folder sync (canon 5.1, roadmap FS-8; plan of 2026-12-23, "sealed shut").

Locks, all of which must pass:
1. Pairing only in person: `pair` answers only on the home network (never through the Cloudflare tunnel, which always adds
   Cf-Connecting-Ip), needs a one-time code shown on the server's own Settings page (10 minutes, used once) and the account
   password. Too many failures from one address are dropped like failed logins.
2. Device key: the computer makes its own Ed25519 key; only the public half comes here. Nothing secret is ever stored on the
   server and no bearer token exists that could be stolen or replayed.
3. Whitelist: every call is signed over a fresh, single-use challenge, the method, the path and the body's hash. A key that
   is not on the list, a reused or stale challenge, or a bad signature gets the same plain 404 as a missing page.
4. Watch and cut: a call from a new address rings the bell; "Remove" in Settings cuts a computer at once (its Syncthing
   device goes too).
5. Least access: a computer lists the folders it may sync; Music, Books, Films and Pineart are read-only for it.

One code connects everything (FS-16, canon 5.2): the same pairing also gives the computer its own API connection for tasks,
calendar, contacts and music (`token_uid` on its record), so nobody makes a token by hand. Remove here, revoking that
connection under Connections, or Disconnect on the computer (`leave`) ends both at once.

TOTP joins lock 1 once SV-6 lands.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import threading
import time
from typing import Any

COMPUTERS_META = "sync_computers"  # {id: {name, public_key, syncthing_id, folders, created, last_seen, last_ip, places}}
CODE_META = "sync_pair_code"  # {"hash", "expires"}
CODE_MINUTES = 10
CHALLENGE_S = 60
READ_ONLY = {"music", "calibre", "videos", "pineart"}
# The computer's own API connection: what Curodav for GNOME reads and changes besides folder sync.
DESKTOP_SCOPES = "read:calendar write:calendar read:contacts write:contacts read:media write:media read:notes"
TUNNEL_HEADERS = ("cf-connecting-ip", "cf-ray", "cf-ipcountry", "cf-visitor", "x-forwarded-for", "forwarded", "x-real-ip")

_challenges: dict[str, float] = {}
_shown: dict[str, Any] = {}
_lock = threading.Lock()


class Refused(Exception):
    """Any failure: the router answers the plain 404 of a missing page, whatever the reason."""


# ---------------------------------------------------------------- the list
def computers(conn) -> dict[str, dict[str, Any]]:
    from . import db

    try:
        return json.loads(db.get_app_meta(conn, COMPUTERS_META) or "{}")
    except ValueError:
        return {}


def _save(conn, value: dict) -> None:
    from . import db

    db.set_app_meta(conn, COMPUTERS_META, json.dumps(value))


def remove(conn, computer_id: str) -> dict | None:
    """Cuts a computer at once: off the list, its API connection revoked and its Syncthing device unpaired."""
    from . import access_tokens
    from . import syncthing_service as st

    value = computers(conn)
    gone = value.pop(computer_id, None)
    _save(conn, value)
    if gone and gone.get("token_uid"):
        access_tokens.revoke_token(conn, gone["token_uid"])
    if gone and gone.get("syncthing_id"):
        try:
            st.remove_device(conn, gone["syncthing_id"])
        except st.SyncthingError:
            pass
    return gone


def of_token(conn, token_uid: str) -> str | None:
    """The computer an API connection belongs to, or None."""
    return next((k for k, v in computers(conn).items() if token_uid and v.get("token_uid") == token_uid), None)


def token_uids(conn) -> set[str]:
    return {v["token_uid"] for v in computers(conn).values() if v.get("token_uid")}


# ---------------------------------------------------------------- lock 1: in person, at home
def new_code(conn) -> str:
    """A one-time pairing code for the Settings page (10 minutes, used once). Only its hash is kept."""
    from . import db

    code = f"{secrets.randbelow(10**8):08d}"
    expires = time.time() + 60 * CODE_MINUTES
    db.set_app_meta(conn, CODE_META, json.dumps({"hash": _hash(code), "expires": expires}))
    with _lock:
        _shown.update(code=code, expires=expires)
    return code


def shown_code() -> dict[str, Any] | None:
    """The code the Settings page shows while it is fresh and unused: kept in memory only (the database has its hash), so it
    never travels in a URL or sits in the browser's history. {"code": "1234 5678", "minutes": n} or None."""
    with _lock:
        code, expires = _shown.get("code"), _shown.get("expires", 0)
    if not code or expires < time.time():
        return None
    return {"code": f"{code[:4]} {code[4:]}", "minutes": max(1, round((expires - time.time()) / 60))}


def _hash(code: str) -> str:
    return hashlib.sha256(("curodav-pair:" + code.replace(" ", "").replace("-", "")).encode()).hexdigest()


def _take_code(conn, code: str) -> bool:
    from . import db

    try:
        stored = json.loads(db.get_app_meta(conn, CODE_META) or "{}")
    except ValueError:
        return False
    if not stored or stored.get("expires", 0) < time.time() or not hmac.compare_digest(stored.get("hash", ""), _hash(code or "")):
        return False
    db.set_app_meta(conn, CODE_META, "{}")  # used once
    with _lock:
        _shown.clear()
    return True


def at_home(request) -> bool:
    """True only for a call straight from the home network: a private or loopback address and none of the headers a tunnel or
    proxy adds (Cloudflare's tunnel reaches the app from 127.0.0.1 too, but always with Cf-Connecting-Ip)."""
    if any(request.headers.get(h) for h in TUNNEL_HEADERS):
        return False
    host = request.client.host if request.client else ""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback


def _public_key(value: str) -> bytes:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    raw = base64.b64decode(value or "", validate=True)
    Ed25519PublicKey.from_public_bytes(raw)  # raises on anything that is not an Ed25519 key
    return raw


def pair(conn, settings, request, body: dict[str, Any]) -> dict[str, Any]:
    """Pairs a computer: home network, a fresh code, the password, its public key and its Syncthing device id. Answers with
    its own API connection too (shown this once; only its hash is kept)."""
    from . import access_tokens, auth
    from . import syncthing_service as st

    ip = auth.client_ip(request)
    if not at_home(request) or auth.login_rate_limited(ip):
        raise Refused
    username = (auth.get_persisted_credentials(conn) or (settings.auth_username, ""))[0]
    ok_password = auth.verify_credentials(settings, username, str(body.get("password") or ""), conn)
    ok_code = _take_code(conn, str(body.get("code") or ""))
    if not (ok_password and ok_code):
        auth.record_failed_login(ip)
        raise Refused
    try:
        key = _public_key(str(body.get("public_key") or ""))
    except Exception as exc:  # noqa: BLE001  a bad key is refused like the rest
        raise Refused from exc
    syncthing_id = str(body.get("syncthing_id") or "").strip().upper()
    from .routers.api_sync import DEVICE_ID

    if not DEVICE_ID.match(syncthing_id):
        raise Refused
    auth.clear_login_attempts(ip)
    computer_id = "pc-" + secrets.token_hex(6)
    name = str(body.get("name") or "Computer").strip()[:80] or "Computer"
    for old in [k for k, v in computers(conn).items() if v.get("syncthing_id") == syncthing_id]:
        remove(conn, old)  # the same computer connecting again: its old entry and connection go, never two of it
    token_uid, token = access_tokens.create_personal_token(conn, f"Curodav on {name}"[:80], DESKTOP_SCOPES)
    value = computers(conn)
    value[computer_id] = {"name": name, "token_uid": token_uid, "public_key": base64.b64encode(key).decode(), "syncthing_id": syncthing_id,
                          "folders": sorted({str(k) for k in body.get("folders") or []} & {*st.TARGETS, "home"}) or [],
                          "created": int(time.time()), "last_seen": 0, "last_ip": ip, "places": [ip]}
    _save(conn, value)
    if not st.running(conn):
        st.start(conn, settings.db_path)
    st.accept_device(conn, syncthing_id, name)
    from . import notifications

    notifications.notify(conn, "reminder", f"{name} is connected", "Paired in person on your home network. Remove it in Settings, Connections if that was not you.",
                         url="/settings/connections", key=f"sync-paired-{computer_id}")
    out = st.status(conn, settings.db_path)
    return {"computer_id": computer_id, "server_syncthing_id": out.get("device_id") or "", "sync_port": st.sync_port(), "token": token}


# ---------------------------------------------------------------- lock 3: signed fresh challenges
def challenge() -> str:
    """A fresh challenge for anyone who asks (it says nothing about who is paired); valid once, for a minute."""
    nonce = secrets.token_urlsafe(24)
    now = time.time()
    with _lock:
        for k in [k for k, t in _challenges.items() if now - t > CHALLENGE_S]:
            del _challenges[k]
        if len(_challenges) > 10000:
            _challenges.clear()
        _challenges[nonce] = now
    return nonce


def signed_path(request) -> str:
    """The path and the query string exactly as sent: a signature covers both, so neither can be changed on the way."""
    query = request.url.query
    return request.url.path + ("?" + query if query else "")


def signed_message(nonce: str, method: str, path: str, body: bytes) -> bytes:
    return "\n".join([nonce, method.upper(), path, hashlib.sha256(body or b"").hexdigest()]).encode()


FAIL_MAX, FAIL_WINDOW_S = 10, 900
_failures: dict[str, list[float]] = {}


def failure_key(request) -> str:
    """Whose failures: through the tunnel every caller reaches the app from 127.0.0.1, so the address Cloudflare saw counts
    there; at home the caller's own address. Kept apart from web sign-in, so a stranger's tries never lock you out of it."""
    host = request.client.host if request.client else "unknown"
    if host in ("127.0.0.1", "::1"):  # only the tunnel (cloudflared on this machine) may say who the caller is
        return request.headers.get("cf-connecting-ip") or host
    return host


def refused_too_often(key: str) -> bool:
    now = time.time()
    with _lock:
        recent = [t for t in _failures.get(key, []) if now - t < FAIL_WINDOW_S]
        _failures[key] = recent
    return len(recent) >= FAIL_MAX


def _failed(key: str) -> None:
    with _lock:
        _failures.setdefault(key, []).append(time.time())
        if len(_failures) > 10000:
            _failures.clear()


def reset_failures() -> None:
    """Tests: start each with a clean slate."""
    with _lock:
        _failures.clear()


def verify(conn, request, body: bytes) -> dict[str, Any]:
    """The paired computer that signed this request, or Refused. Headers: X-Curodav-Computer, X-Curodav-Challenge and
    X-Curodav-Signature (base64 Ed25519 over `signed_message`)."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    where = failure_key(request)
    if refused_too_often(where):
        raise Refused
    computer_id = request.headers.get("x-curodav-computer", "")
    nonce = request.headers.get("x-curodav-challenge", "")
    signature = request.headers.get("x-curodav-signature", "")
    with _lock:
        issued = _challenges.pop(nonce, None)  # single use, even when the rest fails
    record = computers(conn).get(computer_id)
    if not issued or time.time() - issued > CHALLENGE_S or not record:
        _failed(where)
        raise Refused
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(record["public_key"])).verify(
            base64.b64decode(signature, validate=True), signed_message(nonce, getattr(request, "method", "GET"), signed_path(request), body))
    except (InvalidSignature, ValueError, TypeError) as exc:
        _failed(where)
        raise Refused from exc
    _seen(conn, computer_id, request)
    return {"uid": "", "computer_id": computer_id, **record}


def _seen(conn, computer_id: str, request) -> None:
    from . import auth, notifications

    ip = auth.client_ip(request) if at_home(request) else (request.headers.get("cf-connecting-ip") or auth.client_ip(request))
    value = computers(conn)
    record = value.get(computer_id)
    if record is None:
        return
    record["last_seen"] = int(time.time())
    record["last_ip"] = ip
    places = record.setdefault("places", [])
    if ip not in places:
        places.append(ip)
        del places[:-20]
        notifications.notify(conn, "problem", f"{record['name']} synced from a new place", f"Address {ip}. If that was not you, remove it in Settings, Connections.",
                             url="/settings/connections", key=f"sync-place-{computer_id}-{ip}")
    _save(conn, value)


def may_sync(record: dict[str, Any], kind: str) -> bool:
    """Lock 5: only the folders listed for this computer; none when the list is empty."""
    return kind in (record.get("folders") or [])


def owns_folder(conn, record: dict[str, Any], folder_id: str) -> bool:
    """A computer sees and answers only for folders shared with its own Syncthing device."""
    from . import syncthing_service as st

    try:
        folder = st._call(conn, "GET", st._folder_url(folder_id)) or {}
    except st.SyncthingError:
        return False
    return any(d.get("deviceID") == record.get("syncthing_id") for d in folder.get("devices") or [])
