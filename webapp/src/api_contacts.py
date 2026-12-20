"""Contacts over the REST API: read, add, change and delete one contact (the Mini phone app uses these).

Feature document: curodav-notes/documentation/features/contacts.md

Plain fields only: kind (person or org), name, pseudonym, honorary title, organization, role, phones, emails, websites,
addresses, birthday and notes. A person's organization links to the organization of that name when there is one (org_uid).
Tags, social profiles and the photo stay on the web. Lists replace whole when sent (like the web form); fields left out keep
their value. Changes use the same save as the web form, so the birthday event follows.
"""

from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from . import clock, db
from .api_write import EditError

_TEXT = ("full_name", "pseudonym", "title", "role", "org", "notes")
_ADDRESS = ("type", "po_box", "extended", "street", "city", "region", "postal_code", "country")


def _items(value: Any, name: str, keys: tuple[str, ...]) -> list[dict[str, str]]:
    if not isinstance(value, list) or not all(isinstance(i, dict) for i in value):
        raise EditError("invalid", f"{name} must be a list of objects")
    return [{k: str(i.get(k) or "").strip() for k in keys} for i in value]


def shape(contact: dict[str, Any]) -> dict[str, Any]:
    """One contact as the API shows it; the photo is fetched apart by its `photo_version`."""
    return {
        "uid": contact["uid"], "kind": contact.get("kind") or "person", "org_uid": contact.get("org_uid") or "",
        "full_name": contact.get("full_name") or "", "pseudonym": contact.get("pseudonym") or "",
        "title": contact.get("title") or "", "role": contact.get("role") or "", "org": contact.get("org") or "",
        "phones": [{"type": p["type"], "value": p["value"]} for p in contact.get("phones", [])],
        "emails": [{"type": e["type"], "value": e["value"]} for e in contact.get("emails", [])],
        "websites": [{"type": w["type"], "url": w["url"]} for w in contact.get("websites", [])],
        "addresses": [{k: a.get(k) or "" for k in _ADDRESS} for a in contact.get("addresses", [])],
        "birthday": contact.get("birthday") or "", "notes": contact.get("notes") or "",
        "photo_version": contact.get("photo_version") or "", "archived": bool(contact.get("archived_at")),
        "updated_at": contact.get("updated_at") or "",
    }


def list_contacts(conn: sqlite3.Connection, q: str = "", updated_since: str = "", include_archived: bool = False) -> list[dict[str, Any]]:
    rows = db.list_contacts(conn, q or None, include_archived)
    return [shape(c) for c in rows if not updated_since or (c.get("updated_at") or "") > updated_since]


def get_contact(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    contact = db.get_contact(conn, uid)
    if contact is None or contact.get("is_draft"):
        raise EditError("not_found", f"No contact with uid {uid}")
    return shape(contact)


def save_contact(conn: sqlite3.Connection, *, uid: str = "", fields: dict[str, Any]) -> dict[str, Any]:
    """Adds a contact, or changes the one with `uid`."""
    existing = db.get_contact(conn, uid) if uid else None
    if uid and (existing is None or existing.get("is_draft")):
        raise EditError("not_found", f"No contact with uid {uid}")
    row = dict(existing or {})
    for key in _TEXT:
        if key in fields:
            if not isinstance(fields[key], str):
                raise EditError("invalid", f"{key} must be text")
            row[key] = fields[key].strip() or None
    if "kind" in fields:
        if fields["kind"] not in ("person", "org"):
            raise EditError("invalid", "kind must be person or org")
        if existing and fields["kind"] != (existing.get("kind") or "person"):
            raise EditError("invalid", "kind cannot change")
        row["kind"] = fields["kind"]
    if not row.get("full_name"):
        raise EditError("invalid", "full_name is required")
    if "phones" in fields:
        row["phones"] = _items(fields["phones"], "phones", ("type", "value"))
    if "emails" in fields:
        row["emails"] = _items(fields["emails"], "emails", ("type", "value"))
    if "websites" in fields:
        row["websites"] = _items(fields["websites"], "websites", ("type", "url"))
    if "addresses" in fields:
        row["addresses"] = _items(fields["addresses"], "addresses", _ADDRESS)
    if "birthday" in fields:
        text = str(fields["birthday"] or "").strip()
        try:
            row["birthday"] = db.parse_contact_birthday(text) if text else None
        except ValueError as exc:
            raise EditError("invalid", str(exc)) from None
    now = clock.now().isoformat()
    row["uid"] = uid or str(uuid.uuid4())
    row.setdefault("created_at", now)
    row["updated_at"] = now
    # tags and social profiles are not edited here, so they are left as the web has them
    row.pop("tags", None)
    row.pop("social_profiles", None)
    for key in ("phones", "emails", "websites", "addresses"):
        if key not in fields:
            row.pop(key, None)
    db.upsert_contact(conn, row)
    return get_contact(conn, row["uid"])


def delete_contact(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    get_contact(conn, uid)
    db.delete_contact(conn, uid)
    return {"deleted": uid}


def photo(conn: sqlite3.Connection, uid: str) -> tuple[bytes, str]:
    import base64
    contact = db.get_contact(conn, uid)
    if not contact or not contact.get("photo_b64"):
        raise EditError("not_found", "No photo")
    kind = str(contact.get("photo_type") or "jpeg").lower()
    return base64.b64decode(contact["photo_b64"]), f"image/{kind if kind in ('jpeg', 'png', 'gif', 'webp') else 'jpeg'}"
