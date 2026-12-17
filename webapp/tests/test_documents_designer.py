"""Documents made in the designer: a stack of parts kept as a file in α > Documents, shown as pages, printed by Texign."""

import json
import shutil
import subprocess
from urllib.parse import quote

import pytest

from src import db, modules, notebook_export
from src.texign import designer
from tests.test_notebook_export import client  # noqa: F401


@pytest.fixture
def docs(client, monkeypatch):
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    return client


def _new(c, title="Rivers", template="worksheet"):
    done = c.post("/documents/new", data={"title": title, "template": template}, headers={"X-Requested-With": "fetch"})
    assert done.status_code == 200, done.text
    return done.json()["path"]


def test_a_new_document_is_a_file_in_home_documents_with_the_template_parts(docs):
    path = _new(docs)
    assert path == "Collections/Notes/Documents/Rivers.document.json"
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    assert [m["type"] for m in doc["modules"]] == ["title", "text", "question", "pagebreak", "answers"]
    assert "Rivers" in docs.get("/documents").text
    assert "Worksheet" in docs.get("/documents/new").text
    assert 'data-designer' in docs.get("/documents/edit?path=" + quote(path)).text
    opened = docs.post("/documents/new", data={"title": "Seas", "template": "blank", "open": "1"}, follow_redirects=False)
    assert opened.status_code == 303 and opened.headers["location"].startswith("/documents/edit?path=")


def test_the_documents_tab_is_a_workshop_on_the_last_document_with_an_open_window(docs):
    first = _new(docs, "Rivers")
    second = _new(docs, "Seas", "handout")
    opened = docs.get("/documents", follow_redirects=False)
    assert opened.status_code == 303 and opened.headers["location"] == "/documents/edit?path=" + quote(second)
    page = docs.get("/documents/edit?path=" + quote(first)).text
    assert "data-dd-inspector" in page and "data-dd-notes" not in page and 'href="/documents/open?current=' in page
    window = docs.get("/documents/open?current=" + quote(first)).text
    assert 'action="/documents/new"' in window and "Seas" in window and 'aria-current="page"' in window
    assert "Rivers" in docs.get("/documents/all").text


def test_saving_keeps_only_known_parts_and_design_choices_that_exist(docs):
    path = _new(docs)
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    doc["modules"] += [{"type": "virus"}, {"type": "table", "rows": [["a", "b"], ["c"]], "headings": 1}]
    doc["design"]["theme"] = "nowhere"
    doc["details"] = {"organization": "UBB", "secret": "x"}
    saved = docs.post("/documents/doc", json={"path": path, "doc": doc}).json()["doc"]
    assert [m["type"] for m in saved["modules"]][-1] == "table" and "virus" not in [m["type"] for m in saved["modules"]]
    assert saved["design"]["theme"] != "nowhere" and saved["details"] == {"organization": "UBB"}
    assert docs.post("/documents/doc", json={"path": "Home/Notes/x.md", "doc": doc}).status_code == 422
    assert docs.post("/documents/doc", json={"path": "Home/Documents/../x.document.json", "doc": doc}).status_code == 422


def test_the_pages_show_each_part_and_the_latex_prints_them(docs):
    path = _new(docs)
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    text, ex = doc["modules"][1], doc["modules"][2]
    text.update(heading="Before cities", body="Between the **Tigris** & the rivers.\n\n- canals")
    ex["item"] = {"q": "Name a river.", "a": "Tigris", "lines": 2}
    doc["modules"].insert(2, {"id": "n", "type": "notes", "sources": ["note:n1"]})
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "Before cities" in page and "<strong>Tigris</strong>" in page and "Cave" in page and "Name a river." in page and "dp-break" in page
    with db.connect(docs.app.state.settings.db_path) as conn:
        tex, _ = designer.latex(conn, designer.normalize(conn, doc))
    assert r"\maketitle" in tex and r"\section{Before cities}" in tex and r"\section{Cave}" in tex and r"\& the rivers" in tex
    assert r"\usepackage{texign-exercises}" in tex and r"\question[2] Name a river." in tex and r"\answerlines[2]" in tex and r"\clearpage" in tex
    docs.post("/documents/doc", json={"path": path, "doc": doc})
    md = docs.get(f"/documents/doc/export?format=md&path={quote(path)}")
    assert "## Before cities" in md.text and "Rivers.md" in md.headers["content-disposition"]


