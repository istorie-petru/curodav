"""Hardening from the 2026-12-05 security audit: open installs and DNS rebinding, secrets outside the database, spent
refresh tokens, private backups, sign-in with non-ASCII names and the warning about a weak vault file."""

from __future__ import annotations

import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from src import access_tokens, auth, auto_backups, db, main, push, secret_store, syncthing_service


@pytest.fixture
def path(tmp_path: Path) -> Path:
    database = tmp_path / "cache.sqlite"
    with db.connect(database):
        pass
    return database


def _settings(path, **over):
    base = {"db_path": path, "deploy_mode": "local", "skip_auth": False, "auth_username": None, "auth_password": None}
    return SimpleNamespace(**(base | over))


def _rebindable(settings, host: str, url: str = "/", client: str = "192.168.1.9", server: str = "192.168.1.2") -> bool:
    scope = {"type": "http", "path": url, "headers": [(b"host", host.encode())], "client": (client, 1), "server": (server, 8000),
             "app": SimpleNamespace(state=SimpleNamespace())}
    return auth.AuthMiddleware(None)._rebindable(settings, scope)


@pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000", "[::1]:8000", "192.168.1.2", "mybox:8000", "mybox.local", "box.tail1.ts.net"])
def test_open_install_answers_local_names(path, host):
    assert not _rebindable(_settings(path), host)


def test_open_install_refuses_a_public_name_except_on_token_and_feed_paths(path):
    assert _rebindable(_settings(path), "evil.example.com")
    assert _rebindable(_settings(path), "evil.example.com", "/opds")
    for url in ("/health", "/static/style.css", "/public/lists/x.ics", "/api/v1/tasks"):
        assert not _rebindable(_settings(path), "evil.example.com", url)


def test_install_with_a_login_or_in_production_answers_any_name(path):
    assert not _rebindable(_settings(path, deploy_mode="production"), "app.example.com")
    with db.connect(path) as conn:
        auth.set_persisted_credentials(conn, "ana", "long enough")
    assert not _rebindable(_settings(path), "app.example.com")
    skipped = _settings(path, skip_auth=True)
    assert _rebindable(skipped, "evil.example.com", client="127.0.0.1", server="127.0.0.1")


def test_a_run_without_a_login_listens_on_this_machine_only(path, monkeypatch):
    monkeypatch.delenv("CC_HOST", raising=False)
    assert main.listen_host(_settings(path)) == "127.0.0.1"
    assert main.listen_host(_settings(path, deploy_mode="production")) == "0.0.0.0"
    with db.connect(path) as conn:
        auth.set_persisted_credentials(conn, "ana", "long enough")
    assert main.listen_host(_settings(path)) == "0.0.0.0"


def test_service_keys_are_kept_outside_the_database(path):
    with db.connect(path) as conn:
        push.public_key(conn)
        syncthing_service._key(conn)
        assert db.get_app_meta(conn, "push_vapid_private_pem") is None
        assert db.get_app_meta(conn, syncthing_service.KEY_META) is None
        assert secret_store.get(conn, "push_vapid_private_pem") and secret_store.get(conn, syncthing_service.KEY_META)


def test_keys_already_in_the_database_are_moved_and_kept(path):
    with db.connect(path) as conn:
        for key in ("push_vapid_private_pem", "radicale_password", "syncthing_api_key"):
            db.set_app_meta(conn, key, "old-" + key)
        secret_store.move_from_database(conn)
        for key in ("push_vapid_private_pem", "radicale_password", "syncthing_api_key"):
            assert db.get_app_meta(conn, key) is None
            assert secret_store.get(conn, key) == "old-" + key


def test_backups_are_readable_by_their_owner_only(path, tmp_path):
    made = auto_backups.make(path, tmp_path / "backups", "manual")
    assert stat.S_IMODE(made.stat().st_mode) == 0o600


def test_using_a_spent_refresh_token_again_ends_the_connection(path):
    with db.connect(path) as conn:
        conn.execute("INSERT INTO api_tokens (uid, name, kind, client_id, scopes, token_hash, created_at) "
                     "VALUES ('t', 'app', 'oauth', 'c', 'read:notes', 'x', '2026-01-01T00:00:00+00:00')")
        first = access_tokens._token_response(conn, "t", "read:notes")
        second = access_tokens.refresh(conn, {"refresh_token": first["refresh_token"], "client_id": "c"})
        assert access_tokens.check_token(conn, second["access_token"], None)
        with pytest.raises(access_tokens.OAuthError):
            access_tokens.refresh(conn, {"refresh_token": first["refresh_token"], "client_id": "c"})
        assert access_tokens.check_token(conn, second["access_token"], None) is None
        with pytest.raises(access_tokens.OAuthError):
            access_tokens.refresh(conn, {"refresh_token": second["refresh_token"], "client_id": "c"})


def test_a_name_with_diacritics_signs_in(path):
    with db.connect(path) as conn:
        auth.set_persisted_credentials(conn, "István Țurcanu", "parolă bună")
        settings = _settings(path)
        assert auth.verify_credentials(settings, "István Țurcanu", "parolă bună", conn)
        assert not auth.verify_credentials(settings, "Istvan", "parolă bună", conn)


def test_an_argon2id_password_hash_is_accepted_and_left_as_it_is():
    salt = b"0123456789abcdef"
    digest = Argon2id(salt=salt, length=32, iterations=2, lanes=1, memory_cost=19456).derive(b"secret phrase")
    encoded = f"argon2id$19456$2$1${salt.hex()}${digest.hex()}"
    assert auth._verify_password_hash("secret phrase", encoded)
    assert not auth._verify_password_hash("wrong", encoded)
    assert not auth._needs_rehash(encoded)
    assert not auth._verify_password_hash("secret phrase", "argon2id$broken")


def test_only_a_weak_vault_file_is_flagged():
    from src import vault_kdbx as kdbx

    key = kdbx.composite_key("password", None)
    strong = kdbx.new_database("Accounts")
    assert not kdbx.weak_kdf(kdbx.dump(strong, key))
    strong.kdf = {"iterations": 1, "memory": 8 * 1024 * 1024, "parallelism": 1}
    assert kdbx.weak_kdf(kdbx.dump(strong, key))
    assert not kdbx.weak_kdf(b"not a vault")
