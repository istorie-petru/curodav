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


def test_an_author_page_asks_open_library_for_more(client, monkeypatch):
    from src import media_metadata

    asked = []
    monkeypatch.setattr(media_metadata, "_json", lambda url, *a, **k: asked.append(url) or {"docs": [{"key": "/works/1", "title": "Baudolino", "author_name": ["Umberto Eco"], "subject": ["Historical fiction"]}]})
    got = client.get("/plack/data/author", params={"name": "Umberto Eco"}).json()
    assert got["items"][0]["title"] == "Baudolino" and "author=Umberto+Eco" in asked[0]
