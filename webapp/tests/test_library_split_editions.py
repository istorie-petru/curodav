"""Migration 99: one library entry is one edition. An entry with several editions keeps the first; each other edition becomes
an entry of its own, and the handle, note links and note text that cited it follow it."""

from __future__ import annotations

import json

import pytest

from src import db
from src.migrations_library import split_editions


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _work_with_two_editions(conn):
    conn.execute("INSERT INTO citations (uid, type, title, authors_json, year, created_at) VALUES ('w1', 'book', 'Capital', ?, '1867', '2026-01-01')",
                 (json.dumps([{"family": "Marx", "given": "Karl"}]),))
    conn.execute("INSERT INTO citation_editions (uid, citation_uid, year, publisher, created_at) VALUES ('e1', 'w1', '1976', 'Penguin', '2026-01-01')")
    conn.execute("INSERT INTO citation_editions (uid, citation_uid, year, publisher, created_at) VALUES ('e2', 'w1', '1990', 'Vintage', '2026-01-02')")
    conn.execute("INSERT INTO citation_handles (handle, citation_uid, edition_uid, created_at) VALUES ('marx1990', 'w1', 'e2', '2026-01-03')")
    conn.execute("INSERT INTO notebook_documents (uid, title, content_json) VALUES ('n1', 'Note', ?)",
                 (json.dumps({"blocks": [{"type": "paragraph", "data": {"text": '<sup data-footnote-data="{&quot;citation&quot;:{&quot;uid&quot;:&quot;w1@e2&quot;}}">1</sup>'}}]}),))
    conn.execute("INSERT INTO notebook_citations (notebook_uid, citation_uid, edition_uid, position, created_at) VALUES ('n1', 'w1', 'e2', 0, '2026-01-03')")
    conn.commit()


def test_the_second_edition_becomes_its_own_entry_and_its_citations_follow(conn):
    _work_with_two_editions(conn)
    split_editions(conn)
    new = conn.execute("SELECT citation_uid FROM citation_editions WHERE uid = 'e2'").fetchone()[0]
    assert new != "w1"
    assert conn.execute("SELECT citation_uid FROM citation_editions WHERE uid = 'e1'").fetchone()[0] == "w1"
    copy = conn.execute("SELECT title, authors_json, year FROM citations WHERE uid = ?", (new,)).fetchone()
    assert tuple(copy) == ("Capital", json.dumps([{"family": "Marx", "given": "Karl"}]), "1867")
    assert conn.execute("SELECT citation_uid FROM citation_handles WHERE handle = 'marx1990'").fetchone()[0] == new
    assert conn.execute("SELECT citation_uid FROM notebook_citations WHERE notebook_uid = 'n1'").fetchone()[0] == new
    body = conn.execute("SELECT content_json FROM notebook_documents WHERE uid = 'n1'").fetchone()[0]
    assert f"{new}@e2" in body and "w1@e2" not in body


def test_an_entry_with_one_edition_is_left_alone_and_the_split_is_idempotent(conn):
    _work_with_two_editions(conn)
    split_editions(conn)
    before = conn.execute("SELECT COUNT(*) FROM citations").fetchone()[0]
    split_editions(conn)
    assert conn.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == before == 2