def test_a_document_moves_to_the_bin_and_a_copy_keeps_its_parts(docs):
    path = _new(docs)
    copy = docs.post("/documents/doc/duplicate", data={"path": path}, headers={"X-Requested-With": "fetch"}).json()["path"]
    assert copy != path and copy.endswith(".document.json")
    docs.post("/documents/doc/delete", data={"path": path}, headers={"X-Requested-With": "fetch"})
    assert docs.get("/documents/doc?path=" + quote(path)).status_code == 422
    assert len(docs.get("/documents/doc?path=" + quote(copy)).json()["doc"]["modules"]) == 5


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
def test_a_book_with_every_part_prints(docs, tmp_path):
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.blank(conn, "Sumer", "book")
        doc["modules"] += [{"type": "text", "heading": "Intro", "body": "Hello"}, {"type": "table", "rows": [["a", "b"]]},
                           {"type": "exercises", "items": [{"q": "Why?", "a": "Because", "lines": 1}]}, {"type": "answers"}, {"type": "appendix", "heading": "Data", "body": "x"}]
        doc["modules"][2]["sources"] = ["note:n1", "note:n2"]
        tex, collected = designer.latex(conn, designer.normalize(conn, doc))
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    for name, data in collected.images.items():
        (tmp_path / name).write_bytes(data)
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-1500:]
    assert (tmp_path / "doc.pdf").stat().st_size > 1000


def test_cover_rules_are_worked_out_and_printing_counts(docs):
    from datetime import date

    from src import user_profile
    from src.texign import settings

    path = _new(docs, template="book")
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    doc.update(author="=profile", date="=created", details={"version": "=prints", "docid": "=id", "copyright": "=years", "status": "Final"})
    with db.connect(docs.app.state.settings.db_path) as conn:
        user_profile.set_name(conn, "Ana Pop")
        settings.update_front(conn, {"organization": "UBB"})
    for _ in range(2):
        printed = docs.post("/documents/doc/build", json={"path": path, "doc": doc}).json()["printed"]
    assert printed["count"] == 2 and printed["number"] == 1
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc, front = designer.resolved(conn, designer.load(conn, path))
    year = str(date.today().year)
    assert doc["author"] == "Ana Pop" and doc["date"] == date.today().isoformat()
    assert front == {"organization": "UBB", "version": "2", "docid": f"{year}-001", "copyright": year, "status": "Final"}
    assert docs.get("/documents/doc/choices").json()["rules"]["version"][0]["uid"] == "=prints"


def _nested():
    pic = {"type": "text", "heading": "", "body": "Left text"}
    return [{"type": "title"},
            {"type": "section", "title": "Source analysis", "numbering": "roman", "points": 10, "frame": "line", "color": "blue", "children": [
                {"type": "text", "body": "On 5 January 1859 Moldavia elected Cuza."},
                {"type": "columns", "widths": "2:1", "rule": True, "cols": [[pic], [{"type": "table", "rows": [["a", "b"]]}], [{"type": "text", "body": "dropped"}]]},
                {"type": "exercises", "items": [{"q": "When?", "a": "1859", "lines": 2}]},
                {"type": "cover"}]},
            {"type": "section", "title": "Essay", "numbering": "roman", "frame": "filled", "keep": True, "children": [
                {"type": "columns", "mode": "flow", "widths": "1:1", "cols": [[{"type": "text", "body": "Flowing " * 80}], []]}]},
            {"type": "columns", "cols": [[{"type": "section", "children": [{"type": "section", "children": [{"type": "section", "title": "too deep"}]}]}], []]},
            {"type": "answers"}]


def test_sections_and_columns_hold_parts_three_levels_deep(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, {"title": "Union", "design": {"lang": "en"}, "modules": _nested()})
    sec = doc["modules"][1]
    assert [m["type"] for m in sec["children"]] == ["text", "columns", "question"]  # a cover never goes inside a section
    cols = sec["children"][1]["cols"]
    assert len(cols) == 2 and cols[0][0]["body"] == "Left text"  # 2:1 is two columns: a third list is dropped
    deep = doc["modules"][3]["cols"][0][0]["children"][0]
    assert deep["type"] == "section" and deep["children"] == []  # a fourth level is not kept
    ids = [m["id"] for m in designer.walk(doc["modules"])]
    assert len(ids) == len(set(ids))
    assert designer.section_label(sec, [sec, doc["modules"][2]], "en") == "I. Source analysis · 10 points"
    assert designer.section_label(doc["modules"][2], [sec, doc["modules"][2]], "en") == "II. Essay"


