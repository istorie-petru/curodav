"""The explorer's book table, bulk changes with undo, details found online, the Pictures folder and the Read button
(features/library-metadata.md)."""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from src import art, book_details, book_find, db, library_edit, media_metadata, modules


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    monkeypatch.setattr(art, "folder", lambda: tmp_path / "Art")  # never the user's own collection
    (tmp_path / "Art").mkdir()
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path)


def _book(conn, title, author="", year="", publisher=""):
    uid = db.upsert_citation(conn, {"type": "book", "title": title, "year": year, "authors": library_edit.parse_authors(author)})
    if publisher:
        db.save_edition(conn, uid, {"publisher": publisher})
    return uid


@pytest.mark.parametrize("title, expected", [
    ("genette 1992 the architext", {"title": "The architext", "author": "Genette", "year": "1992"}),
    ("mackay-(ed.)-2009---the-cambridge-companion-to-war", {"title": "The cambridge companion to war", "author": "Mackay", "year": "2009"}),
    ("Martin West - Theogony.pdf", {"title": "Theogony", "author": "Martin West"}),
    ("the_golden_bough (1922)", {"title": "The golden bough", "year": "1922"}),
    ("9780198752752.pdf", {}),
])
def test_tidy_reads_a_file_name(title, expected):
    assert library_edit.looks_like_filename(title) or " - " in title
    assert library_edit.tidy(title) == expected


def test_ordinary_titles_are_not_file_names():
    for title in ("The Cheese and the Worms", "Scurta istorie a umbrei", "1984", "Time and Narrative, Volume 1"):
        assert not library_edit.looks_like_filename(title)


def test_a_change_returns_what_undoes_it(client):
    with _conn(client) as conn:
        uid = _book(conn, "Old", "Le Guin, Ursula K.", "1969", "Ace")
        before = library_edit.row_of(conn, uid)
        undo = library_edit.apply(conn, {uid: {"title": "New", "author": "A. One & Two, B.", "year": "1970", "publisher": "Gollancz", "keywords": {"add": ["sf"]},
                                               "series": "Hainish", "status": "planned"}, "gone": {"title": "x"}})
        row = library_edit.row_of(conn, uid)
        assert row["title"] == "New" and row["author"] == "A. One & B. Two" and row["year"] == "1970" and row["publisher"] == "Gollancz" and row["keywords"] == "sf"
        assert list(undo) == [uid]
        library_edit.apply(conn, undo)
        assert library_edit.row_of(conn, uid) == before
        assert db.get_citation_raw(conn, uid)["authors"] == [{"family": "Le Guin", "given": "Ursula K."}]
        assert library_edit.apply(conn, {uid: {"title": "Old"}}) == {}
        with pytest.raises(ValueError):
            library_edit.apply(conn, {uid: {"title": " "}})


def test_the_book_folder_is_a_table_with_missing_filters(client):
    with _conn(client) as conn:
        _book(conn, "Complete Book", "Ann Author", "2001", "Press")
        _book(conn, "orphaned_scan_file")
    page = client.get("/explorer", params={"folder": "library:type:book"}).text
    assert "explorer-books" in page and 'data-cell="publisher"' in page and 'data-explorer-cmd="book-find"' in page and 'data-cell="isbn"' not in page
    assert "Complete Book" in page and "orphaned_scan_file" in page
    narrowed = client.get("/explorer", params={"folder": "library:type:book", "missing": ["author", "filename"]}).text
    assert "orphaned_scan_file" in narrowed and 'data-title="Complete Book"' not in narrowed


def test_tidy_swap_apply_and_the_pane_edit(client):
    with _conn(client) as conn:
        messy = _book(conn, "genette 1992 the architext")
        swapped = _book(conn, "David Hill", "Myself How I Met")
    done = client.post("/explorer/books/tidy", json={"uids": [messy, swapped]}).json()
    assert done["rows"][messy]["title"] == "The architext" and done["rows"][messy]["author"] == "Genette" and swapped not in done["rows"]
    assert client.post("/explorer/books/apply", json={"changes": done["undo"]}).json()["rows"][messy]["author"] == ""
    assert client.post("/explorer/books/swap", json={"uids": [swapped]}).json()["rows"][swapped]["title"] == "Myself How I Met"
    saved = client.post(f"/explorer/entry/{messy}/update-field", json={"field": "publisher", "value": "Seuil"}).json()
    assert saved["before"] == {messy: {"publisher": ""}}
    assert client.post("/explorer/books/apply", json={"changes": {messy: {"nope": "1"}}}).status_code == 400
    assert client.get(f"/explorer/books/set?uids={messy},{swapped}").status_code == 200
    assert client.get(f"/explorer/books/find?uids={messy}").status_code == 200


