"""Curodav Plack in the browser: the page, its library with what the server knows, status and rating only, adding a found
work, the films and episodes, the plack.<domain> root and its links in the sidebar."""

from __future__ import annotations


import pytest
from fastapi.testclient import TestClient

from src import api_discover, book_reader, db, main, sidebar_apps, web_apps
from src.routers import plack as plack_router

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "library")
    monkeypatch.setattr(plack_router, "_warm_starter", lambda db_path: None)  # the starter shelves ask the sources
    folder = tmp_path / "files" / "Collections" / "Videos"
    (folder / "Northern Line" / "Season 1").mkdir(parents=True)
    for n in (1, 2):
        (folder / "Northern Line" / "Season 1" / f"S01E0{n}.mp4").write_bytes(b"x" * 10)
    with TestClient(main.create_app()) as c:
        yield c


def _add(client, **fields):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        return db.upsert_citation(conn, fields)


def _entry(client, uid):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        return db.get_citation_raw(conn, uid)


def _item(client, uid):
    return next(i for i in client.get("/plack/data/library").json()["items"] if i["uid"] == uid)


def test_the_page_loads_with_its_own_look(client):
    page = client.get("/plack").text
    assert "plack/plack.js" in page and "plack/favicon.svg" in page and "data-plk-filters" in page
    assert 'data-palette="fidelity"' in page and "ui/theme.js" in page


def test_the_library_shows_only_what_the_server_holds(client):
    """Typed or looked-up counts never show: a series shows the episodes on the server, a film without files its status only."""
    show = _add(client, type="tv", title="Northern Line", status="current", progress=7, progress_total=40)
    film = _add(client, type="film", title="A Quiet Orchard", status="planned", progress=1, progress_total=1)
    found = client.get("/plack/data/library").json()
    assert found["words"]["watch"]["current"] == "Watching" and found["scale"]["top"] == 5
    series = _item(client, show)
    assert "progress" not in series and "progress_total" not in series
    assert series["screen"]["count"] == 2 and series["screen"]["watched"] == 0 and series["screen"]["next"]["episode"] == 1
    assert _item(client, film)["screen"] is None and _item(client, film)["readable"] is False


