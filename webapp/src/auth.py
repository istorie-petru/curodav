"""Single-user authentication.

The app runs with NO login by default -- the exact behavior it has always
had (local dev, trusted networks; see deploy/README.md's security note).
Configure BOTH `CC_AUTH_USERNAME` and `CC_AUTH_PASSWORD` (webapp/src/
config.py) and every request except `/login` and `/static` requires a
signed session cookie proving the browser logged in with those
credentials.

Everything here is stdlib-only (`hmac`/`hashlib`/`secrets`/`base64`) -- the
session is a *stateless signed cookie*, not a server-side session table, so
there is no schema change and no new runtime dependency (the deployment
image's pinned dependency set stays untouched). The signing secret is
`CC_AUTH_SECRET` when set; otherwise it is auto-generated once and
persisted in `app_meta` (survives restarts; wipe that row or change
`CC_AUTH_SECRET` to force everyone to re-login).

The cookie carries `{"sub": <username>, "exp": <unix ts>}` base64-encoded
plus an HMAC-SHA256 signature over the payload. It is signed, not
encrypted -- a signed cookie is enough here because the payload is
non-sensitive (the username and an expiry), and signing is what prevents
forging a session. Cookie flags: `HttpOnly` (JS never needs to read it),
`SameSite=Lax` (CSRF-safe for a form POST on the same origin), `Path=/`
(every route), a `Max-Age` matching the token's own `exp`.

Requests that want JSON (the `/api/*` routes, the async-CRUD `X-Requested-
With: fetch` header, or an `Accept: application/json`) get a clean 401
instead of a redirect so fetch-driven surfaces never try to parse the
login page as JSON -- everything else gets a 302 to `/login?next=<path>`.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import secrets
import time
from urllib.parse import urlencode, urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse

from .log import get_logger
from . import db, secret_store, web_apps

logger = get_logger(__name__)

# The cookie name + the app_meta key the auto-generated signing secret is
# persisted under (see module docstring). Both are module-level constants
# so src/routers/auth.py (the login/logout routes) and main.py (middleware
# wiring) can reference them without importing each other.
SESSION_COOKIE = "curodav_session"
AUTH_SECRET_KEY = "auth_session_secret"

AUTH_USERNAME_KEY = "auth_username"
AUTH_PASSWORD_HASH_KEY = "auth_password_hash"
AUTH_RECOVERY_TOKEN_KEY = "auth_recovery_token"
MIN_PASSWORD_LENGTH = 8

# The route the forced first-run flow lives at. Public only conditionally
# (see setup_required) -- unlike PUBLIC_PATHS below, which is unconditional.
SETUP_PATH = "/setup"

# PBKDF2-HMAC-SHA256 iteration count for hashing a /setup-chosen password.
# 600_000 is the current OWASP guidance for this primitive; stdlib-only (hashlib).
# Hashes stored with fewer rounds are upgraded at the next successful login.
PBKDF2_ITERATIONS = 600_000

# How long a login stays valid. 30 days -- a personal single-user app where
# "log me in once, keep me logged in" is the expected UX; the deploy's own
# threat model is a trusted network / authenticated proxy anyway (see
# deploy/README.md). Early revocation is narrow, not general-purpose: a
# credentials change (rotate_session_secret) or Settings > Purge all
# invalidates every outstanding session, but there is no way to revoke one
# specific session/device without touching the others, and a fixed
# CC_AUTH_SECRET can't be rotated at all (see rotate_session_secret's own
# docstring).
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30
# A sign-in that is used stays: once a valid cookie has less than this left, a page load gets a fresh one for another
# SESSION_MAX_AGE_SECONDS (same session id, so Sign out everywhere still ends it). Only a month without opening Curodav signs out.
SESSION_RENEW_WITHIN_SECONDS = 60 * 60 * 24 * 15

PUBLIC_PATHS = {"/login", "/login/code", "/health"}

# Paths that bring their own credentials (a bearer token, or the OAuth flow itself) and must never accept the session
# cookie; see api_auth.py. The consent page /oauth/authorize is not among them: it needs the normal login.
API_PATHS = {"/mcp", "/oauth/register", "/oauth/token", "/.well-known/oauth-protected-resource",
             "/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-authorization-server"}
API_PREFIX = "/api/v1/"


# The OPDS catalogue signs e-book readers in with HTTP Basic itself (routers/opds.py) and never reads the session cookie.
OPDS_PREFIX = "/opds"


def is_api_path(path: str) -> bool:
    return path in API_PATHS or path.startswith(API_PREFIX) or path == OPDS_PREFIX or path.startswith(OPDS_PREFIX + "/")


def auth_enabled(settings, conn=None) -> bool:
    """Whether login is enforced for this install: true when EITHER the
        env-var pair (CC_AUTH_USERNAME/PASSWORD, see config.py's docstring) is
        configured, OR a first-run /setup account (or a password set later
        through Settings > General, routers/settings.py::account_settings)
        has been persisted (has_persisted_credentials). A `None` settings
        (middleware before the lifespan set it, or a bare test app) counts as
        disabled.

        `conn` is optional -- pass one in when the caller already holds it
        (routers do); otherwise a short-lived connection is opened only when
        the env pair is absent, the same "conn optional, opened on demand"
        convention session_secret uses.
    """
    if not settings:
        return False
    if settings.auth_username and settings.auth_password:
        return True
    return has_persisted_credentials(settings, conn)


def has_persisted_credentials(settings, conn=None) -> bool:
    """Whether a /setup-created account exists in app_meta, regardless of
    the env-var pair."""
    if not settings:
        return False
    if conn is not None:
        return get_persisted_credentials(conn) is not None
    with db.connect(settings.db_path, reuse_schema=True) as c:  # the schema is made at startup; checking it again cost ~130 queries a request
        return get_persisted_credentials(c) is not None


def get_persisted_credentials(conn) -> tuple[str, str] | None:
    """The (username, password_hash) pair /setup persisted, or None when no
    account has been created yet."""
    username = secret_store.get(conn, AUTH_USERNAME_KEY)
    password_hash = secret_store.get(conn, AUTH_PASSWORD_HASH_KEY)
    if username and password_hash:
        return username, password_hash
    return None


def set_persisted_credentials(conn, username: str, password: str) -> None:
    """Persists a /setup-chosen account: the username in the clear (it's
    not a secret) and the password hashed (hash_password)."""
    secret_store.put(conn, AUTH_USERNAME_KEY, username)
    secret_store.put(conn, AUTH_PASSWORD_HASH_KEY, hash_password(password))


def new_recovery_token() -> str:
    """A recovery token is easy to read out and type: four groups of four
    characters, no look-alikes (no 0/O or 1/I/L)."""
    alphabet = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))


def get_recovery_token(conn) -> str | None:
    return secret_store.get(conn, AUTH_RECOVERY_TOKEN_KEY)


def ensure_recovery_token(conn) -> str:
    """Returns the install's recovery token, creating it the first time (this
    is also the one-time migration for installs that predate it). Stored
    readable, not hashed, because Settings shows it to the logged-in owner."""
    token = get_recovery_token(conn)
    if not token:
        token = regenerate_recovery_token(conn)
    return token


def regenerate_recovery_token(conn) -> str:
    token = new_recovery_token()
    secret_store.put(conn, AUTH_RECOVERY_TOKEN_KEY, token)
    return token


def reset_credentials_with_token(settings, conn, token: str, username: str, password: str) -> str:
    """Sets a new username and password when `token` is the install's recovery
    token, turns two-step sign-in off, then rotates the token and the session secret (every session is
    logged out). Returns the new token; raises ValueError for a wrong token
    or an empty username/password."""
    stored = get_recovery_token(conn)
    if not stored or not _same(stored.upper(), (token or "").strip().upper()):
        raise ValueError("That recovery token is not correct.")
    if not username.strip() or not password:
        raise ValueError("Username and password are required.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must be at least {MIN_PASSWORD_LENGTH} characters.")
    set_persisted_credentials(conn, username.strip(), password)
    rotate_session_secret(settings, conn)
    from . import two_step

    two_step.turn_off(conn)  # the recovery path is also the way back in after losing the phone
    return regenerate_recovery_token(conn)


def setup_required(settings, conn=None) -> bool:
    """Whether an unconfigured install must be forced through GET/POST
    /setup before anything else works. Only true for a deploy_mode other
    than "local" (systemd/docker set CC_DEPLOY_MODE=production -- see
    config.py) that has neither the env-var pair nor a persisted account
    yet. Local dev/manual runs (deploy_mode == "local") are never forced --
    they keep the original "open unless you configure it" default."""
    if not settings:
        return False
    if settings.deploy_mode == "local":
        return False
    return not auth_enabled(settings, conn)


def _same(a: str, b: str) -> bool:
    """Constant-time text comparison; `hmac.compare_digest` itself refuses non-ASCII text."""
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def hash_password(password: str) -> str:
    """PBKDF2-HMAC-SHA256, self-describing so the iteration count/salt
    travel with the hash: `pbkdf2_sha256$<iterations>$<salt-hex>$<hash-hex>`.
    stdlib-only (hashlib), no new runtime dependency."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def _verify_password_hash(password: str, encoded: str) -> bool:
    """Constant-time check of `password` against a stored hash. Any malformed/unrecognized encoding fails closed (False),
    never raises. Argon2id hashes are read ahead of a later release writing them, so that release can be rolled back."""
    if str(encoded).startswith("argon2id$"):
        return _verify_argon2id(password, encoded)
    try:
        algo, iterations_s, salt_hex, hash_hex = encoded.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iterations_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, AttributeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def _verify_argon2id(password: str, encoded: str) -> bool:
    """`argon2id$<memory KiB>$<iterations>$<lanes>$<salt-hex>$<hash-hex>`."""
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

    try:
        _, memory, iterations, lanes, salt_hex, hash_hex = encoded.split("$")
        expected = bytes.fromhex(hash_hex)
        candidate = Argon2id(salt=bytes.fromhex(salt_hex), length=len(expected), iterations=int(iterations),
                             lanes=int(lanes), memory_cost=int(memory)).derive(password.encode("utf-8"))
    except (ValueError, TypeError, OverflowError, MemoryError):
        return False
    return hmac.compare_digest(candidate, expected)


