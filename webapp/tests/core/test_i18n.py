"""English and Romanian: the catalog, plurals, the settings, and pages in Romanian."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src import db, i18n, modules


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _set(client, key, value):
    with db.connect(client.app.state.settings.db_path) as conn:
        db.set_app_meta(conn, key, value)


def test_a_missing_translation_reads_in_english():
    with i18n.using("ro"):
        assert i18n.gettext("A sentence nobody translated") == "A sentence nobody translated"
        assert i18n.gettext("Language") == "Limbă"


def test_romanian_has_three_plural_forms():
    assert [i18n.plural_index("ro", n) for n in (1, 0, 2, 19, 20, 101, 119, 120)] == [0, 1, 1, 1, 2, 1, 1, 2]


def test_numbers_and_months_follow_the_language():
    assert i18n.number(1234.5, 1, lang="ro") == "1.234,5"
    assert i18n.number(1234.5, 1, lang="en") == "1,234.5"
    assert i18n.month(12, short=True, lang="ro") == "dec."


def test_every_catalog_is_valid_and_keeps_placeholders():
    for key, value in i18n.catalog("ro").items():
        for form in value if isinstance(value, list) else [value]:
            assert set(__import__("re").findall(r"%\(\w+\)s", form)) <= set(__import__("re").findall(r"%\(\w+\)s", key)), key


def test_the_page_speaks_the_interface_language(client):
    assert '<html lang="en"' in client.get("/settings/general").text
    client.post("/settings/language/interface", data={"language": "ro"})
    page = client.get("/settings/general").text
    assert '<html lang="ro"' in page
    assert "Format regional" in page and "i18n/ro.js" in page


def test_an_output_follows_the_interface_until_it_has_its_own(client):
    client.post("/settings/language/interface", data={"language": "en"})
    with db.connect(client.app.state.settings.db_path) as conn:
        assert i18n.output_language(conn, "atlas") == "en"
    client.post("/settings/language/atlas", data={"language": "ro"})
    with db.connect(client.app.state.settings.db_path) as conn:
        assert i18n.output_language(conn, "atlas") == "ro"
        assert i18n.output_language(conn, "documents") == "en"
    client.post("/settings/language/atlas", data={"language": "same"})
    with db.connect(client.app.state.settings.db_path) as conn:
        assert i18n.output_language(conn, "atlas") == "en"


def test_region_format_can_differ_from_the_interface(client):
    client.post("/settings/language/interface", data={"language": "en"})
    client.post("/settings/language/region", data={"language": "ro"})
    assert 'data-region="ro"' in client.get("/settings/general").text


def test_playful_wording_has_its_own_romanian():
    from src import terminology

    assert terminology.localized("No tasks yet", "ro", True) == "Nicio sarcină. Suspect de liber"
    assert terminology.localized("No tasks yet", "ro", False) == "Încă nu există sarcini"
    assert terminology.localized("Good evening, Ana", "ro", False) == "Bună seara, Ana"
    assert terminology.localized("No tasks yet", "en", True) == terminology.PLAYFUL["No tasks yet"]
    assert set(terminology.PLAYFUL_RO) == set(terminology.PLAYFUL)


def test_new_documents_take_the_language_cards_documents_choice(client):
    from src.texign import settings as texign_settings

    path = client.app.state.settings.db_path
    with db.connect(path) as conn:
        assert texign_settings.get(conn)["lang"] == "ro"  # an install that never set the card keeps Texign's own default
    client.post("/settings/language/documents", data={"language": "en"})
    with db.connect(path) as conn:
        assert texign_settings.get(conn)["lang"] == "en"
        texign_settings.update(conn, {"lang": "ro"})  # choosing in Texign moves the card along
        assert i18n.output_language(conn, "documents") == "ro"
        texign_settings.update(conn, {"lang": "fr"})  # a language only Texign speaks stays in Texign
        assert texign_settings.get(conn)["lang"] == "fr" and i18n.output_language(conn, "documents") == "ro"
    client.post("/settings/language/documents", data={"language": "same"})
    with db.connect(path) as conn:
        assert texign_settings.get(conn)["lang"] == i18n.interface_language(conn)


def test_atlas_maps_are_built_in_their_own_language(tmp_path):
    from src.atlas import engine

    assert engine.env(tmp_path, "ro")["CARTOBENCH_LANGUAGE"] == "ro"


def test_chicago_words_follow_the_citations_language():
    from src import citation_formats

    chapter = {"type": "chapter", "title": "Ţara", "container_title": "Istorie", "editors": "Ion Pop", "authors": [{"family": "Vlad", "given": "Ana"}]}
    page = {"type": "webpage", "title": "Pagina", "container_title": "Site", "accessed": "2026-03-12"}
    assert "edited by Ion Pop" in citation_formats.bibliography(chapter) and "March 12, 2026" in citation_formats.footnote(page)
    with i18n.using("ro"):
        assert "ediție îngrijită de Ion Pop" in citation_formats.bibliography(chapter) and "În <i>Istorie</i>" in citation_formats.bibliography(chapter)
        assert "12 martie 2026" in citation_formats.footnote(page)


def test_printed_words_and_the_document_date_follow_the_output_language():
    from src import notebook_latex, teaching_pdf

    with i18n.using("ro"):
        assert teaching_pdf._g("Working time %(n)s minutes", n=45) == "Timp de lucru 45 minute"
    assert notebook_latex._doc_date("2026-12-09", "ro") == "9 decembrie 2026"
    assert notebook_latex._doc_date("2026-12-09", "en") == "December 9, 2026"
    assert notebook_latex._doc_date("2026-12-09", "fr") == "2026-12-09"


def test_every_marked_text_has_its_romanian():
    """The untranslated-text check: a text marked with _(), N_(), t() or tn() in a checked area needs its Romanian.
    Run `uv run python scripts/i18n_extract.py --missing AREA` for the list to fill in."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import i18n_extract

    lacking = {area: texts[:5] for area, texts in i18n_extract.missing().items() if texts}
    assert lacking == {}
