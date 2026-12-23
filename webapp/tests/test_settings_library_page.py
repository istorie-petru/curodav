"""Settings > Web apps > Plack (the old Settings > Library) holds its own settings on the page: the reader, word lookups, ratings and Find details save from their rows."""

import json

from starlette.testclient import TestClient

from src import book_reader, db, main


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "library")
    return TestClient(main.create_app(), base_url="http://127.0.0.1", follow_redirects=False)


def test_the_page_saves_each_row_and_the_old_windows_lead_to_it(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as c:
        assert c.get("/settings/library?view=find").headers["location"] == "/settings/web-apps/plack?view=find"
        page = c.get("/settings/web-apps/plack").text
        assert 'id="ratings"' in page and "view=reader" in page and "view=lookups" in page and "view=find" in page
        assert 'id="reader"' in c.get("/settings/web-apps/plack?view=reader").text and 'id="lookups"' in c.get("/settings/web-apps/plack?view=lookups").text
        assert 'id="find-details"' in c.get("/settings/web-apps/plack?view=find").text
        c.post("/settings/library/reader", data={"reader_font": "serif"})
        c.post("/settings/library/reader-switch", data={"key": "justify"})
        c.post("/settings/library/scale", data={"scale": "points10"})
        with db.connect(tmp_path / "c.sqlite") as conn:
            reader = book_reader.settings(conn)
            assert reader["font"] == "serif" and reader["justify"] == "off" and reader["font_size"] == "100"
            assert db.rating_scale(conn) == "points10"
        assert c.get("/settings/library/reader").headers["location"] == "/settings/web-apps/plack#reader"
        assert c.get("/settings/library/sources/tmdb/edit").headers["location"] == "/settings/web-apps/plack#find-details"
        assert c.get("/settings/library/maintenance").status_code == 200
        assert c.get("/settings/library/nonsense").status_code == 404


def test_the_add_window_sends_a_file_first_and_adds_one_entry_from_it(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        fetch = {"X-Requested-With": "fetch"}
        read = client.post("/library/new/file", files={"file": ("Orwell - Animal Farm.txt", b"Text.")}, headers=fetch).json()
        assert read["title"] and read["token"]
        body = {"chosen": json.dumps({"title": "Animal Farm", "authors": ["George Orwell"]}), "kind": "book", "token": read["token"]}
        uid = client.post("/library/new", data=body, headers=fetch).json()["uid"]
        page = client.get(f"/library/{uid}").text
        assert "Animal Farm" in page and "Orwell" in page and ".txt" in page
        again = client.post("/library/new", data=body, headers=fetch)
        assert again.status_code == 422 and "Upload it again" in again.text  # one file, one entry


def test_a_file_left_in_the_add_window_is_forgotten(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        fetch = {"X-Requested-With": "fetch"}
        token = client.post("/library/new/file", files={"file": ("Orwell - Animal Farm.txt", b"Text.")}, headers=fetch).json()["token"]
        assert client.post("/library/new/drop", data={"token": token}, headers=fetch).status_code == 200
        assert client.post("/library/new", data={"chosen": '{"title": "x"}', "token": token}, headers=fetch).status_code == 422
