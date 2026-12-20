"""Documents as a document maker (István 2026-12-17): kinds made from zero, their parts, My details filling what a part leaves empty,
notes copied in instead of linked, New from a kind, a template or an example, and Word. Since 2026-12-20 New offers only worksheets,
articles, books, plans and slides; letters, forms, posters and CVs made before (tests/old_documents) still open and print."""

import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest

from src import db, notebook_export
from src.texign import designer, notes_copy, parts, settings, starts
from tests.test_documents_designer import docs  # noqa: F401
from tests.test_notebook_export import client  # noqa: F401

OLD = Path(__file__).parent / "old_documents"


def _conn(c):
    return db.connect(c.app.state.settings.db_path)


def _new_kind(c, kind):
    done = c.post("/documents/new", data={"title": "", "template": "blank", "kind": kind}, headers={"X-Requested-With": "fetch"})
    assert done.status_code == 200, done.text
    return done.json()["path"]


@pytest.mark.parametrize("kind", designer.NEW_KINDS)
def test_new_gives_each_kind_its_starting_parts_and_look(docs, kind):
    path = _new_kind(docs, kind)
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    assert doc["kind"] == kind and [m["type"] for m in doc["modules"]] == [m["type"] for m in designer.build_parts(designer.KIND_START[kind], "")]
    page = docs.post("/documents/doc/preview", json={"doc": doc})
    assert page.status_code == 200 and "data-part" in page.text
    if kind == "plan":
        assert doc["look"]["orientation"] == "landscape" and doc["modules"][1]["long"] is True
    if kind == "slides":
        assert doc["look"]["paper"] == "slides" and "dp-paper-slides" in page.text


@pytest.mark.parametrize("kind", ["letter", "form", "poster", "cv"])
def test_new_no_longer_makes_the_kinds_free_tools_do_better(docs, kind):
    refused = docs.post("/documents/new", data={"title": "", "template": "blank", "kind": kind}, headers={"X-Requested-With": "fetch"})
    assert refused.status_code == 422
    assert docs.post("/documents/new", data={"title": "", "start": "kind:" + kind}, headers={"X-Requested-With": "fetch"}).status_code == 422
    window = docs.get("/documents/new").text
    assert f'value="kind:{kind}"' not in window and 'value="kind:plan"' in window
    assert kind not in {e["kind"] for e in starts.examples()}
    kinds = {k["uid"]: k["old"] for k in docs.get("/documents/doc/choices").json()["kinds"]}
    assert kinds[kind] is True and kinds["worksheet"] is False


@pytest.mark.parametrize("key", ["letter-cerere", "form-acord", "poster-diploma", "cv-profesor"])
def test_a_document_of_an_old_kind_still_opens_and_previews(docs, key):
    raw = json.loads((OLD / (key + designer.SUFFIX)).read_text(encoding="utf-8"))
    saved = docs.post("/documents/doc/template", json={"doc": raw}).json()
    made = docs.post("/documents/new/template", data={"path": saved["path"]}, headers={"X-Requested-With": "fetch"}).json()["path"]
    doc = docs.get("/documents/doc?path=" + quote(made)).json()["doc"]
    assert doc["kind"] == raw["kind"] and len(doc["modules"]) == len(raw["modules"])
    page = docs.post("/documents/doc/preview", json={"doc": doc})
    assert page.status_code == 200 and "data-part" in page.text


def test_each_new_part_is_cleaned_and_keeps_only_what_it_may_hold():
    for kind in parts.MODULES:
        clean = designer._clean_module({"id": "a", "type": kind, **parts.new(kind)})
        assert clean["type"] == kind and set(parts.new(kind)) <= set(clean), kind
    bad = designer._clean_module({"id": "a", "type": "fields", "rows": [{"label": "x" * 900, "kind": "virus", "n": 99}, "nope"], "cols": 7})
    assert bad["rows"] == [{"label": "x" * 200, "kind": "line", "options": "", "n": 30}] and bad["cols"] == 1
    sig = designer._clean_module({"id": "a", "type": "signature", "who": "nobody"})
    assert sig["who"] == "me" and "date_mode" not in sig
    when = designer._clean_module({"id": "a", "type": "placedate", "date_mode": "sometime"})
    assert when["date_mode"] == "today" and when["place"] == ""
    address = designer._clean_module({"id": "a", "type": "addresses", "sender": "Ana\n  Str. Lungă 3  \n\n", "recipient": "Dl Director"})
    assert address["sender"] == "Ana\nStr. Lungă 3"