def _needs_rehash(encoded: str) -> bool:
    if encoded.startswith("argon2id$"):
        return False
    try:
        return int(encoded.split("$", 3)[1]) < PBKDF2_ITERATIONS
    except (ValueError, IndexError):
        return False


def verify_credentials(
    settings, username: str | None, password: str | None, conn=None
) -> bool:
    """Constant-time comparison of a login attempt against whichever
    account is configured: the env-var pair first (if both are set), else
    the persisted /setup account (hashed). `hmac.compare_digest` on the
    username too (not just the password/hash) so a wrong username doesn't
    short-circuit with a measurable timing difference. Returns False for
    anything missing/empty, and for a disabled install."""
    if not username or not password or not settings:
        return False
    if settings.auth_username and settings.auth_password:
        if _same(username, settings.auth_username) and _same(password, settings.auth_password):
            return True
    if conn is not None:
        persisted = get_persisted_credentials(conn)
    else:
        with db.connect(settings.db_path, reuse_schema=True) as c:
            persisted = get_persisted_credentials(c)
    if persisted:
        stored_user, stored_hash = persisted
        if _same(username, stored_user) and _verify_password_hash(
            password, stored_hash
        ):
            if conn is not None and _needs_rehash(stored_hash):
                secret_store.put(conn, AUTH_PASSWORD_HASH_KEY, hash_password(password))
            return True
    return False


