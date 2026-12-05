"""Contacts, Finance and the Accounts vault in the explorer: their folders, their items, deleting, and the old pages redirecting here."""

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


def test_contacts_folders_info_and_delete(client):
    _seed(client)
    page = client.get("/explorer", params={"folder": "contacts"}).text
    assert "Ada Lovelace" in page and "Old Friend" in page and 'data-xt-key="disk"' in page  # one list; the archived are marked, not in a subfolder
    assert 'data-title="Archived"' not in page
    pane = client.get("/explorer/info", params={"type": "contact", "uid": "p1"}).text
    assert "Analytical" in pane and 'data-open="/contacts/p1"' in page  # opened from the row and its menu, not from the pane
    assert client.post("/explorer/delete", json={"items": [{"type": "contact", "uid": "p1"}]}).json()["deleted"] == 1
    with _conn(client) as conn:
        assert db.get_contact(conn, "p1") is None


def test_finance_folder_shows_the_month_and_totals(client):
    page = client.get("/explorer", params={"folder": "finance", "month": "2026-11"})
    assert page.status_code == 200 and "November 2026" in page.text and "Income" in page.text and "Net" in page.text


def test_a_locked_vault_shows_no_entries(client):
    page = client.get("/explorer", params={"folder": "vault"}).text
    assert "There is no vault yet" in page or "The vault is locked" in page
    assert client.get("/explorer/info", params={"type": "vault", "uid": "x"}).status_code == 404


def test_old_pages_open_in_the_explorer(client):
    html = {"accept": "text/html"}
    def where(url, **params):
        return client.get(url, params=params, headers=html, follow_redirects=False).headers.get("location", "")
    assert where("/contacts") == "/explorer?folder=contacts"
    assert where("/finance/transactions", account="a1", month="2026-10") == "/explorer?folder=finance%3Aacct%3Aa1&month=2026-10"
    assert where("/accounts", view="trash") == "/explorer?folder=vault%3Atrash"
    assert where("/accounts", space="_") == "/explorer?folder=vault%3Aspace%3A"


def test_contacts_group_by_and_tag_filter(client):
    _seed(client)
    with _conn(client) as conn:
        db.upsert_contact(conn, {"uid": "p3", "full_name": "Grace Hopper", "org": "Navy"})
    page = client.get("/explorer", params={"folder": "contacts"}).text
    assert 'explorer-group-head' in page and ">A<" in page and ">G<" in page
    by_org = client.get("/explorer", params={"folder": "contacts", "group": "org"}).text
    assert ">Analytical<" in by_org and ">Navy<" in by_org


def test_finance_ledger_groups_income_and_expenses(client):
    with _conn(client) as conn:
        clean, _ = finance.validate_account(conn, {"name": "Bank", "type": "bank", "currency": "EUR", "opening_balance": "0", "opening_date": "2026-01-01"})
        acct = finance.save_account(conn, clean)
        for kind, amount, text in (("income", "1200", "Salary"), ("expense", "40", "Books")):
            clean, err = finance.validate_transaction(conn, {"date": "2026-11-05", "description": text, "account_uid": acct, "type": kind, "amount": amount})
            assert not err, err
            finance.save_transaction(conn, clean)
    page = client.get("/explorer", params={"folder": "finance", "month": "2026-11"}).text
    assert page.index(">Income<") < page.index("Salary") < page.index(">Expenses<") < page.index("Books")
    assert "explorer-group-total" in page
