"""The contact view shows one value per row (2026-11-30): home and work phone and email, one website, address and profile.
What has no row (extra phones, a second address, other profiles) is sent back unchanged so a save never drops it."""

from __future__ import annotations

import re

from src import db
from src.routers import contacts as contacts_router

from tests.test_contacts_field_parity_phone_email import _fake_request, _make_contact, conn  # noqa: F401


def _view(conn, uid):
    return contacts_router.contact_detail(uid, _fake_request(f"/contacts/{uid}"), conn=conn).body.decode()


def _pairs(body, kind, value):
    names = re.findall(r'name="(%s_type|%s_%s)" value="([^"]*)"' % (kind, kind, value), body)
    types = [v for n, v in names if n.endswith("_type")]
    values = [v for n, v in names if not n.endswith("_type")]
    return list(zip(types, values))


def test_each_phone_and_email_has_its_own_row(conn):
    uid = _make_contact(conn)
    db.set_contact_phones(conn, uid, [{"type": "Cell", "value": "555-1111"}, {"type": "Work", "value": "555-2222"}])
    db.set_contact_emails(conn, uid, [{"type": "Work", "value": "a@work.com"}])
    body = _view(conn, uid)
    for label in ("Home phone", "Work phone", "Home email", "Work email", "Website", "Street", "City", "Postal code", "Country", "GitHub", "Other profile"):
        assert label in body
    assert 'href="tel:555-1111"' in body and 'href="tel:555-2222"' in body and 'href="mailto:a@work.com"' in body
    assert set(re.findall(r'class="contact-type-select[^>]*name="([^"]+)"', body)) <= {"address_type"}  # only an address has a type to pick


def test_a_cell_phone_keeps_its_own_row_and_extras_go_back_unchanged(conn):
    uid = _make_contact(conn)
    db.set_contact_phones(conn, uid, [{"type": "Cell", "value": "555-1111"}, {"type": "Work", "value": "555-2222"},
                                      {"type": "Fax", "value": "555-3333"}])
    db.set_contact_websites(conn, uid, [{"type": "Home", "url": "https://a.example"}, {"type": "Work", "url": "https://b.example"}])
    body = _view(conn, uid)
    assert {p for p in _pairs(body, "phone", "value") if p[1]} == {("Cell", "555-1111"), ("Work", "555-2222"), ("Fax", "555-3333")}
    assert [u for u in re.findall(r'name="website_url" value="([^"]*)"', body) if u] == ["https://a.example", "https://b.example"]
