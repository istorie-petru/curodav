"""Cited work: an entry with no file behind it shows that Kind, keeps the type it is cited as, and turns back once a file comes."""

from fastapi.testclient import TestClient

from src import api_service, db
from src.deps import get_db
from src.main import app


def _library(c):
    book = db.upsert_citation(c, {"title": "Alpha Book", "type": "book", "year": "1999"})
    film = db.upsert_citation(c, {"title": "Beta Film", "type": "film", "year": "2005"})
    owned = db.upsert_citation(c, {"title": "Gamma Owned", "type": "book", "year": "2010"})
    edition = db.save_edition(c, owned, {"publisher": "Penguin"})
    db.set_edition_file(c, edition, b"%PDF-1.4 test", "gamma.pdf")
    return book, film, owned


def _titles(page):
    return sorted(x["title"] for x in page["items"])


def test_kind_filters_follow_the_files(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        _library(c)
        assert _titles(db.page_citations(c, types=["cited-work"], by_kind=True)) == ["Alpha Book", "Beta Film"]
        assert _titles(db.page_citations(c, types=["book"], by_kind=True)) == ["Gamma Owned"]
        # The API's type filter still means what an entry is cited as.
        assert _titles(db.page_citations(c, types=["book"])) == ["Alpha Book", "Gamma Owned"]


def test_api_says_which_entries_are_cited_works(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        book, _film, owned = _library(c)
        items = {x["uid"]: x for x in api_service.list_citations(c)["items"]}
    assert items[book]["cited_work"] is True and items[book]["media"]["kind"] == "Cited work" and items[book]["type"] == "book"
    assert items[owned]["cited_work"] is False and items[owned]["media"]["kind"] == "Book"


def test_the_window_shows_cited_work_and_cites_as_until_a_file_comes(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        book, _film, _owned = _library(c)
        app.dependency_overrides[get_db] = lambda: c
        try:
            cl = TestClient(app)
            before = cl.get(f"/library/{book}").text
            listed = cl.get("/library?layout=list&q=type:\"cited work\"").text
            edition = db.save_edition(c, book, {"publisher": "Vintage"})
            db.set_edition_file(c, edition, b"%PDF-1.4 test", "alpha.pdf")
            after = cl.get(f"/library/{book}").text
        finally:
            app.dependency_overrides.clear()
    assert "Cited work" in before and "Cites as" in before
    assert "Alpha Book" in listed and "Gamma Owned" not in listed
    assert "Cites as" not in after
