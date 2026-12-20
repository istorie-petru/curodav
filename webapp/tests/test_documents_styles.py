"""Document styles (István 2026-12-12): a style per scope sets the title, contents, chapter openings, bibliography, heading face and
boxes; every part can keep its own layout; each style has a print-friendly twin; a thesis and a recap book start from templates."""

import shutil
import subprocess

import pytest

from src import db, notebook_export
from src.texign import designer, notes_copy
from tests.test_documents_designer import docs  # noqa: F401
from tests.test_notebook_export import client  # noqa: F401

BLOCKS = [{"type": "paragraph", "data": {"text": "The army took the capital."}}]


def _tex(client, doc):
    with db.connect(client.app.state.settings.db_path) as conn:
        return designer.latex(conn, designer.normalize(conn, doc))


def _blank(client, template, title="Rome"):
    with db.connect(client.app.state.settings.db_path) as conn:
        return designer.blank(conn, title, template)


def test_a_thesis_starts_in_the_academic_style_with_a_title_page(docs):
    doc = _blank(docs, "thesis")
    assert doc["kind"] == "book" and doc["look"]["style"] == "academic" and doc["look"]["density"] == "normal" and doc["look"]["spacing"] == "relaxed"
    assert [m["type"] for m in doc["modules"]] == ["title", "contents", "text", "text", "text", "bibliography", "appendix"]
    assert doc["modules"][2]["heading"] and doc["modules"][4]["heading"]
    doc["modules"][0].update(institution="Universitatea Babeș-Bolyai", supervisor="Prof. Ion Popescu", place="Cluj-Napoca")
    tex, _ = _tex(docs, doc)
    for line in (r"\usepackage{texign-styles}", r"\texigntitle{academic}", r"\texigncontents{leaders}", r"\texignchapter{centred}",
                 r"\texignface{serif}", r"\texigncallouts{lines}", r"\texignrunhead{centred}", r"\linespread{1.15}", r"\texignairy"):
        assert line in tex, line
    assert r"\texignbiblio{academic}" in tex and "institution={Universitatea Babeș-Bolyai}" in tex and "supervisor={Prof. Ion Popescu}" in tex
    assert tex.index(r"\texignthesis{") < tex.index(r"\maketitle")


def test_a_worksheet_is_in_the_classroom_scope_with_a_band_and_its_points(docs):
    doc = _blank(docs, "worksheet")
    doc["modules"][2]["items"] = [{"q": "Why?", "points": 4}, {"q": "When?", "points": 2}]
    tex, _ = _tex(docs, doc)
    assert doc["kind"] == "worksheet" and doc["look"]["style"] == "classroom" and r"\texigntitle{band}" in tex and r"\texignairy" not in tex
    assert r"\texignnumbers{accent}" in tex and r"\texignface" not in tex
    doc["look"]["print"] = True  # Print friendly is a switch since 2026-12-12 (an older "classroom-print" style reads the same)
    tex, _ = _tex(docs, doc)
    assert r"\texigntitle{bandline}" in tex and r"\definecolor{accent}{gray}{0}" in tex


def test_a_part_keeps_its_own_layout_over_the_style(docs):
    doc = _blank(docs, "thesis")
    doc["modules"][1]["layout"] = "texign"
    doc["modules"][5]["layout"] = "single"
    doc["look"]["chapter"] = "big"
    tex, _ = _tex(docs, doc)
    assert r"\texigncontents" not in tex and r"\texignbiblio{single}" in tex and r"\texignchapter{big}" in tex
    doc["modules"][0]["layout"] = "nowhere"
    assert designer._clean_module(doc["modules"][0])["layout"] == ""


def test_an_older_document_takes_the_style_of_its_scope(docs):
    doc = _blank(docs, "article")
    doc.pop("kind")
    doc["look"].pop("style")
    assert designer.style_of(doc) == "texign"
    doc["modules"].append({"id": "x", "type": "exercises", "items": []})
    assert designer.style_of(doc) == "classroom"
    tex, _ = _tex(docs, {**doc, "look": {**doc["look"], "style": ""}})
    assert r"\texigntitle{band}" in tex


