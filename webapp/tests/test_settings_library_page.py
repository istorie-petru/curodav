"""Settings > Web apps > Plack (the old Settings > Library) holds its own settings on the page: the reader, word lookups, ratings and Find details save from their rows."""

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
