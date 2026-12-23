"""The Library search box: key:value terms, and the list that only shows when something is searched."""

from fastapi.testclient import TestClient

from src import db, library_query
from src.deps import get_db
from src.main import app

NAMES = {"book": "Book", "film": "Film"}


def test_terms_become_filters_and_the_rest_stays_text():
    out = library_query.parse('dune type:film status:reading year:2000-2010 author:"le guin" space:Uni bogus:1', NAMES)
    assert out["types"] == ["film"] and out["statuses"] == ["current"] and out["spaces"] == ["Uni"]
    assert (out["year_lo"], out["year_hi"]) == (2000, 2010)
    assert out["text"] == "dune le guin bogus:1"


def test_year_comparisons():
    assert library_query.parse("year:>1990", NAMES)["year_lo"] == 1991
    assert library_query.parse("year:<1990", NAMES)["year_hi"] == 1989


