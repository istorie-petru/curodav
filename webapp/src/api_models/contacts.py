"""Contacts, people and organisations. canon: 12. Calendar, tasks, habits and contacts"""

from __future__ import annotations

from typing import Literal

from .common import Model


class ContactValue(Model):
    """A phone number or an email address."""

    type: str
    value: str


class ContactWebsite(Model):
    type: str
    url: str


class ContactAddress(Model):
    type: str
    po_box: str
    extended: str
    street: str
    city: str
    region: str
    postal_code: str
    country: str


class Contact(Model):
    """`title` is honorary (Dr). `org` is the organisation's name and `org_uid` its own contact, if any. `birthday` is YYYY-MM-DD, or
    --MM-DD without a year. `photo_version` is "" without a photo."""

    uid: str
    kind: Literal["person", "org"]
    org_uid: str
    full_name: str
    pseudonym: str
    title: str
    role: str
    org: str
    phones: list[ContactValue]
    emails: list[ContactValue]
    websites: list[ContactWebsite]
    addresses: list[ContactAddress]
    birthday: str
    notes: str
    photo_version: str
    archived: bool
    updated_at: str


class Contacts(Model):
    items: list[Contact]


class ContactDeleted(Model):
    """The uid of what was deleted."""

    deleted: str