def test_my_details_fill_a_letter_sender_signature_and_logo(docs):
    assert "My details" in docs.get("/settings/pdf-engine/documents").text
    page = docs.get("/settings/pdf-engine/documents/me").text
    assert 'action="/documents/me"' in page and 'name="address"' in page and 'name="signature"' in page
    saved = docs.post("/documents/me", data={"author": "Ana Pop", "role": "Profesor", "organization": "Școala nr. 1", "address": "Str. Lungă 3\nGalați",
                                              "location": "Galați", "email": "ana@example.org"}, follow_redirects=False)
    assert saved.status_code == 303
    with _conn(docs) as conn:
        me = settings.front(conn)
        assert me["address"] == "Str. Lungă 3\nGalați"
        doc = designer.blank(conn, "Cerere", "blank", "letter")
        tex, _ = designer.latex(conn, designer.normalize(conn, doc))
    assert "Ana Pop" in tex and r"Str. Lungă 3\\Galați" in tex and "Galați, " in tex and r"\maketitle" in tex
    assert "address=" not in tex and "email=" not in tex  # My details stay off the cover's \texigncoverset
    sender = next(m for m in doc["modules"] if m["type"] == "addresses")
    assert parts.sender_lines({**sender, "sender": "Altcineva"}, me) == ["Altcineva"]


def test_an_older_notes_part_is_copied_in_and_the_document_as_it_was_is_kept(docs, monkeypatch):
    monkeypatch.setattr(notes_copy, "note_text", lambda conn, src, names: [{"title": "Unirea", "body": "Text **important** [@hitchins1996, 45].", "uid": "u1"}])
    path = _new_kind(docs, "article")
    with _conn(docs) as conn:
        found = designer.explorer_files.resolve(conn, path)
        raw = json.loads(found.read_text(encoding="utf-8"))
        raw["modules"].append({"id": "old", "type": "notes", "sources": ["note:u1"]})
        raw["modules"].append({"id": "gl", "type": "glossary", "title": ""})
        found.write_text(json.dumps(raw), encoding="utf-8")
    monkeypatch.setattr(designer, "_glossary", lambda conn, uids: [{"term": "Unire", "definition": "Unirea Principatelor."}] if "u1" in uids else [])
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    types = [m["type"] for m in doc["modules"]]
    assert "notes" not in types and "glossary" not in types
    copied = next(m for m in doc["modules"] if m["type"] == "text" and m["heading"] == "Unirea")
    assert "**important**" in copied["body"] and next(m for m in doc["modules"] if m["type"] == "terms")["rows"][0]["t"] == "Unire"
    with _conn(docs) as conn:
        on_disk = json.loads(designer.explorer_files.resolve(conn, path).read_text(encoding="utf-8"))
        from src.texign import doc_tools

        kept = doc_tools.versions(conn, on_disk["uid"])
    assert "notes" not in [m["type"] for m in on_disk["modules"]] and len(kept) == 1


def test_add_from_a_note_copies_its_text(docs, monkeypatch):
    monkeypatch.setattr(notes_copy, "note_text", lambda conn, src, names: [{"title": "Unirea", "body": "Textul notei.", "uid": "u1"}] if src == "note:u1" else [])
    got = docs.get("/documents/doc/note?src=note:u1").json()
    assert got == {"notes": [{"title": "Unirea", "body": "Textul notei."}]}
    assert docs.get("/documents/doc/note?src=note:none").status_code == 422


