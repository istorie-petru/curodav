"""A browser sign-in that is used stays: a cookie near its end gets a fresh one on a page load, with the same session id."""

from starlette.testclient import TestClient

from src import auth, main


def test_a_cookie_near_its_end_is_renewed_and_keeps_its_session(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_AUTH_USERNAME", "alice")
    monkeypatch.setenv("CC_AUTH_PASSWORD", "s3cret-pass")
    monkeypatch.delenv("CC_SKIP_AUTH", raising=False)
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as client:
        assert client.post("/login", data={"username": "alice", "password": "s3cret-pass"}).status_code == 303
        token = client.cookies.get(auth.SESSION_COOKIE)
        assert client.get("/tasks").headers.get("set-cookie") is None  # fresh: nothing to renew
        sid = auth.session_id(token)
        old = auth.make_session_token(_secret(client), "alice", max_age=3 * 86400, sid=sid)
        client.cookies.set(auth.SESSION_COOKIE, old)
        answer = client.get("/tasks")
        assert answer.status_code == 200
        fresh = answer.cookies.get(auth.SESSION_COOKIE)
        assert fresh and fresh != old and auth.session_id(fresh) == sid
        assert auth.read_session_token(_secret(client), fresh) == "alice"
        assert client.get("/api/v1/tasks").headers.get("set-cookie") is None  # the API is never given cookies


def _secret(client):
    from src import db

    with db.connect(client.app.state.settings.db_path) as conn:
        return auth.session_secret(client.app.state.settings, conn)
