"""Media in the library: kinds, tracking, the custom rating system, covers, automatic details and the now page."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from src import db, media, media_metadata
from src.routers import media as media_router


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _png(w=60, h=90) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


class _Upload:
    def __init__(self, data: bytes, filename="cover.png"):
        self.data, self.filename = data, filename

    async def read(self, size=-1):
        return self.data


def test_status_words_follow_the_kind():
    assert media.status_label("current", media.kind_for("anime").verb) == "Watching"
    assert media.status_label("finished", media.kind_for("book").verb) == "Read"
    assert media.status_label("planned", "play") == "To play"


def test_old_reading_statuses_are_understood():
    assert [media.normal_status(s) for s in ("to_read", "reading", "read", "dropped", "bogus")] == ["planned", "current", "finished", "dropped", ""]


def test_stepping_progress_starts_and_reaching_the_total_finishes():
    row = {"progress": 0, "progress_total": 3, "status": "planned", "started_on": "", "finished_on": ""}
    row.update(media.advance(row, 1, "2026-10-29"))
    assert (row["status"], row["started_on"], row["finished_on"]) == ("current", "2026-10-29", "")
    row.update(media.advance(row, 5, "2026-10-30"))
    assert (row["progress"], row["status"], row["finished_on"]) == (3, "finished", "2026-10-30")


def test_progress_never_goes_below_zero():
    assert media.advance({"progress": 0, "progress_total": 0, "status": ""}, -1, "2026-10-29")["progress"] == 0


def test_marking_finished_by_hand_fills_the_progress_and_dates():
    out = media.on_status_change({"progress": 4, "progress_total": 12, "status": "current", "started_on": "2026-10-01"}, "finished", "2026-10-29")
    assert out == {"finished_on": "2026-10-29", "progress": 12}


@pytest.mark.parametrize("scale,typed,stored,shown", [("stars5", "4", 80.0, "★★★★"), ("stars5half", "3.5", 70.0, "★★★½"),
                                                      ("points10", "7", 70.0, "7 / 10"), ("points100", "85", 85.0, "85 / 100")])
def test_ratings_are_stored_exactly_whatever_the_scale(scale, typed, stored, shown):
    assert media.from_scale(typed, scale) == stored
    assert media.stars(stored, scale) == shown


def test_changing_the_scale_keeps_ratings_meaningful():
    stored = media.from_scale("4", "stars5")
    assert media.to_scale(stored, "points10") == 8


def test_overall_is_the_weighted_mean_of_criteria_else_the_one_set_by_hand():
    criteria = [{"uid": "story", "weight": 2}, {"uid": "art", "weight": 1}]
    assert media.overall(None, criteria, {"story": 90, "art": 60}) == 80
    assert media.overall(50, criteria, {"story": 90}) == 90 and media.overall(50, criteria, {}) == 50
    assert media.overall(None, [{"uid": "v", "weight": 1}, {"uid": "a", "weight": 1}], {"v": 40, "a": 60}) == 50
    assert media.overall(None, criteria, {}) is None


def test_criteria_apply_to_their_kinds_or_to_all():
    criteria = [{"uid": "a", "kinds": []}, {"uid": "b", "kinds": ["anime"]}]
    assert [c["uid"] for c in media.criteria_for(criteria, "book")] == ["a"]
    assert [c["uid"] for c in media.criteria_for(criteria, "anime")] == ["a", "b"]


def test_old_star_rating_becomes_a_score_and_status_is_renamed(tmp_path):
    from src import migrations_media

    with db.connect(tmp_path / "cache.sqlite") as conn:
        conn.execute("ALTER TABLE citations DROP COLUMN score")
        conn.execute("ALTER TABLE citations ADD COLUMN rating INTEGER NOT NULL DEFAULT 0")
        conn.execute("INSERT INTO citations (uid, title, status, rating) VALUES ('c1', 'Capital', 'reading', 4)")
        migrations_media.media_tracking(conn)
        migrations_media.media_tracking(conn)
        row = conn.execute("SELECT status, score FROM citations WHERE uid = 'c1'").fetchone()
        assert (row[0], row[1]) == ("current", 80.0)
        assert "rating" not in {r[1] for r in conn.execute("PRAGMA table_info(citations)")}


def test_the_window_saves_tracking_and_criteria_ratings(conn):
    from src.routers import notebook as notebook_router

    story = db.save_rating_criterion(conn, "Story", "2", ["anime"])
    db.set_rating_scale(conn, "points10")
    resp = notebook_router.create_citation(title="Frieren", type="anime", year="", container_title="", author_family=[], author_given=[],
                                           status="current", score="", series="Frieren saga", volume="2",
                                           crit_uid=[story], crit_value=["9"], x_requested_with="fetch", conn=conn)
    uid = json.loads(resp.body)["uid"]
    c = db.get_citation(conn, uid)
    assert (c["progress"], c["progress_total"], c["season"], c["status"]) == (0, 0, 0, "current")
    assert c["started_on"] and (c["series"], c["volume"]) == ("Frieren saga", "2")
    assert db.citation_ratings(conn, uid) == {story: 90.0}
    assert db.overall_ratings(conn, [c])[uid] == 90.0


def _upload(name: str, data: bytes):
    return SimpleNamespace(filename=name, file=io.BytesIO(data))


def test_an_article_keeps_a_word_file_and_a_film_keeps_no_file(conn):
    from src.routers import notebook as notebook_router

    resp = notebook_router.create_citation(title="Paper", type="article-journal", year="", container_title="", author_family=[], author_given=[],
                                           edition_uid="", file=_upload("paper.docx", b"PK\x03\x04word"), x_requested_with="fetch", conn=conn)
    assert resp.status_code == 200
    (paper,) = db.page_citations(conn)["items"]
    (edition,) = db.list_editions(conn, paper["uid"])
    assert edition["file_name"].endswith(".docx") and db.edition_file_format(edition) == "DOCX" and edition["file_label"] == "paper.docx"
    refused = notebook_router.create_citation(title="Film", type="film", year="", container_title="", author_family=[], author_given=[],
                                              edition_uid="", file=_upload("a.pdf", b"%PDF-1.4"), x_requested_with="fetch", conn=conn)
    assert refused.status_code == 422


def test_unknown_files_are_refused_and_a_link_sits_beside_a_file(conn):
    uid = db.upsert_citation(conn, {"title": "Report", "type": "report"})
    euid = db.save_edition(conn, uid, {"url": "https://example.org/r"})
    assert "can't be attached" in db.set_edition_file(conn, euid, b"MZ", "setup.exe")
    assert db.set_edition_file(conn, euid, b"%PDF-1.7", "r.pdf") is None
    e = db.get_edition(conn, euid)
    assert e["url"] == "https://example.org/r" and db.edition_file_format(e) == "PDF"


def test_deleting_a_custom_kind_keeps_its_entries_as_other(conn):
    kind = db.save_media_kind(conn, {"name": "Game", "verb": "play", "unit": "hours", "icon": "gamepad-2"})
    uid = db.upsert_citation(conn, {"title": "Outer Wilds", "type": f"custom:{kind}"})
    assert db.kind_of(conn, f"custom:{kind}").verb == "play"
    db.delete_media_kind(conn, kind)
    assert db.get_citation(conn, uid)["type"] == "other"


def test_a_custom_cover_overrides_the_fetched_one_and_can_be_removed(conn):
    import asyncio

    uid = db.upsert_citation(conn, {"title": "Dune"})
    db.set_cover(conn, uid, media_metadata.to_webp(_png()), "fetched")
    fetched = db.cover_path(conn, uid)
    asyncio.run(media_router.upload_cover(uid, _Upload(_png(30, 45)), x_requested_with="fetch", conn=conn))
    custom = db.cover_path(conn, uid)
    assert custom != fetched and "custom" in custom.name
    media_router.remove_cover(uid, x_requested_with="fetch", conn=conn)
    assert db.cover_path(conn, uid) == fetched


def test_a_cover_that_is_not_an_image_is_refused(conn):
    import asyncio

    uid = db.upsert_citation(conn, {"title": "Dune"})
    resp = asyncio.run(media_router.upload_cover(uid, _Upload(b"not an image"), x_requested_with="fetch", conn=conn))
    assert resp.status_code == 422 and db.cover_path(conn, uid) is None


def test_deleting_an_entry_deletes_its_covers_and_ratings(conn):
    uid = db.upsert_citation(conn, {"title": "Dune"})
    db.set_cover(conn, uid, media_metadata.to_webp(_png()), "custom")
    path = db.cover_path(conn, uid)
    crit = db.save_rating_criterion(conn, "Story", 1, [])
    db.set_citation_ratings(conn, uid, {crit: 50.0})
    db.delete_citation(conn, uid)
    assert not path.exists() and db.citation_ratings(conn, uid) == {}


def test_covers_are_only_downloaded_from_known_image_hosts():
    assert media_metadata.cover_allowed("https://covers.openlibrary.org/b/id/1-L.jpg")
    assert media_metadata.cover_allowed("https://is1-ssl.mzstatic.com/image/x.jpg")
    assert not media_metadata.cover_allowed("http://covers.openlibrary.org/b/id/1-L.jpg")
    assert not media_metadata.cover_allowed("https://169.254.169.254/latest")
    assert not media_metadata.cover_allowed("https://evil.example/covers.openlibrary.org")


def test_names_are_split_into_family_and_given():
    assert media_metadata.split_name("Ursula K. Le Guin") == {"family": "Le Guin", "given": "Ursula K."}
    assert media_metadata.split_name("Tolkien, J. R. R.") == {"family": "Tolkien", "given": "J. R. R."}


def _fake_service(monkeypatch, answers: dict[str, object]):
    asked = []

    def fetch(url, data=None, headers=None):
        asked.append(url)
        for prefix, answer in answers.items():
            if url.startswith(prefix):
                return answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        raise media_metadata.LookupError_("offline")

    monkeypatch.setattr(media_metadata, "_fetch", fetch)
    return asked


def test_the_service_is_chosen_by_kind_and_an_isbn_or_doi(monkeypatch):
    asked = _fake_service(monkeypatch, {"https://": {}})
    for kind, q in (("book", "9780140449136"), ("book", "10.1000/xyz"), ("tv", "Severance"), ("film", "Dune")):
        media_metadata.search(kind, q, off=frozenset({"googlebooks"}))
    assert asked[0].startswith("https://openlibrary.org/search.json?") and "isbn=9780140449136" in asked[0]
    assert asked[1].startswith("https://api.crossref.org/works/10.1000/xyz")
    assert asked[2].startswith("https://api.tvmaze.com/search/shows")
    assert asked[3].startswith("https://itunes.apple.com/search")
    media_metadata.search("film", "Dune", tmdb_key="k")
    assert asked[4].startswith("https://api.themoviedb.org/3/search/movie")


def test_books_ask_open_library_and_google_books_and_take_their_answers_in_turn(monkeypatch):
    asked = _fake_service(monkeypatch, {
        "https://openlibrary.org/": {"docs": [{"title": "Dune"}, {"title": "Dune Messiah"}]},
        "https://www.googleapis.com/books/": {"items": [{"volumeInfo": {"title": "Dune", "authors": ["Frank Herbert"], "publishedDate": "1965-08-01", "publisher": "Chilton",
                                                                        "imageLinks": {"thumbnail": "http://books.google.com/books/content?id=1&edge=curl"}}}]}})
    found = media_metadata.search("book", "Dune", google_key="g")
    assert [f["provider"] for f in found] == ["openlibrary", "googlebooks", "openlibrary"]
    google = found[1]
    assert google["year"] == "1965" and google["authors"] == [{"family": "Herbert", "given": "Frank"}]
    assert google["cover_url"] == "https://books.google.com/books/content?id=1" and media_metadata.cover_allowed(google["cover_url"])
    assert "key=g" in asked[1]


def test_one_book_source_being_down_leaves_the_other(monkeypatch):
    _fake_service(monkeypatch, {"https://www.googleapis.com/books/": {"items": [{"volumeInfo": {"title": "Dune"}}]}})
    assert [f["title"] for f in media_metadata.search("book", "Dune")] == ["Dune"]
    _fake_service(monkeypatch, {"https://openlibrary.org/": {"docs": []}})
    assert media_metadata.search("book", "Nothing") == []
    _fake_service(monkeypatch, {})
    with pytest.raises(media_metadata.LookupError_):
        media_metadata.search("book", "Dune")


def test_a_chosen_result_saves_its_ids_total_and_cover_with_the_entry(conn, monkeypatch):
    _fake_service(monkeypatch, {"https://covers.openlibrary.org/": _png()})
    uid = db.upsert_citation(conn, {"title": "The Dispossessed", "type": "book"})
    media_router.apply_found(conn, uid, {"provider": "openlibrary", "id": "/works/1", "total": "387", "cover_url": "https://covers.openlibrary.org/b/id/1-L.jpg"})
    c = db.get_citation(conn, uid)
    assert c["progress_total"] == 387 and db.external_ids(c) == {"openlibrary": "/works/1"}
    assert db.cover_path(conn, uid) is not None


def test_an_uploaded_cover_wins_and_remove_clears_it(conn, monkeypatch):
    _fake_service(monkeypatch, {})
    uid = db.upsert_citation(conn, {"title": "A"})
    media_router.apply_found(conn, uid, {"cover_bytes": _png()})
    assert db.get_citation_raw(conn, uid)["cover_custom"]
    media_router.apply_found(conn, uid, {"cover_remove": True})
    assert not db.get_citation_raw(conn, uid)["cover_custom"]


def test_a_service_that_cannot_be_reached_is_reported_not_raised(conn, monkeypatch):
    _fake_service(monkeypatch, {})
    out = media_router.lookup_results(kind="book", q="Dune", conn=conn)
    assert out["results"] == [] and "could not be reached" in out["error"]


def test_the_library_lists_reading_first_and_pages_by_number(conn):
    for title in ("Zed", "Alpha", "Beta"):
        db.upsert_citation(conn, {"title": title, "type": "book"})
    db.upsert_citation(conn, {"title": "Middle", "type": "book", "status": "current"})
    first = db.page_citations(conn, sort="status", limit=2)
    second = db.page_citations(conn, sort="status", limit=2, offset=2)
    assert [c["title"] for c in first["items"]] == ["Middle", "Alpha"] and first["total"] == 4
    assert [c["title"] for c in second["items"]] == ["Beta", "Zed"]


def test_the_library_can_be_filtered_by_status_and_sorted_by_rating(conn):
    a = db.upsert_citation(conn, {"title": "A", "status": "current", "score": 40.0})
    b = db.upsert_citation(conn, {"title": "B", "status": "finished", "score": 90.0})
    db.upsert_citation(conn, {"title": "C"})
    assert [c["uid"] for c in db.page_citations(conn, statuses=["current"])["items"]] == [a]
    assert [c["title"] for c in db.page_citations(conn, sort="rating")["items"]] == ["B", "A", "C"]
    assert [c["title"] for c in db.page_citations(conn, statuses=["none"])["items"]] == ["C"]


def test_the_tmdb_key_is_kept_out_of_the_database(conn):
    db.set_tmdb_key(conn, "abc123")
    assert db.tmdb_key(conn) == "abc123"
    assert db.get_app_meta(conn, db.media.TMDB_KEY) is None
    db.set_tmdb_key(conn, "")
    assert db.tmdb_key(conn) == ""


def test_the_sources_table_lists_each_service_with_its_state(conn):
    rows = {r["name"]: r for r in media_router._sources(conn)}
    assert rows["AniList"]["status"] == "On" and rows["TMDB"]["status"] == "Needs a key"
    db.set_tmdb_key(conn, "k")
    db.set_source_off(conn, "tvmaze", True)
    rows = {r["name"]: r for r in media_router._sources(conn)}
    assert rows["TMDB"]["status"] == "On" and rows["TVmaze"]["status"] == "Off"


def test_a_switched_off_source_answers_nothing_and_films_fall_back(conn):
    from src import media_metadata

    assert media_metadata.provider_for("tv", "", frozenset({"tvmaze"})) == "tvmaze"
    assert media_metadata.search("tv", "x", "", frozenset({"tvmaze"})) == []
    assert media_metadata.provider_for("film", "k", frozenset({"tmdb"})) == "itunes"
    assert media_metadata.provider_for("film", "", frozenset({"itunes"})) == ""


def test_games_are_a_built_in_kind_with_no_source_and_the_old_kind_pages_are_gone(conn):
    from src import media_metadata

    kind = media.kind_for("game")
    assert (kind.name, kind.verb, kind.custom) == ("Game", "play", False)
    assert "game" in dict(db.CITATION_TYPES) and media_metadata.search("game", "zelda") == []
    assert not any("/kinds" in getattr(r, "path", "") for r in media_router.settings_router.routes)


@pytest.mark.parametrize("type_key,row,text", [
    ("book", {"progress": 120, "progress_total": 387}, "31%"),
    ("tv", {"progress": 10, "progress_total": 28, "season": 1}, "36%"),
    ("manga", {"progress": 45, "progress_total": 100}, "45%"),
    ("film", {"status": "finished", "finished_on": "2026-03-01"}, "Watched 2026-03-01"),
    ("film", {"status": "planned"}, ""),
])
def test_progress_is_worded_for_each_kind(type_key, row, text):
    assert media.progress_text(row, media.kind_for(type_key)) == text





def test_the_window_saves_a_dropped_file_without_an_edition_choice(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from src import main

    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    with TestClient(main.create_app(), base_url="http://127.0.0.1") as c:
        c.post("/settings/modules/library", data={"enabled": "1"}, headers={"Origin": "http://127.0.0.1"})
        c.post("/library", data={"title": "Scan", "type": "report", "edition_uid": ""}, files={"file": ("scan.png", b"\x89PNG\r\n")},
               headers={"Origin": "http://127.0.0.1", "X-Requested-With": "fetch"})
        with db.connect(tmp_path / "c.sqlite") as conn:
            (scan,) = db.page_citations(conn)["items"]
            (edition,) = db.list_editions(conn, scan["uid"])
        served = c.get(f"/library/editions/{edition['uid']}/file")
    assert served.headers["content-type"] == "image/png" and served.content == b"\x89PNG\r\n"