def test_sections_and_columns_show_on_the_pages_and_in_latex(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, {"title": "Union", "design": {"lang": "en"}, "modules": _nested()})
        tex, _ = designer.latex(conn, doc)
    assert r"\begin{tcolorbox}" in tex and "\\subsection*{I. Source analysis · 10 points}" in tex and r"\begin{minipage}[t]" in tex
    assert r"\begin{multicols}{2}" in tex and r"\texignboxed" in tex and r"\begin{exercise}" in tex
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "I. Source analysis · 10 points" in page and "dp-columns" in page and "Left text" in page and "When?" in page


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
def test_sections_and_columns_print(docs, tmp_path):
    with db.connect(docs.app.state.settings.db_path) as conn:
        tex, collected = designer.latex(conn, designer.normalize(conn, {"title": "Union", "design": {"lang": "en"}, "modules": _nested()}))
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-1500:]


LOOK = {"paper": "a5", "orientation": "landscape", "margins": "narrow", "font": "atkinson", "size": "large", "spacing": "relaxed", "accent": "#1D4ED8",
        "bw": True, "watermark": "Draft", "nameline": True, "first": True, "header": ["{title}", "", "{date}"], "footer": ["", "Page {page} of {pages}", "{name}"]}


def test_a_documents_look_reaches_the_pages_and_the_latex(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        assert designer.normalize(conn, {"title": "x"})["look"] == designer.LOOK_DEFAULT
        doc = designer.normalize(conn, {"title": "Union", "design": {"lang": "en"}, "look": {**LOOK, "font": "comic", "accent": "red"}, "modules": [{"type": "title"}, {"type": "text", "body": "Hi"}]})
        assert doc["look"]["font"] == "texign" and doc["look"]["accent"] == ""  # unknown choices fall back
        assert designer.normalize(conn, {"title": "x", "look": {"font": "plex"}})["look"]["font"] == "texign"  # Texign's own before 2026-12-12
        heads, _ = designer.latex(conn, designer.normalize(conn, {"title": "x", "look": {"h1": "plain", "h2": "number_line"}, "modules": [{"type": "title"}]}))
        assert r"\texignheading{section}{false}{false}" in heads and r"\texignheading{subsection}{true}{true}" in heads and "{subsubsection}" not in heads
        inter, _ = designer.latex(conn, designer.normalize(conn, {"title": "x", "look": {"font": "inter"}, "modules": [{"type": "title"}]}))
        assert r"\setmainfont{Inter}[Extension=.ttf," in inter
        doc["look"] = designer.clean_look(LOOK)
        tex, _ = designer.latex(conn, doc)
        plain, _ = designer.latex(conn, designer.normalize(conn, {"title": "Union", "modules": [{"type": "title"}]}))
    for line in (r"\geometry{a5paper,landscape,hmargin=16mm", r"\KOMAoptions{fontsize=13pt}", r"\linespread{1.15}", r"\setmainfont{Atkinson-Hyperlegible}",
                 r"\definecolor{accent}{HTML}{1D4ED8}", r"\usepackage{draftwatermark}", r"\usepackage{lastpage}", r"\ihead*{Union}",
                 r"\cfoot*{Page {\pagemark} of {\pageref*{\texignlast}}}", "Name \\hrulefill"):
        assert line in tex, line
    assert r"\geometry" not in plain and r"\clearpairofpagestyles" not in plain
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "dp-paper-a5" in page and "dp-font-atkinson" in page and 'data-watermark="Draft"' in page and "dp-pg" in page and "dp-nameline" in page


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
@pytest.mark.parametrize("font", ["libertinus", "garamond", "sourceserif", "fira", "atkinson"])
def test_every_font_and_the_look_print(docs, tmp_path, font):
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, {"title": "Union", "look": {**LOOK, "font": font}, "modules": [{"type": "title"}, {"type": "text", "body": "Șapte țări, **bold** and *italic*."}]})
        tex, _ = designer.latex(conn, doc)
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-1500:]


def _png() -> bytes:
    import struct
    import zlib
    raw = b"".join(b"\x00" + bytes([200, 180, 150]) * 40 for _ in range(30))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 40, 30, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _extras(conn):
    from src import explorer_files
    home = explorer_files.resolve(conn, "Home")
    home.mkdir(parents=True, exist_ok=True)
    (home / "europe.png").write_bytes(_png())
    return {"title": "Union", "design": {"lang": "en"}, "modules": [
        {"type": "title"},
        {"type": "picture", "src": "Home/europe.png", "caption": "Europe, 1859", "width": "half", "align": "center",
         "labels": [{"x": 20, "y": 30, "a": "Moldavia"}, {"x": 70.55, "y": 140, "a": "Wallachia"}, {"x": "west", "y": 1}]},
        {"type": "quote", "body": "We want *union*.", "author": "Kogălniceanu", "ref": "Speech, 1857", "space": "loose"},
        {"type": "quote", "body": "Plain words.", "author": "Someone"},
        {"type": "wordbank", "title": "Words", "words": "Cuza, Iași, Bucharest, 1859", "shuffle": True},
        {"type": "divider", "style": "stars", "size": "large"},
        {"type": "table", "rows": [["Year", "Event"], ["1859", "=double election"]], "headings": True, "show": "both"},
        {"type": "text", "body": "Only for the teacher.", "show": "answers"},
        {"type": "text", "body": "Only for pupils.", "show": "sheet"}]}