def session_secret(settings, conn=None) -> str:
    """The HMAC key used to sign session cookies. `CC_AUTH_SECRET` when the
    operator configured one; otherwise an auto-generated value persisted in
    `app_meta` under AUTH_SECRET_KEY (generated on first use). A `conn` may
    be passed in when the caller already holds one (the login route does);
    otherwise a short-lived connection is opened here -- the same
    convention as deps.py's `_cached_app_meta`."""
    if settings.auth_session_secret:
        return settings.auth_session_secret
    if conn is None:
        with db.connect(settings.db_path, reuse_schema=True) as conn:
            return _persisted_secret(conn)
    return _persisted_secret(conn)


def _persisted_secret(conn) -> str:
    secret = secret_store.get(conn, AUTH_SECRET_KEY)
    if secret:
        return secret
    secret = secrets.token_urlsafe(32)
    secret_store.put(conn, AUTH_SECRET_KEY, secret)
    return secret


def rotate_session_secret(settings, conn) -> str:
    """Generates and persists a new session-signing secret, invalidating
        every session cookie already issued: `read_session_token`'s HMAC check
        fails for a cookie signed under a secret that no longer matches what's
        in `app_meta`. This is the same mechanism `routers/settings.py::
        purge_all` already relies on to force a re-login after a purge -- see
        its comment -- generalized to a second trigger: call this whenever
        persisted login credentials are (re)established (`set_persisted_
        credentials`, from either /setup or Settings > General's password-change
        form), so a stolen cookie -- or a session started under the
        just-replaced password -- can't keep working past the moment the
        account owner changes their password.

        A no-op returning the existing value when `CC_AUTH_SECRET` is
        configured (`settings.auth_session_secret`) -- that secret is
        operator-fixed, never stored in `app_meta`, and can't be rotated from
        here; the module docstring's "change CC_AUTH_SECRET to force everyone
        to re-login" is the equivalent action for that configuration.

        The caller is responsible for updating any in-process cache of the old
        value the same way `purge_all` does (`AuthMiddleware` caches the secret
        on `app.state._cc_auth_secret`) -- otherwise the very request that
        triggered the rotation would look unauthenticated to itself on its next
        hit, since the middleware would still be comparing against the secret
        this call just replaced.
    """
    if settings and settings.auth_session_secret:
        return settings.auth_session_secret
    secret = secrets.token_urlsafe(32)
    secret_store.put(conn, AUTH_SECRET_KEY, secret)
    return secret


