"""Curodav Plack in the browser: the page, its library with what the server knows, status and rating only, adding a found
work, the films and episodes, the plack.<domain> root and its links in the sidebar."""

from __future__ import annotations


import pytest
from fastapi.testclient import TestClient

from src import api_contract, api_discover, book_reader, db, main, sidebar_apps, web_apps
from src.routers import api_plack
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "library")
    monkeypatch.setattr(api_plack, "_warm_starter", lambda db_path: None)  # the starter shelves ask the sources
    folder = tmp_path / "files" / "Collections" / "Videos"
    (folder / "Northern Line" / "Season 1").mkdir(parents=True)
    for n in (1, 2):
        (folder / "Northern Line" / "Season 1" / f"S01E0{n}.mp4").write_bytes(b"x" * 10)
    with TestClient(main.create_app()) as c:
        yield as_web_app(c, "plack")


def _add(client, **fields):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        return db.upsert_citation(conn, fields)


def _entry(client, uid):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        return db.get_citation_raw(conn, uid)


def _item(client, uid):
    return next(i for i in client.get("/api/v1/media/library").json()["items"] if i["uid"] == uid)


def test_the_page_loads_with_its_own_look(client):
    page = client.get("/plack").text
    assert "plack/plack.js" in page and "plack/favicon-books.svg" in page and "data-plk-filters" in page
    assert 'data-palette="fidelity"' in page and "ui/theme.js" in page


def test_the_library_shows_only_what_the_server_holds(client):
    """Typed or looked-up counts never show: a series shows the episodes on the server, a film without files its status only."""
    show = _add(client, type="tv", title="Northern Line", status="current", progress=7, progress_total=40)
    film = _add(client, type="film", title="A Quiet Orchard", status="planned", progress=1, progress_total=1)
    found = client.get("/api/v1/media/library").json()
    assert found["words"]["watch"]["current"] == "Watching" and found["scale"]["top"] == 5
    series = _item(client, show)
    assert "progress" not in series and "progress_total" not in series
    assert series["screen"]["count"] == 2 and series["screen"]["watched"] == 0 and series["screen"]["next"]["episode"] == 1
    assert _item(client, film)["screen"] is None and _item(client, film)["readable"] is False


