"""Pineart's links live in Feeds (plan-pineart-links-into-feeds-2026-12-06.md): the migration and the Pineart view of them."""

from __future__ import annotations

import json
import sqlite3

from src import art_links, feeds, migrations_feeds


def _db(old: list[tuple] | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT)")
    # The table as it was before 6.1.1 (no cover, position or origin).
    conn.execute("CREATE TABLE feed_links (uid TEXT PRIMARY KEY, url TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', keywords TEXT NOT NULL DEFAULT '', "
                 "note TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT NOT NULL DEFAULT '')")
    conn.execute("CREATE TABLE art_links (uid TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', "
                 "group_name TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0, cover TEXT NOT NULL DEFAULT '')")
    conn.executemany("INSERT INTO art_links (uid, title, url, description, group_name, icon, position, cover) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", old or [])
    return conn


OLD = [("a", "Shop", "https://www.shop.example/me/", "My prints", "Shops", "store", 1, "pic1"),
       ("b", "Adult site", "https://adult.example/", "", "NSFW art", "", 2, ""),
       ("c", "No group", "https://plain.example/", "", "", "", 3, "")]


def test_the_links_move_with_their_uid_group_note_and_cover_and_the_old_table_stays():
    conn = _db(OLD)
    migrations_feeds.pineart_links(conn)
    got = {l["uid"]: l for l in feeds.list_links(conn)}
    assert set(got) == {"a", "b", "c"}
    assert (got["a"]["keywords"], got["a"]["note"], got["a"]["cover"], got["a"]["position"]) == (["Shops", "Pineart"], "My prints", "pic1", 1)
    assert got["b"]["keywords"] == ["NSFW art", "NSFW", "Pineart"] and got["c"]["keywords"] == ["Pineart"]
    assert conn.execute("SELECT COUNT(*) FROM art_links").fetchone()[0] == 3
    assert json.loads(conn.execute("SELECT value FROM app_meta WHERE key = 'pineart_links_moved'").fetchone()[0]) == {"moved": 3, "merged": 0, "total": 3}


def test_running_it_twice_changes_nothing_and_keeps_edits_made_in_feeds():
    conn = _db(OLD)
    migrations_feeds.pineart_links(conn)
    feeds.save_link(conn, uid="a", fields={"note": "Changed here"})
    feeds.delete_link(conn, "c")
    migrations_feeds.pineart_links(conn)
    got = {l["uid"]: l for l in feeds.list_links(conn)}
    assert set(got) == {"a", "b"} and got["a"]["note"] == "Changed here"
    assert conn.execute("SELECT COUNT(*) FROM feed_links").fetchone()[0] == 3  # the deleted one is not made again
    assert json.loads(conn.execute("SELECT value FROM app_meta WHERE key = 'pineart_links_moved'").fetchone()[0])["moved"] == 3


def test_the_same_address_in_feeds_takes_the_keywords_cover_and_note_instead_of_a_second_row():
    conn = _db(OLD)
    migrations_feeds.pineart_links(conn)  # adds the columns
    conn.execute("DELETE FROM feed_links")
    conn.execute("INSERT INTO feed_links (uid, url, title, keywords, note, created_at, updated_at) VALUES ('f', 'http://shop.example/me', 'Mine', 'Tools', '', '2026-12-01T10:00:00', '2026-12-01T10:00:00')")
    migrations_feeds.pineart_links(conn)
    got = {l["uid"]: l for l in feeds.list_links(conn)}
    assert set(got) == {"f", "b", "c"}
    assert (got["f"]["keywords"], got["f"]["note"], got["f"]["cover"], got["f"]["title"]) == (["Tools", "Shops", "Pineart"], "My prints", "pic1", "Mine")


def test_a_database_without_pineart_only_gets_the_columns():
    conn = _db()
    conn.execute("DROP TABLE art_links")
    migrations_feeds.pineart_links(conn)
    assert {"cover", "position", "origin_uid"} <= {r[1] for r in conn.execute("PRAGMA table_info(feed_links)")}
    assert conn.execute("SELECT * FROM app_meta").fetchall() == []