def start_session(conn) -> str:
    """Records a new login so it can be revoked; returns its id for the cookie."""
    sid = secrets.token_urlsafe(16)
    conn.execute("INSERT INTO login_sessions (sid, created_at) VALUES (?, ?)", (sid, datetime.now(timezone.utc).isoformat()))
    conn.commit()
    return sid


def end_session(conn, sid: str | None) -> None:
    if sid:
        conn.execute("DELETE FROM login_sessions WHERE sid = ?", (sid,))
        conn.commit()


def end_all_sessions(settings, conn) -> str:
    """Revokes every login: the session rows go, and the signing secret rotates so cookies from before sessions were recorded die too."""
    conn.execute("DELETE FROM login_sessions")
    conn.commit()
    return rotate_session_secret(settings, conn)


def session_is_live(conn, sid: str) -> bool:
    return conn.execute("SELECT 1 FROM login_sessions WHERE sid = ?", (sid,)).fetchone() is not None


def make_session_token(secret: str, username: str, max_age: int = SESSION_MAX_AGE_SECONDS, sid: str | None = None) -> str:
    """Builds a signed session cookie value for `username` valid `max_age`
    seconds from now: `base64url(json({"sub","exp"})).hmac_sha256_hex`."""
    claims = {"sub": username, "exp": int(time.time()) + max_age}
    if sid:
        claims["sid"] = sid
    payload = json.dumps(claims, separators=(",", ":")).encode()
    b64 = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
    sig = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def session_id(token: str | None) -> str | None:
    """The sid inside a cookie value, if it has one. Read only after read_session_token has verified the signature."""
    try:
        b64 = token.split(".", 1)[0]
        sid = json.loads(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))).get("sid")
    except Exception:
        return None
    return sid if isinstance(sid, str) else None


