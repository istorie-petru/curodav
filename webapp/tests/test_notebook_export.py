"""Note export: the Texign source a note becomes, the export window, and the formats that need no Texign install."""

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from src import db, modules, notebook_export, notebook_latex

BLOCKS = [
    {"type": "header", "data": {"text": "Setting", "level": 2}},
    {"type": "paragraph", "data": {"text": 'Plato & co<sup class="cdx-footnote-ref" data-note="Rep. 514a">1</sup> 50% <b>bold</b>'}},
    {"type": "callout", "data": {"type": "warning", "title": "Mind", "message": "this"}},
    {"type": "quote", "data": {"text": "Light", "caption": "515e"}},
    {"type": "table", "data": {"withHeadings": True, "content": [["A", "B"], ["1", "2"]]}},
    {"type": "timeline", "data": {"items": [{"date": "399 BC", "title": "Trial", "description": "x"}]}},
    {"type": "list", "data": {"style": "checklist", "items": [{"content": "done", "meta": {"checked": True}, "items": []}]}},
]


def test_a_note_becomes_texign_latex():
    tex, _ = notebook_latex.document([{"title": "Cave & Sun", "blocks": BLOCKS, "date": "2026-11-02"}], notebook_latex.Options(lang="en"))
    assert r"\documentclass[lang=en,notes=foot,citations=academia]{texign-article}" in tex
    assert r"\title{Cave \& Sun}" in tex and r"\section{Setting}" in tex
    assert r"Plato \& co\note{Rep. 514a} 50\% \textbf{bold}" in tex
    assert r"\begin{warning}[Mind]" in tex and r"\begin{quotation}[515e]" in tex
    assert r"\head{A} & \head{B} \\" in tex and r"\event{399 BC}{Trial}{x}" in tex


def test_several_notes_become_chapters_of_a_book():
    notes = [{"title": "One", "blocks": BLOCKS, "date": ""}, {"title": "Two", "blocks": BLOCKS, "date": ""}]
    tex, _ = notebook_latex.document(notes, notebook_latex.Options(doc_class="book", notes="end", one_sided=True), "Collected")
    assert "{texign-book}" in tex and "sides=one" in tex and r"\chapter{One}" in tex and r"\chapter{Two}" in tex
    assert r"\title{Collected}" in tex and r"\printnotes" in tex


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_TEXIGN_DIR", str(tmp_path / "no-texign"))
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    monkeypatch.setattr(notebook_export, "texign_root", lambda conn: None)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        with db.connect(c.app.state.settings.db_path) as conn:
            for uid, title in (("n1", "Cave"), ("n2", "Sun")):
                db.upsert_notebook_document(conn, {"uid": uid, "title": title, "content_json": json.dumps({"blocks": BLOCKS}), "document_type": "simple",
                                                   "note_type": "", "is_template": 0, "created_at": "2026-11-01", "updated_at": "2026-11-02"})
        yield c


def test_export_choices_live_in_settings_and_the_formats_without_texign(client):
    settings = client.get("/settings/notebook").text
    assert 'id="export"' in settings and "LaTeX source" in settings and "value=\"texign\"" not in settings
    assert client.get("/notebook/export", params={"uids": "n1,n2"}, follow_redirects=False).headers["location"] == "/settings/notebook#export"
    client.post("/notebook/export-defaults", data={"format": "markdown"})
    kept = client.post("/notebook/export", data={"uids": ["n2"]})
    assert "Sun.md" in kept.headers["content-disposition"]
    every = client.post("/notebook/export", data={"all": "1", "format": "markdown", "together": "0"})
    assert sorted(zipfile.ZipFile(io.BytesIO(every.content)).namelist()) == ["Cave.md", "Sun.md"]
    md = client.post("/notebook/export", data={"uids": ["n1"], "format": "markdown"})
    assert md.headers["content-type"].startswith("text/markdown") and "Cave.md" in md.headers["content-disposition"]
    tex = client.post("/notebook/export", data={"uids": ["n1", "n2"], "format": "tex", "together": "0"})
    names = zipfile.ZipFile(io.BytesIO(tex.content)).namelist()
    assert sorted(names) == ["Cave.zip", "Sun.zip"]
    printed = client.post("/notebook/export", data={"uids": ["n1", "n2"], "format": "print"}).json()
    assert printed["print_url"].startswith("/notebook/print-many?uids=n1%2Cn2")
    page = client.get(printed["print_url"]).text
    assert "<h1>Cave</h1>" in page and "<h1>Sun</h1>" in page
    refused = client.post("/notebook/export", data={"uids": ["n1"], "format": "texign"})
    assert refused.status_code == 422 and "not installed" in refused.json()["error"]
