"""Organisations in Contacts: a contact of kind org, the people linked to it, its Next and History, and the API."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timezone

import pytest

from src import api_contacts, db, migrations_contacts
from src.routers import contacts as contacts_router

from tests.test_contacts_field_parity_phone_email import _fake_request


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _contact(conn, uid, name, **extra):
    db.upsert_contact(conn, {"uid": uid, "full_name": name, "created_at": _now(), "updated_at": _now(), **extra})


def _save_person(conn, org, uid=None):
    """Saves a person through the web form, as the view does."""
    fields = dict(
        full_name="Ana Popescu", pseudonym="", title="", role="Product lead", org=org,
        phone_type=[], phone_value=[], email_type=[], email_value=[], website_type=[], website_url=[], address_type=[],
        address_po_box=[], address_extended=[], address_street=[], address_city=[], address_region=[], address_postal_code=[],
        address_country=[], social_type=[], social_value=[], birthday="", tags="", notes="", photo=None, conn=conn,
    )
    if uid:
        asyncio.run(contacts_router.update_contact(uid=uid, remove_photo="", **fields))
        return uid
    asyncio.run(contacts_router.create_contact(**fields))
    return next(c["uid"] for c in db.list_contacts(conn, kind="person") if c["full_name"] == "Ana Popescu")


def _task(conn, uid, title, status="active", due=None, completed=None):
    db.upsert_task(conn, {"uid": uid, "title": title, "description": "", "status": status, "progress": 0, "tags": [],
                          "due_at": due, "completed_at": completed, "created_at": _now(), "updated_at": _now()})


def _event(conn, uid, title, start):
    db.upsert_event(conn, {"uid": uid, "title": title, "description": "", "all_day": 0, "status": "active", "tags": [],
                           "start_at": start, "end_at": start, "created_at": _now(), "updated_at": _now()})


def test_the_migration_adds_kind_and_link_and_runs_twice(tmp_path):
    raw = sqlite3.connect(tmp_path / "old.sqlite")
    raw.execute("CREATE TABLE contacts (uid TEXT PRIMARY KEY, full_name TEXT, org TEXT)")
    raw.execute("INSERT INTO contacts VALUES ('c1', 'Ana', 'Acme')")
    for _ in range(2):
        migrations_contacts.organisations(raw)
    assert raw.execute("SELECT kind, org_uid FROM contacts").fetchone() == ("person", None)


def test_a_typed_organisation_is_made_once_and_linked(conn):
    ana = _save_person(conn, "Acme")
    _contact(conn, "dan", "Dan Radu", org="acme ")
    orgs = db.list_contacts(conn, kind="org")
    assert [o["full_name"] for o in orgs] == ["Acme"]
    assert db.get_contact(conn, ana)["org_uid"] == orgs[0]["uid"]
    dan = db.get_contact(conn, "dan")
    assert dan["org_uid"] == orgs[0]["uid"] and dan["org"] == "Acme"


def test_renaming_an_organisation_renames_it_on_its_people_and_deleting_keeps_the_text(conn):
    ana = _save_person(conn, "Acme")
    org = db.get_contact(conn, db.get_contact(conn, ana)["org_uid"])
    db.upsert_contact(conn, {**org, "full_name": "Acme Labs", "updated_at": _now()})
    assert db.get_contact(conn, ana)["org"] == "Acme Labs"
    db.delete_contact(conn, org["uid"])
    after = db.get_contact(conn, ana)
    assert after["org_uid"] is None and after["org"] == "Acme Labs"


def test_names_typed_before_organisations_existed_become_organisations(conn):
    db.upsert_contact(conn, {"uid": "a", "full_name": "Ana", "org": "Globex", "created_at": _now(), "updated_at": _now()})
    db.upsert_contact(conn, {"uid": "b", "full_name": "Bo", "org": "globex", "created_at": _now(), "updated_at": _now()})
    assert db.unlinked_organisation_names(conn) == ["Globex"]
    assert db.make_organisations_from_names(conn) == 1
    org = db.list_contacts(conn, kind="org")[0]
    assert {db.get_contact(conn, u)["org_uid"] for u in ("a", "b")} == {org["uid"]}
    assert db.unlinked_organisation_names(conn) == []


def test_next_and_history_split_and_include_the_people(conn):
    _contact(conn, "org", "Acme", kind="org")
    _contact(conn, "ana", "Ana", org="Acme")
    _task(conn, "t-open", "Send the contract", due="2026-12-20")
    _task(conn, "t-done", "Prepare questions", status="done", completed="2026-12-03T10:00")
    _event(conn, "e-past", "Meeting at Acme", "2026-12-04T10:00:00")
    _event(conn, "e-next", "Call with Ana", "2027-01-06T10:00:00")
    db.set_object_contacts(conn, "task", "t-open", ["org"])
    db.set_object_contacts(conn, "task", "t-done", ["ana"])
    db.set_object_contacts(conn, "event", "e-past", ["org", "ana"])
    db.set_object_contacts(conn, "event", "e-next", ["ana"])
    now = "2026-12-18T20:00"
    timeline = db.split_next_history(db.list_contact_objects(conn, "org", now), now)
    assert [i["uid"] for i in timeline["next"]] == ["t-open", "e-next"]
    assert {i["uid"] for i in timeline["history"]} == {"e-past", "t-done"}
    summary = db.organisation_summaries(conn, now)["org"]
    assert summary["people"] == 1 and summary["next"] == "2026-12-20"


def test_history_runs_newest_first_and_next_soonest_first_with_undated_tasks_last():
    objects = {"tasks": [{"uid": "a", "title": "a", "status": "active", "due_at": None},
                         {"uid": "b", "title": "b", "status": "active", "due_at": "2026-12-30"},
                         {"uid": "c", "title": "c", "status": "done", "completed_at": "2026-11-01"}],
               "events": [{"uid": "d", "title": "d", "start_at": "2026-12-01T09:00", "series": False}]}
    split = db.split_next_history(objects, "2026-12-18T20:00")
    assert [i["uid"] for i in split["next"]] == ["b", "a"]
    assert [i["uid"] for i in split["history"]] == ["d", "c"]


def test_the_organisations_view_and_an_organisation_window(conn):
    _contact(conn, "org", "Acme", kind="org")
    _contact(conn, "ana", "Ana Popescu", org="Acme", role="Product lead")
    people = contacts_router.list_contacts(_fake_request("/contacts"), view="", conn=conn).body.decode()
    assert "Ana Popescu" in people and ">Acme<" not in people
    orgs = contacts_router.list_contacts(_fake_request("/contacts"), view="org", conn=conn).body.decode()
    assert "avatar-square" in orgs and "1 person" in orgs and "Ana Popescu" not in orgs
    assert 'href="/contacts/new?kind=org"' in orgs
    window = contacts_router.contact_detail("org", _fake_request("/contacts/org"), conn=conn).body.decode()
    assert "People" in window and "Product lead" in window and "Birthday" not in window
    person = contacts_router.contact_detail("ana", _fake_request("/contacts/ana"), conn=conn).body.decode()
    assert 'href="/contacts/org" data-modal>Acme</a>' in person


def test_an_empty_contact_s_notes_editor_is_empty(conn):
    _contact(conn, "ana", "Ana")
    body = contacts_router.contact_detail("ana", _fake_request("/contacts/ana"), conn=conn).body.decode()
    assert ">None</textarea>" not in body


def test_the_api_shows_and_saves_the_kind(conn):
    made = api_contacts.save_contact(conn, fields={"full_name": "Acme", "kind": "org"})
    assert made["kind"] == "org"
    ana = api_contacts.save_contact(conn, fields={"full_name": "Ana", "org": "Acme"})
    assert ana["kind"] == "person" and ana["org_uid"] == made["uid"]
    with pytest.raises(Exception):
        api_contacts.save_contact(conn, uid=made["uid"], fields={"kind": "person"})