def test_an_entry_with_a_file_offers_read_on_its_row_and_menu(client):
    with _conn(client) as conn:
        with_file, without = _book(conn, "With file"), _book(conn, "Without")
        euid = db.save_edition(conn, with_file, {})
        assert db.set_edition_file(conn, euid, b"%PDF-1.4 x", "a.pdf") is None
    page = client.get("/explorer", params={"folder": "library:type:book"}).text
    assert f'data-read="/library/{with_file}/read?edition={euid}"' in page and 'data-explorer-cmd="read"' in page
    assert page.count('data-read="') == 1  # the one without a file offers none


def test_isbns_are_checked_and_read_from_text():
    assert book_find.valid_isbn("978-0-8018-4387-7") == "9780801843877"
    assert book_find.valid_isbn("9780801843878") == "" and book_find.valid_isbn("0306406152") == "0306406152"
    assert book_find.isbn_in("Printed 1992. ISBN-13: 978-0-8018-4387-7 (pbk) 10 9 8") == "9780801843877"
    assert book_find.isbn_in("call 0123456780") == ""


def test_found_details_are_reviewed_then_applied(client, monkeypatch):
    found = media_metadata._candidate(provider="openlibrary", title="The Architext", subtitle="An Introduction", authors=[{"family": "Genette", "given": "Gérard"}],
                                      year="1992", publisher="California", cover_url="https://covers.openlibrary.org/b/id/1-L.jpg")
    other = media_metadata._candidate(provider="openlibrary", title="Something else entirely")
    monkeypatch.setattr(media_metadata, "search", lambda *a, **k: [other, found])
    picture = io.BytesIO()
    Image.new("RGB", (20, 30), "red").save(picture, "WEBP")
    monkeypatch.setattr(media_metadata, "download_cover", lambda url: picture.getvalue())
    with _conn(client) as conn:
        uid = _book(conn, "genette 1992 the architext")
        answer = book_find.proposals(book_find.find(conn, uid))
    best = answer[0]
    assert best["sure"] and best["fields"]["title"] == "The Architext"
    assert {r["field"] for r in best["rows"] if r["ticked"]} == {"title", "subtitle", "author", "year", "publisher", "cover"}
    assert not answer[1]["sure"] and not any(r["ticked"] for r in answer[1]["rows"])
    review = client.get("/explorer/books/find/one", params={"uid": uid}).text
    assert "The Architext" in review and "data-book-field" in review
    picks = {r["field"]: r["new"] for r in best["rows"] if r["ticked"]}
    done = client.post("/explorer/books/find/apply", json={"picks": {uid: picks}}).json()
    assert done["rows"][uid]["author"] == "Gérard Genette" and done["rows"][uid]["cover"]
    undone = client.post("/explorer/books/apply", json={"changes": done["undo"]}).json()
    assert undone["rows"][uid]["title"] == "genette 1992 the architext" and undone["rows"][uid]["cover"] == ""


def test_the_pictures_folder_shows_edits_and_bins_pictures(client):
    def png(colour):
        out = io.BytesIO()
        Image.new("RGB", (40, 60), colour).save(out, "PNG")
        return out.getvalue()

    added = client.post("/explorer/pictures/upload", files=[("files", ("calm_sea.png", png("blue"), "image/png"))], headers={"X-Requested-With": "fetch"})
    assert added.json()["added"] == 1
    with _conn(client) as conn:
        hidden, _ = art.add(conn, png("red"), title="Secret", tags=["private"])
        conn.execute("UPDATE art_tags SET sensitive = 1 WHERE name = 'private'")
        conn.commit()
        uid = conn.execute("SELECT uid FROM art_items WHERE title = 'calm sea'").fetchone()[0]
    page = client.get("/explorer", params={"folder": "pictures", "view": "grid"}).text  # opened plainly, Pictures opens Pineart
    assert "calm sea" in page and "Secret" not in page
    assert "Secret" in client.get("/explorer", params={"folder": "pictures", "sensitive": "1"}).text
    assert client.post(f"/explorer/picture/{uid}/update-field", json={"field": "keywords", "value": "sea, blue"}).status_code == 200
    assert "calm sea" in client.get("/explorer", params={"folder": "pictures", "q": "blue"}).text
    assert client.post(f"/explorer/picture/{uid}/update-field", json={"field": "source", "value": "javascript:alert(1)"}).status_code == 400
    assert "sea" in client.get("/explorer/info", params={"type": "picture", "uid": uid}).text
    assert client.get(f"/explorer/pictures/{uid}/image", params={"size": 480}).status_code == 200
    assert client.get(f"/explorer/pictures/{uid}/view").status_code == 200
    assert client.post("/explorer/delete", json={"items": [{"type": "picture", "uid": uid}]}).json()["deleted"] == 1
    assert "calm sea" not in client.get("/explorer", params={"folder": "pictures"}).text