def read_session_token(secret: str, token: str | None) -> str | None:
    """Verifies a session cookie value and returns the username it was
    issued to, or None when missing/malformed/tampered/expired. The
    signature is checked with constant-time comparison before anything in
    the payload is trusted."""
    if not isinstance(token, str):
        return None
    try:
        b64, sig = token.split(".", 1)
    except ValueError:
        return None
    expected = hmac.new(secret.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        # base64.urlsafe_b64decode wants padding; the token strips it, so
        # re-add the "=" padding it omitted.
        payload = json.loads(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)))
    except Exception:
        return None
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < time.time():
        return None
    sub = payload.get("sub")
    return sub if isinstance(sub, str) else None


def session_renewal(secret: str, token: str, now: float | None = None) -> str | None:
    """A fresh cookie value for a valid `token` that ends within SESSION_RENEW_WITHIN_SECONDS, else None."""
    username = read_session_token(secret, token)
    if username is None:
        return None
    try:
        b64 = token.split(".", 1)[0]
        exp = json.loads(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))).get("exp")
    except Exception:
        return None
    now = time.time() if now is None else now
    if not isinstance(exp, int) or exp - now > SESSION_RENEW_WITHIN_SECONDS:
        return None
    return make_session_token(secret, username, sid=session_id(token))


def _wants_json(scope: dict) -> bool:
    """Whether an unauthenticated request to a protected route should get a
    401 JSON instead of a login redirect -- true for the `/api/*` surface
    and any fetch-based request (the async-CRUD `X-Requested-With: fetch`
    header, or an explicit JSON Accept)."""
    if scope["path"].startswith("/api/"):
        return True
    headers = dict(scope.get("headers") or [])
    if headers.get(b"x-requested-with") == b"fetch":
        return True
    accept = headers.get(b"accept", b"")
    return b"application/json" in accept


def _is_loopback_host(host: str | None) -> bool:
    """True for the addresses this app's "open unless you configure it"
    local-dev default has always assumed as the trusted boundary -- the
    machine talking to itself. Anything else (a LAN/Tailscale IP, a public
    address, ...) means a request reached this process from somewhere that
    default didn't anticipate. IPv6-mapped/loopback forms included since a
    dual-stack listener can hand either form to `scope["server"]` depending
    on how the client connected."""
    return host in ("127.0.0.1", "::1", "localhost")


def skip_auth_applies(settings, scope: dict) -> bool:
    """True when the dev-only CC_SKIP_AUTH switch waives login for this request.

    Honoured only in local deploy mode and only when both the listening
    address and the client are loopback, so a production run or a request
    from another machine can never use it."""
    if not settings or not getattr(settings, "skip_auth", False) or settings.deploy_mode != "local":
        return False
    server, client = scope.get("server"), scope.get("client")
    return bool(server and client and _is_loopback_host(server[0]) and _is_loopback_host(client[0]))


_LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".home.arpa", ".internal", ".ts.net")


def local_name(settings, scope: dict) -> bool:
    """Whether the Host a request names is one a public web page cannot point at this server (DNS rebinding): an IP
    address, a name without a dot, a local network name or a web app's configured address."""
    header = dict(scope.get("headers") or []).get(b"host", b"").decode("latin-1")
    try:
        name = web_apps.hostname(header).rstrip(".")
    except ValueError:
        return False
    if not name or "." not in name or name.endswith(_LOCAL_SUFFIXES):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    apps = web_apps.config(settings.db_path)["apps"].values() if settings.db_path else ()
    return any(name == web_apps.hostname(a.get("address", "")) for a in apps)


def _settings_from_scope(scope: dict):
    """The app's Settings, read off `scope["app"].state.settings` -- the
    lifespan sets them there (main.py). A bare/no-lifespan app (this
    suite's tests, or a misconfiguration) yields None, which auth_enabled
    treats as "login not enforced" rather than crashing every request."""
    app = scope.get("app")
    state = getattr(app, "state", None)
    return getattr(state, "settings", None) if state is not None else None