def test_new_parts_and_layout_print_on_the_sheet_and_the_answer_sheet(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, _extras(conn))
        pic = doc["modules"][1]
        assert pic["labels"] == [{"x": 20.0, "y": 30.0, "a": "Moldavia"}, {"x": 70.5, "y": 100.0, "a": "Wallachia"}] and pic["width"] == "half"
        sheet, _ = designer.latex(conn, doc)
        key, _ = designer.latex(conn, doc, "answers")
    assert r"\begin{minipage}{0.5\linewidth}" in sheet and "at (0.200,0.700) {1}" in sheet and r"\begin{source}{Speech, 1857 (Kogălniceanu)}" in sheet
    assert r"\head{Year} & \head{Event} \\ \texignheadrule" in sheet and r"\begin{tabular}{@{}ll@{}}" in sheet  # short columns keep their width
    assert r"\begin{quotation}[Someone]" in sheet and r"\mbox{Iași}" in sheet and "* \\quad * \\quad *" in sheet
    assert "Only for pupils." in sheet and "Only for the teacher." not in sheet and "double election" not in sheet
    assert "Only for the teacher." in key and "Only for pupils." not in key and "double election" in key and "Moldavia" in key
    assert r"\tl_gset:Nn \g_texign_answers_tl { show }" in key
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "dp-mark" in page and "dp-w-half" in page and "dp-wordbank" in page and "dp-quote is-source" in page and "dp-answer-cell" in page and "Answer sheet only" in page


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
@pytest.mark.parametrize("variant", ["", "answers"])
def test_new_parts_print(docs, tmp_path, variant):
    with db.connect(docs.app.state.settings.db_path) as conn:
        tex, collected = designer.latex(conn, designer.normalize(conn, _extras(conn)), variant)
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    for name, data in collected.images.items():
        (tmp_path / name).write_bytes(data)
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-1500:]


# ---------------------------------------------------------------- questions, worksheets and exams (2026-12-12)

def _quiz():
    return {"title": "Union", "design": {"lang": "en"}, "keywords": ["1859"], "modules": [
        {"type": "title"},
        {"type": "exercises", "title": "All kinds", "items": [
            {"id": "a", "type": "short", "q": "Who was elected?", "a": "Cuza", "lines": 2, "points": 2},
            {"id": "b", "type": "long", "q": "Explain the union.", "lines": 3, "space": "grid"},
            {"id": "c", "type": "choice", "q": "Which year?", "choices": [{"t": "1848", "ok": False}, {"t": "1859", "ok": True}, {"t": "", "ok": True}]},
            {"id": "d", "type": "truefalse", "q": "Cuza ruled both.", "a": "TRUE"},
            {"id": "e", "type": "cloze", "q": "The union was in [1859] at [Iași] and [Bucharest](http://x)."},
            {"id": "f", "type": "matching", "q": "Match.", "pairs": [["Cuza", "prince"], ["Kogălniceanu", "minister"], ["Iași", "capital"]]},
            {"id": "g", "type": "ordering", "q": "Put in order.", "order": ["election in Moldavia", "election in Wallachia", "union"]},
            {"id": "h", "type": "text", "q": "Read the text below."},
            {"q": "Old style question", "a": "old", "lines": 6}]},
        {"type": "answers"}]}


