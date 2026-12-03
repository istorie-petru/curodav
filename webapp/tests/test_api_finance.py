"""Finance over the REST API, as the Curodav Purse app uses it."""

from __future__ import annotations

import uuid

import pytest

from src import db, finance, tags
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401

API = "/api/v1/finance"


def _h(client, scopes="write:finance"):
    return _bearer(_personal_token(client, scopes)[1])


def _db(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


@pytest.fixture()
def money(app_client):
    with _db(app_client) as conn:
        bank = finance.save_account(conn, {"name": "Bank", "abbreviation": "", "type": "bank", "currency": "RON",
                                           "opening_balance": 100000, "opening_date": "2026-01-01"})
        tags.add_tag(conn, "food")
    return app_client, bank


def _spend(bank, uid=None, **more):
    return {"uid": uid or str(uuid.uuid4()), "date": "2026-02-03", "type": "expense", "amount": 4250, "account_uid": bank,
            "description": "Lunch", "tags": ["food"], **more}


def test_money_needs_its_own_scope(money):
    client, bank = money
    for scopes in ("read:notes read:calendar", "read:media write:files", "read"):
        assert client.get(API, headers=_h(client, scopes)).status_code == 403
    reading = _h(client, "read:finance")
    assert client.get(API, headers=reading).status_code == 200
    assert client.post(f"{API}/transactions", json=_spend(bank), headers=reading).status_code == 403


def test_a_repeated_add_makes_one_transaction(money):
    client, bank = money
    h, body = _h(client), _spend(bank)
    first = client.post(f"{API}/transactions", json=body, headers=h)
    again = client.post(f"{API}/transactions", json={**body, "amount": 9999}, headers=h)
    assert first.status_code == again.status_code == 201 and again.json()["amount"] == 4250
    found = client.get(f"{API}/transactions", headers=h).json()
    assert [t["amount"] for t in found["items"]] == [4250] and found["next"] is None and found["items"][0]["tags"] == ["food"]
    (account,) = client.get(API, headers=h).json()["accounts"]
    assert account["balance"] == 100000 - 4250


def test_change_delete_and_pages(money):
    client, bank = money
    h = _h(client)
    uids = [client.post(f"{API}/transactions", json=_spend(bank, date=f"2026-02-0{i}"), headers=h).json()["uid"] for i in range(1, 4)]
    page = client.get(f"{API}/transactions", params={"limit": 2}, headers=h).json()
    assert [t["uid"] for t in page["items"]] == uids[:0:-1] and page["next"] == 2
    assert client.get(f"{API}/transactions", params={"since": "2026-02-03"}, headers=h).json()["items"][0]["uid"] == uids[2]
    changed = client.put(f"{API}/transactions/{uids[0]}", json=_spend(bank, amount=100, tags=[]), headers=h).json()
    assert (changed["amount"], changed["tags"]) == (100, [])
    for _ in range(2):
        assert client.delete(f"{API}/transactions/{uids[0]}", headers=h).status_code == 200
    assert client.put(f"{API}/transactions/{uids[0]}", json=_spend(bank), headers=h).status_code == 404


def test_bad_input_is_refused(money):
    client, bank = money
    h = _h(client)
    for wrong in ({"amount": 0}, {"amount": 12.5}, {"amount": "12"}, {"uid": "not-a-uuid"}, {"account_uid": "nope"},
                  {"date": "2025-12-31"}, {"type": "gift"}, {"tags": "food"}):
        assert client.post(f"{API}/transactions", json={**_spend(bank), **wrong}, headers=h).status_code == 422, wrong
    assert client.get(f"{API}/transactions", headers=h).json()["items"] == []


def test_a_scheduled_payment_is_posted_once(money):
    client, bank = money
    with _db(client) as conn:
        uid = finance.save_scheduled(conn, {"date": "2026-02-05", "type": "expense", "amount": 150000, "account_uid": bank, "to_account_uid": None,
                                            "description": "Rent", "recurrence": "FREQ=MONTHLY", "task_uid": None, "tags": []})
    h = _h(client)
    (row,) = client.get(API, headers=h).json()["scheduled"]
    assert client.post(f"{API}/scheduled/{uid}/post", json={"date": row["date"]}, headers=h).json()["description"] == "Rent"
    assert client.post(f"{API}/scheduled/{uid}/post", json={"date": row["date"]}, headers=h).status_code == 409
    assert len(client.get(f"{API}/transactions", headers=h).json()["items"]) == 1


def test_finance_switched_off_answers_not_found(monkeypatch, request):
    monkeypatch.setenv("CC_MODULES", "notebook")
    app_client = request.getfixturevalue("app_client")
    assert app_client.get(API, headers=_h(app_client)).status_code == 404