class AuthMiddleware:
    """Pure-ASGI gate in front of the whole app. Runs for every HTTP
    request; when auth is enabled and the request isn't to a public path
    and carries no valid session cookie, it answers 302-to-/login (or 401
    JSON for API/fetch requests) instead of letting the route run. A
    middleware (rather than a per-router dependency) is the only layer
    that provably covers every route -- including ones registered in the
    future -- so no router can silently forget to require auth."""

    def __init__(self, app, *, get_settings=_settings_from_scope):
        self.app = app
        self._get_settings = get_settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        settings = self._get_settings(scope)
        path = scope["path"]
        if self._rebindable(settings, scope):
            response = PlainTextResponse("Curodav has no login here, so it answers only to localhost, an IP address or a local "
                                         "network name. Set a login to use this address.", status_code=421)
            return await response(scope, receive, send)
        if path in PUBLIC_PATHS or path.startswith("/static/") or is_api_path(path):
            return await self.app(scope, receive, send)

        if skip_auth_applies(settings, scope):
            return await self.app(scope, receive, send)

        if settings and settings.deploy_mode != "local":
            if not self._configured(settings, scope):
                if path == SETUP_PATH:
                    return await self.app(scope, receive, send)
                return await self._deny(scope, receive, send, SETUP_PATH)
        elif not self._configured(settings, scope):
            if settings is not None:
                self._warn_if_exposed(scope)
            return await self.app(scope, receive, send)

        request = Request(scope)
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            secret = self._get_secret(settings, scope)
            if read_session_token(secret, token) and self._session_live(settings, token):
                fresh = session_renewal(secret, token) if scope["method"] == "GET" and not _wants_json(scope) else None
                if fresh is None:
                    return await self.app(scope, receive, send)
                secure = is_secure_request(request)

                async def renewing(message):
                    if message["type"] == "http.response.start":
                        cookie = (f"{SESSION_COOKIE}={fresh}; Max-Age={SESSION_MAX_AGE_SECONDS}; Path=/; HttpOnly; SameSite=lax"
                                  + ("; Secure" if secure else ""))
                        message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", cookie.encode("latin-1"))]}
                    await send(message)

                return await self.app(scope, receive, renewing)

        return await self._deny(scope, receive, send, "/login")

    def _rebindable(self, settings, scope) -> bool:
        """A request that would be answered without a login, under a name anyone could point here. The token-checked API
        is left open; the OPDS catalogue is not, as it is open on an install without a login."""
        if not settings or settings.deploy_mode != "local":
            return False
        path = scope["path"]
        opds = path == OPDS_PREFIX or path.startswith(OPDS_PREFIX + "/")
        if path == "/health" or path.startswith("/static/") or (is_api_path(path) and not opds):
            return False
        if not (skip_auth_applies(settings, scope) or not self._configured(settings, scope)):
            return False
        return not local_name(settings, scope)

    async def _deny(self, scope, receive, send, target: str):
        if _wants_json(scope):
            response = JSONResponse(
                {"ok": False, "detail": "Authentication required"}, status_code=401
            )
        else:
            path = scope["path"]
            query = scope.get("query_string") or b""
            qs = f"?{query.decode('latin-1')}" if query else ""
            response = RedirectResponse(
                url=f"{target}?{urlencode({'next': path + qs})}", status_code=302
            )
        return await response(scope, receive, send)

    def _configured(self, settings, scope) -> bool:
        """Cached "does this install have an account yet" check (env pair,
                a persisted /setup account, or a password set later through
                Settings > General) -- used by both deploy modes now:
                production uses it to decide whether to force /setup, local mode
                uses it to decide whether a session is required at all. Once True,
                it stays True for the process lifetime except for Settings > Purge
                all, which resets the cache (see routers/settings.py::purge_all) --
                a fresh install then needs to reconfigure, matching a wiped
                database's actual state. The False path (genuinely not configured
                yet) re-checks the DB every request, same as _get_secret's own
                on-demand connection; for production that's expected only for the
                brief window between install and finishing /setup, and for a local
                install that never configures anything it's the permanent (if
                cheap) steady state -- see auth_enabled's docstring for that
                tradeoff.
        """
        app = scope.get("app")
        state = getattr(app, "state", None)
        if state is not None and getattr(state, "_cc_auth_configured", False):
            return True
        configured = auth_enabled(settings)
        if configured and state is not None:
            state._cc_auth_configured = True
        return configured

    def _warn_if_exposed(self, scope) -> None:
        """Cached on
                `app.state` the same way `_configured` caches its own answer, so a
                busy exposed install logs this once, not on every request.
        """
        app = scope.get("app")
        state = getattr(app, "state", None)
        if state is not None and getattr(state, "_cc_exposure_warned", False):
            return
        server = scope.get("server")
        host = server[0] if server else None
        if _is_loopback_host(host):
            return
        logger.warning(
            "SECURITY: this request reached the app at host %r, but it is "
            "running with no login configured (CC_DEPLOY_MODE=local and no "
            "CC_AUTH_USERNAME/PASSWORD, no /setup account). Anyone who can "
            "reach this address has full, unauthenticated access. Set "
            "CC_AUTH_USERNAME/CC_AUTH_PASSWORD, or set "
            "CC_DEPLOY_MODE=production to require first-run /setup, before "
            "exposing this beyond localhost.",
            host,
        )
        if state is not None:
            state._cc_exposure_warned = True

    @staticmethod
    def _session_live(settings, token: str) -> bool:
        """A cookie carrying a session id needs its row; cookies from before sessions were recorded stay valid until they expire."""
        sid = session_id(token)
        if not sid:
            return True
        with db.connect(settings.db_path, reuse_schema=True) as conn:
            return session_is_live(conn, sid)

    def _get_secret(self, settings, scope) -> str:
        """The signing secret, cached on `app.state` for the process
        lifetime so the per-request middleware check doesn't open a DB
        connection on every hit after the first (the same memoized-once
        reasoning deps.py documents for `_cached_app_meta`)."""
        if settings.auth_session_secret:
            return settings.auth_session_secret
        app = scope.get("app")
        state = getattr(app, "state", None)
        cached = getattr(state, "_cc_auth_secret", None)
        if cached:
            return cached
        secret = session_secret(settings)
        if state is not None:
            state._cc_auth_secret = secret
        return secret