def test_every_question_type_is_kept_shown_and_printed_with_its_answers(docs):
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, _quiz())
        sec = doc["modules"][1]  # an Exercises part written before 2026-12-12 is now a section of questions
        assert sec["type"] == "section" and sec["title"] == "All kinds" and sec["numbering"] == "none"
        items = [c["item"] if c["type"] == "question" else {"type": c["type"], "q": c["body"]} for c in sec["children"]]
        assert [i["type"] for i in items] == ["short", "long", "choice", "truefalse", "cloze", "matching", "ordering", "text", "long"]
        assert items[3]["a"] == "true" and items[8]["id"] == "q9" and items[0]["points"] == 2
        sheet, _ = designer.latex(conn, doc)
        key, _ = designer.latex(conn, doc, "answers")
    assert r"\question[2] Who was elected?" in sheet and r"\answergrid[24mm]" in sheet and r"\correct 1859" in sheet and r"\choice 1848" in sheet
    assert r"\blank[" in sheet and "{1859} at " in sheet and "{Iași} and [Bucharest]" in sheet
    assert "Kogălniceanu" in sheet and r"\fbox{\makebox[1.1em]{\phantom{0}}}" in sheet and "Read the text below." in sheet and "All kinds" in sheet
    assert r"\section*{Answers}" not in sheet and r"\textbf{\textcolor{accent}{True}}" not in sheet  # the key is on the answer sheet only
    assert r"\section*{Answers}" in key and "1859; Iași" in key and r"\qpts{2}" in key
    assert r"\textbf{\textcolor{accent}{True}}" in key and r"\tl_gset:Nn \g_texign_answers_tl { show }" in key
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "dp-fill" in page and "dp-match" in page and "dp-order" in page and "dp-space is-grid" in page and "dp-key" in page and "Cuza" in page
    shown = docs.post("/documents/doc/preview", json={"doc": doc, "answers": True}).text
    assert "is-answers" in shown and "dp-fill is-on" in shown and 'class="is-right"' in shown and "dp-model" in shown


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
@pytest.mark.parametrize("variant", ["", "answers"])
def test_every_question_type_prints(docs, tmp_path, variant):
    with db.connect(docs.app.state.settings.db_path) as conn:
        tex, _ = designer.latex(conn, designer.normalize(conn, _quiz()), variant)
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-1500:]


def _bank_doc(docs, n_choice=6, n_short=4):
    path = _new(docs, "Bank sheet")
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    items = [{"id": f"c{k}", "type": "choice", "q": f"Choice {k}?", "choices": [{"t": "yes", "ok": True}, {"t": "no", "ok": False}], "keywords": ["easy" if k % 2 else "hard"]}
             for k in range(n_choice)]
    items += [{"id": f"s{k}", "type": "short", "q": f"Short {k}?", "a": f"answer {k}"} for k in range(n_short)]
    items += [{"id": "m1", "type": "matching", "q": "Match.", "pairs": [["a", "1"], ["b", "2"]]}]
    doc["modules"][2:3] = [{"type": "question", "item": it} for it in items]
    doc["keywords"] = ["union"]
    return path, docs.post("/documents/doc", json={"path": path, "doc": doc}).json()["doc"]


def test_questions_written_in_documents_are_the_question_bank(docs):
    from src import teaching as t

    path, doc = _bank_doc(docs)
    with db.connect(docs.app.state.settings.db_path) as conn:
        bank = [q for q in t._records(conn, "question") if str(q.get("origin") or "").startswith(doc["uid"] + ":")]
        assert len(bank) == 11 and all("union" in q["terms"]["keywords"] for q in bank)
        match = next(q for q in bank if q["type"] == "matching")
        assert match["options"] == [{"text": "a", "match": "1"}, {"text": "b", "match": "2"}] and t.complete(match)
        assert "easy" in next(q for q in bank if q["origin"].endswith(":c1"))["terms"]["keywords"]
    rows = docs.get("/documents/doc/bank?q=choice 1").json()["rows"]
    assert rows and rows[0]["document"] == "Bank sheet" and rows[0]["type_name"] == "Multiple choice"
    doc["modules"] = [m for m in doc["modules"] if m["type"] != "question" or m["item"]["id"] in ("c0", "c1")]
    doc["modules"][2]["item"]["q"] = "Changed?"
    docs.post("/documents/doc", json={"path": path, "doc": doc})
    with db.connect(docs.app.state.settings.db_path) as conn:
        bank = [q for q in t._records(conn, "question") if str(q.get("origin") or "").startswith(doc["uid"] + ":")]
        assert sorted(q["text"] for q in bank) == ["Changed?", "Choice 1?"]
        from src import teaching_docs
        assert teaching_docs.where(conn, bank[0]["uid"]).startswith("/documents/edit?path=")
    copy = docs.post("/documents/doc/duplicate", data={"path": path}, headers={"X-Requested-With": "fetch"}).json()["path"]
    docs.post("/documents/doc/delete", data={"path": path}, headers={"X-Requested-With": "fetch"})
    with db.connect(docs.app.state.settings.db_path) as conn:
        texts = sorted(q["text"] for q in t._records(conn, "question"))
    assert texts == ["Changed?", "Choice 1?"] and copy  # the copy's questions stay, the deleted document's left
    with db.connect(docs.app.state.settings.db_path) as conn:  # a document deleted outside Curodav: its questions are hidden, not deleted
        from src.texign import designer as dz
        (dz._root(conn) / copy[len(dz.FOLDER) + 1:]).unlink()
        assert len(t._records(conn, "question")) == 2
    assert docs.get("/documents/doc/bank?q=choice").json()["rows"] == []