def test_save_as_template_then_new_from_it_and_from_an_example(docs):
    path = _new_kind(docs, "plan")
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    doc["title"] = "Cerere de concediu"
    saved = docs.post("/documents/doc/template", json={"doc": doc}).json()
    assert saved["path"] == "Templates/Documents/Cerere de concediu.document.json" and saved["templates"][0]["kind"] == "plan"
    choices = docs.get("/documents/doc/choices").json()
    assert choices["templates"][0]["name"] == "Cerere de concediu" and {e["kind"] for e in choices["examples"]} == {"worksheet", "article", "plan", "slides"}
    made = docs.post("/documents/new/template", data={"path": saved["path"]}, headers={"X-Requested-With": "fetch"}).json()["path"]
    copy = docs.get("/documents/doc?path=" + quote(made)).json()["doc"]
    assert made.startswith("Collections/Notes/Documents/") and copy["uid"] != doc["uid"] and copy["kind"] == "plan"
    assert docs.post("/documents/new/template", data={"path": "Home/x.document.json"}, headers={"X-Requested-With": "fetch"}).status_code == 422
    for example in starts.examples():
        made = docs.post("/documents/new/example", data={"key": example["key"]}, headers={"X-Requested-With": "fetch"})
        assert made.status_code == 200, example
        doc = docs.get("/documents/doc?path=" + quote(made.json()["path"])).json()["doc"]
        assert doc["kind"] == example["kind"] and docs.post("/documents/doc/preview", json={"doc": doc}).status_code == 200
    assert docs.post("/documents/new/example", data={"key": "../x"}, headers={"X-Requested-With": "fetch"}).status_code == 422


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_word_export_has_the_text_and_the_new_parts(docs):
    raw = json.loads((OLD / ("form-acord" + designer.SUFFIX)).read_text(encoding="utf-8"))  # a form made before 2026-12-20
    saved = docs.post("/documents/doc/template", json={"doc": raw}).json()
    made = docs.post("/documents/new/template", data={"path": saved["path"]}, headers={"X-Requested-With": "fetch"}).json()["path"]
    got = docs.get("/documents/doc/export?format=docx&path=" + quote(made))
    assert got.status_code == 200 and got.content[:2] == b"PK" and "docx" in got.headers["content-disposition"]
    import io
    import zipfile

    text = zipfile.ZipFile(io.BytesIO(got.content)).read("word/document.xml").decode()
    assert "Acordul părinților" in text and "Numele elevului" in text and "☐ Da" in text


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
@pytest.mark.parametrize("where", [starts.EXAMPLES / "plan-planificare", starts.EXAMPLES / "slides-1848", OLD / "letter-cerere", OLD / "form-acord",
                                   OLD / "poster-diploma", OLD / "cv-profesor"], ids=lambda p: p.name)
def test_every_kind_prints(docs, tmp_path, where):
    with _conn(docs) as conn:
        doc = designer.normalize(conn, json.loads(where.with_name(where.name + designer.SUFFIX).read_text(encoding="utf-8")))
        tex, collected = designer.latex(conn, doc)
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    for name, data in collected.images.items():
        (tmp_path / name).write_bytes(data)
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300, check=False)
    assert done.returncode == 0, done.stdout[-1500:]
    assert (tmp_path / "doc.pdf").stat().st_size > 1000


def test_note_titles_are_no_headings_and_text_headings_fit_under_their_place():
    """István 2026-12-20: a note copied in keeps its title only as an offer (from), and a Text part's own headings are fitted under
    where the part sits, or kept as written."""
    from src import notebook_markdown

    blocks = notebook_markdown.markdown_to_blocks("## Cauze\n\nText.\n\n### Detalii\n\nMai mult.")
    fit = lambda **kw: designer.body_offset({"heading": kw.get("heading", ""), **kw}, kw.get("depth", 0), kw.get("book", False), blocks)  # noqa: E731
    assert fit() == 0 and fit(heading="Unirea") == 1 and fit(depth=1) == 1 and fit(depth=1, heading="Unirea") == 2
    assert fit(book=True) == 0 and fit(book=True, heading="Unirea") == 0 and fit(book=True, depth=1, heading="Unirea") == 1
    assert fit(headings="keep") == 1 and fit(headings="keep", depth=1, heading="Unirea") == 1
    clean = designer._clean_module({"id": "m1", "type": "text", "heading": "", "body": "x", "from": "Unirea", "headings": "keep"})
    assert clean["from"] == "Unirea" and clean["headings"] == "keep"
    assert "headings" not in designer._clean_module({"id": "m1", "type": "text", "heading": "", "body": "x", "headings": "odd"})
