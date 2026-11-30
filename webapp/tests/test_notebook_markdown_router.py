"""What the raw (Markdown) editor asks the server: names by id, and generated text for citations typed into the Markdown."""

from __future__ import annotations

import asyncio
import json

import pytest

from src import db
from src.routers import notebook_markdown as router


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


class _Request:
    def __init__(self, body):
        self.body = body

    async def json(self):
        return self.body


def _post(conn, markers):
    resp = asyncio.run(router.citations(_Request({"markers": markers}), conn=conn))
    return resp.status_code, json.loads(resp.body)


def test_names_give_each_note_title_by_id(conn):
    db.upsert_notebook_document(conn, {"uid": "n1", "title": "Union notes", "content_json": "{}", "document_type": "full", "note_type": "", "is_template": 0})
    names = json.loads(router.names(conn=conn).body)
    assert names["notes"]["n1"]["title"] == "Union notes"


def test_typed_citations_come_back_generated_with_ibid_by_their_place(conn):
    a = db.upsert_citation(conn, {"type": "book", "title": "Greek Roads", "year": "1999", "authors": [{"family": "Pop", "given": "Ana"}]})
    cite = lambda page, n: {"class": "cdx-footnote-ref", "data-note-id": f"md-{n}", "data-note": "", "data-cite": json.dumps({"mode": "auto", "uid": a, "secondary": "", "page": page})}
    status, body = _post(conn, [cite("12", 1), {"class": "cdx-footnote-ref", "data-note-id": "x", "data-note": "Own words"}, cite("14", 2), cite("15", 3)])
    assert status == 200
    kinds = [m.get("data-footnote-kind") for m in body["markers"]]
    assert kinds == ["page_citation", None, "opere_citato", "ibidem"]
    assert "Greek Roads" in body["markers"][0]["data-note"] and "data-cite" not in body["markers"][0]
    assert body["markers"][1]["data-note"] == "Own words"


def test_a_citation_naming_no_source_is_kept_as_a_plain_note(conn):
    status, body = _post(conn, [{"class": "cdx-footnote-ref", "data-note-id": "md-1", "data-note": "",
                                 "data-cite": json.dumps({"mode": "cf.", "uid": "nobody2020", "secondary": "", "page": "4"})}])
    assert status == 200
    marker = body["markers"][0]
    assert "data-cite" not in marker and "data-footnote-kind" not in marker
    assert marker["data-note"] == "[cf. @nobody2020, 4]"


def test_a_malformed_request_is_refused_with_a_message(conn):
    status, body = _post(conn, "nope")
    assert status == 400 and body["field"] == "markers"
