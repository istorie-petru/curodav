"""Texign documents: library citations reach the PDF as cited sources, and a document can be made of notes, tags and Markdown files."""

import io
import json
import zipfile

import pytest

from src import db, notebook_export, notebook_latex
from src.texign import citations, sources
from tests.test_notebook_export import client  # noqa: F401


def _book(conn, uid="c1"):
    db.upsert_citation(conn, {"uid": uid, "type": "book", "title": "Istoria", "year": "1966",
                              "authors": [{"family": "Giurescu", "given": "C."}], "created_at": "2026-01-01", "updated_at": "2026-01-01"})


def _cite(mode="auto", ref="c1", page="45", **extra):
    spec = {"mode": mode, "uid": ref, "secondary": "", "page": page, **extra}
    return {"type": "paragraph", "data": {"text": f"Text<sup class=\"cdx-footnote-ref\" data-note=\"\" data-cite='{json.dumps(spec)}'></sup>."}}


def _tex(conn, blocks, **options):
    return notebook_latex.document([{"title": "N", "blocks": blocks, "date": ""}], notebook_latex.Options(**options), citer=citations.Citer(conn))


def test_a_library_citation_is_cited_by_handle_and_listed_in_the_bibliography(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        _book(conn)
        tex, files = _tex(conn, [_cite(), _cite("cf.", page=""), _cite("passim", page="")])
    assert "citations=chicago" in tex and r"\cite[{45}]{giurescu1966}." in tex
    assert r"\cite[Cf.][{}]{giurescu1966}" in tex and r"\cite[{passim}]{giurescu1966}" in tex
    assert r"\addbibresource{sources.bib}" in tex and r"\printsources" in tex
    assert b"@book{giurescu1966," in files.images["sources.bib"]


def test_the_bibliography_can_be_left_out_while_citations_stay(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        _book(conn)
        tex, _ = _tex(conn, [_cite()], bibliography=False)
    assert r"\addbibresource" in tex and r"\printsources" not in tex


def test_an_unknown_source_is_kept_as_written_and_cannot_inject_latex(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        tex, files = _tex(conn, [_cite(ref=r"x}\input{/etc/passwd}", page=r"1}\input{a")])
    assert r"\input{" not in tex and r"\textbackslash{}input" in tex and "sources.bib" not in files.images


def test_a_markdown_file_and_a_tag_are_sources_beside_notes(client, tmp_path, monkeypatch):
    from src import api_files

    note = tmp_path / "a.md"
    note.write_text("---\ntitle: From a file\n---\n\nSee[^1].\n\n[^1]: [@giurescu1966, 12]\n", encoding="utf-8")
    monkeypatch.setattr(api_files, "file_path", lambda conn, rel: note)
    with db.connect(client.app.state.settings.db_path) as conn:
        _book(conn)
        from src import citation_handles

        citation_handles.ensure(conn, "c1")
        conn.execute("INSERT INTO object_labels (object_type, object_id, label_name) VALUES ('notebook', 'n2', 'uni')")
        conn.commit()
        got = sources.resolve(conn, ["file:Home/a.md", "tag:uni", "note:Cave", "n2"])
        assert [n["title"] for n in got] == ["From a file", "Sun", "Cave"]
        tex, _ = notebook_latex.document(got, notebook_latex.Options(), "All", citer=citations.Citer(conn))
        assert r"\cite[{12}]{giurescu1966}" in tex
        data, _, _ = notebook_export.export(conn, ["file:Home/a.md"], "tex", True, notebook_latex.Options())
        with pytest.raises(notebook_export.ExportError, match="There is no note"):
            notebook_export.export(conn, ["note:Nothing"], "tex", True, notebook_latex.Options())
    assert "sources.bib" in zipfile.ZipFile(io.BytesIO(data)).namelist()


def test_the_export_window_lists_the_selection_first(client):
    page = client.get("/notebook/export", params={"uids": "n2"}).text
    assert 'id="notebook-export-form"' in page and page.index('value="note:n2"') < page.index('value="note:n1"')
    assert 'name="bibliography"' in page


def test_a_citation_written_in_the_text_becomes_an_endnote(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        _book(conn)
        from src import citation_handles

        citation_handles.ensure(conn, "c1")
        text = "Said [@giurescu1966, 45]. Also [cf. @giurescu1966]. Not [@nobody, 1], nor <code>[@giurescu1966]</code>."
        tex, files = _tex(conn, [{"type": "paragraph", "data": {"text": text}}])
    assert r"Said\cite[{45}]{giurescu1966}." in tex and r"Also\cite[Cf.][{}]{giurescu1966}" in tex
    assert "[@nobody, 1]" in tex and r"\texttt{[@giurescu1966]}" in tex and "sources.bib" in files.images
