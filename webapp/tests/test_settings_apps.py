"""The settings pages of Documents, Atlas and Captures (Settings > Modules) and of Feeds (Settings > Core): they open, they save, and what
they save is what new documents and new feeds start from."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src import db as store, feeds, modules
from src.texign import settings as texign_settings
from tests.test_feeds import RSS, db as feeds_db, fake

OPML = b"""<?xml version="1.0"?><opml version="2.0"><head><title>t</title></head><body>
<outline text="Tech" type="rss" xmlUrl="https://tech.example/feed.xml"/><outline text="Gone" type="rss" xmlUrl="https://gone.example/feed.xml"/></body></opml>"""


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    monkeypatch.setattr(feeds, "http_get", fake({"https://tech.example/feed.xml": RSS}))
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _conn(client):
    return store.connect(client.app.state.settings.db_path)


def test_each_new_app_has_its_own_settings_page_in_its_group(client):
    for url, words in (("/settings/pdf-engine", ("TeX Live", "Map engine")),
                       ("/settings/pdf-engine/documents", ("New documents", "Colophon", "Cover details", "Each kind starts as")),
                       ("/settings/pdf-engine/maps", ("C: &gt; Maps", "Map builds")),
                       ("/settings/pdf-engine/places", ("The map engine is not installed",)),
                       ("/settings/pdf-engine/builds", ("Documents and notes", "Maps")),
                       ("/settings/web-apps/captures", ("Pictures and videos", "HEIC pictures", "Place names", "Curodav Captures", "Address")),
                       ("/settings/feeds", ("Feeds followed", "Articles kept", "Importance"))):
        page = client.get(url)
        assert page.status_code == 200, url
        assert all(w in page.text for w in words), url
    urls = {k: m.settings_url for k, m in modules.MODULES.items()}
    assert (urls["texign"], urls["atlas"], urls["captures"]) == ("/settings/pdf-engine/documents", "/settings/pdf-engine/maps", "/settings/web-apps/captures")
    for old, new in (("/settings/documents", "/settings/pdf-engine/documents"), ("/settings/atlas", "/settings/pdf-engine/maps"),
                     ("/settings/documents/themes", "/settings/pdf-engine/themes"), ("/settings/documents/cover", "/settings/pdf-engine/documents/cover"),
                     ("/atlas/builds", "/settings/pdf-engine/builds#maps"), ("/settings/captures", "/settings/web-apps/captures")):
        assert client.get(old, follow_redirects=False).headers["location"] == new, old
    assert "/settings/modules" not in urls.values()  # no module tab falls back on the Modules list


def test_the_pdf_engine_is_its_own_page_on_the_settings_home(client, monkeypatch):
    from src import header_views

    monkeypatch.setattr(modules, "enabled_keys", lambda: {"texign", "atlas", "notebook"})
    assert "/settings/pdf-engine" not in [u for _, u in modules.settings_items()]  # not a tab under Modules
    names = [g["name"] for g in header_views.current_settings_groups()]
    assert names[names.index("Modules") + 1:names.index("Modules") + 3] == ["Web apps", "PDF engine"]
    assert "/settings/pdf-engine" in client.get("/settings").text
    views = [u for _, u in header_views.pdf_engine_group()["items"]]
    assert views == ["/settings/pdf-engine", "/settings/pdf-engine/documents", "/settings/pdf-engine/themes", "/settings/pdf-engine/maps",
                     "/settings/pdf-engine/places", "/settings/pdf-engine/builds"]


def test_a_document_choice_is_saved_and_refused_when_unknown(client):
    done = client.post("/settings/pdf-engine/documents", data={"lang": "en", "colophon": "1"}, follow_redirects=False)
    assert done.headers["location"] == "/settings/pdf-engine/documents"
    with _conn(client) as conn:
        chosen = texign_settings.get(conn)
    assert (chosen["lang"], chosen["colophon"]) == ("en", "1")
    refused = client.post("/settings/pdf-engine/documents", data={"cover": "golden"}, follow_redirects=False)
    assert "error=" in refused.headers["location"]


def test_notebook_settings_point_to_documents_for_the_document_choices(client):
    page = client.get("/settings/notebook").text
    assert "/settings/pdf-engine/documents#new" in page and "export-lang-form" not in page


def test_new_feeds_start_from_the_settings(client):
    assert client.post("/settings/feeds/new", data={"keep_limit": "500"}, follow_redirects=False).status_code == 303
    assert client.post("/settings/feeds/new", data={"importance": "high"}, follow_redirects=False).status_code == 303
    assert "error=" in client.post("/settings/feeds/new", data={"importance": "urgent"}, follow_redirects=False).headers["location"]
    made = client.post("/explorer/feeds/new", data={"kind": "feed", "url": "https://tech.example/feed.xml"}, headers={"X-Requested-With": "fetch"})
    assert made.status_code == 201
    with _conn(client) as conn:
        source = feeds.get_source(conn, made.json()["uid"])
    assert (source["keep_limit"], source["importance"]) == (500, "high")


def test_opml_imports_through_a_window_and_exports_as_a_download(client):
    assert client.get("/settings/feeds/import").status_code == 200
    done = client.post("/settings/feeds/import", files={"file": ("feeds.opml", OPML, "text/x-opml")}, follow_redirects=False)
    assert "1%20feed%20added%2C%201%20skipped" in done.headers["location"]
    out = client.get("/settings/feeds/export.opml")
    assert out.status_code == 200 and "attachment" in out.headers["content-disposition"] and b"tech.example/feed.xml" in out.content


def test_new_defaults_fall_back_when_the_database_has_only_feed_tables():
    assert feeds.new_defaults(feeds_db()) == feeds.NEW_DEFAULTS
