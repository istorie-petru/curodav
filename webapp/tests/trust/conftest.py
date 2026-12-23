"""What the trust tests share: a Curodav with a real login on a throwaway data folder, and something of everything in it."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from src import api_auth, api_calendar, api_finance, auth, clock, db, demo_data, main, notes_files

BASE = "https://testserver"
USER, PASSWORD = "alice", "s3cret-pass"


class Data:
    """The data folder of one install: its database, notes, pictures, secrets and backups."""

    def __init__(self, base: Path) -> None:
        self.base, self.db, self.backups = base, base / "curodav.sqlite", base / "backups"
        self.files, self.notes = base / "files", base / "files" / "Collections" / "Notes"
        self.secrets, self.art = base / "secrets.json", base / "libraries" / "Art"

    def conn(self):
        return db.connect(self.db, reuse_schema=True)

    def note_files(self) -> dict[str, str]:
        return {p.relative_to(self.notes).as_posix(): p.read_text(encoding="utf-8") for p in sorted(self.notes.rglob("*.md"))}

    def note(self, uid: str, title: str, text: str) -> None:
        with self.conn() as conn:
            db.upsert_notebook_document(conn, {"uid": uid, "title": title, "blocks": [{"id": "p1", "type": "paragraph", "data": {"text": text}}],
                                               "document_type": "full", "note_type": "", "created_at": "2026-10-01T10:00:00+00:00",
                                               "updated_at": clock.now().isoformat()})
            conn.commit()
            notes_files.sync(conn)


@pytest.fixture
def data(tmp_path, monkeypatch) -> Data:
    """An install with a login of its own (kept in secrets.json, like on the server) and its first notes, tasks and money."""
    made = Data(tmp_path / "data")
    for name, value in {"CC_DB_PATH": made.db, "CC_BACKUP_DIR": made.backups, "CC_FILES_DIR": made.files, "HOME": tmp_path / "home"}.items():
        monkeypatch.setenv(name, str(value))
    for name in ("CC_SKIP_AUTH", "CC_AUTH_USERNAME", "CC_AUTH_PASSWORD", "CC_AUTH_SECRET", "CC_DEPLOY_MODE", "CC_ACCOUNTS_FILE"):
        monkeypatch.delenv(name, raising=False)
    auth.reset_rate_limits()
    api_auth.reset_rate_limits()
    with db.connect(made.db) as conn:
        auth.set_persisted_credentials(conn, USER, PASSWORD)
        auth.ensure_recovery_token(conn)
        auth.session_secret(main.load_settings(), conn)
        demo_data.load(conn)
        api_calendar.save_event(conn, fields={"title": "Seminar", "start_at": "2026-11-03T10:00", "end_at": "2026-11-03T12:00"})
        api_finance.add_account(conn, {"uid": "6f1c0c52-3a39-4c0e-9f0e-0d3a2b7c1a11", "name": "Cash", "type": "cash", "currency": "EUR", "opening_balance": 1250, "opening_date": "2026-11-01"})
        conn.commit()
        notes_files.sync(conn)
    yield made
    clock.set_override(None)
    auth.reset_rate_limits()
    api_auth.reset_rate_limits()


@pytest.fixture
def app(data):
    """The whole app on `data`, reached as the network reaches it: no session, no token."""
    with TestClient(main.create_app(), base_url=BASE, headers={"Origin": BASE}, follow_redirects=False) as client:
        yield client


def sign_in(client: TestClient):
    return client.post("/login", data={"username": USER, "password": PASSWORD, "next": "/settings"})


def signed_in(client: TestClient) -> bool:
    """Whether this browser is let in, asked of a page that needs the login."""
    answer = client.get("/settings/connections")
    return answer.status_code == 200


def at(text: str) -> None:
    clock.set_override(datetime.fromisoformat(text).astimezone().astimezone(timezone.utc))


def secrets_of(data: Data) -> dict:
    return json.loads(data.secrets.read_text(encoding="utf-8"))
