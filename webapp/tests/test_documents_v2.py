"""Documents v2 (István 2026-12-17 21:16): columns place things side by side, each column with its own alignment; a signature is
one person and place and date a part of their own; blocks add several parts at once; every theme has a Print and a Screen face;
pages are true to their paper, and Fit on one page fits each page's parts to it."""

import json

from src import db
from src.texign import designer, parts
from tests.test_documents_designer import docs  # noqa: F401
from tests.test_notebook_export import client  # noqa: F401


def _conn(c):
    return db.connect(c.app.state.settings.db_path)


def _doc(conn, **extra):
    raw = {"title": "Diplomă", "kind": "poster", "design": {"lang": "ro"}, "modules": designer.build_parts(["diploma"], "ro"), **extra}
    return designer.normalize(conn, raw)


def test_an_old_signature_becomes_place_and_date_beside_a_signature():
    old = [{"id": "s1", "type": "signature", "place": "Iași", "date_mode": "blank", "name": "Ana", "role": "Profesor", "picture": True, "stamp": True, "layout": "split"},
           {"id": "s2", "type": "signature", "place": "", "date_mode": "today", "name": "", "role": "", "layout": "right"}]
    new = parts.split_signatures(old)
    cols = new[0]
    assert cols["type"] == "columns" and cols["align"] == "bottom" and cols["cell_align"] == ["left", "right"]
    when, sign = cols["cols"][0][0], cols["cols"][1][0]
    assert when == {"id": "s1d", "type": "placedate", "place": "Iași", "date_mode": "blank"}
    assert sign["type"] == "signature" and sign["name"] == "Ana" and sign["picture"] and sign["stamp"] and "place" not in sign
    assert [(m["type"], m["align"]) for m in new[1:]] == [("placedate", "right"), ("signature", "right")]
    assert parts.split_signatures(new) == new  # once only


def test_blocks_are_offered_by_kind_and_add_plain_parts(docs):
    blocks = {b["key"]: b for b in docs.get("/documents/doc/choices").json()["blocks"]}
    assert {"placesign", "signatures2", "logos3", "letterhead", "pictext", "diploma", "slide"} <= set(blocks)
    assert "poster" in blocks["diploma"]["kinds"] and "letter" not in blocks["diploma"]["kinds"] and "slides" in blocks["slide"]["kinds"]
    diploma = blocks["diploma"]["parts"]
    assert [m["type"] for m in diploma] == ["columns", "bigtext", "text", "columns", "placedate"]
    assert diploma[0]["cell_align"] == ["left", "center", "right"] and [c[0]["type"] for c in diploma[0]["cols"]] == ["logo"] * 3
    assert [c[0]["who"] for c in diploma[3]["cols"]] == ["other", "me"]
    ids = [m["id"] for m in designer.walk(diploma)]
    assert len(ids) == len(set(ids))


def test_each_column_keeps_its_alignment_in_print_and_preview(docs):
    with _conn(docs) as conn:
        doc = _doc(conn)
        tex, _ = designer.latex(conn, doc)
        page = designer.preview(conn, doc)
    assert r"\texignboxed\raggedright" in tex and r"\texignboxed\centering" in tex and r"\texignboxed\raggedleft" in tex
    assert r"\begin{minipage}[b]" in tex  # the signatures line up at the bottom
    cols = page["parts"][0]
    assert cols["cell_align"] == ["left", "center", "right"]
    html = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "dp-col-al-center" in html and "dp-col-al-right" in html and "is-bottom" in html and "dp-placedate" in html


def test_fit_on_one_page_fits_each_page_and_drops_running_heads(docs):
    with _conn(docs) as conn:
        doc = _doc(conn)
        assert doc["look"]["fit"] is False  # a raw document keeps what it says; New and examples give a poster its kind's look
        doc["look"]["fit"] = True
        tex, _ = designer.latex(conn, doc)
    assert tex.count(r"\texignfit{") == 1 and r"\newcommand\texignfit" in tex and r"\pagestyle{empty}" in tex
    pages = designer.fit_pages([{"id": "a", "type": "text"}, {"id": "b", "type": "pagebreak"}, {"id": "c", "type": "section", "newpage": True},
                                {"id": "d", "type": "section", "newpage": False}])
    assert [[m["id"] for m in p] for p in pages] == [["a"], ["c", "d"]] and pages[1][0]["newpage"] is False


def test_poster_and_slides_take_their_faces_and_fit(docs):
    for kind, face, paper in (("poster", "print", None), ("slides", "screen", "#1e2127")):  # a poster is a kind New no longer offers, made before
        with _conn(docs) as conn:
            doc = designer.normalize(conn, designer.blank(conn, "Old " + kind, "blank", kind))
        assert doc["look"]["face"] == face and doc["look"]["fit"] is True
        html = docs.post("/documents/doc/preview", json={"doc": doc}).text
        assert f"dp-made-{face}" in html and "data-fit" in html and "data-paged" in html
        with _conn(docs) as conn:
            tex, _ = designer.latex(conn, designer.normalize(conn, doc))
        assert (r"\pagecolor{paper}" in tex) == bool(paper)
        if paper:
            assert r"\definecolor{paper}{HTML}{" + paper.lstrip("#").upper() + "}" in tex and "--dp-paper:" + paper in html.lower()
        if kind == "poster":
            assert r"\AddToHook{shipout/background}" in tex  # Ceremony's double frame


def test_ink_only_is_a_print_choice_and_screen_keeps_its_colours():
    assert designer.style_of({"look": {"style": "bold", "print": True}}) == "bold-print"
    assert designer.style_of({"look": {"style": "bold", "print": True, "face": "screen"}}) == "bold"
    assert designer.face_colors({"look": {"style": "texign"}}) is None
    assert designer.face_colors({"look": {"style": "ceremony"}})["accent"] == "#8A6D1F"
    assert {"ceremony", "bold"} <= {k for k, v in designer.STYLES.items() if not v.get("print")}


def test_pages_are_drawn_true_to_their_paper():
    assert designer.page_box({"look": {"paper": "a4", "orientation": "landscape"}})["w"] == 792.0
    a5 = designer.page_box({"look": {"paper": "a5"}})
    assert (a5["w"], a5["h"]) == (394.7, 560.0)
    slides = designer.page_box({"look": {"paper": "slides", "orientation": "landscape", "margins": "narrow"}})
    assert slides["w"] > slides["h"] and slides["side"] == round(16 * designer.PX_PER_MM, 1)


def test_a_fitted_document_prints_no_table_that_runs_over_pages(docs):
    with _conn(docs) as conn:
        doc = designer.normalize(conn, {"title": "Plan", "kind": "plan", "look": {"fit": True},
                                        "modules": [{"id": "t", "type": "table", "long": True, "headings": True, "rows": [["a", "b"], ["c", "d"]]}]})
        tex, _ = designer.latex(conn, doc)
    assert "xltabular" not in tex and r"\texignfit{" in tex
    assert json.dumps(doc)  # the document itself keeps its table's choice