def test_an_unchanged_library_answers_304_to_its_etag(client):
    first = client.get("/api/v1/media/library")
    again = client.get("/api/v1/media/library", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_status_and_rating_change_but_counts_are_refused(client):
    uid = _add(client, type="book", title="SPQR")
    assert client.put(f"/api/v1/media/items/{uid}/mark", json={"status": "current"}, headers=ORIGIN).status_code == 200
    rated = client.put(f"/api/v1/media/items/{uid}/mark", json={"rating": 4}, headers=ORIGIN).json()
    assert rated["rating"]["rating"] == 4
    entry = _entry(client, uid)
    assert entry["status"] == "current" and entry["started_on"]
    assert client.put(f"/api/v1/media/items/{uid}/mark", json={"progress": 30}, headers=ORIGIN).status_code == 422
    assert client.put("/api/v1/media/items/nope/mark", json={"status": "current"}, headers=ORIGIN).status_code == 404


def test_an_entry_for_the_panel_has_its_summary_videos_and_reference(client):
    uid = _add(client, type="tv", title="Northern Line", summary="Trains at night.")
    found = client.get(f"/api/v1/media/items/{uid}").json()
    assert found["summary"] == "Trains at night." and [v["episode"] for v in found["videos"]] == [1, 2]
    assert "Northern Line" in found["reference"] and found["rating"]["overall"] is None
    assert client.get("/api/v1/media/items/nope").status_code == 404


def test_playing_an_episode_to_its_end_moves_the_series_on(client):
    uid = _add(client, type="tv", title="Northern Line", status="planned")
    first = client.get(f"/api/v1/media/items/{uid}").json()["videos"][0]
    assert client.get(f"/api/v1/media/videos/{first['id']}").json()["state"] == "ready"
    assert client.get(f"/api/v1/media/videos/{first['id']}/file", headers={"Range": "bytes=0-1"}).status_code == 206
    done = client.put(f"/api/v1/media/videos/{first['id']}/place", json={"position": 99, "duration": 100}, headers=ORIGIN).json()
    assert done["watched"] and _entry(client, uid)["status"] == "current"
    assert _item(client, uid)["screen"]["watched"] == 1 and _item(client, uid)["screen"]["next"]["episode"] == 2


def test_a_found_work_is_added_without_counts(client, monkeypatch):
    monkeypatch.delenv(api_contract.STRICT, raising=False)  # sends a field the server passes over
    monkeypatch.setattr(api_discover, "_check", lambda kind: None)
    made = client.post("/api/v1/media/items", json={"type": "anime", "title": "Orb", "year": "2024", "total": 25, "progress": 3, "status": "planned"},
                       headers=ORIGIN).json()
    entry = _entry(client, made["uid"])
    assert entry["title"] == "Orb" and entry["status"] == "planned" and not entry.get("progress")


def test_a_plack_host_opens_plack_at_its_root(client):
    got = client.get("/", headers={"Host": "plack.example.test"}, follow_redirects=False)
    assert got.status_code == 303 and got.headers["location"] == "/plack"


def test_plack_is_a_web_app_and_an_app_in_the_sidebar(client, monkeypatch):
    assert "plack" in {key for key, *_ in web_apps.APPS}
    assert sidebar_apps.BY_KEY["plack"].href == "/plack/books"
    assert "plack" in sidebar_apps.WEB_APPS  # opened from the profile menu, not the sidebar (István 2026-12-24)
    monkeypatch.setenv("CC_MODULES", "notebook")
    assert client.get("/plack").status_code == 404


def test_a_book_reads_full_screen_inside_plack(client):
    uid = _add(client, type="book", title="Silent Library")
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        edition = db.save_edition(conn, uid, {})
        db.set_edition_file(conn, edition, b"%PDF-1.4\n%%EOF\n", "book.pdf")
        conn.commit()
    page = client.get(f"/plack/read/{uid}")
    assert page.status_code == 200
    assert "plk-reader-bar" in page.text and "plack-reader-main" in page.text and 'id="mobile-nav-drawer"' not in page.text
    assert "frame-src 'self' blob:" in page.headers["content-security-policy"]  # the reader's own policy, as on /library/<uid>/read
    plain = client.get(f"/library/{uid}/read").text
    assert "plk-reader-bar" not in plain


def test_read_shows_only_for_files_the_reader_opens(client, monkeypatch):
    from src import book_convert
    uid = _add(client, type="book", title="Plain Text Book")
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_edition_file(conn, db.save_edition(conn, uid, {}), b"Once upon a time.", "book.txt")
        conn.commit()
    monkeypatch.setattr(book_convert, "tools_available", lambda: False)
    assert _item(client, uid)["readable"] is False  # a text file opens only once Calibre converts it
    monkeypatch.setattr(book_convert, "tools_available", lambda: True)
    assert _item(client, uid)["readable"] is True


def test_search_over_every_kind_and_the_starter_shelves(client, monkeypatch, tmp_path):
    monkeypatch.setattr(api_discover, "search_many", lambda conn, kinds, q: {"sections": [{"key": k, "title": k, "items": []} for k in kinds], "failed": []})
    got = client.get("/api/v1/media/search/kinds", params={"kinds": "book,anime", "q": "Dune"}).json()
    assert [s["key"] for s in got["sections"]] == ["book", "anime"]
    monkeypatch.setattr(api_discover, "starter", lambda conn, path: {"sections": [{"key": "book", "title": "Books", "list": "popular", "items": []}], "stale": False, "note": ""})
    assert client.get("/api/v1/media/starter").json() == {"sections": [{"key": "book", "title": "Books", "list": "popular", "items": []}], "note": ""}


def test_details_dates_and_the_description_edit_in_place(client):
    uid = _add(client, type="book", title="Orb", status="current")
    got = client.patch(f"/api/v1/media/items/{uid}", json={"title": "Orb: On the Movements", "authors": ["Uoto"], "year": "2020",
                     "series": "Orb", "volume": "1", "publisher": "Shogakukan", "summary": "Heliocentrism, forbidden.", "keywords": ["History", "History", " Science "],
                     "started_on": "2026-12-01", "finished_on": ""}, headers=ORIGIN).json()
    assert got["title"] == "Orb: On the Movements" and got["authors"] == ["Uoto"] and got["series"] == "Orb" and got["publisher"] == "Shogakukan"
    assert got["keywords"] == ["History", "Science"] and got["summary"] == "Heliocentrism, forbidden." and got["started_on"] == "2026-12-01"
    for refused in ({"progress": 3}, {"started_on": "yesterday"}, {"title": " "}):
        assert client.patch(f"/api/v1/media/items/{uid}", json=refused, headers=ORIGIN).status_code == 422


def test_removing_reading_progress_and_deleting(client):
    uid = _add(client, type="book", title="Orb", status="current")
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        book_reader.save_position(conn, uid, "epubcfi(/6/4)", 0.4)
    assert _item(client, uid)["read_fraction"] == 0.4
    assert client.delete(f"/api/v1/media/items/{uid}/position", headers=ORIGIN).status_code == 200
    assert _item(client, uid)["read_fraction"] is None and _entry(client, uid)["status"] == "current"
    assert client.delete(f"/api/v1/media/items/{uid}", headers=ORIGIN).json()["binned"] == 0
    assert _entry(client, uid) is None
    assert client.delete(f"/api/v1/media/items/{uid}", headers=ORIGIN).status_code == 404


def test_genres_come_from_one_list_at_most_three(client):
    uid = _add(client, type="book", title="Orb")
    assert client.patch(f"/api/v1/media/items/{uid}", json={"genres": ["history", "Science"]}, headers=ORIGIN).json()["genres"] == ["History", "Science"]
    assert _item(client, uid)["genres"] == ["History", "Science"] and "Romance" in client.get("/api/v1/media/library").json()["genres"]
    for refused in (["Romcom"], ["History", "Science", "War", "Drama"]):
        assert client.patch(f"/api/v1/media/items/{uid}", json={"genres": refused}, headers=ORIGIN).status_code == 422
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_app_meta(conn, "plack_genres", '["History", "War"]')  # Science taken off the list later
    assert client.patch(f"/api/v1/media/items/{uid}", json={"genres": ["Science"]}, headers=ORIGIN).json()["genres"] == ["Science"]
    assert client.patch(f"/api/v1/media/items/{uid}", json={"genres": []}, headers=ORIGIN).json()["genres"] == []


def test_typed_author_names_keep_their_particles(client):
    uid = _add(client, type="book", title="The Dispossessed")
    client.patch(f"/api/v1/media/items/{uid}", json={"authors": ["Ursula K. Le Guin"]}, headers=ORIGIN)
    assert _entry(client, uid)["authors"] == [{"family": "Le Guin", "given": "Ursula K."}]


def test_an_author_page_asks_open_library_for_more(client, monkeypatch):
    from src import media_metadata

    asked = []
    monkeypatch.setattr(media_metadata, "_json", lambda url, *a, **k: asked.append(url) or {"docs": [{"key": "/works/1", "title": "Baudolino", "author_name": ["Umberto Eco"], "subject": ["Historical fiction"]}]})
    got = client.get("/api/v1/media/author", params={"name": "Umberto Eco"}).json()
    assert got["items"][0]["title"] == "Baudolino" and "author=Umberto+Eco" in asked[0]


def test_library_care_lists_what_is_missing_and_merges_authors_with_one_undo(client):
    eco = _add(client, type="book", title="Baudolino", authors=[{"given": "Umberto.", "family": "Eco"}], year="2000")
    rose = _add(client, type="book", title="The Name of the Rose", authors=[{"given": "Umberto", "family": "Eco"}], year="1980")
    bare = _add(client, type="book", title="Ion")
    missing = {m["uid"]: m["lacks"] for m in client.get("/api/v1/media/care/missing").json()["items"]}
    assert "Author" in missing[bare] and "Year" in missing[bare] and "Author" not in missing.get(eco, [])
    groups = client.get("/api/v1/media/care/authors").json()["items"]
    assert len(groups) == 1 and {n["name"] for n in groups[0]["names"]} == {"Umberto. Eco", "Umberto Eco"}
    got = client.post("/api/v1/media/care/merge-authors", json={"names": [n["name"] for n in groups[0]["names"]], "into": "Umberto Eco"}, headers=ORIGIN).json()
    assert _item(client, eco)["authors"] == _item(client, rose)["authors"] == ["Umberto Eco"]
    assert client.get("/api/v1/media/care/authors").json()["items"] == []
    assert client.post(f"/api/v1/media/care/undo/{got['change']}", headers=ORIGIN).status_code == 200
    assert _item(client, eco)["authors"] == ["Umberto. Eco"]


def test_library_care_shows_duplicates_of_one_kind(client):
    one = _add(client, type="book", title="Wolf Hall")
    two = _add(client, type="book", title="Wolf hall")
    _add(client, type="film", title="Wolf Hall")
    groups = client.get("/api/v1/media/care/duplicates").json()["items"]
    assert len(groups) == 1 and {e["uid"] for e in groups[0]["entries"]} == {one, two}


def test_details_found_online_wait_for_review_and_fill_only_empty_fields(client, monkeypatch):
    from src import media_metadata

    uid = _add(client, type="book", title="Ion", year="1920")
    other = _add(client, type="book", title="Night")
    found = [{"title": "Ion", "authors": ["Liviu Rebreanu"], "year": "1921", "publisher": "Minerva", "genres": ["Historical fiction"], "provider": "openlibrary"}]
    monkeypatch.setattr(media_metadata, "search", lambda kind, q, *a, **k: found if q.startswith("Ion") else [{"title": "Nightfall"}])
    got = client.post("/api/v1/media/care/find", json={"uids": [uid, other]}, headers=ORIGIN).json()
    assert got == {"found": 1, "looked": 2, "failed": 0}
    assert _entry(client, uid)["publisher"] in ("", None)  # nothing written before Review
    proposal = client.get("/api/v1/media/care/review").json()["items"][0]
    assert "year" not in proposal["fields"] and proposal["fields"]["publisher"] == "Minerva" and proposal["fields"]["genres"] == ["History"]
    client.patch(f"/api/v1/media/items/{other}", json={"publisher": "Polirom"}, headers=ORIGIN)
    done = client.post("/api/v1/media/care/apply", json={"picks": [{"uid": uid, "fields": ["authors", "publisher"]}]}, headers=ORIGIN).json()
    item = _item(client, uid)
    assert done["applied"] == 1 and item["authors"] == ["Liviu Rebreanu"] and item["genres"] == [] and item["year"] == "1920"
    assert _entry(client, uid)["authors"] == [{"family": "Rebreanu", "given": "Liviu"}]
    assert client.get("/api/v1/media/care/review").json()["items"] == []
    client.post(f"/api/v1/media/care/undo/{done['change']}", headers=ORIGIN)
    assert _item(client, uid)["authors"] == []


def test_suggested_genres_can_be_dismissed(client):
    uid = _add(client, type="book", title="Orb", keywords=["romance novels"])
    assert client.post("/api/v1/media/care/suggest-genres", json={"uids": [uid]}, headers=ORIGIN).json()["found"] == 1
    assert client.get("/api/v1/media/care/review").json()["items"][0]["fields"]["genres"] == ["Romance"]
    client.post("/api/v1/media/care/dismiss", json={"uids": [uid]}, headers=ORIGIN)
    assert client.get("/api/v1/media/care/review").json()["items"] == [] and _item(client, uid)["genres"] == []


def _send(client, name, data):
    return client.post("/api/v1/media/incoming", files={"file": (name, data, "application/octet-stream")}, headers=ORIGIN).json()


def _new(client, chosen, kind, **more):
    return client.post("/api/v1/media/add", json={"chosen": chosen, "kind": kind, **more}, headers=ORIGIN)


def test_the_add_window_adds_every_kind_and_a_book_with_its_one_file(client):
    found = {"title": "Mushishi", "type": "anime", "provider": "anilist", "id": "457", "year": "2005", "genres": ["Slice of Life"]}
    item = _item(client, _new(client, found, "anime", status="planned").json()["uid"])
    assert item["type"] == "anime" and item["status"] == "planned" and item["genres"] == ["Slice of Life"]
    typed = _new(client, {"title": "Stalker", "authors": ["Arkady Strugatsky"]}, "film").json()
    assert _entry(client, typed["uid"])["type"] == "film" and _item(client, typed["uid"])["authors"] == ["Arkady Strugatsky"]
    sent = _send(client, "notes.txt", b"Chapter one.")
    book = _new(client, {"title": "My notes"}, "book", status="current", token=sent["token"]).json()
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        assert len(db.list_editions(conn, book["uid"])) == 1
    assert _entry(client, book["uid"])["status"] == "current"
    assert _new(client, {"title": "Again"}, "book", token=sent["token"]).status_code == 404  # used up
    for refused in ({"kind": "game"}, {"kind": "book", "chosen": {}}, {"kind": "book", "status": "soon"}, {"kind": "book", "token": "../x"}):
        assert client.post("/api/v1/media/add", json={"chosen": {"title": "X"}, **refused}, headers=ORIGIN).status_code in (404, 422)
    epub = _send(client, "s.epub", b"x")
    assert _new(client, {"title": "Stalker"}, "film", token=epub["token"]).status_code == 422


def test_films_and_episodes_go_into_videos_and_one_show_shares_its_entry(client):
    show = {"title": "Northern Line"}
    first = _new(client, show, "tv", token=_send(client, "Northern Line S02E01.mkv", b"v")["token"]).json()
    second = _new(client, show, "tv", token=_send(client, "Northern Line S02E02.mkv", b"v")["token"]).json()
    assert first["uid"] == second["uid"] and first["file"] == "Northern Line/Season 2/Northern Line S02E01.mkv"
    film = _new(client, {"title": "Stalker", "year": "1979"}, "film", token=_send(client, "stalker.mp4", b"v")["token"]).json()
    assert film["file"] == "Stalker (1979)/Stalker (1979).mp4" and _entry(client, film["uid"])["type"] == "film"
    assert _new(client, {"title": "Stalker", "year": "1979"}, "film", token=_send(client, "stalker.mp4", b"v")["token"]).status_code == 422
    read = _send(client, "Severance.S01E03.1080p.WEB.mkv", b"v")
    assert read["kind"] == "tv" and read["title"] == "Severance" and read["episode"] == 3


def test_a_dropped_file_is_read_and_kept_aside_until_add(client):
    got = _send(client, "Liviu Rebreanu - Ion.txt", b"Text.")
    assert got["title"] == "Ion" and got["authors"] == ["Liviu Rebreanu"] and got["kind"] == "book" and len(got["token"]) == 32
    assert _send(client, "Berserk v02.cbz", b"PK")["kind"] == "manga"
    assert client.get("/api/v1/media/library").json()["items"] == []
    client.delete(f"/api/v1/media/incoming/{got['token']}", headers=ORIGIN)
    assert _new(client, {"title": "Ion"}, "book", token=got["token"]).status_code == 404


def test_delete_puts_the_book_in_the_bin(client, tmp_path):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_app_meta(conn, "books_store", "own")  # Collections/Books, as on a server since the books left Calibre
    book = _new(client, {"title": "Some Book", "authors": ["Ann Bee"]}, "book", token=_send(client, "x.pdf", b"%PDF-1.4\n%%EOF\n")["token"]).json()
    assert (tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Some Book" / "Some Book.pdf").is_file()
    assert client.delete(f"/api/v1/media/items/{book['uid']}", headers=ORIGIN).json()["binned"] == 1
    assert not (tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Some Book").exists()
    assert list((tmp_path / "files" / "System" / "Bin").glob("*/Some Book/Some Book.pdf"))


def test_delete_bins_a_file_kept_in_curodavs_own_store(client, tmp_path):
    book = _new(client, {"title": "My notes"}, "book", token=_send(client, "notes.txt", b"Chapter one.")["token"]).json()
    assert client.delete(f"/api/v1/media/items/{book['uid']}", headers=ORIGIN).json()["binned"] == 1
    binned = list((tmp_path / "files" / "System" / "Bin").glob("*/*.txt"))
    assert len(binned) == 1 and binned[0].read_bytes() == b"Chapter one."


def test_episodes_join_the_show_whatever_its_kind_and_take_its_name(client):
    anime = _new(client, {"title": "Mushishi"}, "anime").json()["uid"]
    one = _new(client, {"title": "Mushishi"}, "tv", token=_send(client, "Mushi-shi S01E01.mp4", b"v")["token"]).json()
    two = _new(client, {"title": "Mushishi"}, "tv", token=_send(client, "Mushi-shi S01E02 The Green Seat.mp4", b"v")["token"]).json()
    assert one["uid"] == two["uid"] == anime and one["file"] == "Mushishi/Season 1/Mushishi S01E01.mp4"
    assert two["file"] == "Mushishi/Season 1/Mushishi S01E02 - The Green Seat.mp4"
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        from src import video_library

        assert {v["entry"] for v in video_library.listing(conn) if v["show"] == "Mushishi"} == {anime}
        assert len([c for c in db.list_citations(conn) if c["title"] == "Mushishi"]) == 1
    long = _new(client, {"title": "A" * 200, "year": "2001"}, "film", token=_send(client, "long.mkv", b"v")["token"]).json()
    assert long["file"].endswith(".mkv")


def test_a_file_name_with_the_title_first_is_read_the_right_way_round(client, monkeypatch):
    import subprocess

    from src import book_convert

    # with Calibre installed, a PDF with no title inside is named after the temporary copy: that name is not the title
    monkeypatch.setattr(book_convert.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(book_convert.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "Title               : book\nAuthor(s)           : Unknown\n", ""))
    sent = _send(client, "The Little Prince - Antoine de Saint-Exupery.pdf", b"%PDF-1.4\n%%EOF\n")
    assert sent["title"] == "The Little Prince" and sent["authors"] == ["Antoine de Saint-Exupery"]
    assert _send(client, "Ursula K. Le Guin - The Dispossessed.epub", b"PK")["title"] == "The Dispossessed"
    for name, title in (("Orwell - Animal Farm.pdf", "Animal Farm"), ("Herbert - Dune Messiah.epub", "Dune Messiah"), ("Mircea Eliade - Maitreyi.epub", "Maitreyi")):
        assert _send(client, name, b"%PDF-1.4\n%%EOF\n")["title"] == title, name


def test_delete_puts_everything_back_when_the_bin_refuses(client, tmp_path, monkeypatch):
    from src import explorer_files

    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_app_meta(conn, "books_store", "own")
    book = _new(client, {"title": "Kept Book", "authors": ["Ann Bee"]}, "book", token=_send(client, "x.pdf", b"%PDF-1.4\n%%EOF\n")["token"]).json()
    monkeypatch.setattr(explorer_files, "move_to_bin", lambda conn, path, origin: None)
    assert client.delete(f"/api/v1/media/items/{book['uid']}", headers=ORIGIN).status_code == 422
    assert _entry(client, book["uid"]) is not None
    assert (tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Kept Book" / "Kept Book.pdf").is_file()


def test_collections_are_hand_picked_in_order_or_filled_by_rules(client):
    dune = _add(client, type="book", title="Dune", year="1965", status="finished", authors=[{"given": "Frank", "family": "Herbert"}])
    ion = _add(client, type="book", title="Ion", year="1920")
    film = _add(client, type="film", title="Stalker", year="1979")
    made = client.post("/api/v1/media/collections", json={"name": "  Desert  island ", "entries": [ion, dune]}, headers=ORIGIN).json()["uid"]
    assert client.post(f"/api/v1/media/collections/{made}/add", json={"entries": [film, ion]}, headers=ORIGIN).json()["added"] == 1
    got = {c["uid"]: c for c in client.get("/api/v1/media/library").json()["collections"]}
    assert got[made]["name"] == "Desert island" and got[made]["entries"] == [ion, dune, film] and got[made]["rules"] is None
    client.post(f"/api/v1/media/collections/{made}/remove", json={"entries": [dune]}, headers=ORIGIN)
    smart = client.post("/api/v1/media/collections", json={"name": "Old books", "rules": {"view": "books", "year_to": 1970, "order": "year"}}, headers=ORIGIN).json()["uid"]
    finished = client.post("/api/v1/media/collections", json={"name": "Herbert done", "rules": {"author": "herbert", "status": "finished"}}, headers=ORIGIN).json()["uid"]
    got = {c["uid"]: c for c in client.get("/api/v1/media/library").json()["collections"]}
    assert got[made]["entries"] == [ion, film] and got[smart]["entries"] == [ion, dune] and got[finished]["entries"] == [dune]
    assert client.post(f"/api/v1/media/collections/{smart}/add", json={"entries": [film]}, headers=ORIGIN).status_code == 422
    for refused in ({"name": ""}, {"name": "X", "rules": {"view": "games"}}, {"name": "X", "rules": {"colour": "red"}}, {"name": "X", "rules": {"year_to": "soon"}}):
        assert client.post("/api/v1/media/collections", json=refused, headers=ORIGIN).status_code == 422
    assert client.post("/api/v1/media/collections", json={"name": "Ghost", "entries": ["no-such-entry"]}, headers=ORIGIN).status_code == 404
    assert "Ghost" not in {c["name"] for c in client.get("/api/v1/media/library").json()["collections"]}  # nothing half made
    client.delete(f"/api/v1/media/items/{film}", headers=ORIGIN)  # a deleted entry leaves its collections
    client.patch(f"/api/v1/media/collections/{made}", json={"name": "Island", "icon": "palm-tree"}, headers=ORIGIN)
    got = {c["uid"]: c for c in client.get("/api/v1/media/library").json()["collections"]}
    assert got[made]["name"] == "Island" and got[made]["entries"] == [ion] and got[made]["icon"] == "palm-tree"
    assert client.patch(f"/api/v1/media/collections/{made}", json={"icon": "<svg>"}, headers=ORIGIN).status_code == 422
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    client.put(f"/api/v1/media/collections/{made}/picture", files={"file": ("p.png", png, "image/png")}, headers=ORIGIN)
    url = next(c for c in client.get("/api/v1/media/library").json()["collections"] if c["uid"] == made)["picture"]
    picture = client.get(url)
    assert picture.content == png and picture.headers["content-type"] == "image/png" and "nosniff" in picture.headers["x-content-type-options"]
    assert client.put(f"/api/v1/media/collections/{made}/picture", files={"file": ("p.png", b"<html>", "image/png")}, headers=ORIGIN).status_code == 422
    assert client.delete(f"/api/v1/media/collections/{made}", headers=ORIGIN).json() == {"uid": made}
    assert _entry(client, ion) is not None and made not in {c["uid"] for c in client.get("/api/v1/media/library").json()["collections"]}


def test_migrations_178_and_179_make_the_collection_tables_safely_twice(tmp_path):
    import sqlite3

    from src import migrations_library

    conn = sqlite3.connect(tmp_path / "m.sqlite")
    for _ in range(2):
        migrations_library.plack_collections(conn)
        migrations_library.plack_collection_icons(conn)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(plack_collections)")}
    assert {"uid", "name", "description", "rules_json", "picture", "icon"} <= columns
    assert {r[1] for r in conn.execute("PRAGMA table_info(plack_collection_entries)")} == {"collection_uid", "citation_uid", "position"}


# ---- plan step 8: Plack's own settings ----
def test_plack_settings_keep_the_genre_list_the_scale_and_the_sources(client):
    got = client.get("/api/v1/media/settings").json()
    assert got["genres"] == got["built_in"] and got["scale"] == "stars5" and {s["key"] for s in got["sources"]} >= {"openlibrary", "anilist", "tmdb"}
    got = client.put("/api/v1/media/settings", json={"genres": ["Romance", " Cozy ", "Romance"], "scale": "points10", "source": {"key": "anilist", "on": False}}, headers=ORIGIN).json()
    assert got["genres"] == ["Romance", "Cozy"] and got["scale"] == "points10"
    assert next(s for s in got["sources"] if s["key"] == "anilist")["on"] is False
    library = client.get("/api/v1/media/library").json()
    assert library["genres"] == ["Romance", "Cozy"] and library["scale"]["top"] == 10
    assert client.put("/api/v1/media/settings", json={"genres": None}, headers=ORIGIN).json()["genres"] == got["built_in"]
    for refused in ({"scale": "stars7"}, {"source": {"key": "acoustid", "on": False}}, {"theme": "dark"}):
        assert client.put("/api/v1/media/settings", json=refused, headers=ORIGIN).status_code == 422


# ---- plan step 7: the cover changes in the inspector ----
def test_an_entry_takes_its_own_cover_and_gives_it_back(client):
    import io

    from PIL import Image

    uid = _add(client, type="book", title="Orb")
    png = io.BytesIO()
    Image.new("RGB", (20, 30), "teal").save(png, "PNG")
    got = client.put(f"/api/v1/media/items/{uid}/cover", files={"file": ("c.png", png.getvalue(), "image/png")}, headers=ORIGIN)
    assert got.status_code == 200 and got.json()["own_cover"] is True and _item(client, uid)["cover"]
    assert client.put(f"/api/v1/media/items/{uid}/cover", files={"file": ("c.png", b"not a picture", "image/png")}, headers=ORIGIN).status_code == 422
    assert client.delete(f"/api/v1/media/items/{uid}/cover", headers=ORIGIN).json()["own_cover"] is False
    assert not _item(client, uid)["cover"]


# ---- plan step 9: Library care, Files ----
def _own_books(client):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_app_meta(conn, "books_store", "own")


def test_care_files_lists_books_without_an_entry_and_entries_whose_file_is_gone(client, tmp_path):
    from src import calibre_library, media_books

    _own_books(client)
    kept = _new(client, {"title": "Gone Book", "authors": ["Ann Bee"]}, "book", token=_send(client, "x.pdf", b"%PDF-1.4\n%%EOF\n")["token"]).json()
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        lib = media_books.library(conn)
        loose = lib.add_book(calibre_library.BookMeta(title="Loose Book", authors=["Cy Dee"]))
        lib.add_format(loose, b"%PDF-1.4\n%%EOF\n", "pdf")
    import shutil

    shutil.rmtree(tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Gone Book")
    rows = {r["kind"]: r for r in client.get("/api/v1/media/care/files").json()["items"]}
    assert rows["new"]["title"] == "Loose Book" and rows["gone"]["uid"] == kept["uid"]
    got = client.post("/api/v1/media/care/files/forget", json={"editions": [rows["gone"]["edition"]]}, headers=ORIGIN).json()
    assert got["forgotten"] == 1 and _entry(client, kept["uid"])["title"] == "Gone Book"
    assert [r["kind"] for r in client.get("/api/v1/media/care/files").json()["items"]] == ["new"]


def test_care_files_names_a_moved_folder_after_its_book_with_one_undo(client, tmp_path):
    _own_books(client)
    book = _new(client, {"title": "Some Book", "authors": ["Ann Bee"]}, "book", token=_send(client, "x.pdf", b"%PDF-1.4\n%%EOF\n")["token"]).json()
    books = tmp_path / "files" / "Collections" / "Books"
    (books / "Ann Bee" / "Some Book").rename(books / "Some Book")  # the user moved it by hand
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        conn.execute("UPDATE book_store SET path = 'Some Book'")
        conn.commit()
    rows = client.get("/api/v1/media/care/files").json()["items"]
    assert [(r["kind"], r["uid"], r["want"]) for r in rows] == [("moved", book["uid"], "Ann Bee/Some Book")]
    got = client.post("/api/v1/media/care/files/tidy", json={"books": [rows[0]["book"]]}, headers=ORIGIN).json()
    assert got["moved"] == 1 and (books / "Ann Bee" / "Some Book" / "Some Book.pdf").is_file() and client.get("/api/v1/media/care/files").json()["items"] == []
    assert client.post(f"/api/v1/media/care/undo/{got['change']}", headers=ORIGIN).status_code == 200
    assert (books / "Some Book" / "Some Book.pdf").is_file() and not (books / "Ann Bee").exists()


# ---- Library care as Sound's (István 2026-12-21): spellings, doubles, the whole-library run, Review in one call
def test_author_spellings_across_transliterations_and_initials_are_one_author(client):
    for given, family in (("Fyodor", "Dostoevsky"), ("Fiodor", "Dostoievski"), ("F. M.", "Dostoevsky"), ("Leo", "Tolstoy"), ("Lev", "Tolstoy"),
                          ("Thomas", "Mann"), ("Heinrich", "Mann"), ("Mircea", "Eliade"), ("Mircea", "ELIADE")):
        _add(client, type="book", title=given + family, authors=[{"given": given, "family": family}])
    groups = {frozenset(n["name"] for n in g["names"]): g["sure"] for g in client.get("/api/v1/media/care/authors").json()["items"]}
    assert groups == {frozenset({"Fyodor Dostoevsky", "Fiodor Dostoievski", "F. M. Dostoevsky"}): False,
                      frozenset({"Leo Tolstoy", "Lev Tolstoy"}): False, frozenset({"Mircea Eliade", "Mircea ELIADE"}): True}


def test_an_entry_without_an_author_joins_doubles_only_of_one_author(client):
    a = _add(client, type="book", title="Ash", authors=[{"given": "Ann", "family": "Bee"}])
    _add(client, type="book", title="Ash", authors=[{"given": "Cy", "family": "Dee"}])
    _add(client, type="book", title="Ash")
    b = _add(client, type="book", title="Salt", authors=[{"given": "Ann", "family": "Bee"}])
    c = _add(client, type="book", title="Salt")
    groups = [{e["uid"] for e in g["entries"]} for g in client.get("/api/v1/media/care/duplicates").json()["items"]]
    assert groups == [{b, c}] and a


def test_the_whole_library_run_writes_sure_matches_as_one_change_and_keeps_the_rest_for_review(client, monkeypatch):
    import time

    from src import media_metadata

    sure = _add(client, type="book", title="Ion", authors=[{"given": "Liviu", "family": "Rebreanu"}], year="1920")
    other = _add(client, type="book", title="Night", authors=[{"given": "Elie", "family": "Wiesel"}])
    gone = _add(client, type="book", title="Nowhere Book", year="1999")
    _add(client, type="book", title="Baudolino", authors=[{"given": "Umberto.", "family": "Eco"}], year="2000", genres=["Fantasy"])
    _add(client, type="book", title="The Name of the Rose", authors=[{"given": "Umberto", "family": "Eco"}], year="1980", genres=["Fantasy"])
    found = {"Ion": [{"title": "Ion", "authors": ["Liviu Rebreanu"], "publisher": "Minerva", "genres": ["Historical fiction"], "provider": "openlibrary"}],
             "Night": [{"title": "Night", "authors": ["Someone Else"], "publisher": "Hill", "provider": "openlibrary"}]}
    monkeypatch.setattr(media_metadata, "search", lambda kind, q, *a, **k: found.get(q.split(" ")[0], []))
    assert client.post("/api/v1/media/care/run", json={}, headers=ORIGIN).json()["running"]
    for _ in range(100):
        job = client.get("/api/v1/media/care/job").json()
        if not job["running"]:
            break
        time.sleep(0.05)
    assert "1 entry filled in" in job["message"] and "1 author spelling merged" in job["message"] and "1 wait for you" in job["message"]
    assert _entry(client, sure)["publisher"] == "Minerva" and _item(client, sure)["genres"] == ["History"]
    assert _entry(client, other)["publisher"] in ("", None) and _entry(client, gone)["publisher"] in ("", None)
    seen = client.get("/api/v1/media/care/overview").json()
    details = [p for p in seen["proposals"] if p["kind"] == "details"]
    assert [(p["uid"], p["why"], p["fields"]["publisher"], p["now"]["publisher"], p["authors"]) for p in details] == [(other, "The author is not the same", "Hill", "", ["Elie Wiesel"])]
    run = client.get("/api/v1/media/care/history").json()["items"][0]
    assert run["summary"].startswith("Library tidied")
    client.post(f"/api/v1/media/care/undo/{run['uid']}", headers=ORIGIN)
    assert _entry(client, sure)["publisher"] in ("", None) and {tuple(i["authors"]) for i in client.get("/api/v1/media/library").json()["items"] if i["title"] == "Baudolino"} == {("Umberto. Eco",)}


def test_skipped_proposals_stay_hidden_until_shown_again(client):
    _add(client, type="book", title="A", authors=[{"given": "Leo", "family": "Tolstoy"}])
    _add(client, type="book", title="B", authors=[{"given": "Lev", "family": "Tolstoy"}])
    key = client.get("/api/v1/media/care/overview").json()["proposals"][0]["key"]
    client.post("/api/v1/media/care/skip", json={"keys": [key]}, headers=ORIGIN)
    seen = client.get("/api/v1/media/care/overview").json()
    assert seen["proposals"] == [] and seen["skipped"] == 1
    client.post("/api/v1/media/care/skip", json={"keys": [], "skip": False}, headers=ORIGIN)
    assert [p["key"] for p in client.get("/api/v1/media/care/overview").json()["proposals"]] == [key]


def test_a_stopped_run_keeps_what_it_wrote_with_its_undo_and_a_bare_title_waits_for_a_yes(client, monkeypatch, tmp_path):
    from pathlib import Path

    from src import media_metadata, notifications, plack_care

    first = [_add(client, type="book", title=f"Book {n}", authors=[{"given": "Ann", "family": "Bee"}]) for n in range(8)]
    bare = _add(client, type="book", title="Poems")
    broken = first[3]
    later = _add(client, type="book", title="Book 9", authors=[{"given": "Ann", "family": "Bee"}])
    monkeypatch.setattr(media_metadata, "search", lambda kind, q, *a, **k: [{"title": q.split(" Ann")[0], "authors": ["Ann Bee"], "publisher": "Polirom", "provider": "openlibrary"}])
    real = plack_care._write
    monkeypatch.setattr(plack_care, "_write", lambda conn, uid, fields: (_ for _ in ()).throw(ValueError("no")) if uid == broken else real(conn, uid, fields))

    def progress(done, total, note=""):
        if done >= 8:  # the bell's Stop after the first batch
            raise notifications.Stopped()

    with db.connect(Path(tmp_path / "c.sqlite"), reuse_schema=True) as conn:
        with pytest.raises(notifications.Stopped):
            plack_care.tidy(conn, progress)
    written = [u for u in first if _entry(client, u)["publisher"] == "Polirom"]
    assert len(written) == 7 and broken not in written and _entry(client, later)["publisher"] in ("", None)
    run = client.get("/api/v1/media/care/history").json()["items"][0]
    assert run["summary"] == "Library tidied: 7 entries filled in"
    client.post(f"/api/v1/media/care/undo/{run['uid']}", headers=ORIGIN)
    assert all(_entry(client, u)["publisher"] in ("", None) for u in first)
    with db.connect(Path(tmp_path / "c.sqlite"), reuse_schema=True) as conn:
        plack_care.tidy(conn, lambda *a, **k: None, [bare])
    details = [p for p in client.get("/api/v1/media/care/overview").json()["proposals"] if p["kind"] == "details"]
    assert [(p["uid"], p["why"]) for p in details] == [(bare, "Only the title fits")]


def test_doubles_merge_into_the_one_kept_with_tracking_ratings_collections_and_its_file(client, tmp_path):
    keep = _add(client, type="book", title="Ion", authors=[{"given": "Liviu", "family": "Rebreanu"}], status="planned")
    other = _new(client, {"title": "Ion", "authors": ["Liviu Rebreanu"]}, "book", token=_send(client, "ion.txt", b"Chapter one.")["token"]).json()["uid"]
    third = _new(client, {"title": "Ion", "authors": ["L. Rebreanu"]}, "book", token=_send(client, "ion2.txt", b"Another copy.")["token"]).json()["uid"]
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.upsert_citation(conn, {**db.get_citation_raw(conn, other), "status": "finished", "finished_on": "2026-01-02", "publisher": "Minerva"})
        conn.execute("INSERT INTO citation_ratings (citation_uid, criterion_uid, value) VALUES (?, '', 9)", (other,))
        conn.execute("INSERT INTO plack_collections (uid, name, created_at, updated_at) VALUES ('col1', 'Romanian', '2026-12-22', '2026-12-22')")
        conn.execute("INSERT INTO plack_collection_entries (collection_uid, citation_uid, position) VALUES ('col1', ?, 0)", (other,))
        conn.commit()
    got = client.post("/api/v1/media/care/merge-doubles", json={"keep": keep, "others": [other, third]}, headers=ORIGIN).json()
    assert got == {"kept": keep, "merged": 2, "binned": 1}
    now = _entry(client, keep)
    assert now["status"] == "finished" and now["finished_on"] == "2026-01-02" and now["publisher"] == "Minerva"
    assert _entry(client, other) is None and _entry(client, third) is None
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        assert conn.execute("SELECT value FROM citation_ratings WHERE citation_uid = ?", (keep,)).fetchone()[0] == 9
        assert conn.execute("SELECT citation_uid FROM plack_collection_entries WHERE collection_uid = 'col1'").fetchone()[0] == keep
        assert len(db.list_editions(conn, keep)) == 1  # one file came along, the other went to the Bin
    assert [p.read_bytes() for p in (tmp_path / "files" / "System" / "Bin").glob("*/*.txt")] == [b"Another copy."]


def test_an_entry_kept_as_typed_is_never_looked_up(client, monkeypatch):
    import time

    from src import media_metadata

    mine = _add(client, type="book", title="Ion", authors=[{"given": "Liviu", "family": "Rebreanu"}])
    asked = []
    monkeypatch.setattr(media_metadata, "search", lambda kind, q, *a, **k: asked.append(q) or [{"title": "Ion", "authors": ["Liviu Rebreanu"], "publisher": "Minerva"}])
    client.post("/api/v1/media/care/own", json={"uids": [mine]}, headers=ORIGIN)
    assert client.get(f"/api/v1/media/items/{mine}").json()["own_details"] is True
    assert [m["own"] for m in client.get("/api/v1/media/care/missing").json()["items"]] == [True]
    client.post("/api/v1/media/care/run", json={}, headers=ORIGIN)
    for _ in range(100):
        if not client.get("/api/v1/media/care/job").json()["running"]:
            break
        time.sleep(0.05)
    assert asked == [] and _entry(client, mine)["publisher"] in ("", None)
    client.post("/api/v1/media/care/own", json={"uids": [mine], "own": False}, headers=ORIGIN)
    assert client.get(f"/api/v1/media/items/{mine}").json()["own_details"] is False


def test_typed_values_win_over_the_found_ones_on_apply(client, monkeypatch):
    from src import media_metadata

    uid = _add(client, type="book", title="Night", authors=[{"given": "Elie", "family": "Wiesel"}])
    monkeypatch.setattr(media_metadata, "search", lambda kind, q, *a, **k: [{"title": "Night", "authors": ["Someone"], "publisher": "Hill", "year": "1960"}])
    client.post("/api/v1/media/care/find", json={"uids": [uid]}, headers=ORIGIN)
    client.post("/api/v1/media/care/apply", json={"picks": [{"uid": uid, "fields": ["publisher", "year"], "values": {"publisher": "Hill and Wang"}}]}, headers=ORIGIN)
    now = _entry(client, uid)
    assert now["publisher"] == "Hill and Wang" and now["year"] == "1960"


def test_the_first_words_of_a_book_and_a_title_read_from_them(client):
    from src import plack_care

    uid = _new(client, {"title": "scan_0042"}, "book", token=_send(client, "scan_0042.txt", "EDITURA MINERVA\n\nION\nRoman\n\nCapitolul I\nDrumul care pleacă din Armadia".encode())["token"]).json()["uid"]
    got = client.get(f"/api/v1/media/care/first-words/{uid}").json()
    assert got["words"].startswith("EDITURA MINERVA ION Roman") and got["read_from"] == "txt"
    assert plack_care._title_from(["Copyright 1920", "THE FORGOTTEN CITY", "a novel", "Chapter 1"]) == "The Forgotten City"
    assert plack_care._title_from(["ISBN 978-0", "www.example.com"]) == ""


def test_what_counts_as_a_double_can_be_changed(client):
    a = _add(client, type="book", title="Dune", authors=[{"given": "Frank", "family": "Herbert"}])
    b = _add(client, type="film", title="Dune", authors=[{"given": "Frank", "family": "Herbert"}])
    c = _add(client, type="book", title="Dune", authors=[{"given": "Ann", "family": "Bee"}])
    seen = client.get("/api/v1/media/care/duplicates").json()
    assert seen["items"] == [] and seen["rule"] == {"kind": True, "author": True, "volume": True}
    assert client.post("/api/v1/media/care/doubles-rule", json={"kind": False}, headers=ORIGIN).json() == {"kind": False, "author": True, "volume": True}
    assert [{e["uid"] for e in g["entries"]} for g in client.get("/api/v1/media/care/duplicates").json()["items"]] == [{a, b}]
    client.post("/api/v1/media/care/doubles-rule", json={"author": False}, headers=ORIGIN)
    assert [{e["uid"] for e in g["entries"]} for g in client.get("/api/v1/media/care/duplicates").json()["items"]] == [{a, b, c}]


def test_the_first_pages_give_an_author_beside_the_title(client):
    uid = _new(client, {"title": "scan_0042"}, "book", token=_send(client, "scan_0042.txt", "EDITURA MINERVA\n\nPĂDUREA SPÂNZURAȚILOR\nroman\n\nLIVIU REBREANU\n\nCartea întâi".encode())["token"]).json()["uid"]
    got = client.get(f"/api/v1/media/care/first-words/{uid}").json()
    assert got["title"] == "Pădurea Spânzuraților" and got["authors"] == ["Liviu Rebreanu"]
    client.patch(f"/api/v1/media/items/{uid}", json={"authors": got["authors"]}, headers=ORIGIN)
    assert [a["family"] for a in _entry(client, uid)["authors"]] == ["Rebreanu"]


def test_plack_parts_are_pages_of_their_own(client):
    """Plack Books, Asiart, Video and Games (István 2026-12-23): each its own page; /plack alone is Books, an asked entry goes along."""
    html = {"accept": "text/html"}
    for part, name in (("books", "Plack Books"), ("asiart", "Plack Asiart"), ("video", "Plack Video"), ("games", "Plack Games")):
        page = client.get(f"/plack/{part}", headers=html)
        assert page.status_code == 200 and f'data-part="{part}"' in page.text and name in page.text, part
    assert client.get("/plack/nothing", headers=html).status_code == 404
    got = client.get("/plack?open=abc", headers=html, follow_redirects=False)
    assert got.status_code == 307 and got.headers["location"] == "/plack/books?open=abc"


def test_the_web_apps_stay_out_of_the_sidebar(client):  # István 2026-12-24: they remain in the profile menu
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        sidebar_apps.save(conn, [{"key": "dashboard", "shown": True}, {"key": "plack", "shown": True}])
        rows = {r["key"]: r for r in sidebar_apps.layout(conn)}
        assert not set(sidebar_apps.WEB_APPS) & set(rows)
        assert not set(sidebar_apps.WEB_APPS) & {r["key"] for g in sidebar_apps.grouped(list(rows.values())) for r in g["apps"]}
    assert 'href="/plack/books"' not in client.get("/").text.split('id="mobile-nav-drawer"')[1].split("</nav>")[0]
