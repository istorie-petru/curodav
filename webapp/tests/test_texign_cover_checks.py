"""Texign inside Curodav: its own copy builds, mdpdf's cover and colophon are document choices, and the checks say what to fix before a build."""

import shutil
import subprocess

import pytest

from src import db, notebook_export, notebook_latex
from src.texign import checks, settings, spec as specs
from tests.test_notebook_export import client  # noqa: F401


def _note(title="Essay", *blocks):
    return {"title": title, "blocks": list(blocks), "date": ""}


def _para(text):
    return {"type": "paragraph", "data": {"text": text}}


def test_curodav_carries_its_own_texign():
    root = notebook_export.BUNDLED
    assert (root / "tools" / "texign-build").is_file()
    assert {"texign-article.cls", "texign-book.cls", "texign-worksheet.cls", "texign-cover.sty"} <= {p.name for p in (root / "tex" / "latex" / "texign").iterdir()}


def test_a_cover_takes_the_place_of_the_title_block_and_its_details_are_escaped():
    tex, _ = notebook_latex.document([_note("Essay", _para("Text"))], notebook_latex.Options(cover="modern", colophon=True),
                                     front={"author": "István", "organization": "UBB & co", "docid": "A_1", "role": ""})
    assert r"\texigncover[modern]" in tex and r"\texigncolophon" in tex and r"\maketitle" not in tex
    assert r"\author{István}" in tex and r"organization={UBB \& co}" in tex and r"docid={A\_1}" in tex and "role=" not in tex


def test_without_a_cover_the_title_block_stays():
    tex, _ = notebook_latex.document([_note("Essay", _para("Text"))], notebook_latex.Options(), front={"organization": "UBB"})
    assert r"\maketitle" in tex and r"\texigncover" not in tex and r"\texigncoverset" not in tex


def test_cover_and_colophon_are_spec_choices_and_in_the_text_form(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        got = specs.normalize(conn, {"text": "--article a.md --cover modern --colophon"})
        assert (got["cover"], got["colophon"]) == ("modern", "1")
        assert specs.normalize(conn, {"sources": ["a.md"]})["cover"] == "none"
        with pytest.raises(specs.SpecError):
            specs.normalize(conn, {"sources": ["a.md"], "cover": "diagonal"})
        options = specs.latex_options(got)
        assert (options.cover, options.colophon) == ("modern", True)


def test_cover_details_are_kept_and_unknown_ones_refused(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        assert settings.update_front(conn, {"organization": "  Universitatea   Babeș-Bolyai "})["organization"] == "Universitatea Babeș-Bolyai"
        assert settings.front(conn)["organization"] == "Universitatea Babeș-Bolyai" and settings.front(conn)["role"] == ""
        with pytest.raises(ValueError):
            settings.update_front(conn, {"favourite": "x.png"})


def test_the_checks_name_what_to_fix():
    broken = '<span class="cdx-wikilink" contenteditable="false" data-target-uid="" data-target-title="Missing note">Missing note</span>'
    note = _note("Essay", {"type": "header", "data": {"level": 1, "text": "Top"}}, {"type": "header", "data": {"level": 3, "text": "Deep"}},
                 _para("See " + broken), {"type": "image", "data": {"caption": ""}})
    kinds = sorted(p["kind"] for p in checks._note_problems(note))
    assert kinds == ["caption", "heading", "link"]
    assert [p["kind"] for p in checks._note_problems(_note("Empty"))] == ["empty"]


def test_the_length_is_counted_like_mdpdf_stats():
    words = " ".join(["word"] * 450)
    assert checks.stats([_note("Long", _para(f"<b>{words}</b>"))]) == {"words": 450, "minutes": 2, "pages": 2}
    assert checks.stats([]) == {"words": 0, "minutes": 0, "pages": 0}


def test_an_unknown_source_and_an_unknown_citation_are_problems(client, monkeypatch):
    with db.connect(client.app.state.settings.db_path) as conn:
        assert checks.run(conn, {"sources": ["note:Nowhere"]})["problems"][0]["kind"] == "source"
        monkeypatch.setattr(checks.sources, "resolve", lambda c, s: [_note("Essay", _para("As shown [@nobody1999, 4]."))])
        found = checks.run(conn, {"sources": ["note:Essay"]})
    assert [p["kind"] for p in found["problems"]] == ["citation"] and "@nobody1999" in found["problems"][0]["message"]
    assert found["words"] == 4


@pytest.mark.slow
@pytest.mark.skipif(not (shutil.which("lualatex") and shutil.which("biber") and shutil.which("kpsewhich")), reason="needs TeX Live")
def test_the_bundled_texign_builds_a_cover_and_a_colophon(tmp_path):
    if subprocess.run(["kpsewhich", "IBMPlexMath-Regular.otf"], capture_output=True).returncode != 0:
        pytest.skip("needs the IBM Plex fonts")
    tex, _ = notebook_latex.document([_note("Războaiele dacice", _para("Traian a purtat două războaie."))],
                                     notebook_latex.Options(cover="plain", colophon=True), front={"author": "István", "copyright": "2026"})
    (tmp_path / "doc.tex").write_text(tex, encoding="utf-8")
    done = subprocess.run(["bash", str(notebook_export.BUNDLED / "tools" / "texign-build"), str(tmp_path / "doc.tex")], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout[-800:]
    assert (tmp_path / "doc.pdf").stat().st_size > 1000


def test_builds_themes_and_cover_details_live_in_settings(client, monkeypatch):
    from src import modules

    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    for view in ("builds", "recipes", "themes", "cover"):
        url = {"builds": "/settings/pdf-engine/builds", "themes": "/settings/pdf-engine/themes"}.get(view, f"/settings/pdf-engine/documents/{view}")
        assert client.get(url).status_code == 200
        assert client.get(f"/documents/{view}", follow_redirects=False).headers["location"] == url
    assert client.get("/documents/nowhere").status_code == 404
    assert client.post("/documents/themes/new", data={"name": "Seminar", "base": "texign"}, follow_redirects=False).status_code == 303
    assert client.post("/documents/themes/seminar", data={"accent": "#284b8c"}, follow_redirects=False).status_code == 303
    page = client.get("/settings/pdf-engine/themes?theme=seminar").text
    assert "#284b8c" in page
    assert client.post("/documents/themes/seminar", data={"accent": "#eeeeee"}, headers={"X-Requested-With": "fetch"}).status_code == 422
    assert client.post("/documents/cover", data={"organization": "UBB"}, follow_redirects=False).status_code == 303
    assert 'value="UBB"' in client.get("/settings/pdf-engine/documents/cover").text
    assert client.post("/documents/themes/seminar/delete", follow_redirects=False).status_code == 303
    assert "seminar" not in client.get("/settings/pdf-engine/themes").text
