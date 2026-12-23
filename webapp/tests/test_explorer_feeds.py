"""The Feeds folder of the explorer: the sources and links as .rss and .link files, their window, adding and in-place edits."""

from __future__ import annotations

import pytest
from cd_tags import header_search, options, tag
from fastapi.testclient import TestClient

from src import feeds, modules
from tests.test_feeds import RSS, fake


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    monkeypatch.setattr(feeds, "http_get", fake({"https://tech.example/feed.xml": RSS, "https://blog.example/a": b"<html><title>A page</title></html>"}))
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def test_feeds_has_its_own_page(client):
    page = client.get("/feeds").text
    assert "Unread" in page and "Links" in page and 'data-tab="feeds" class="tab-btn tab-btn-app active"' in page
    assert client.get("/explorer?folder=feeds", follow_redirects=False).headers["location"] == "/feeds"
    assert client.get("/explorer?folder=feeds:links", follow_redirects=False).headers["location"] == "/feeds?show=links"


def test_adding_a_feed_and_a_link_shows_files_that_edit_in_place(client, monkeypatch):
    assert client.get("/explorer/feeds/new?kind=feed").status_code == 200
    made = client.post("/explorer/feeds/new", data={"kind": "feed", "url": "https://tech.example/feed.xml", "keyword": "Tech", "importance": "high"}, headers={"X-Requested-With": "fetch"})
    assert made.status_code == 201
    uid = made.json()["uid"]
    page = client.get("/feeds").text
    assert uid in [o[0] for f in header_search(page)["filters"] if f["name"] == "source" for o in f["options"]]  # the source is a choice in the header's Filters panel
    page = client.get(f"/feeds?source={uid}").text
    assert "Tech Daily" in page and f"/explorer/feeds/view/feed/{uid}" in page  # picked, its window (changes or removes it) is in the header
    assert client.get(f"/explorer/feeds/view/feed/{uid}").status_code == 200
    assert "Keep at most" in client.get(f"/explorer/info?type=feed&uid={uid}").text
    assert client.post(f"/explorer/feed/{uid}/update-field", json={"field": "importance", "value": "low"}).json() == {"ok": True}
    assert client.post(f"/explorer/feed/{uid}/update-field", json={"field": "keep_limit", "value": "abc"}).status_code == 400
    link = client.post("/explorer/feeds/new", data={"kind": "link", "url": "https://blog.example/a", "keyword": "read, later"}, headers={"X-Requested-With": "fetch"})
    assert link.status_code == 201
    assert "A page" in client.get("/feeds", params={"show": "links"}).text
    deleted = client.post("/explorer/delete", json={"items": [{"type": "feed", "uid": uid}, {"type": "link", "uid": link.json()["uid"]}]}).json()
    assert deleted["deleted"] == 2


def test_a_bad_address_is_refused_in_the_window(client):
    refused = client.post("/explorer/feeds/new", data={"kind": "link", "url": "", "keyword": ""}, headers={"X-Requested-With": "fetch"})
    assert refused.status_code in (400, 422)


def test_the_add_window_names_groups_and_keeps_a_new_feed(client):
    window = client.get("/explorer/feeds/new?kind=feed").text
    assert "allow-new" in tag(window, "cd-choice", name="keyword") and tag(window, "cd-choice", name="keep_limit") and tag(window, "cd-choice", name="importance", mode="single")
    made = client.post("/explorer/feeds/new", data={"kind": "feed", "url": "https://tech.example/feed.xml", "title": "My tech", "keyword": "",
                                                    "keyword_new": "News", "importance": "low", "keep_limit": "500"}, headers={"X-Requested-With": "fetch"})
    assert made.status_code == 201
    page = client.get(f"/explorer/info?type=feed&uid={made.json()['uid']}").text
    assert "My tech" in page and "News" in page and "500" in page
    assert "News" in options(tag(client.get("/explorer/feeds/new?kind=feed").text, "cd-choice", name="keyword")).values()  # the next feed can pick the keyword
    link = client.post("/explorer/feeds/new", data={"kind": "link", "url": "https://blog.example/a", "title": "Own title", "keywords": ["read", ""],
                                                    "note": "for later"}, headers={"X-Requested-With": "fetch"})
    assert link.status_code == 201
    view = client.get(f"/explorer/feeds/view/link/{link.json()['uid']}").text
    assert "Own title" in view and "for later" in view and "read" in view