def _exam(docs, variants=3):
    path = _new(docs, "Exam", "exam")
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    assert [m["type"] for m in doc["modules"]] == ["title", "bank", "bank"] and doc["look"]["header"][2] == "{variant}"
    doc["modules"][1].update(qtype="choice", count=2, keywords=["union"], split=[{"keyword": "easy", "percent": 50}, {"keyword": "hard", "percent": 50}], title="Choose")
    doc["modules"][2].update(qtype="short", count=2, lines=3)
    doc["exam"] = {"variants": variants, "overlap": "questions", "shuffle": True, "total": 10, "duplex": True}
    doc["modules"].append({"type": "answers"})
    doc["design"]["lang"] = "en"
    return path, docs.post("/documents/doc", json={"path": path, "doc": doc}).json()["doc"]


def test_an_exam_draws_different_variants_from_the_bank(docs):
    _bank_doc(docs)
    path, doc = _exam(docs)
    with db.connect(docs.app.state.settings.db_path) as conn:
        assert any(d["kind"]["key"] == "exam" and d["kind"]["label"] == "Exam · 3" for d in designer.listing(conn))
        tex, _ = designer.latex(conn, doc, "", None, True)
        one, _ = designer.latex(conn, doc)
    assert tex.count(r"\maketitle") == 3 and "Alpaca 1" in tex and "Brazil 2" in tex and "Cobalt 3" in tex and one.count(r"\maketitle") == 1
    assert r"\ifodd\ReadonlyShipoutCounter" in tex and r"\setcounter{page}{1}" in tex and r"\def\texignvariant{Brazil 2}" in tex and r"\label{texign-v2}" in tex
    assert tex.count(r"\section*{Answers}") == 0 and tex.count(r"\question[2.5]") == 12
    page = docs.post("/documents/doc/preview", json={"doc": doc, "variant": 1}).text
    assert "Brazil 2" in page and 'data-exam-names="Alpaca 1|Brazil 2|Cobalt 3"' in page and "From the bank" in page and "Choice" in page
    summary = docs.post("/documents/doc/bank/summary", json={"doc": doc}).json()
    first = summary["parts"][doc["modules"][1]["id"]]
    assert [r["need"] for r in first["rows"]] == [1, 1] and first["rows"][0]["available"] == 3 and summary["shortages"] == []
    doc["exam"]["overlap"] = "none"
    doc["exam"]["variants"] = 5
    assert docs.post("/documents/doc/bank/summary", json={"doc": doc}).json()["shortages"]
    window = docs.get("/documents/open").text
    assert 'action="/documents/new"' in window and 'name="template"' not in window  # New is always blank (2026-12-12)


@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber")), reason="TeX Live is not installed")
def test_an_exam_prints_every_variant_and_its_answers(docs, monkeypatch):
    import io
    import zipfile

    monkeypatch.setattr(notebook_export, "texign_root", lambda conn: notebook_export.BUNDLED)

    _bank_doc(docs)
    _, doc = _exam(docs, 2)
    with db.connect(docs.app.state.settings.db_path) as conn:
        data = designer.exam_zip(conn, doc)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert names == ["Exam - exams.pdf", "Exam - answers.pdf"]
    if not shutil.which("pdfinfo"):
        return
    pages = subprocess.run(["pdfinfo", "-"], input=zipfile.ZipFile(io.BytesIO(data)).read(names[0]), capture_output=True).stdout.decode()
    assert "Pages:" in pages and int(pages.split("Pages:")[1].split()[0]) % 2 == 0  # each variant starts on an odd page


def test_the_answer_grid_has_lozenges_to_mark_and_boxes_to_write_in(docs):
    quiz = _quiz()
    quiz["modules"].append({"type": "grid", "title": ""})
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, quiz)
        sheet, _ = designer.latex(conn, doc)
        key, _ = designer.latex(conn, doc, "answers")
    grid = sheet.split("Answer grid")[1]
    assert r"\makebox[8.5mm][l]{\texignbubble{A}}\makebox[8.5mm][l]{\texignbubble{B}}" in grid and r"\texignbubble*" not in grid
    assert r"\makebox[8.5mm][l]{\texignbubble*{B}}" in key and r"\texignwritebox{40}{1859}" in key
    page = docs.post("/documents/doc/preview", json={"doc": doc, "answers": True}).text
    assert "dp-grid" in page and "dp-bubble is-on" in page


