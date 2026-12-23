"""Feeds and saved links: reading feeds, finding them, fetching on a schedule, and the /api/v1 routes of the Feeds app."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import httpx
import pytest

from src import feed_parse, feeds
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401

RSS = b"""<?xml version="1.0"?><rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>Tech Daily</title><link>https://tech.example/</link>
<item><title>Nvidia CEO returns</title><link>/a1</link><guid>a1</guid><pubDate>Sat, 05 Dec 2026 10:00:00 +0000</pubDate><dc:creator>Ann</dc:creator>
<description>&lt;p&gt;The chip maker &lt;b&gt;said&lt;/b&gt; today.&lt;/p&gt;</description></item>
<item><title>Second</title><link>/a2</link><guid>a2</guid><pubDate>Fri, 04 Dec 2026 10:00:00 +0000</pubDate></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title><link href="https://blog.example/"/><entry><id>x1</id><title>Hello</title>
<link rel="alternate" href="https://blog.example/x1"/><updated>2026-12-05T08:00:00Z</updated><summary>Short text</summary><author><name>Bo</name></author></entry></feed>"""
PAGE = b'<html><head><title>Tech Daily home</title><meta name="description" content="News about chips"><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head></html>'


def fake(routes: dict[str, bytes]):
    calls: list[tuple[str, dict]] = []

    def get(url: str, headers: dict):
        calls.append((url, headers))
        if url in routes:
            body = routes[url]
            return 200, body, {"etag": '"v1"'}, url
        return 404, b"", {}, url
    get.calls = calls  # type: ignore[attr-defined]
    return get


def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    from src import migrations_feeds
    migrations_feeds.feed_tables(conn)
    return conn


def test_rss_and_atom_read_into_items():
    rss = feed_parse.parse(RSS, "https://tech.example/feed.xml")
    assert (rss.title, rss.site_url) == ("Tech Daily", "https://tech.example/")
    first = rss.items[0]
    assert (first.title, first.link, first.author, first.published) == ("Nvidia CEO returns", "https://tech.example/a1", "Ann", "2026-12-05T10:00:00")
    assert first.summary == "The chip maker said today."
    atom = feed_parse.parse(ATOM)
    assert (atom.items[0].guid, atom.items[0].author, atom.items[0].published) == ("x1", "Bo", "2026-12-05T08:00:00")


def test_a_page_is_not_a_feed_and_entities_are_refused():
    for bad in (b"<html><body>hi</body></html>", b"not xml", b'<!DOCTYPE r [<!ENTITY a "b">]><rss><channel/></rss>'):
        try:
            feed_parse.parse(bad)
        except feed_parse.FeedError:
            continue
        raise AssertionError("accepted " + bad[:20].decode())


def test_a_feed_is_found_from_its_page_or_a_usual_place():
    get = fake({"https://tech.example/": PAGE, "https://tech.example/feed.xml": RSS})
    assert feeds.find_feed("tech.example/", lambda u, h: get(u.replace("http://", "https://"), h))[0] == "https://tech.example/feed.xml"
    guess = fake({"https://x.example/": b"<html></html>", "https://x.example/rss": ATOM})
    assert feeds.find_feed("https://x.example/", guess)[0] == "https://x.example/rss"
    try:
        feeds.find_feed("https://none.example/", fake({"https://none.example/": b"<html></html>"}))
    except feeds.FeedsError as exc:
        assert exc.code == "invalid"


def test_adding_keeps_options_and_marks_the_old_read():
    conn = db()
    get = fake({"https://tech.example/feed.xml": RSS})
    src = feeds.add_source(conn, "https://tech.example/feed.xml", {"keyword": "Tech", "importance": "high", "keep_limit": 50}, get)
    assert (src["title"], src["keyword"], src["importance"], src["keep_limit"]) == ("Tech Daily", "Tech", "high", 50)
    assert src["unread"] == 2  # both are among the newest five
    listed = feeds.list_items(conn, state="unread")["items"]
    assert [i["title"] for i in listed] == ["Nvidia CEO returns", "Second"] and listed[0]["keyword"] == "Tech"
    try:
        feeds.add_source(conn, "https://tech.example/feed.xml", {}, get)
    except feeds.FeedsError as exc:
        assert exc.code == "conflict"


def test_refresh_is_conditional_adds_only_new_and_trims_to_the_limit():
    conn = db()
    get = fake({"https://tech.example/feed.xml": RSS})
    src = feeds.add_source(conn, "https://tech.example/feed.xml", {}, get)
    assert feeds.refresh_source(conn, src["uid"], get) == 0
    assert feeds.refresh_source(conn, src["uid"], get) == 0
    assert get.calls[-1][1] == {"If-None-Match": '"v1"'}
    newer = RSS.replace(b"</channel>", b"<item><title>Third</title><guid>a3</guid><pubDate>Sun, 06 Dec 2026 10:00:00 +0000</pubDate></item></channel>")
    get2 = fake({"https://tech.example/feed.xml": newer})
    assert feeds.refresh_source(conn, src["uid"], get2) == 1
    feeds.mark_item(conn, feeds.list_items(conn)["items"][2]["uid"], {"starred": True})
    feeds.change_source(conn, src["uid"], {"keep_limit": 10})
    conn.execute("UPDATE feed_sources SET keep_limit = 1")
    feeds._trim(conn, src["uid"])
    assert sorted(i["title"] for i in feeds.list_items(conn)["items"]) == ["Second", "Third"]  # the newest and the starred one


def test_a_failing_feed_waits_longer_and_says_why():
    conn = db()
    src = feeds.add_source(conn, "https://tech.example/feed.xml", {}, fake({"https://tech.example/feed.xml": RSS}))
    broken = fake({})
    feeds.refresh_source(conn, src["uid"], broken)
    feeds.refresh_source(conn, src["uid"], broken)
    row = feeds.get_source(conn, src["uid"])
    assert row["failures"] == 2 and "404" in row["last_error"]
    assert feed_parse.interval_minutes(["2026-12-05T10:00:00", "2026-12-05T08:00:00"], 0) == 60
    assert feed_parse.interval_minutes(["2026-12-05T10:00:00", "2026-12-05T08:00:00"], 2) == 240
    assert feed_parse.interval_minutes([], 0) == 360 and feed_parse.interval_minutes([], 9) == 1440


def test_links_take_a_title_and_lines_from_the_page_and_keep_keywords():
    conn = db()
    get = fake({"https://tech.example/": PAGE})
    link = feeds.save_link(conn, fields={"url": "https://tech.example/", "keywords": ["chips", "News", "chips"]}, get=get)
    assert (link["title"], link["summary"], link["keywords"]) == ("Tech Daily home", "News about chips", ["chips", "News"])
    changed = feeds.save_link(conn, uid=link["uid"], fields={"note": "read later"}, get=get)
    assert changed["note"] == "read later" and changed["title"] == "Tech Daily home"
    assert [l["uid"] for l in feeds.list_links(conn, "chips")] == [link["uid"]]
    for bad in ({"url": "ftp://x"}, {"url": "javascript:alert(1)"}, {}):
        try:
            feeds.save_link(conn, fields=bad, get=get)
        except feeds.FeedsError as exc:
            assert exc.code == "invalid"
    feeds.delete_link(conn, link["uid"])
    assert feeds.list_links(conn) == []


def test_opml_round_trips_with_folders_as_keywords():
    conn = db()
    feeds.add_source(conn, "https://tech.example/feed.xml", {"keyword": "Tech"}, fake({"https://tech.example/feed.xml": RSS}))
    data = feeds.export_opml(conn)
    read = feed_parse.opml_read(data)
    assert read == [{"title": "Tech Daily", "url": "https://tech.example/feed.xml", "keyword": "Tech"}]
    conn2 = db()
    out = feeds.import_opml(conn2, data, fake({"https://tech.example/feed.xml": RSS}))
    assert out["added"] == 1 and feeds.list_sources(conn2)[0]["keyword"] == "Tech"


def test_the_routes_need_the_feeds_scopes(app_client):
    read = _bearer(_personal_token(app_client, "read:feeds")[1])
    write = _bearer(_personal_token(app_client, "write:feeds")[1])
    other = _bearer(_personal_token(app_client, "read:calendar")[1])
    assert app_client.get("/api/v1/feeds", headers=other).status_code == 403
    assert app_client.get("/api/v1/feeds", headers=read).json() == {"items": []}
    assert app_client.post("/api/v1/links", json={"url": "https://a.example", "title": "A"}, headers=read).status_code == 403
    made = app_client.post("/api/v1/links", json={"url": "https://a.example/", "title": "A", "keywords": ["x"]}, headers=write)
    assert made.status_code == 201 and made.json()["keywords"] == ["x"]
    assert app_client.get("/api/v1/links?q=x", headers=read).json()["items"][0]["title"] == "A"
    assert app_client.get("/api/v1/feeds/items?state=bogus", headers=read).status_code == 422
    assert app_client.patch("/api/v1/feeds/items/nope", json={"read": True}, headers=write).status_code == 404
    assert app_client.delete(f"/api/v1/links/{made.json()['uid']}", headers=write).json()["deleted"]


def test_the_feeds_app_token_holds_only_feed_scopes():
    from src import access_tokens
    assert access_tokens.APPS["feeds"]["scopes"] == "read:feeds write:feeds"
    assert "read:feeds" in access_tokens.normal_scopes("write:feeds").split()


def test_a_site_that_does_not_answer_is_refused_calmly_and_an_import_goes_on():
    def get(url: str, headers: dict):
        raise httpx.ConnectError("no route")

    with pytest.raises(feeds.FeedsError, match="did not answer"):
        feeds.add_source(db(), "https://away.example/feed.xml", {}, get)
    opml = b'<opml><body><outline text="Away" xmlUrl="https://away.example/feed.xml"/></body></opml>'
    assert feeds.import_opml(db(), opml, get) == {"added": 0, "skipped": ["Away: The address did not answer"]}
