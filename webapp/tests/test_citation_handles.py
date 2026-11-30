"""Citation handles (Markdown build plan step 1): made on first citing, from author and year, unique, editable, the BibLaTeX key,
and accepted by the API's [@handle, page] endnotes."""

import json

import pytest

from src import api_endnotes, biblatex, citation_handles, db


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def _work(conn, title, family, year, given="Constantin"):
    return db.upsert_citation(conn, {"title": title, "type": "book", "year": year, "authors": [{"family": family, "given": given}]})


def _marker(ref):
    data = json.dumps({"citation": {"uid": ref}, "page": "45"}).replace('"', "&quot;")
    return f'<sup class="cdx-footnote-ref" data-note="x" data-footnote-kind="page_citation" data-footnote-data="{data}"></sup>'


def test_a_source_gets_its_handle_when_a_note_first_cites_it(conn):
    a = _work(conn, "Istoria românilor", "Giurescu", "1966")
    b = _work(conn, "Istoria românilor II", "Giurescu", "1966")
    never = _work(conn, "Uncited", "Pop", "2019")
    note = {"blocks": [{"type": "paragraph", "data": {"text": "One" + _marker(a) + " two" + _marker(b)}}]}
    db.upsert_notebook_document(conn, {"uid": "n1", "title": "N", "content_json": json.dumps(note), "document_type": "simple",
                                       "note_type": "", "is_template": 0, "created_at": "2026-11-30", "updated_at": "2026-11-30"})
    db.set_notebook_document_content(conn, "n1", note)
    assert citation_handles.handle_for(conn, a) == "giurescu1966" and citation_handles.handle_for(conn, b) == "giurescu1966b"
    assert citation_handles.handle_for(conn, never) == ""


def test_diacritics_no_author_editions_and_renaming(conn):
    a = _work(conn, "Studii", "Kogălniceanu", "1891", "Mihail")
    assert citation_handles.ensure(conn, a) == "kogalniceanu1891"
    untitled = db.upsert_citation(conn, {"title": "Istoria Transilvaniei", "type": "book", "year": "1971", "authors": []})
    assert citation_handles.ensure(conn, untitled) == "istoria1971"
    ed = db.save_edition(conn, a, {"year": "1975"})
    assert citation_handles.ensure(conn, f"{a}@{ed}") == "kogalniceanu1975"
    with pytest.raises(citation_handles.HandleError):
        citation_handles.set_handle(conn, untitled, "kogalniceanu1891")
    with pytest.raises(citation_handles.HandleError):
        citation_handles.set_handle(conn, untitled, "1bad handle")
    citation_handles.set_handle(conn, untitled, "ist1971")
    assert citation_handles.resolve(conn, "IST1971") == (untitled, "")


def test_the_bib_file_is_keyed_by_handle_and_the_api_cites_by_handle(conn):
    a = _work(conn, "Istoria românilor & co", "Giurescu", "1966")
    citation_handles.ensure(conn, a)
    text = biblatex.bib(conn)
    assert text.startswith("@book{giurescu1966,") and "author = {Giurescu, Constantin}" in text and r"\&" in text
    blocks = [{"type": "paragraph", "data": {"text": '<sup class="cdx-footnote-ref" data-note-id="md-1" data-note="" data-cite="'
               + json.dumps({"mode": "auto", "uid": "giurescu1966", "secondary": "", "page": "45"}).replace('"', "&quot;") + '"></sup>'}}]
    api_endnotes.resolve(conn, blocks)
    assert "Giurescu" in blocks[0]["data"]["text"] and a in blocks[0]["data"]["text"]
