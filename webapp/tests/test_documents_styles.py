"""Document styles (István 2026-12-12): a style per scope sets the title, contents, chapter openings, bibliography, heading face and
boxes; every part can keep its own layout; each style has a print-friendly twin; a thesis and a recap book start from templates."""

import shutil
import subprocess

import pytest

from src import db, notebook_export
from src.texign import designer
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
    assert [m["type"] for m in doc["modules"]] == ["title", "contents", "text", "notes", "text", "bibliography", "appendix"]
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
    notes = {"tag:Comunism": [{"uid": "n1", "title": "Alegerile din 1946", "blocks": BLOCKS}, {"uid": "n2", "title": "Abdicarea", "blocks": BLOCKS}],
             "tag:Holocaust": [{"uid": "n3", "title": "Transnistria", "blocks": BLOCKS}]}
    monkeypatch.setattr(designer, "_chapter_notes", lambda conn, source: notes.get(source, []))
    monkeypatch.setattr(designer, "_glossary", lambda conn, uids: [{"term": "Sovietizare", "definition": "Preluarea modelului URSS."}] if "n1" in uids else [])
    monkeypatch.setattr(designer, "_self_check", lambda conn, word, limit=6: ["Ce s-a întâmplat în 1946?"] if word == "Comunism" else [])
    chapters = next(m for m in doc["modules"] if m["type"] == "chapters")
    chapters["sources"] = ["tag:Comunism", "tag:Holocaust", "note:n9"]
    return doc


def test_a_recap_book_makes_a_chapter_of_every_tag(docs, monkeypatch):
    doc = _recap(monkeypatch, _blank(docs, "recap"))
    assert doc["look"]["style"] == "classroom" and doc["design"]["doc_class"] == "book"
    tex, _ = _tex(docs, doc)
    assert r"\chapter{Comunism}" in tex and r"\chapter{Holocaust}" in tex and r"\section{Alegerile din 1946}" in tex
    assert r"\begin{texigninthis}" in tex and r"\texigninthisitem{\thechapter.1}{Abdicarea}" in tex
    assert tex.count(r"\begin{texignkeyterms}") == 1 and r"\item[Sovietizare]" in tex and r"\item Ce s-a întâmplat în 1946?" in tex
    assert r"\texigncontents{chapters}" in tex and r"\texignchapter{big}" in tex
    chapters = next(m for m in doc["modules"] if m["type"] == "chapters")
    chapters.update(intro=False, terms=False, check=False)
    tex, _ = _tex(docs, doc)
    assert "texigninthis" not in tex.split(r"\begin{document}")[1] and r"\begin{texignkeyterms}" not in tex
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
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
    assert doc["kind"] == "worksheet" and [m["type"] for m in doc["modules"]] == ["title"]
    assert doc["look"]["style"] == "classroom" and doc["look"]["density"] == "compact" and doc["look"]["nameline"] is True


def test_a_kind_prints_only_its_parts_and_keeps_the_rest_in_the_file(docs):
    doc = _blank(docs, "worksheet")
    doc["modules"][2]["item"] = {"q": "Why the crusades?", "points": 2}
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
    assert [k["uid"] for k in got["kinds"]] == ["worksheet", "article", "book"] and len(got["densities"]) == 3
    parts = {m["type"]: m["kinds"] for m in got["modules"]}
    assert "article" not in parts["exercises"] and parts["cover"] == ["book"] and "worksheet" in parts["grid"]
    assert {g["key"] for g in got["groups"]} == {"write", "pictures", "questions", "frame", "arrange"}
    assert got["defaults"]["worksheet"]["classroom"]["compact"]["nameline"] is True and got["starts"]["book"]["density"] == "normal"