def test_an_exercise_as_a_section_carries_the_points_rule(docs):
    quiz = _quiz()
    quiz["look"] = {"pts_show": "section", "points": "short"}  # points on the section heading only, still in the barem
    quiz["modules"][1]["items"] = [{"id": f"c{k}", "type": "choice", "q": f"Q{k}?", "points": 1, "choices": [{"t": "x", "ok": True}, {"t": "y", "ok": False}]} for k in range(3)]
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, quiz)
        sheet, _ = designer.latex(conn, doc)
        key, _ = designer.latex(conn, doc, "answers")
    assert "All kinds (3 × 1p)" in sheet and r"\question[" not in sheet and r"\qpts{1}" in key
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "(3 × 1p)" in page
    quiz["look"]["truefalse"] = "none"
    quiz["modules"][1]["items"].append({"id": "t", "type": "truefalse", "q": "Yes?", "a": "true", "points": 1})
    with db.connect(docs.app.state.settings.db_path) as conn:
        sheet, _ = designer.latex(conn, designer.normalize(conn, quiz))
    assert r"\qpoints[True" not in sheet and "Yes?" in sheet


def test_the_paper_preview_speaks_the_documents_language(docs):
    path = _new(docs)
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    doc["look"]["nameline"] = True
    doc["modules"][2]["item"] = {"type": "truefalse", "q": "Rome fell in 476.", "a": "true"}
    doc["design"]["lang"] = "ro"
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "Nume" in page and "Adevărat" in page
    doc["design"]["lang"] = "en"
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "Name" in page and "True" in page and "Adevărat" not in page


def test_course_notes_with_a_self_check_are_an_article_not_a_worksheet(docs):
    path = _new(docs, "Notes", "article")
    doc = docs.get("/documents/doc?path=" + quote(path)).json()["doc"]
    doc["modules"].append({"type": "exercises", "title": "Check", "items": [{"type": "short", "q": "Who?"}]})
    docs.post("/documents/doc", json={"path": path, "doc": doc})
    sheet = _new(docs, "Sheet", "worksheet")
    with db.connect(docs.app.state.settings.db_path) as conn:
        kinds = {d["path"]: d["kind"]["key"] for d in designer.listing(conn)}
    assert kinds[path] == "article" and kinds[sheet] == "worksheet"


def test_a_worksheet_with_an_answer_grid_marks_on_the_filled_grid_and_has_no_page_numbers(docs):
    quiz = _quiz()
    quiz["look"] = {"style": "classroom"}
    quiz["modules"] = [m for m in quiz["modules"] if m["type"] != "answers"] + [{"type": "grid", "title": ""}, {"type": "answers", "title": ""}]
    with db.connect(docs.app.state.settings.db_path) as conn:
        doc = designer.normalize(conn, quiz)
        sheet, _ = designer.latex(conn, doc)
        key, _ = designer.latex(conn, doc, "answers")
    assert r"\clearpairofpagestyles" in sheet
    assert "Answer grid · Answer key" in key
    listed = key.split(r"\section*{Answers}")[-1]
    assert "1859; Iași" not in listed and "Cuza" in listed  # the cloze is marked on the grid, the short answer is listed