def test_the_designer_offers_the_styles_with_their_scope_and_the_layouts(docs):
    got = docs.get("/documents/doc/choices").json()
    styles = {s["uid"]: s for s in got["styles"]}
    assert styles["academic"]["scope"] == "papers" and styles["classroom-print"]["scope"] == "classroom" and styles["texign-print"]["print"]
    assert {x["uid"] for x in got["layouts"]["contents"]} == {"", "texign", "leaders", "chapters"}
    assert "exercises" in got["scope_kinds"]


def _recap(monkeypatch, doc):
    """A recap book as it was before 2026-12-17: a Chapters from tags part, its notes linked."""
    notes = {"tag:Comunism": [{"uid": "n1", "title": "Alegerile din 1946", "body": "The army took the capital."}, {"uid": "n2", "title": "Abdicarea", "body": "## Regele\n\nPleacă."}],
             "tag:Holocaust": [{"uid": "n3", "title": "Transnistria", "body": "The army took the capital."}]}
    monkeypatch.setattr(notes_copy, "note_text", lambda conn, source, names: notes.get(source, [{"title": source, "body": "", "uid": ""}]))
    monkeypatch.setattr(designer, "_glossary", lambda conn, uids: [{"term": "Sovietizare", "definition": "Preluarea modelului URSS."}] if "n1" in uids else [])
    k = next(k for k, m in enumerate(doc["modules"]) if m["type"] == "text")
    doc["modules"][k] = {"id": "ch", "type": "chapters", "sources": ["tag:Comunism", "tag:Holocaust"], "intro": True, "terms": True, "check": True}
    return doc


def test_an_older_recap_book_has_its_chapters_copied_in_as_text(docs, monkeypatch):
    """Notes are copied into documents, never linked (István 2026-12-17): a recap's chapters become text, a callout and terms."""
    doc = _recap(monkeypatch, _blank(docs, "recap"))
    with db.connect(docs.app.state.settings.db_path) as conn:
        clean = designer.normalize(conn, doc)
    kinds = [m["type"] for m in clean["modules"]]
    assert "chapters" not in kinds and kinds.count("callout") == 2 and "terms" in kinds
    chapter = next(m for m in clean["modules"] if m["type"] == "text" and m["heading"] == "Comunism")
    body = next(m for m in clean["modules"] if m["id"] == "ch-n0")["body"]
    assert chapter and "# Alegerile din 1946" in body and "### Regele" in body
    tex, _ = _tex(docs, clean)
    assert r"\chapter{Comunism}" in tex and r"\chapter{Holocaust}" in tex and r"\item[Sovietizare]" in tex and "Alegerile din 1946" in tex
    page = docs.post("/documents/doc/preview", json={"doc": clean}).text
    assert "Comunism" in page and "Alegerile din 1946" in page


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
@pytest.mark.parametrize("template,style", [("thesis", "academic"), ("thesis", "academic-print"), ("recap", "classroom"),
                                            ("recap", "classroom-print"), ("worksheet", "classroom"), ("worksheet", "classroom-print"), ("article", "texign-print")])
def test_every_style_prints(docs, monkeypatch, tmp_path, template, style):
    doc = _blank(docs, template)
    doc["look"]["style"] = style
    if template == "recap":
        doc = _recap(monkeypatch, doc)
    for m in doc["modules"]:
        if m["type"] == "notes":
            m["sources"] = ["note:n1", "note:n2"]
        if m["type"] == "exercises":
            m["items"] = [{"q": "Why?", "a": "Because", "lines": 1, "points": 2}]
    tex, collected = _tex(docs, doc)
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    for name, data in collected.images.items():
        (tmp_path / name).write_bytes(data)
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-1500:]
    assert (tmp_path / "doc.pdf").stat().st_size > 1000


# Kind, Style and Theme (István 2026-12-12 rework)

