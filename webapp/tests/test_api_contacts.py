"""Contacts over /api/v1 (read:contacts, write:contacts), used by Curodav Mini."""

from __future__ import annotations

from src import access_tokens
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


def _h(client, scopes):
    return _bearer(_personal_token(client, scopes)[1])


def test_contact_create_change_read_delete(app_client):
    w = _h(app_client, "write:contacts")
    made = app_client.post("/api/v1/contacts", json={
        "full_name": "Ada Lovelace", "org": "Analytical", "phones": [{"type": "Mobile", "value": "+40 700 111 222"}],
        "emails": [{"type": "Home", "value": "ada@example.org"}], "birthday": "1815-12-10"}, headers=w)
    assert made.status_code == 201
    body = made.json()
    uid = body["uid"]
    assert body["phones"] == [{"type": "Mobile", "value": "+40 700 111 222"}] and body["birthday"] == "1815-12-10"
    changed = app_client.patch(f"/api/v1/contacts/{uid}", json={"role": "Mathematician"}, headers=w).json()
    assert changed["role"] == "Mathematician" and changed["org"] == "Analytical" and changed["emails"][0]["value"] == "ada@example.org"
    listed = app_client.get("/api/v1/contacts?q=Ada", headers=w).json()["items"]
    assert [c["uid"] for c in listed] == [uid]
    assert app_client.get("/api/v1/contacts?updated_since=2999-01-01", headers=w).json()["items"] == []
    assert app_client.delete(f"/api/v1/contacts/{uid}", headers=w).json() == {"deleted": uid}
    assert app_client.get(f"/api/v1/contacts/{uid}", headers=w).status_code == 404


def test_contact_validation_and_scopes(app_client):
    w = _h(app_client, "write:contacts")
    assert app_client.post("/api/v1/contacts", json={"full_name": " "}, headers=w).status_code == 422
    assert app_client.post("/api/v1/contacts", json={"full_name": "X", "phones": "no"}, headers=w).status_code == 422
    assert app_client.patch("/api/v1/contacts/nope", json={"role": "x"}, headers=w).status_code == 404
    other = _h(app_client, "read:calendar")
    assert app_client.get("/api/v1/contacts", headers=other).status_code == 403
    assert app_client.post("/api/v1/contacts", json={"full_name": "X"}, headers=other).status_code == 403
    reader = _h(app_client, "read:contacts")
    assert app_client.get("/api/v1/contacts", headers=reader).status_code == 200
    assert app_client.post("/api/v1/contacts", json={"full_name": "X"}, headers=reader).status_code == 403


def test_mini_token_holds_contacts_scopes():
    assert "write:contacts" in access_tokens.APPS["mini"]["scopes"]
    assert "read:contacts" in access_tokens.normal_scopes("write:contacts").split()
