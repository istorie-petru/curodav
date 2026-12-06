"""A note per book made from its highlights: made at the first highlight, added to later, never rewritten."""

from __future__ import annotations

import pytest

from src import book_annotations, book_highlight_notes, db


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _book(conn):
    return db.upsert_citation(conn, {"title": "Groundwork", "type": "book"})


def test_note_is_made_once_and_grows(conn):
    cuid = _book(conn)
    first = book_annotations.add(conn, cuid, 0, "Act only according to that maxim")
    note = book_highlight_notes.add_highlight(conn, cuid, first, "Act only according to that maxim")
    second = book_annotations.add(conn, cuid, 1, "Kingdom of ends")
    assert book_highlight_notes.add_highlight(conn, cuid, second, "Kingdom of ends") == note
    text = db.get_notebook_document(conn, note)["content_md"]
    assert "maxim" in text and "Kingdom of ends" in text
    assert db.get_notebook_document(conn, note)["title"] == "Highlights: Groundwork"


def test_quote_can_leave_the_note_alone_or_with_the_highlight(conn):
    cuid = _book(conn)
    a = book_annotations.add(conn, cuid, 0, "Only this")
    note = book_highlight_notes.add_highlight(conn, cuid, a, "Only this")
    book_annotations.remove(conn, cuid, a)
    assert "Only this" in db.get_notebook_document(conn, note)["content_md"]
    b = book_annotations.add(conn, cuid, 0, "And this")
    book_highlight_notes.add_highlight(conn, cuid, b, "And this")
    assert book_highlight_notes.remove_quote(conn, b)
    assert "And this" not in db.get_notebook_document(conn, note)["content_md"]


def test_opted_out_book_makes_no_note(conn):
    cuid = _book(conn)
    book_highlight_notes.set_enabled(conn, cuid, False)
    a = book_annotations.add(conn, cuid, 0, "Quiet")
    assert book_highlight_notes.add_highlight(conn, cuid, a, "Quiet") == ""