def test_an_unchanged_library_answers_304_to_its_etag(client):
    first = client.get("/plack/data/library")
    again = client.get("/plack/data/library", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304


def test_status_and_rating_change_but_counts_are_refused(client):
    uid = _add(client, type="book", title="SPQR")
    assert client.put(f"/plack/data/item/{uid}/track", json={"status": "current"}, headers=ORIGIN).status_code == 200
    rated = client.put(f"/plack/data/item/{uid}/track", json={"rating": 4}, headers=ORIGIN).json()
    assert rated["rating"]["rating"] == 4
    entry = _entry(client, uid)
    assert entry["status"] == "current" and entry["started_on"]
    assert client.put(f"/plack/data/item/{uid}/track", json={"progress": 30}, headers=ORIGIN).status_code == 422
    assert client.put("/plack/data/item/nope/track", json={"status": "current"}, headers=ORIGIN).status_code == 404


def test_an_entry_for_the_panel_has_its_summary_videos_and_reference(client):
    uid = _add(client, type="tv", title="Northern Line", summary="Trains at night.")
    found = client.get(f"/plack/data/item/{uid}").json()
    assert found["summary"] == "Trains at night." and [v["episode"] for v in found["videos"]] == [1, 2]
    assert "Northern Line" in found["reference"] and found["rating"]["overall"] is None
    assert client.get("/plack/data/item/nope").status_code == 404


def test_playing_an_episode_to_its_end_moves_the_series_on(client):
    uid = _add(client, type="tv", title="Northern Line", status="planned")
    first = client.get(f"/plack/data/item/{uid}").json()["videos"][0]
    assert client.get(f"/plack/video/{first['id']}").json()["state"] == "ready"
    assert client.get(f"/plack/video/{first['id']}/file", headers={"Range": "bytes=0-1"}).status_code == 206
    done = client.put(f"/plack/video/{first['id']}/place", json={"position": 99, "duration": 100}, headers=ORIGIN).json()
    assert done["watched"] and _entry(client, uid)["status"] == "current"
    assert _item(client, uid)["screen"]["watched"] == 1 and _item(client, uid)["screen"]["next"]["episode"] == 2


def test_a_found_work_is_added_without_counts(client, monkeypatch):
    monkeypatch.setattr(api_discover, "_check", lambda kind: None)
    made = client.post("/plack/data/add", json={"type": "anime", "title": "Orb", "year": "2024", "total": 25, "progress": 3, "status": "planned"},
                       headers=ORIGIN).json()
    entry = _entry(client, made["uid"])
    assert entry["title"] == "Orb" and entry["status"] == "planned" and not entry.get("progress")


def test_a_plack_host_opens_plack_at_its_root(client):
    got = client.get("/", headers={"Host": "plack.example.test"}, follow_redirects=False)
    assert got.status_code == 303 and got.headers["location"] == "/plack"


def test_plack_is_a_web_app_and_an_app_in_the_sidebar(client, monkeypatch):
    assert "plack" in {key for key, *_ in web_apps.APPS}
    assert sidebar_apps.BY_KEY["plack"].href == "/plack"
    assert any("plack" in apps for _, apps in sidebar_apps.GROUPS)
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
    monkeypatch.setattr(api_discover, "search_many", lambda conn, kinds, q: {"sections": [{"key": k, "items": []} for k in kinds], "failed": []})
    got = client.get("/plack/data/search", params={"kind": "book,anime", "q": "Dune"}).json()
    assert [s["key"] for s in got["sections"]] == ["book", "anime"]
    monkeypatch.setattr(api_discover, "starter", lambda conn, path: {"sections": [{"key": "book", "items": []}], "stale": False, "note": ""})
    assert client.get("/plack/data/starter").json() == {"sections": [{"key": "book", "items": []}], "note": ""}


def test_details_dates_and_the_description_edit_in_place(client):
    uid = _add(client, type="book", title="Orb", status="current")
    got = client.put(f"/plack/data/item/{uid}/details", json={"title": "Orb: On the Movements", "authors": ["Uoto"], "year": "2020",
                     "series": "Orb", "volume": "1", "publisher": "Shogakukan", "summary": "Heliocentrism, forbidden.", "keywords": ["History", "History", " Science "],
                     "started_on": "2026-12-01", "finished_on": ""}, headers=ORIGIN).json()
    assert got["title"] == "Orb: On the Movements" and got["authors"] == ["Uoto"] and got["series"] == "Orb" and got["publisher"] == "Shogakukan"
    assert got["keywords"] == ["History", "Science"] and got["summary"] == "Heliocentrism, forbidden." and got["started_on"] == "2026-12-01"
    for refused in ({"progress": 3}, {"started_on": "yesterday"}, {"title": " "}):
        assert client.put(f"/plack/data/item/{uid}/details", json=refused, headers=ORIGIN).status_code == 422


def test_removing_reading_progress_and_deleting(client):
    uid = _add(client, type="book", title="Orb", status="current")
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        book_reader.save_position(conn, uid, "epubcfi(/6/4)", 0.4)
    assert _item(client, uid)["read_fraction"] == 0.4
    assert client.post(f"/plack/data/item/{uid}/forget-place", headers=ORIGIN).status_code == 200
    assert _item(client, uid)["read_fraction"] is None and _entry(client, uid)["status"] == "current"
    assert client.post(f"/plack/data/item/{uid}/delete", headers=ORIGIN).json()["binned"] == 0
    assert _entry(client, uid) is None
    assert client.post(f"/plack/data/item/{uid}/delete", headers=ORIGIN).status_code == 404


def test_genres_come_from_one_list_at_most_three(client):
    uid = _add(client, type="book", title="Orb")
    assert client.put(f"/plack/data/item/{uid}/details", json={"genres": ["history", "Science"]}, headers=ORIGIN).json()["genres"] == ["History", "Science"]
    assert _item(client, uid)["genres"] == ["History", "Science"] and "Romance" in client.get("/plack/data/library").json()["genres"]
    for refused in (["Romcom"], ["History", "Science", "War", "Drama"]):
        assert client.put(f"/plack/data/item/{uid}/details", json={"genres": refused}, headers=ORIGIN).status_code == 422
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_app_meta(conn, "plack_genres", '["History", "War"]')  # Science taken off the list later
    assert client.put(f"/plack/data/item/{uid}/details", json={"genres": ["Science"]}, headers=ORIGIN).json()["genres"] == ["Science"]
    assert client.put(f"/plack/data/item/{uid}/details", json={"genres": []}, headers=ORIGIN).json()["genres"] == []


def test_typed_author_names_keep_their_particles(client):
    uid = _add(client, type="book", title="The Dispossessed")
    client.put(f"/plack/data/item/{uid}/details", json={"authors": ["Ursula K. Le Guin"]}, headers=ORIGIN)
    assert _entry(client, uid)["authors"] == [{"family": "Le Guin", "given": "Ursula K."}]


def test_an_author_page_asks_open_library_for_more(client, monkeypatch):
    from src import media_metadata

    asked = []
    monkeypatch.setattr(media_metadata, "_json", lambda url, *a, **k: asked.append(url) or {"docs": [{"key": "/works/1", "title": "Baudolino", "author_name": ["Umberto Eco"], "subject": ["Historical fiction"]}]})
    got = client.get("/plack/data/author", params={"name": "Umberto Eco"}).json()
    assert got["items"][0]["title"] == "Baudolino" and "author=Umberto+Eco" in asked[0]


def test_library_care_lists_what_is_missing_and_merges_authors_with_one_undo(client):
    eco = _add(client, type="book", title="Baudolino", authors=[{"given": "Umberto.", "family": "Eco"}], year="2000")
    rose = _add(client, type="book", title="The Name of the Rose", authors=[{"given": "Umberto", "family": "Eco"}], year="1980")
    bare = _add(client, type="book", title="Ion")
    missing = {m["uid"]: m["lacks"] for m in client.get("/plack/care/missing").json()["items"]}
    assert "Author" in missing[bare] and "Year" in missing[bare] and "Author" not in missing.get(eco, [])
    groups = client.get("/plack/care/authors").json()["items"]
    assert len(groups) == 1 and {n["name"] for n in groups[0]["names"]} == {"Umberto. Eco", "Umberto Eco"}
    got = client.post("/plack/care/merge-authors", json={"names": [n["name"] for n in groups[0]["names"]], "into": "Umberto Eco"}, headers=ORIGIN).json()
    assert _item(client, eco)["authors"] == _item(client, rose)["authors"] == ["Umberto Eco"]
    assert client.get("/plack/care/authors").json()["items"] == []
    assert client.post(f"/plack/care/undo/{got['change']}", headers=ORIGIN).status_code == 200
    assert _item(client, eco)["authors"] == ["Umberto. Eco"]


def test_library_care_shows_duplicates_of_one_kind(client):
    one = _add(client, type="book", title="Wolf Hall")
    two = _add(client, type="book", title="Wolf hall")
    _add(client, type="film", title="Wolf Hall")
    groups = client.get("/plack/care/duplicates").json()["items"]
    assert len(groups) == 1 and {e["uid"] for e in groups[0]["entries"]} == {one, two}


def test_details_found_online_wait_for_review_and_fill_only_empty_fields(client, monkeypatch):
    from src import media_metadata

    uid = _add(client, type="book", title="Ion", year="1920")
    other = _add(client, type="book", title="Night")
    found = [{"title": "Ion", "authors": ["Liviu Rebreanu"], "year": "1921", "publisher": "Minerva", "genres": ["Historical fiction"], "provider": "openlibrary"}]
    monkeypatch.setattr(media_metadata, "search", lambda kind, q, *a, **k: found if q.startswith("Ion") else [{"title": "Nightfall"}])
    got = client.post("/plack/care/find", json={"uids": [uid, other]}, headers=ORIGIN).json()
    assert got == {"found": 1, "looked": 2, "failed": 0}
    assert _entry(client, uid)["publisher"] in ("", None)  # nothing written before Review
    proposal = client.get("/plack/care/review").json()["items"][0]
    assert "year" not in proposal["fields"] and proposal["fields"]["publisher"] == "Minerva" and proposal["fields"]["genres"] == ["History"]
    client.put(f"/plack/data/item/{other}/details", json={"publisher": "Polirom"}, headers=ORIGIN)
    done = client.post("/plack/care/apply", json={"picks": [{"uid": uid, "fields": ["authors", "publisher"]}]}, headers=ORIGIN).json()
    item = _item(client, uid)
    assert done["applied"] == 1 and item["authors"] == ["Liviu Rebreanu"] and item["genres"] == [] and item["year"] == "1920"
    assert _entry(client, uid)["authors"] == [{"family": "Rebreanu", "given": "Liviu"}]
    assert client.get("/plack/care/review").json()["items"] == []
    client.post(f"/plack/care/undo/{done['change']}", headers=ORIGIN)
    assert _item(client, uid)["authors"] == []


def test_suggested_genres_can_be_dismissed(client):
    uid = _add(client, type="book", title="Orb", keywords=["romance novels"])
    assert client.post("/plack/care/suggest-genres", json={"uids": [uid]}, headers=ORIGIN).json()["found"] == 1
    assert client.get("/plack/care/review").json()["items"][0]["fields"]["genres"] == ["Romance"]
    client.post("/plack/care/dismiss", json={"uids": [uid]}, headers=ORIGIN)
    assert client.get("/plack/care/review").json()["items"] == [] and _item(client, uid)["genres"] == []


def _send(client, name, data):
    return client.post("/plack/data/incoming", files={"file": (name, data, "application/octet-stream")}, headers=ORIGIN).json()


def _new(client, chosen, kind, **more):
    return client.post("/plack/data/new", json={"chosen": chosen, "kind": kind, **more}, headers=ORIGIN)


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
        assert client.post("/plack/data/new", json={"chosen": {"title": "X"}, **refused}, headers=ORIGIN).status_code in (404, 422)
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
    assert client.get("/plack/data/library").json()["items"] == []
    client.post(f"/plack/data/incoming/{got['token']}/drop", headers=ORIGIN)
    assert _new(client, {"title": "Ion"}, "book", token=got["token"]).status_code == 404


def test_delete_puts_the_book_in_the_bin(client, tmp_path):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_app_meta(conn, "books_store", "own")  # Collections/Books, as on a server since the books left Calibre
    book = _new(client, {"title": "Some Book", "authors": ["Ann Bee"]}, "book", token=_send(client, "x.pdf", b"%PDF-1.4\n%%EOF\n")["token"]).json()
    assert (tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Some Book" / "Some Book.pdf").is_file()
    assert client.post(f"/plack/data/item/{book['uid']}/delete", headers=ORIGIN).json()["binned"] == 1
    assert not (tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Some Book").exists()
    assert list((tmp_path / "files" / "System" / "Bin").glob("*/Some Book/Some Book.pdf"))


def test_delete_bins_a_file_kept_in_curodavs_own_store(client, tmp_path):
    book = _new(client, {"title": "My notes"}, "book", token=_send(client, "notes.txt", b"Chapter one.")["token"]).json()
    assert client.post(f"/plack/data/item/{book['uid']}/delete", headers=ORIGIN).json()["binned"] == 1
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
    assert client.post(f"/plack/data/item/{book['uid']}/delete", headers=ORIGIN).status_code == 422
    assert _entry(client, book["uid"]) is not None
    assert (tmp_path / "files" / "Collections" / "Books" / "Ann Bee" / "Kept Book" / "Kept Book.pdf").is_file()


def test_collections_are_hand_picked_in_order_or_filled_by_rules(client):
    dune = _add(client, type="book", title="Dune", year="1965", status="finished", authors=[{"given": "Frank", "family": "Herbert"}])
    ion = _add(client, type="book", title="Ion", year="1920")
    film = _add(client, type="film", title="Stalker", year="1979")
    made = client.post("/plack/data/collections", json={"name": "  Desert  island ", "entries": [ion, dune]}, headers=ORIGIN).json()["uid"]
    assert client.post(f"/plack/data/collections/{made}/add", json={"entries": [film, ion]}, headers=ORIGIN).json()["added"] == 1
    got = {c["uid"]: c for c in client.get("/plack/data/library").json()["collections"]}
    assert got[made]["name"] == "Desert island" and got[made]["entries"] == [ion, dune, film] and got[made]["rules"] is None
    client.post(f"/plack/data/collections/{made}/remove", json={"entries": [dune]}, headers=ORIGIN)
    smart = client.post("/plack/data/collections", json={"name": "Old books", "rules": {"view": "books", "year_to": 1970, "order": "year"}}, headers=ORIGIN).json()["uid"]
    finished = client.post("/plack/data/collections", json={"name": "Herbert done", "rules": {"author": "herbert", "status": "finished"}}, headers=ORIGIN).json()["uid"]
    got = {c["uid"]: c for c in client.get("/plack/data/library").json()["collections"]}
    assert got[made]["entries"] == [ion, film] and got[smart]["entries"] == [ion, dune] and got[finished]["entries"] == [dune]
    assert client.post(f"/plack/data/collections/{smart}/add", json={"entries": [film]}, headers=ORIGIN).status_code == 422
    for refused in ({"name": ""}, {"name": "X", "rules": {"view": "games"}}, {"name": "X", "rules": {"colour": "red"}}, {"name": "X", "rules": {"year_to": "soon"}}):
        assert client.post("/plack/data/collections", json=refused, headers=ORIGIN).status_code == 422
    assert client.post("/plack/data/collections", json={"name": "Ghost", "entries": ["no-such-entry"]}, headers=ORIGIN).status_code == 404
    assert "Ghost" not in {c["name"] for c in client.get("/plack/data/library").json()["collections"]}  # nothing half made
    client.post(f"/plack/data/item/{film}/delete", headers=ORIGIN)  # a deleted entry leaves its collections
    client.put(f"/plack/data/collections/{made}", json={"name": "Island", "icon": "palm-tree"}, headers=ORIGIN)
    got = {c["uid"]: c for c in client.get("/plack/data/library").json()["collections"]}
    assert got[made]["name"] == "Island" and got[made]["entries"] == [ion] and got[made]["icon"] == "palm-tree"
    assert client.put(f"/plack/data/collections/{made}", json={"icon": "<svg>"}, headers=ORIGIN).status_code == 422
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    client.post(f"/plack/data/collections/{made}/picture", files={"file": ("p.png", png, "image/png")}, headers=ORIGIN)
    url = next(c for c in client.get("/plack/data/library").json()["collections"] if c["uid"] == made)["picture"]
    picture = client.get(url)
    assert picture.content == png and picture.headers["content-type"] == "image/png" and "nosniff" in picture.headers["x-content-type-options"]
    assert client.post(f"/plack/data/collections/{made}/picture", files={"file": ("p.png", b"<html>", "image/png")}, headers=ORIGIN).status_code == 422
    assert client.post(f"/plack/data/collections/{made}/delete", headers=ORIGIN).json() == {"uid": made}
    assert _entry(client, ion) is not None and made not in {c["uid"] for c in client.get("/plack/data/library").json()["collections"]}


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
    got = client.get("/plack/data/settings").json()
    assert got["genres"] == got["built_in"] and got["scale"] == "stars5" and {s["key"] for s in got["sources"]} >= {"openlibrary", "anilist", "tmdb"}
    got = client.put("/plack/data/settings", json={"genres": ["Romance", " Cozy ", "Romance"], "scale": "points10", "source": {"key": "anilist", "on": False}}, headers=ORIGIN).json()
    assert got["genres"] == ["Romance", "Cozy"] and got["scale"] == "points10"
    assert next(s for s in got["sources"] if s["key"] == "anilist")["on"] is False
    library = client.get("/plack/data/library").json()
    assert library["genres"] == ["Romance", "Cozy"] and library["scale"]["top"] == 10
    assert client.put("/plack/data/settings", json={"genres": None}, headers=ORIGIN).json()["genres"] == got["built_in"]
    for refused in ({"scale": "stars7"}, {"source": {"key": "acoustid", "on": False}}, {"theme": "dark"}):
        assert client.put("/plack/data/settings", json=refused, headers=ORIGIN).status_code == 422


# ---- plan step 7: the cover changes in the inspector ----
def test_an_entry_takes_its_own_cover_and_gives_it_back(client):
    import io

    from PIL import Image

    uid = _add(client, type="book", title="Orb")
    png = io.BytesIO()
    Image.new("RGB", (20, 30), "teal").save(png, "PNG")
    got = client.post(f"/plack/data/item/{uid}/cover", files={"file": ("c.png", png.getvalue(), "image/png")}, headers=ORIGIN)
    assert got.status_code == 200 and got.json()["own_cover"] is True and _item(client, uid)["cover"]
    assert client.post(f"/plack/data/item/{uid}/cover", files={"file": ("c.png", b"not a picture", "image/png")}, headers=ORIGIN).status_code == 422
    assert client.post(f"/plack/data/item/{uid}/cover/remove", headers=ORIGIN).json()["own_cover"] is False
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
    rows = {r["kind"]: r for r in client.get("/plack/care/files").json()["items"]}
    assert rows["new"]["title"] == "Loose Book" and rows["gone"]["uid"] == kept["uid"]
    got = client.post("/plack/care/files/forget", json={"editions": [rows["gone"]["edition"]]}, headers=ORIGIN).json()
    assert got["forgotten"] == 1 and _entry(client, kept["uid"])["title"] == "Gone Book"
    assert [r["kind"] for r in client.get("/plack/care/files").json()["items"]] == ["new"]


def test_care_files_names_a_moved_folder_after_its_book_with_one_undo(client, tmp_path):
    _own_books(client)
    book = _new(client, {"title": "Some Book", "authors": ["Ann Bee"]}, "book", token=_send(client, "x.pdf", b"%PDF-1.4\n%%EOF\n")["token"]).json()
    books = tmp_path / "files" / "Collections" / "Books"
    (books / "Ann Bee" / "Some Book").rename(books / "Some Book")  # the user moved it by hand
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        conn.execute("UPDATE book_store SET path = 'Some Book'")
        conn.commit()
    rows = client.get("/plack/care/files").json()["items"]
    assert [(r["kind"], r["uid"], r["want"]) for r in rows] == [("moved", book["uid"], "Ann Bee/Some Book")]
    got = client.post("/plack/care/files/tidy", json={"books": [rows[0]["book"]]}, headers=ORIGIN).json()
    assert got["moved"] == 1 and (books / "Ann Bee" / "Some Book" / "Some Book.pdf").is_file() and client.get("/plack/care/files").json()["items"] == []
    assert client.post(f"/plack/care/undo/{got['change']}", headers=ORIGIN).status_code == 200
    assert (books / "Some Book" / "Some Book.pdf").is_file() and not (books / "Ann Bee").exists()
