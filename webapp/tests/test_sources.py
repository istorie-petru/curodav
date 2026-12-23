"""Notebook Sources (canon 6.4, 5.9.0): sources.bib written and read back, migration 186 from the Library, citing an owned Plack
book, the Sources page and window, and the picker."""

from __future__ import annotations

import json

import pytest
from starlette.requests import Request

from src import citation_handles, db, migrations_sources, sources, sources_bib, sources_find
from src.routers import sources as sources_router


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _request(path="/notebook/sources", query=b"", navigate=False):
    headers = [(b"sec-fetch-mode", b"navigate")] if navigate else []
    return Request({"type": "http", "method": "GET", "path": path, "query_string": query, "scheme": "http",
                    "server": ("testserver", 80), "root_path": "", "headers": headers})


def _bib(conn) -> str:
    return sources.path(conn).read_text(encoding="utf-8")


def test_a_source_is_written_to_sources_bib_keyed_by_its_handle(conn):
    ref = sources.create(conn, {"title": "Istoria românilor", "type": "book", "year": "1966", "publisher": "Editura Științifică",
                                "authors": [{"family": "Giurescu", "given": "Constantin C."}], "keywords": ["history"]})
    text = _bib(conn)
    assert "@book{giurescu1966," in text and "author = {Giurescu, Constantin C.}" in text and "publisher = {Editura Științifică}" in text
    assert f"curodavid = {{{ref}}}" in text and "keywords = {history}" in text
    assert sources.get(conn, ref)["handle"] == "giurescu1966"


def test_the_bib_reads_back_what_it_wrote(conn):
    rec = {"uid": "u1", "type": "manga", "title": "50% & {braces}_x", "authors": [{"family": "Le Guin", "given": "Ursula K."}, {"family": "NASA", "given": ""}],
           "year": "1969", "container_title": "", "pages": "10--20", "url": "https://example.org/a_b", "plack_uid": "p1", "keywords": ["a", "b"]}
    item = sources_bib.parse(sources_bib.entry("leguin1969", rec))[0]
    back = sources_bib.to_source(item)
    assert back["handle"] == "leguin1969" and back["type"] == "manga" and back["title"] == "50% & {braces}_x"
    assert back["authors"] == rec["authors"] and back["url"] == rec["url"] and back["uid"] == "u1" and back["plack_uid"] == "p1"
    assert back["keywords"] == ["a", "b"] and back["pages"] == "10--20"


def test_a_zotero_entry_is_read_with_its_usual_fields():
    text = """@comment{x}
@Article{smith2001,
  author = {Smith, John and Jane Doe},
  title = {{A Study}},
  journal = "Annals",
  year = 2001,
  doi = {10.1/x},
  abstract = {kept as it is},
}"""
    back = sources_bib.to_source(sources_bib.parse(text)[0])
    assert back["type"] == "article-journal" and back["title"] == "A Study" and back["container_title"] == "Annals" and back["year"] == "2001"
    assert back["authors"] == [{"family": "Smith", "given": "John"}, {"family": "Doe", "given": "Jane"}]
    assert back["extra"] == {"abstract": "kept as it is"}


def test_an_outside_edit_of_the_file_is_read_again(conn):
    ref = sources.create(conn, {"title": "Old title", "authors": [{"family": "Bloch", "given": "Marc"}], "year": "1924"})
    path = sources.path(conn)
    text = _bib(conn).replace("title = {Old title}", "title = {Les rois thaumaturges}").replace("bloch1924,", "rois,")
    text += "\n@book{new2020,\n  title = {Added in Zotero},\n  date = {2020},\n}\n"
    path.write_text(text, encoding="utf-8")
    counts = sources.sync_file(conn)
    assert counts["new"] == 1 and counts["changed"] == 1
    rec = sources.get(conn, ref)
    assert rec["title"] == "Les rois thaumaturges" and rec["handle"] == "rois"  # the same source, found by curodavid
    assert sources.by_handle(conn, "new2020")["title"] == "Added in Zotero"
    assert "curodavid" in _bib(conn).split("new2020")[1]  # written back with its new id


def test_an_entry_taken_out_of_the_file_goes_unless_a_note_cites_it(conn):
    db.upsert_notebook_document(conn, {"uid": "d1", "title": "Note", "blocks": [], "document_type": "full", "note_type": "", "created_at": "2026-01-01", "updated_at": "2026-01-01"})
    kept = sources.create(conn, {"title": "Cited"})
    gone = sources.create(conn, {"title": "Not cited"})
    db.set_notebook_citations(conn, "d1", [kept])
    path = sources.path(conn)
    entries = sources_bib.parse(_bib(conn))
    path.write_text(sources_bib.HEADER, encoding="utf-8")
    sources.sync_file(conn)
    assert sources.get(conn, kept) is not None and sources.get(conn, gone) is None
    assert len(entries) == 2


def test_an_unreadable_file_is_left_alone(conn):
    ref = sources.create(conn, {"title": "Safe"})
    sources.path(conn).write_text("@book{broken, title = {never closed", encoding="utf-8")
    sources.sync_file(conn)
    assert sources.get(conn, ref) is not None