def test_a_title_page_names_the_book_when_there_is_no_isbn(client, monkeypatch):
    pages = ["Istoria unei umbre\n\nVictor Ieronim Stoichiță\n\nEditura Humanitas", "Copyright 2000"]
    assert book_find.title_lines(pages) == ["Istoria unei umbre", "Victor Ieronim Stoichiță", "Editura Humanitas"]
    right = media_metadata._candidate(title="Istoria unei umbre", authors=[{"family": "Stoichita", "given": "Victor Ieronim"}], publisher="Humanitas", year="2000")
    listed = media_metadata._candidate(title="Instaurarea tabloului", authors=[{"family": "Stoichita", "given": "Victor Ieronim"}])
    asked = []

    def search(kind, q, *a, **k):
        asked.append(q)
        return [listed, right] if "Istoria" in q else []

    monkeypatch.setattr(media_metadata, "search", search)
    monkeypatch.setattr(book_find, "_book_file", lambda conn, editions: "scan_0042.pdf")
    monkeypatch.setattr(book_find, "_file_pages", lambda path, n: pages[:n])
    with _conn(client) as conn:
        uid = _book(conn, "scan_0042")
        found = book_find.find(conn, uid)
    best = found["results"][0]
    assert best["fields"]["title"] == "Istoria unei umbre" and best["sure"] and best["why"] == "Title and author are on its first pages"
    assert not found["results"][1]["sure"] and any("Istoria unei umbre Victor" in q for q in asked)


def test_the_settings_job_fills_sure_matches_and_keeps_the_rest_for_review(client, monkeypatch):
    monkeypatch.setattr(book_details, "PAUSE", 0)
    monkeypatch.setattr(media_metadata, "search", lambda *a, **k: [media_metadata._candidate(title="Dune", authors=[{"family": "Herbert", "given": "Frank"}], year="1965",
                                                                                              publisher="Chilton")])
    with _conn(client) as conn:
        uid = _book(conn, "Dune", year="1965")
        assert "1 authors added, 1 books waiting" in book_details.find_missing(conn)
        assert library_edit.row_of(conn, uid)["author"] == "Frank Herbert" and library_edit.row_of(conn, uid)["publisher"] == ""
        assert book_details.find_missing(conn) == "Nothing is missing" and book_find.waiting_count(conn) == 1
    settings = client.get("/settings/library?view=find").text
    assert "1 waiting for review" in settings and 'id="find-pages-form"' in settings
    review = client.get("/explorer/books/found").text
    assert "Chilton" in review and "data-book-dismiss" in review
    client.post("/explorer/books/find/apply", json={"picks": {uid: {"publisher": "Chilton"}}})
    with _conn(client) as conn:
        assert book_find.waiting_count(conn) == 0 and library_edit.row_of(conn, uid)["publisher"] == "Chilton"
    client.post("/settings/library/find-pages", data={"pages": "2"})
    client.post("/settings/library/find-fill", data={})
    with _conn(client) as conn:
        assert book_find.pages_to_read(conn) == 2 and not book_details.fill_sure(conn)
    client.post("/settings/library/find-again")
    with _conn(client) as conn:
        assert [c["uid"] for c in book_details.missing(conn)] == [uid]  # looked at again: it still has no cover


def test_plack_settings_list_the_books_that_need_a_look(client):
    """Settings > Web apps > Plack, "Needs a look": each gap some book has, its books in a window, and a lookup for them."""
    with _conn(client) as conn:
        clean = _book(conn, "Dune", author="Frank Herbert", year="1965", publisher="Chilton")
        scan = _book(conn, "scan_0042.pdf")
    page = client.get("/settings/web-apps/plack").text
    assert "Needs a look" in page and "Title is a file name" in page and "No author" in page
    assert f"/explorer/books/find?uids={scan}" in page.replace("%2C", ",")
    window = client.get("/settings/web-apps/plack/needs/filename").text
    assert "scan_0042.pdf" in window and f'href="/library/{scan}"' in window and "Dune" not in window
    assert client.get("/settings/web-apps/plack/needs/nonsense").status_code == 404
    assert clean not in client.get("/settings/web-apps/plack/needs/author").text