RATE_LIMIT_MAX_ATTEMPTS = 5
RATE_LIMIT_WINDOW_SECONDS = 15 * 60

_login_attempts: dict[str, list[float]] = {}


def _prune(key: str, now: float) -> list[float]:
    attempts = [t for t in _login_attempts.get(key, []) if now - t < RATE_LIMIT_WINDOW_SECONDS]
    if attempts:
        _login_attempts[key] = attempts
    else:  # an address seen once is not kept for ever: a year of internet scanners would pile up here
        _login_attempts.pop(key, None)
    if len(_login_attempts) > 10_000:
        for old in [k for k, v in _login_attempts.items() if not v or now - v[-1] >= RATE_LIMIT_WINDOW_SECONDS]:
            _login_attempts.pop(old, None)
    return attempts


def login_rate_limited(key: str) -> bool:
    """True once `key` (a client IP) has RATE_LIMIT_MAX_ATTEMPTS failed
    logins within the last RATE_LIMIT_WINDOW_SECONDS. A locked-out key
    stays locked until its oldest attempt ages out of the window (a
    rolling lockout, not a fixed one -- each new attempt while locked
    keeps pushing it back out, same as most login-throttling
    implementations)."""
    return len(_prune(key, time.time())) >= RATE_LIMIT_MAX_ATTEMPTS


def record_failed_login(key: str) -> None:
    now = time.time()
    _prune(key, now)
    _login_attempts.setdefault(key, []).append(now)


