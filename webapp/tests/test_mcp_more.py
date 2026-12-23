"""The AI connector reaches finance, feeds, habits, music, files and pictures under their own scopes, and search finds them by name."""

from __future__ import annotations

from src import api_service, db, feeds, files_tree, finance, mcp_server, tags
from tests.test_api_access import _conn, app_client  # noqa: F401


def _call(conn, name, args, scopes):
    got = mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}, {"uid": "t1", "scopes": scopes})
    return got["result"]


def _names(conn, scopes):
    return {t["name"] for t in mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"uid": "t1", "scopes": scopes})["result"]["tools"]}


def test_each_area_shows_its_tools_only_with_its_scope(app_client):
    with _conn(app_client) as conn:
        plain = _names(conn, "read:notes")
        assert not {"list_transactions", "list_articles", "list_habits", "list_folder", "list_pictures", "save_transaction"} & plain
        assert {"finance_overview", "list_transactions", "save_transaction"} <= _names(conn, "write:finance")
        assert {"list_articles", "mark_article", "follow_feed", "save_link"} <= _names(conn, "write:feeds")
        assert {"list_habits", "log_habit"} <= _names(conn, "write:calendar")
        assert {"list_folder", "read_text_file"} <= _names(conn, "read:files")
        assert not any("delete" in n for n in _names(conn, "write:finance write:feeds write:calendar write:media write:files"))


def test_money_is_listed_and_added_in_minor_units(app_client):
    with _conn(app_client) as conn:
        bank = finance.save_account(conn, {"name": "Bank", "abbreviation": "", "type": "bank", "currency": "RON", "opening_balance": 0, "opening_date": "2026-01-01"})
        tags.add_tag(conn, "food")
        made = _call(conn, "save_transaction", {"date": "2026-02-03", "type": "expense", "amount": 1250, "account_uid": bank, "description": "Lunch at Ana's",
                                                "tags": ["food"]}, "write:finance")["structuredContent"]
        assert made["amount"] == 1250 and made["tags"] == ["food"]
        listed = _call(conn, "list_transactions", {"q": "lunch"}, "read:finance")["structuredContent"]["items"]
        assert [t["uid"] for t in listed] == [made["uid"]]
        assert _call(conn, "save_transaction", {"date": "2026-02-03", "type": "expense", "amount": -5, "account_uid": bank}, "write:finance")["isError"]
        hits = api_service.search(conn, "lunch", api_service.kinds_for({"scopes": "read:finance"}))
        assert [(h["kind"], h["uid"]) for h in hits] == [("transaction", made["uid"])]


def test_links_are_saved_and_found_and_feeds_errors_read_as_tool_errors(app_client):
    with _conn(app_client) as conn:
        saved = _call(conn, "save_link", {"url": "https://example.org/atlas", "title": "Atlas of the Cold War", "keywords": ["history"]}, "write:feeds")
        uid = saved["structuredContent"]["uid"]
        assert [k["uid"] for k in _call(conn, "list_links", {"q": "atlas"}, "read:feeds")["structuredContent"]["items"]] == [uid]
        assert _call(conn, "save_link", {"url": "not an address"}, "write:feeds")["isError"]
        assert _call(conn, "mark_article", {"uid": "nope", "read": True}, "write:feeds")["isError"]
        assert _call(conn, "list_articles", {}, "read:feeds")["structuredContent"]["items"] == []
        assert [h["kind"] for h in api_service.search(conn, "atlas", api_service.kinds_for({"scopes": "read:feeds"}))] == ["link"]
        assert feeds.list_links(conn)[0]["keywords"] == ["history"]


def test_a_habit_day_is_logged_for_today(app_client):
    with _conn(app_client) as conn:
        db.upsert_task(conn, {"uid": "h1", "title": "Water", "description": "", "status": "active", "is_habit": 1, "recurrence": "FREQ=DAILY",
                              "created_at": "2026-01-01T00:00:00+00:00"})
        logged = _call(conn, "log_habit", {"uid": "h1", "value": 1}, "write:calendar")["structuredContent"]
        assert logged["done_today"]
        assert [h["uid"] for h in _call(conn, "list_habits", {}, "read:calendar")["structuredContent"]["items"]] == ["h1"]


def test_text_files_are_read_and_other_files_refused(app_client):
    with _conn(app_client) as conn:
        root = files_tree.root_for(conn)
        (root / "Collections" / "Notes" / "Notes").mkdir(parents=True, exist_ok=True)
        (root / "Collections" / "Notes" / "Notes" / "plan.md").write_text("# Plan\n\nRead Hobsbawm.")
        (root / "Collections" / "Notes" / "Notes" / "photo.jpg").write_bytes(b"\xff\xd8")
        names = [i["name"] for i in _call(conn, "list_folder", {"path": "Collections/Notes/Notes"}, "read:files")["structuredContent"]["items"]]
        assert sorted(names) == ["photo.jpg", "plan.md"]
        assert "Hobsbawm" in _call(conn, "read_text_file", {"path": "Collections/Notes/Notes/plan.md"}, "read:files")["structuredContent"]["text"]
        assert _call(conn, "read_text_file", {"path": "Collections/Notes/Notes/photo.jpg"}, "read:files")["isError"]
        assert _call(conn, "read_text_file", {"path": "../../etc/passwd"}, "read:files")["isError"]
        hits = api_service.search(conn, "plan", api_service.kinds_for({"scopes": "read:files"}))
        assert [(h["kind"], h["uid"]) for h in hits] == [("file", "Collections/Notes/Notes/plan.md")]


def test_pictures_and_music_answer_even_when_empty(app_client):
    with _conn(app_client) as conn:
        assert _call(conn, "list_pictures", {}, "read:images")["structuredContent"]["items"] == []
        assert _call(conn, "list_picture_albums", {}, "read:images")["structuredContent"]["items"] == []
        assert api_service.search(conn, "anything", ["song", "picture"]) == []


def test_songs_are_found_and_added_to_a_playlist_once(app_client):
    from src import music_listening
    with _conn(app_client) as conn:
        for i, title in enumerate(("Bella ciao", "Bandiera rossa"), 1):
            conn.execute("INSERT INTO music_tracks (id, path, title, artist, album, added_at) VALUES (?, ?, ?, 'Coro', 'Canti', '2026-01-01')",
                         (i, f"/music/Coro/{title}.mp3", title))
        conn.commit()
        hits = api_service.search(conn, "bella", api_service.kinds_for({"scopes": "read:media"}))
        assert [(h["kind"], h["uid"]) for h in hits] == [("song", conn.execute("SELECT uid FROM music_tracks WHERE id = 1").fetchone()[0])]
        uid = music_listening.save_playlist(conn, {"name": "Partisans"})
        assert _call(conn, "add_to_playlist", {"playlist_uid": uid, "song_ids": [1, 2]}, "write:media")["structuredContent"]["count"] == 2
        again = _call(conn, "add_to_playlist", {"playlist_uid": uid, "song_ids": [hits[0]["uid"]]}, "write:media")
        again = again["structuredContent"]
        assert again["count"] == 2
        listed = _call(conn, "list_playlists", {}, "read:media")["structuredContent"]["items"]
        assert [s["title"] for s in listed[0]["songs"]] == ["Bella ciao", "Bandiera rossa"]
        assert not _call(conn, "listening_stats", {"range": "week"}, "read:media").get("isError")
