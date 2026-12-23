"""Core rule (SP-1): every table belongs to the hub or to one app, so it is known what moves when an app gets its own database."""

from __future__ import annotations

from collections import Counter

import pytest

import src.main  # noqa: F401  declares every module, so their migrations run too
from src import db, table_owners
from src.apps.captures import server
from src.apps.kit import store as kit_store


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    with db.connect(tmp_path_factory.mktemp("owners") / "curodav.sqlite") as conn:
        yield {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def test_every_table_of_a_new_database_has_an_owner(fresh):
    unclaimed = sorted(t for t in fresh if table_owners.owner_of(t) is None)
    assert not unclaimed, f"name their owner in src/table_owners.py: {unclaimed}"


def test_no_table_is_claimed_twice():
    twice = [t for t, n in Counter(table_owners.HUB + table_owners.PLACK + table_owners.SOUND + table_owners.PINEART).items() if n > 1]
    assert not twice


def test_a_tables_name_says_its_app(fresh):
    """Sound's, Pineart's and Plack's own prefixes never appear under another owner, so a new table lands where it belongs."""
    prefixes = {"music_": "sound", "art_": "pineart", "plack_": "plack", "video_": "plack", "citation": "plack"}
    wrong = {t: table_owners.owner_of(t) for t in fresh for prefix, owner in prefixes.items() if t.startswith(prefix) and table_owners.owner_of(t) != owner}
    assert not wrong


def test_captures_database_holds_only_its_own_tables(tmp_path):
    server.prepare(tmp_path / "captures.sqlite")
    conn = kit_store.connect(tmp_path / "captures.sqlite")
    try:
        found = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'captures_%'")}
    finally:
        conn.close()
    assert found and not any(table_owners.owner_of(t) for t in found)
