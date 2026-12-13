"""Contacts, Finance and the Accounts vault have their own pages again (sidebar_apps.py); their old explorer folders open those pages."""

import pytest
from fastapi.testclient import TestClient

from src import db, finance, modules


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path)


def _seed(client):
    with _conn(client) as conn:
        db.upsert_contact(conn, {"uid": "p1", "full_name": "Ada Lovelace", "org": "Analytical"})
        db.upsert_contact(conn, {"uid": "p2", "full_name": "Old Friend"})
        db.archive_contact(conn, "p2")


def test_contacts_have_their_own_page_again(client):
    _seed(client)
    page = client.get("/contacts").text
    assert "Ada Lovelace" in page and 'data-tab="contacts" class="tab-btn tab-btn-app active"' in page and "data-tree" not in page  # an app, not a folder of the tree
    pane = client.get("/explorer/info", params={"type": "contact", "uid": "p1"}).text
    assert "Analytical" in pane
    assert client.post("/explorer/delete", json={"items": [{"type": "contact", "uid": "p1"}]}).json()["deleted"] == 1
    with _conn(client) as conn:
        assert db.get_contact(conn, "p1") is None


def test_finance_has_its_own_page_again(client):
    page = client.get("/finance/transactions", params={"month": "2026-11"})
    assert page.status_code == 200 and "November 2026" in page.text and 'data-tab="finance" class="tab-btn tab-btn-app active"' in page.text


def test_accounts_have_their_own_page_again(client):
    page = client.get("/accounts").text
    assert "No vault yet" in page and 'data-tab="accounts" class="tab-btn tab-btn-app active"' in page
    assert client.get("/explorer/info", params={"type": "vault", "uid": "x"}).status_code == 404


def test_the_old_explorer_folders_of_the_apps_open_their_pages(client):
    def where(folder):
        return client.get("/explorer", params={"folder": folder}, follow_redirects=False).headers.get("location", "")
    assert where("contacts") == "/contacts" and where("finance") == "/finance/transactions" and where("vault") == "/accounts"
    assert where("feeds") == "/feeds" and where("notebook") == "/notebook" and where("library") == "/library"
    assert where("music") == "/sound" and where("pictures") == "/pineart"
    html = {"accept": "text/html"}
    for url in ("/contacts", "/finance/transactions", "/accounts", "/library", "/notebook"):
        assert client.get(url, headers=html, follow_redirects=False).status_code == 200, url