def test_the_pineart_shape_groups_by_keyword_and_shows_nsfw_to_clients_that_only_know_groups():
    assert art_links.group_of(["Pineart", "Shops"]) == "Shops" and art_links.group_of(["Pineart"]) == ""
    link = {"uid": "x", "title": "T", "url": "https://x.example", "note": "N", "cover": "", "keywords": ["Shops", "NSFW", "Pineart"]}
    got = art_links.payload(link)
    assert (got["group_name"], got["nsfw"], got["description"]) == ("Shops NSFW", True, "N")
    assert art_links.payload({**link, "keywords": ["Pineart"]})["group_name"] == ""
    assert art_links.payload({**link, "keywords": ["NSFW", "Pineart"]})["group_name"] == "NSFW"


def test_saving_from_a_pineart_page_replaces_the_group_and_leaves_other_keywords():
    kept = ["Shops", "Business", "Pineart"]
    assert art_links.keywords_for(kept, {"group_name": "Portfolios"}) == ["Portfolios", "Business", "Pineart"]
    assert art_links.keywords_for(kept, {"title": "x"}) == kept
    assert art_links.keywords_for(kept, {"group_name": ""}) == ["Business", "Pineart"]
    assert art_links.keywords_for([], {"group_name": "Shops"}) == ["Shops", "Pineart"]
    assert art_links.keywords_for([], {"group_name": "Adult nsfw"}) == ["Adult nsfw", "NSFW", "Pineart"]
    shown = art_links.shown_group(["Shops", "NSFW", "Pineart"])  # what the page sends back unchanged
    assert art_links.keywords_for(["Shops", "NSFW", "Pineart"], {"group_name": shown}) == ["Shops", "NSFW", "Pineart"]


def test_the_pineart_list_holds_only_links_with_the_keyword_and_keeps_their_order():
    conn = _db()
    migrations_feeds.pineart_links(conn)
    for url, words, position in (("https://a.example", ["Pineart"], 2), ("https://b.example", ["Pineart"], 1), ("https://c.example", ["Other"], 0)):
        link = feeds.save_link(conn, fields={"url": url, "title": url, "keywords": words}, trusted=True)
        conn.execute("UPDATE feed_links SET position = ? WHERE uid = ?", (position, link["uid"]))
    shown = feeds.list_links(conn, keyword="pineart", by_position=True)
    assert [l["url"] for l in shown] == ["https://b.example", "https://a.example"]


def test_a_link_is_marked_and_unmarked_nsfw_from_its_pineart_group():
    marked = art_links.keywords_for(["Shops", "Pineart"], {"group_name": "Shops NSFW"})
    assert marked == ["Shops NSFW", "NSFW", "Pineart"] and art_links.payload({"uid": "x", "title": "", "url": "", "note": "", "cover": "", "keywords": marked})["nsfw"]
    assert art_links.keywords_for(marked, {"group_name": "Shops"}) == ["Shops", "Pineart"]
    from_feeds = ["Art", "NSFW", "Pineart", "prints"]
    assert art_links.keywords_for(from_feeds, {"group_name": art_links.shown_group(from_feeds), "title": "x"}) == from_feeds


def test_nsfw_links_stay_out_of_feeds_search_and_the_api_even_when_named():
    conn = _db(OLD)
    migrations_feeds.pineart_links(conn)
    conn.execute("CREATE TABLE art_tags (name TEXT PRIMARY KEY, sensitive INTEGER NOT NULL DEFAULT 0)")
    conn.execute("INSERT INTO art_tags (name, sensitive) VALUES ('Lewd', 1), ('Shops', 0)")
    feeds.save_link(conn, fields={"url": "https://other.example/", "title": "Other", "keywords": ["lewd"]})
    assert {l["uid"] for l in feeds.list_links(conn, sensitive=False)} == {"a", "c"}
    assert feeds.list_links(conn, q="nsfw", sensitive=False) == [] and feeds.list_links(conn, keyword="NSFW", sensitive=False) == []
    assert len(feeds.list_links(conn)) == 4  # Pineart's NSFW mode and lookups by uid still see them
    assert "b" in {l["uid"] for l in feeds.list_links(conn, keyword=art_links.MARK, by_position=True)}