def test_a_worksheets_points_follow_its_rule_and_its_questions_restart_in_each_section(docs):
    def q(qid, qtype, **kw):
        return {"type": "question", "item": {"id": qid, "type": qtype, "q": f"{qid}?", **kw}}

    look = {"pts_rule": "type", "pt_matching": 2, "pts_start": 10}
    doc = {"title": "Union", "kind": "worksheet", "design": {"lang": "en"}, "look": look, "modules": [
        {"type": "title"},
        {"type": "section", "title": "Sources", "numbering": "auto", "children": [q("a", "short"), q("b", "matching", pairs=[["x", "1"], ["y", "2"], ["z", "3"]])]},
        {"type": "section", "title": "Essay", "numbering": "auto", "children": [q("c", "long", points=9, fixed=True), q("d", "choice")]},
        {"type": "answers"}]}
    with db.connect(docs.app.state.settings.db_path) as conn:
        clean = designer.normalize(conn, doc)
        printed = designer.printed_parts(clean)
        points = [it["points"] for m in designer.walk(printed["modules"]) if m["type"] == "exercises" for it in m["items"]]
        assert points == [2, 6, 9, 1] and designer.total_points(clean) == 28  # short 2, 3 pairs x 2, typed by hand 9, choice 1, 10 from the start
        sheet, _ = designer.latex(conn, clean)
        key, _ = designer.latex(conn, clean, "answers")
        assert r"\csname p@exercise\endcsname{II.}" in sheet and r"\setcounter{exercise}{0}" in sheet and "I. Sources" in sheet
        assert "Points from the start" in key and r"\qpts{10}" in key
        clean["look"].update(pts_rule="total", pts_total=30, pts_show="none")
        printed = designer.printed_parts(clean)
        items = [it for m in designer.walk(printed["modules"]) if m["type"] == "exercises" for it in m["items"]]
        assert [it["key_points"] for it in items] == [3.67, 3.67, 9, 3.67] and all(it["points"] == 0 for it in items)
        clean["look"]["qnumbers"] = "run"
        sheet, _ = designer.latex(conn, clean)
        assert r"p@exercise" not in sheet and r"\question[" not in sheet
    page = docs.post("/documents/doc/preview", json={"doc": doc, "answers": True}).text
    assert "II.1." in page and "Points from the start" in page


def test_a_worksheet_title_has_its_details_name_line_fields_grade_box_and_instructions(docs):
    title = {"type": "title", "layout": "table", "school": "Colegiul Mihai Viteazul", "subject": "Istorie", "cls": "a IX-a B", "teacher": "Prof. X",
             "total": True, "name_fields": ["name", "group", "nowhere"], "grade": True, "name_pos": "below", "instructions": "Toate subiectele sunt **obligatorii**."}
    doc = {"title": "Test", "kind": "worksheet", "design": {"lang": "en"}, "look": {"nameline": True, "pts_rule": "each", "pts_each": 5},
           "modules": [title, {"type": "question", "item": {"type": "short", "q": "Why?"}}]}
    with db.connect(docs.app.state.settings.db_path) as conn:
        clean = designer.normalize(conn, doc)
        assert clean["modules"][0]["name_fields"] == ["name", "group"]
        tex, _ = designer.latex(conn, clean)
    assert r"\begin{tabular*}" in tex and "Colegiul Mihai Viteazul & a IX-a B" in tex and r"Istorie & Prof. X" in tex and "5 points" in tex
    assert tex.index(r"\maketitle") < tex.index("Group") and "Class" not in tex.split(r"\maketitle")[1].split("Why?")[0] and r"\fbox" in tex
    assert r"\textbf{obligatorii}" in tex or "obligatorii" in tex
    page = docs.post("/documents/doc/preview", json={"doc": doc}).text
    assert "dp-headtable" in page and "dp-grade" in page and "Group" in page and "<strong>obligatorii</strong>" in page


def test_the_answer_key_runs_on_one_line_and_splits_by_section(docs):
    def q(qid, answer, points):
        return {"type": "question", "item": {"id": qid, "type": "short", "q": f"{qid}?", "a": answer, "points": points, "fixed": True}}

    doc = {"title": "Union", "kind": "worksheet", "design": {"lang": "en"}, "look": {"points": "short"}, "modules": [
        {"type": "section", "title": "Sources", "numbering": "auto", "children": [q("a", "Cuza", 1), q("b", "Iași", 5)]},
        {"type": "section", "title": "Essay", "numbering": "auto", "children": [q("c", "1859", 2)]},
        {"type": "answers", "flow": "inline", "by_section": True}]}
    with db.connect(docs.app.state.settings.db_path) as conn:
        clean = designer.normalize(conn, doc)
        key, _ = designer.latex(conn, clean, "answers")
    assert clean["modules"][-1]["flow"] == "inline" and clean["modules"][-1]["by_section"] is True
    listed = key.split(r"\section*{Answers}")[-1]
    assert listed.index("I. Sources") < listed.index("Cuza") < listed.index("II. Essay") < listed.index("1859")
    assert r"Cuza~{\sffamily\footnotesize (\qpts{1})}\hskip1.2em" in listed  # one paragraph, the next answer after a gap
    page = docs.post("/documents/doc/preview", json={"doc": clean, "answers": True}).text
    assert page.count("dp-key-group") == 2 and page.count('class="dp-key-flow"') == 2 and "(5p)" in page
    clean["modules"][-1].update(flow="lines", by_section=False)
    page = docs.post("/documents/doc/preview", json={"doc": clean, "answers": True}).text
    assert "dp-key-group" not in page and "dp-key-flow" not in page and "Cuza" in page
