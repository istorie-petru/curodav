"""Settings > Connections: phone apps connect in one step, a new token is shown once and can be removed."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from src import access_tokens, db, main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_AUTH_USERNAME", "alice")
    monkeypatch.setenv("CC_AUTH_PASSWORD", "s3cret-pass")
    monkeypatch.delenv("CC_SKIP_AUTH", raising=False)
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as c:
        c.post("/login", data={"username": "alice", "password": "s3cret-pass", "next": "/"}, headers={"Origin": "http://testserver"})
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


def test_a_new_token_is_shown_once_in_its_window(client):
    created = client.post("/settings/api-access/tokens", data={"name": "Claude Code"}, headers={"Origin": "http://testserver"})
    assert created.status_code == 303 and "/settings/api-access/pair/" in created.headers["location"]
    assert "api-secret" not in client.get(created.headers["location"], headers={"X-Requested-With": "fetch"}).text
    window = client.get(created.headers["location"]).text
    secret = _secret(window)
    assert "Claude Code" in window and secret not in client.get(created.headers["location"]).text
    with _conn(client) as conn:
        assert access_tokens.check_token(conn, secret) is not None
    assert "Claude Code" in client.get("/settings/connections").text


def test_connecting_an_app_makes_its_token_and_shows_the_qr_code(client):
    made = client.post("/settings/api-access/apps/plack", headers={"Origin": "http://testserver"})
    window = client.get(made.headers["location"]).text
    assert 'class="api-qr pair-qr"' in window and "curodav://pair?url=" in window and "Curodav Plack" in window
    page = client.get("/settings/connections").text
    assert page.count("Not connected") == 6 and "Connect another phone" in page and "Curodav Media" not in page
    assert "Not used yet · Reads media; edits media" in page  # a paired app says what it may do (ST-3)
    with _conn(client) as conn:
        (token,) = [t for t in access_tokens.list_tokens(conn) if access_tokens.app_of(t) == "plack"]
    assert token["scopes"] == "read:media write:media"
    assert "Unknown" in client.post("/settings/api-access/apps/nope", headers={"Origin": "http://testserver"}).headers["location"]


def test_one_code_connects_every_phone_app_each_with_its_own_token(client):
    made = client.post("/settings/api-access/apps-all", headers={"Origin": "http://testserver"})
    window = client.get(made.headers["location"]).text
    assert "curodav://pair-all?url=" in window and 'class="api-qr pair-qr"' in window and "Copy token" not in window
    with _conn(client) as conn:
        tokens = {access_tokens.app_of(t): t for t in access_tokens.list_tokens(conn)}
        assert set(tokens) == {"mini", "plack", "sound", "pineart", "purse", "feeds", "captures"}
        assert tokens["purse"]["scopes"] == "read:finance write:finance"
        # No other app, and no token that merely "reads", sees money.
        assert all("finance" not in tokens[app]["scopes"] for app in ("mini", "plack", "sound", "pineart"))
        # Pineart reads and edits Feeds' articles and links beside its pictures; Sound and Plack do not.
        assert set(tokens["pineart"]["scopes"].split()) == {"read:media", "write:media", "read:feeds", "write:feeds"}
        assert all("feeds" not in tokens[app]["scopes"] for app in ("plack", "sound"))
        assert set(tokens["mini"]["scopes"].split()) == {f"{verb}:{area}" for area in ("calendar", "notes", "files", "contacts") for verb in ("read", "write")} | {"write:library", "read:university"} and tokens["sound"]["scopes"] == "read:media write:media"
        link = window.split('href="curodav://pair-all?', 1)[1].split('"', 1)[0].replace("&amp;", "&")
        secrets = dict(part.split("=", 1) for part in link.split("&"))
        assert access_tokens.check_token(conn, secrets["mini"], "read:notes")["uid"] == tokens["mini"]["uid"]
        assert access_tokens.check_token(conn, secrets["mini"], "read:media") is None
    # The code is shown once.
    assert "shown only once" in client.get(made.headers["location"]).text


def test_an_old_media_token_stays_listed_until_removed(client):
    with _conn(client) as conn:
        access_tokens.create_app_token(conn, "media")
    assert "Curodav Media" in client.get("/settings/connections").text


def test_the_old_page_address_opens_connections(client):
    assert client.get("/settings/api-access").headers["location"] == "/settings/connections"


def test_removing_a_token_stops_it(client):
    with _conn(client) as conn:
        uid, secret = access_tokens.create_personal_token(conn, "Script")
    client.post(f"/settings/api-access/tokens/{uid}/revoke", headers={"Origin": "http://testserver"})
    with _conn(client) as conn:
        assert access_tokens.check_token(conn, secret) is None
    assert "Script" not in client.get("/settings/connections").text


def _secret(page: str) -> str:
    return page.split('class="api-secret">', 1)[1].split("<", 1)[0]


def test_the_new_token_window_starts_with_the_three_read_switches_on(client):
    page = client.get("/settings/api-access/new").text
    assert page.count("<cd-switch") == 20 and page.count(" checked") == 3


def test_a_token_gets_exactly_the_switches_that_were_on(client):
    made = client.post("/settings/api-access/tokens", data={"name": "Uni", "scopes_sent": "1", "grant": ["write:university"]},
                       headers={"Origin": "http://testserver"})
    window = client.get(made.headers["location"]).text
    with _conn(client) as conn:
        token = access_tokens.check_token(conn, _secret(window), None)
    assert token["scopes"] == "read:university write:university"
    assert "Reads university; edits university" in client.get("/settings/connections").text


def test_changing_a_token_saves_and_says_so(client):
    with _conn(client) as conn:
        uid, secret = access_tokens.create_personal_token(conn, "Script")
    window = client.get(f"/settings/api-access/tokens/{uid}/edit").text
    assert window.count(" checked") == 3
    saved = client.post(f"/settings/api-access/tokens/{uid}", data={"scopes_sent": "1", "grant": ["read:notes", "write:notes"]},
                        headers={"Origin": "http://testserver"})
    assert saved.headers["location"].endswith("note=Access%20saved")
    with _conn(client) as conn:
        assert access_tokens.check_token(conn, secret, "write:notes") is not None
        assert access_tokens.check_token(conn, secret, "read:calendar") is None


def test_a_change_is_listed_and_undone_from_settings(client):
    from src import mcp_server

    with _conn(client) as conn:
        result = mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "create_note", "arguments": {"title": "From the assistant"}}}, {"uid": "t", "scopes": "write:notes"})
        uid = result["result"]["structuredContent"]["uid"]
        change = conn.execute("SELECT uid FROM api_changes").fetchone()[0]
    assert "Created note From the assistant" in client.get("/settings/connections/activity").text
    done = client.post(f"/settings/api-access/changes/{change}/undo", headers={"Origin": "http://testserver"})
    assert done.headers["location"].endswith("note=Undone")
    with _conn(client) as conn:
        assert db.get_notebook_document(conn, uid) is None
    assert "undone" in client.get("/settings/connections/activity").text


def test_the_backups_page_lists_the_start_backup_and_opens_it(client):
    from src import auto_backups

    settings = client.app.state.settings
    name = auto_backups.make(settings.db_path, settings.backup_dir, "morning").name
    assert "Morning" in client.get("/settings/backups").text
    window = client.get(f"/settings/backups/{name}").text
    assert "Compared with now" in window and "Restore everything" in window


def test_phones_use_plain_http_only_at_home_or_over_tailscale():
    home = ["192.168.1.113", "10.0.0.2", "172.20.0.5", "100.101.102.103", "localhost", "nas", "pc.local", "box.tail1234.ts.net", "[fd7a:115c:a1e0::1]"]
    away = ["curodav.example", "8.8.8.8", "100.128.0.1", "ts.net.evil.com", "", None]
    assert all(access_tokens.phone_plain_http_ok(h) for h in home)
    assert not any(access_tokens.phone_plain_http_ok(h) for h in away)


def test_the_code_window_says_when_a_phone_would_refuse_the_address():
    from src.routers import settings_api_access as page
    assert page._pairing("http://curodav.example:8000", "cdv_a")["public_http"]
    assert not page._pairing("http://100.64.3.4:8000", "cdv_a")["public_http"]
    assert not page._pairing("https://curodav.example", "cdv_a")["public_http"]