def test_new_is_a_blank_worksheet_opened_at_once(docs):
    made = docs.post("/documents/new", data={"open": "1"}, follow_redirects=False)
    assert made.status_code == 303 and "Untitled" in made.headers["location"]
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.load(conn, "Home/Documents/Untitled.document.json")
    assert doc["kind"] == "worksheet" and [m["type"] for m in doc["modules"]] == ["nameline", "title", "question"]
    assert doc["look"]["style"] == "classroom" and doc["look"]["density"] == "compact" and "nameline" not in doc["look"]


def test_a_kind_prints_only_its_parts_and_keeps_the_rest_in_the_file(docs):
    doc = _blank(docs, "worksheet")
    doc["modules"][3]["item"] = {"q": "Why the crusades?", "points": 2}
    doc["kind"] = "article"
    tex, _ = _tex(docs, doc)
    assert "Why the crusades?" not in tex and r"\begin{exercise}" not in tex
    with db.connect(docs.app.state.settings.db_path) as conn:
        assert "question" in [m["type"] for m in designer.normalize(conn, doc)["modules"]]
        assert designer.normalize(conn, {**doc, "kind": "book"})["design"]["doc_class"] == "book"
    doc["kind"] = "book"  # a book keeps exercises as a self-check, not the answer key
    tex, _ = _tex(docs, doc)
    assert "Why the crusades?" in tex


def test_the_style_sets_the_density_and_print_friendly_is_one_switch(docs):
    doc = _blank(docs, "article")
    doc["look"].update(density="compact")
    assert r"\texignairy" not in _tex(docs, doc)[0]
    doc["look"].update(density="loose")
    assert r"\texignairy" in _tex(docs, doc)[0]
    assert designer.clean_look({"style": "academic-print"}) | {} == {**designer.clean_look({"style": "academic"}), "print": True}
    assert designer.clean_look({"bw": True})["print"] is True and designer.style_of({"look": {"style": "texign", "print": True}}) == "texign-print"


def test_each_kind_keeps_its_own_defaults(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        assert designer.default_look(conn, "worksheet")["density"] == "compact" and designer.default_look(conn, "book")["style"] == "texign"
        designer.save_default_look(conn, {**designer.default_look(conn, "article"), "style": "academic", "font": "inter"}, "article")
        art = designer.default_look(conn, "article")
        assert art["style"] == "academic" and art["font"] == "inter" and designer.default_look(conn, "worksheet")["font"] == "texign"
        table = designer.defaults_table(conn)
        assert table["article"]["texign"]["loose"]["size"] == "large" and table["article"]["texign"]["loose"]["font"] == "inter"
        designer.reset_default_look(conn, "article")
        assert designer.default_look(conn, "article")["style"] == "texign"
    assert docs.post("/settings/pdf-engine/kind", data={"kind": "book", "style": "academic", "density": "loose"}, follow_redirects=False).status_code == 303
    with db.connect(docs.app.state.settings.db_path) as conn:
        book = designer.default_look(conn, "book")
    assert book["style"] == "academic" and book["density"] == "loose" and book["spacing"] == "onehalf"
    assert "Each kind starts as" in docs.get("/settings/pdf-engine/documents").text


def test_the_panel_gets_kinds_groups_and_defaults(docs):
    got = docs.get("/documents/doc/choices").json()
    assert [k["uid"] for k in got["kinds"]] == ["worksheet", "article", "book", "letter", "form", "poster", "plan", "cv", "slides"] and len(got["densities"]) == 3
    assert [k["uid"] for k in got["kinds"] if not k["old"]] == ["worksheet", "article", "book", "plan", "slides"]
    parts = {m["type"]: m["kinds"] for m in got["modules"]}
    assert "article" not in parts["exercises"] and parts["cover"] == ["article", "book"] and "worksheet" in parts["grid"]
    assert {g["key"] for g in got["groups"]} == {"write", "pictures", "letters", "questions", "frame", "arrange"}
    assert set(parts["notes"]) == set(designer.KINDS) and "chapters" not in parts and "letter" in parts["signature"]
    assert "nameline" not in got["defaults"]["worksheet"]["classroom"]["compact"] and got["starts"]["book"]["density"] == "normal"