def test_a_handle_must_be_free_and_well_formed(conn):
    a = sources.create(conn, {"title": "A", "handle": "taken"})
    b = sources.create(conn, {"title": "B"})
    with pytest.raises(sources.SourceError):
        sources.update(conn, b, {"handle": "TAKEN"})
    with pytest.raises(sources.SourceError):
        sources.update(conn, b, {"handle": "1bad"})
    assert sources.get(conn, a)["handle"] == "taken"


def _plack_book(conn, uid="p1", with_file=True, status=""):
    conn.execute("INSERT INTO citations (uid, type, title, authors_json, year, status, created_at) VALUES (?, 'book', 'Capital', ?, '1867', ?, '2026-01-01')",
                 (uid, json.dumps([{"family": "Marx", "given": "Karl"}]), status))
    conn.execute("INSERT INTO citation_editions (uid, citation_uid, publisher, file_name, created_at) VALUES (?, ?, 'Meissner', ?, '2026-01-01')",
                 (uid + "e", uid, "capital.epub" if with_file else ""))
    conn.commit()


def test_citing_an_owned_book_makes_its_source_and_nothing_in_plack(conn):
    _plack_book(conn)
    before = conn.execute("SELECT COUNT(*) FROM citations").fetchone()[0]
    handle = citation_handles.ensure(conn, "p1")
    rec = sources.by_handle(conn, handle)
    assert handle == "marx1867" and rec["uid"] == "p1" and rec["plack_uid"] == "p1" and rec["publisher"] == "Meissner"
    assert conn.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == before
    sources.create(conn, {"title": "Only cited"})
    assert conn.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == before


def test_the_picker_offers_sources_then_owned_books(conn):
    _plack_book(conn)
    sources.create(conn, {"title": "Capital and ideology", "authors": [{"family": "Piketty", "given": "Thomas"}], "year": "2019"})
    found = sources_find.picker(conn, "capital")
    assert [i["in_plack"] for i in found] == [False, True]
    assert found[1]["uid"] == "p1"
    citation_handles.ensure(conn, "p1")
    assert [i["in_plack"] for i in sources_find.picker(conn, "capital")] == [False, False]  # cited once, it is a source


def test_deleting_the_plack_book_unlinks_its_source(conn):
    _plack_book(conn)
    citation_handles.ensure(conn, "p1")
    db.delete_citation(conn, "p1")
    rec = sources.get(conn, "p1")
    assert rec is not None and rec["plack_uid"] == "" and "plackid" not in _bib(conn)


def test_migration_186_turns_cited_works_into_sources(conn):
    conn.execute("DELETE FROM sources")
    _plack_book(conn, "owned")  # has a file: stays in Plack, its source links to it
    _plack_book(conn, "cited", with_file=False)  # no file, not tracked: only a source now
    _plack_book(conn, "tracked", with_file=False, status="planned")  # no file but tracked: stays
    conn.execute("INSERT INTO citation_handles (handle, citation_uid, edition_uid, created_at) VALUES ('marx', 'owned', '', '2026-01-01')")
    db.upsert_notebook_document(conn, {"uid": "d1", "title": "Note", "blocks": [], "document_type": "full", "note_type": "", "created_at": "2026-01-01", "updated_at": "2026-01-01"})
    conn.execute("INSERT INTO notebook_citations (notebook_uid, citation_uid, edition_uid, position, created_at) VALUES ('d1', 'owned', '', 0, '2026-01-01')")
    conn.commit()
    migrations_sources.library_to_sources(conn)
    owned, cited = sources.get(conn, "owned"), sources.get(conn, "cited")
    assert owned["handle"] == "marx" and owned["plack_uid"] == "owned"
    assert cited is not None and cited["plack_uid"] == "" and db.get_citation(conn, "cited") is None
    assert db.get_citation(conn, "tracked") is not None and sources.get(conn, "tracked") is None
    assert [c["uid"] for c in db.list_notebook_citations(conn, "d1")] == ["owned"]


def test_the_sources_page_lists_them_and_the_window_edits_one(conn):
    ref = sources.create(conn, {"title": "Capital", "authors": [{"family": "Marx", "given": "Karl"}], "year": "1867", "type": "book"})
    page = sources_router.sources_page(_request(), q="", conn=conn).body.decode()
    assert "Capital" in page and "@marx1867" in page and "Marx" in page
    assert "No sources match" in sources_router.sources_page(_request(), q="zzzz", conn=conn).body.decode()
    window = sources_router.view(ref, _request(f"/notebook/sources/{ref}"), conn=conn).body.decode()
    assert 'action="/notebook/sources/' in window and "Cites as" in window and "Find details" in window
    moved = sources_router.view(ref, _request(f"/notebook/sources/{ref}", navigate=True), conn=conn)
    assert moved.status_code == 303 and moved.headers["location"] == f"/notebook/sources?open={ref}"


def test_authors_are_typed_as_family_given_pairs():
    assert sources_router._authors_from_text("Marx, Karl; Friedrich Engels; NASA") == [
        {"family": "Marx", "given": "Karl"}, {"family": "Engels", "given": "Friedrich"}, {"family": "NASA", "given": ""}]


def test_find_details_fills_only_what_is_empty_from_the_owned_book(conn):
    _plack_book(conn)
    ref = sources.create(conn, {"title": "Capital", "year": "1990", "plack_uid": "p1"})
    filled = sources_find.fill(conn, ref)
    rec = sources.get(conn, ref)
    assert "publisher" in filled and "authors" in filled and rec["publisher"] == "Meissner" and rec["year"] == "1990"
