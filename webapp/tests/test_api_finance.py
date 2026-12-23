"""Finance over the REST API, as the Curodav Purse app uses it."""

from __future__ import annotations

import uuid

import pytest

from src import api_contract, db, finance, tags
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401

API = "/api/v1/finance"


@pytest.fixture(autouse=True)
def _strict(monkeypatch):
    monkeypatch.setenv(api_contract.STRICT, "1")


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


def test_an_account_is_added_once_under_the_phones_uid(money):
    client, _bank = money
    h, uid = _h(client), str(uuid.uuid4())
    body = {"uid": uid, "name": "Card", "type": "credit_card", "currency": "EUR", "opening_balance": -2500, "opening_date": "2026-01-10"}
    made = client.post(f"{API}/accounts", json=body, headers=h)
    again = client.post(f"{API}/accounts", json={**body, "name": "Other"}, headers=h)
    assert made.status_code == again.status_code == 201 and made.json() == again.json()
    assert (made.json()["name"], made.json()["balance"], made.json()["closed"]) == ("Card", -2500, False)
    assert len(client.get(API, headers=h).json()["accounts"]) == 2
    for wrong in ({"uid": "x"}, {"name": "bank"}, {"name": ""}, {"type": "gold"}, {"currency": "XXX"}, {"opening_balance": 1.5}, {"opening_date": "soon"}):
        assert client.post(f"{API}/accounts", json={**body, "uid": str(uuid.uuid4()), "name": "New", **wrong}, headers=h).status_code == 422, wrong
    assert client.post(f"{API}/accounts", json=body, headers=_h(client, "read:finance")).status_code == 403


def test_monthly_limits_are_read_set_and_taken_away(money):
    client, _bank = money
    h = _h(client)
    assert client.get(API, headers=h).json()["limits"] == []
    for amount in (50000, 60000):  # made, then changed
        got = client.put(f"{API}/limits", json={"tag": "food", "currency": "RON", "amount": amount}, headers=h)
        assert got.status_code == 200 and got.json() == {"tag": "food", "currency": "RON", "amount": amount}
    client.put(f"{API}/limits", json={"tag": "food", "currency": "EUR", "amount": 100}, headers=h)
    assert [(x["currency"], x["amount"]) for x in client.get(API, headers=h).json()["limits"]] == [("EUR", 100), ("RON", 60000)]
    for wrong in ({"amount": 0}, {"amount": "5"}, {"tag": " "}, {"currency": "XXX"}):
        assert client.put(f"{API}/limits", json={"tag": "food", "currency": "RON", "amount": 5, **wrong}, headers=h).status_code == 422, wrong
    client.delete(f"{API}/limits/food", params={"currency": "EUR"}, headers=h)
    assert [x["currency"] for x in client.get(API, headers=h).json()["limits"]] == ["RON"]
    for _ in range(2):  # one already gone is no error
        assert client.delete(f"{API}/limits/food", headers=h).json() == {"tag": "food"}
    assert client.get(API, headers=h).json()["limits"] == []


def test_a_transfer_between_currencies_says_what_arrives(money):
    client, bank = money
    h, euro = _h(client), str(uuid.uuid4())
    client.post(f"{API}/accounts", json={"uid": euro, "name": "Euro", "type": "savings", "currency": "EUR", "opening_date": "2026-01-01"}, headers=h)
    move = _spend(bank, type="transfer", to_account_uid=euro, amount=50000, tags=[])
    assert client.post(f"{API}/transactions", json=move, headers=h).status_code == 422
    assert client.post(f"{API}/transactions", json={**move, "to_amount": -5}, headers=h).status_code == 422
    assert client.post(f"{API}/transactions", json={**move, "to_amount": 10000}, headers=h).json()["to_amount"] == 10000
    assert {a["name"]: a["balance"] for a in client.get(API, headers=h).json()["accounts"]} == {"Bank": 50000, "Euro": 10000}
    url = f"{API}/transactions/{move['uid']}"
    # A phone from before this field changes the note only: what arrived stays. With another amount it must say so.
    assert client.put(url, json={**move, "description": "Trip"}, headers=h).json()["to_amount"] == 10000
    assert client.put(url, json={**move, "amount": 60000}, headers=h).status_code == 422
    assert client.put(url, json={**move, "amount": 60000, "to_amount": 12000}, headers=h).json()["to_amount"] == 12000


def test_a_balance_correction_keeps_its_sign_and_nothing_else_may_have_one(money):
    client, bank = money
    h = _h(client)
    fix = _spend(bank, type="adjustment", amount=-300, tags=[])
    assert client.post(f"{API}/transactions", json=fix, headers=h).json()["amount"] == -300
    assert client.put(f"{API}/transactions/{fix['uid']}", json={**fix, "amount": -500}, headers=h).json()["amount"] == -500
    assert client.get(API, headers=h).json()["accounts"][0]["balance"] == 99500
    assert client.post(f"{API}/transactions", json=_spend(bank, type="adjustment", amount=0), headers=h).status_code == 422
    for kind in ("expense", "income", "transfer"):
        assert client.post(f"{API}/transactions", json=_spend(bank, type=kind, amount=-5), headers=h).status_code == 422


def test_scheduled_payments_are_no_longer_offered(money):
    client, bank = money
    with _db(client) as conn:
        uid = finance.save_scheduled(conn, {"date": "2026-02-05", "type": "expense", "amount": 150000, "account_uid": bank, "to_account_uid": None,
                                            "description": "Rent", "recurrence": "FREQ=MONTHLY", "task_uid": None, "tags": []})
    h = _h(client)
    assert client.get(API, headers=h).json()["scheduled"] == []
    assert client.post(f"{API}/scheduled/{uid}/post", json={"date": "2026-02-05"}, headers=h).status_code in (404, 405)
    assert client.get(f"{API}/transactions", headers=h).json()["items"] == []


def test_finance_switched_off_answers_not_found(monkeypatch, request):
    monkeypatch.setenv("CC_MODULES", "notebook")
    app_client = request.getfixturevalue("app_client")
    assert app_client.get(API, headers=_h(app_client)).status_code == 404