def clear_login_attempts(key: str) -> None:
    _login_attempts.pop(key, None)


def reset_rate_limits() -> None:
    """Test-only escape hatch: the module-level dict above is process-wide
    state, so a test suite exercising login_submit repeatedly needs a way
    to start each test with a clean slate rather than tripping a lockout
    left over from an earlier test."""
    _login_attempts.clear()


def client_ip(request: Request) -> str:
    """The rate-limit bucket key. `request.client` is None for a
    hand-built scope with no "client" entry (this suite's direct
    router-function-call tests) -- "unknown" groups those together, which
    is fine for tests (reset_rate_limits clears it between them) and never
    happens for a real request, where an ASGI server always sets it."""
    return request.client.host if request.client else "unknown"


def is_secure_request(request: Request) -> bool:
    """Whether the session cookie should carry the `Secure` flag for this
    request -- true when the request's own scheme is "https". Both deploy
    configs (deploy/systemd/curodav.service, the Docker image's uvicorn
    CMD) already pass `--proxy-headers`, which makes uvicorn trust a
    reverse proxy's `X-Forwarded-Proto` header and set the ASGI scope's
    scheme accordingly -- so this reflects the real, original scheme even
    when the app itself only ever speaks plain HTTP to the proxy sitting
    in front of it. A bare HTTP install (the common LAN/Tailscale case
    with no reverse proxy) gets `Secure` omitted, exactly as before this
    existed -- `Secure` on a cookie sent over plain HTTP would just get
    the cookie silently dropped by the browser, locking the operator out."""
    return request.url.scheme == "https"


CSRF_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def _request_origin_host(request: Request) -> str | None:
    """The host:port a same-origin browser request's Origin (preferred) or
    Referer header would carry. None when neither header is present."""
    source = request.headers.get("origin") or request.headers.get("referer")
    if not source:
        return None
    try:
        return urlsplit(source).netloc or None
    except ValueError:
        return None


def is_same_origin_request(request: Request) -> bool:
    """False (reject) whenever the Origin/Referer host doesn't match the
    request's own Host -- including when both headers are absent, since
    every modern browser sends at least one on a cross-origin or
    same-origin POST; a mutating request with neither is itself
    suspicious enough to fail closed rather than assume same-origin."""
    host = request.headers.get("host")
    origin_host = _request_origin_host(request)
    return bool(host) and bool(origin_host) and origin_host == host


class CSRFMiddleware:
    """Rejects cross-origin state-changing requests (POST/PUT/PATCH/
    DELETE/...) that carry this app's session cookie. Only relevant when
    auth is enabled and a session exists: without a cookie-based session,
    there is no ambient credential for a forged cross-site request to ride
    on, so the check is a no-op on a fully-open install -- consistent with
    this app's existing "disabled auth changes nothing" convention
    (AuthMiddleware). SameSite=Lax on the session cookie already blocks
    most of this in current browsers; this is the second, explicit layer
    the still-open "CSRF protection is genuinely missing" gap called for,
    without threading a token through every form/fetch() in the app."""

    def __init__(self, app, *, get_settings=_settings_from_scope):
        self.app = app
        self._get_settings = get_settings

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in CSRF_SAFE_METHODS or is_api_path(scope["path"]):
            # API paths never read the session cookie, so a forged request has nothing to ride on.
            return await self.app(scope, receive, send)
        request = Request(scope)
        if request.cookies.get(SESSION_COOKIE) is None:
            # Nothing for a forged request to exploit yet -- covers the
            # login/setup POSTs themselves, which run before any session
            # cookie exists.
            return await self.app(scope, receive, send)
        if is_same_origin_request(request):
            return await self.app(scope, receive, send)
        # Asked last: it can need the database, and only a cross-origin request carrying a session cookie gets here.
        if not auth_enabled(self._get_settings(scope)):
            return await self.app(scope, receive, send)
        response = JSONResponse(
            {"ok": False, "detail": "CSRF check failed: request origin does not match host"},
            status_code=403,
        )
        return await response(scope, receive, send)