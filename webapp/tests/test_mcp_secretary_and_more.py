"""5.9.0 connector additions: the day at a glance, time allocations, server info, backup status, more Finance, Plack and Sound tools,
Plack names for the Library's tools (old names still answer), and a tool's own failure read as a tool error and written to Logs."""

from __future__ import annotations

import logging
from dataclasses import replace

from src import api_media, clock, db, finance, mcp_server, plack_collections, release, tags
from tests.test_api_access import _conn, app_client  # noqa: F401

DAY = "2026-12-21"


def _rpc(conn, method, params=None, scopes="read", settings=None):
    message = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return mcp_server.handle(conn, message, {"uid": "t1", "name": "Claude", "scopes": scopes}, settings)


def _call(conn, name, args, scopes, settings=None):
    return _rpc(conn, "tools/call", {"name": name, "arguments": args}, scopes, settings)["result"]


def test_the_server_tells_its_real_version_apps_and_permissions(app_client):
    with _conn(app_client) as conn:
        assert _rpc(conn, "initialize", {"protocolVersion": "2025-11-25"})["result"]["serverInfo"]["version"] == release.VERSION
        info = _call(conn, "server_info", {}, "read:notes read:calendar")["structuredContent"]
        assert info["version"] == release.VERSION and info["apps_on"]
        assert {"read:notes", "read:calendar"} <= set(info["scopes"]) and "write:notes" not in info["scopes"]


def test_today_gathers_events_tasks_and_time_set_aside(app_client, monkeypatch):
    from datetime import date

    monkeypatch.setattr(clock, "today", lambda: date(2026, 12, 21))
    with _conn(app_client) as conn:
        for uid, title, due, status in (("t1", "Essay", "2026-12-19", "active"), ("t2", "Slides", "2026-12-21T18:00", "active"),
                                        ("t3", "Novel", None, "in_progress"), ("t4", "Later", "2026-12-30", "active"), ("t5", "Old", "2026-12-01", "done")):
            db.upsert_task(conn, {"uid": uid, "title": title, "description": "", "status": status, "due_at": due, "created_at": "2026-12-01T00:00:00+00:00"})
        db.upsert_event(conn, {"uid": "e1", "title": "Seminar", "description": "", "status": "confirmed", "start_at": "2026-12-21T10:00", "end_at": "2026-12-21T12:00", "all_day": 0,
                               "created_at": "2026-12-01T00:00:00+00:00"})
        conn.commit()
        made = _call(conn, "add_time_allocation", {"kind": "work", "day": DAY, "start": "14:00", "end": "16:00", "aim": "Essay", "tasks": ["t1"]},
                     "write:calendar")["structuredContent"]
        assert (made["kind"], made["aim"], [t["uid"] for t in made["tasks"]]) == ("work", "Essay", ["t1"])
        day = _call(conn, "today", {}, "read:calendar")["structuredContent"]
        assert day["day"] == DAY and day["weekday"] == "Monday"
        assert [e["uid"] for e in day["events"]] == ["e1"]
        assert [(t["uid"], t["late"]) for t in day["tasks_due"]] == [("t1", True), ("t2", False)]
        assert [t["uid"] for t in day["tasks_in_progress"]] == ["t3"]
        assert [(a["kind"], a["start"]) for a in day["time_allocations"]] == [("work", "14:00")]
        assert "academic_next" not in day  # no read:university
        listed = _call(conn, "list_time_allocations", {"start": DAY, "end": "2026-12-22"}, "read:calendar")["structuredContent"]["items"]
        assert [(a["day"], a["start"], a["end"]) for a in listed] == [(DAY, "14:00", "16:00")]
        assert _call(conn, "add_time_allocation", {"kind": "work", "day": DAY, "start": "16:00", "end": "15:00"}, "write:calendar")["isError"]
        assert _call(conn, "list_time_allocations", {"start": DAY, "end": "2027-03-01"}, "read:calendar")["isError"]


def test_backup_status_reads_the_backup_folder_and_changes_nothing(app_client):
    settings = app_client.app.state.settings
    with _conn(app_client) as conn:
        got = _call(conn, "backup_status", {}, "read:notes", settings)
        assert not got.get("isError")
        status = got["structuredContent"]
        assert {"newest", "snapshots", "restore_check", "second_disk", "problems"} <= set(status)
        tools = {t["name"]: t for t in _rpc(conn, "tools/list", scopes="read:notes")["result"]["tools"]}
        assert tools["backup_status"]["annotations"]["readOnlyHint"] is True
        assert not any(n.startswith(("restore_backup", "back_up", "delete")) for n in tools)


def test_more_money_tools(app_client):
    with _conn(app_client) as conn:
        tags.add_tag(conn, "food")
        ron = _call(conn, "add_finance_account", {"name": "Bank", "type": "bank", "currency": "RON", "opening_balance": 10000, "opening_date": "2026-01-01"}, "write:finance")
        eur = _call(conn, "add_finance_account", {"name": "Euro", "type": "savings", "currency": "EUR", "opening_date": "2026-01-01"}, "write:finance")
        ron, eur = ron["structuredContent"]["uid"], eur["structuredContent"]["uid"]
        assert {a["name"] for a in finance.list_accounts(conn)} == {"Bank", "Euro"}
        assert _call(conn, "add_finance_account", {"name": "X", "type": "pocket"}, "write:finance")["isError"]
        moved = _call(conn, "save_transaction", {"date": "2026-02-01", "type": "transfer", "amount": 5000, "to_amount": 1000,
                                                 "account_uid": ron, "to_account_uid": eur}, "write:finance")
        assert not moved.get("isError"), moved
        moved = moved["structuredContent"]
        assert moved["to_amount"] == 1000
        _call(conn, "save_transaction", {"date": "2026-02-03", "type": "expense", "amount": 1250, "account_uid": ron, "tags": ["food"]}, "write:finance")
        limit = _call(conn, "set_spending_limit", {"tag": "food", "amount": 50000, "currency": "RON"}, "write:finance")
        assert not limit.get("isError")
        year = _call(conn, "finance_year", {"year": 2026, "currency": "RON"}, "read:finance")["structuredContent"]
        food = next(t for t in year["tags"] if t["tag"] == "food")
        assert food["amount"] == 1250 and food["limit"] is not None


def test_a_playlist_is_made_with_its_songs(app_client):
    with _conn(app_client) as conn:
        for i, title in enumerate(("Bella ciao", "Bandiera rossa"), 1):
            conn.execute("INSERT INTO music_tracks (id, path, title, artist, album, added_at) VALUES (?, ?, ?, 'Coro', 'Canti', '2026-01-01')",
                         (i, f"/music/Coro/{title}.mp3", title))
        conn.commit()
        made = _call(conn, "new_playlist", {"name": "Partisans", "song_ids": [2, 1, 2, 99]}, "write:media")["structuredContent"]
        assert (made["count"], made["not_found"]) == (2, [99])
        listed = _call(conn, "list_playlists", {}, "read:media")["structuredContent"]["items"]
        assert [(p["name"], [s["title"] for s in p["songs"]]) for p in listed] == [("Partisans", ["Bandiera rossa", "Bella ciao"])]
        assert _call(conn, "new_playlist", {"name": " "}, "write:media")["isError"]


def test_plack_tools_take_plack_names_and_the_old_names_still_answer(app_client):
    with _conn(app_client) as conn:
        uid = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "The Age of Extremes"}}, "write:library")["structuredContent"]["uid"]
        listed = {t["name"] for t in _rpc(conn, "tools/list", scopes="read:notes write:library")["result"]["tools"]}
        assert {"list_plack", "get_plack_item", "plack_save_item", "plack_set_tracking"} <= listed
        assert not {"list_citations", "get_citation", "library_save_entry"} & listed
        old = _call(conn, "get_citation", {"uid": uid}, "read:notes")["structuredContent"]
        assert old["title"] == "The Age of Extremes" == _call(conn, "get_plack_item", {"uid": uid}, "read:notes")["structuredContent"]["title"]
        assert not _call(conn, "library_set_tracking", {"uid": uid, "status": "current"}, "write:library").get("isError")
        shelf = plack_collections.save(conn, {"name": "Hobsbawm"})["uid"]
        smart = plack_collections.save(conn, {"name": "Books", "rules": {"view": "books"}})["uid"]
        added = _call(conn, "add_to_plack_collection", {"collection_uid": shelf, "item_uids": [uid]}, "write:media")["structuredContent"]
        assert added["added"] == 1
        assert _call(conn, "add_to_plack_collection", {"collection_uid": smart, "item_uids": [uid]}, "write:media")["isError"]
        assert _call(conn, "add_to_plack_collection", {"collection_uid": shelf, "item_uids": ["nope"]}, "write:media")["isError"]
        cols = {c["name"]: c for c in _call(conn, "list_plack_collections", {}, "read:media")["structuredContent"]["items"]}
        assert [i["title"] for i in cols["Hobsbawm"]["items"]] == ["The Age of Extremes"] and cols["Books"]["smart"]
        marks = _call(conn, "book_highlights", {"uid": uid}, "read:media")["structuredContent"]
        assert marks == api_media.reading(conn, uid) and marks["highlights"] == []
        assert _call(conn, "book_highlights", {"uid": "nope"}, "read:media")["isError"]


def test_a_tools_own_failure_is_a_tool_error_in_the_logs(app_client, monkeypatch, caplog):
    broken = replace(mcp_server.TOOLS_BY_NAME["server_info"], run=lambda c, a, t: 1 / 0)
    monkeypatch.setitem(mcp_server.TOOLS_BY_NAME, "server_info", broken)
    with _conn(app_client) as conn, caplog.at_level(logging.WARNING):
        got = _call(conn, "server_info", {}, "read:notes")
        assert got["isError"] and "Logs" in got["content"][0]["text"]
        assert _call(conn, "get_note", {"uid": "nope"}, "read:notes")["isError"]
    text = caplog.text
    assert "ZeroDivisionError" in text and "/mcp server_info answered 500" in text and "/mcp get_note answered 404" in text


def test_plack_details_are_edited_and_a_note_is_written_on_an_item(app_client):
    from src import api_service, plack_genres

    with _conn(app_client) as conn:
        uid = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "Age of Extremes"}}, "write:library")["structuredContent"]["uid"]
        genre = plack_genres.genre_list(conn)[0]
        assert genre in _call(conn, "plack_genres", {}, "read:media")["structuredContent"]["genres"]
        got = _call(conn, "plack_edit_details", {"uid": uid, "title": "The Age of Extremes", "authors": ["Eric Hobsbawm"], "year": "1994",
                                                 "series": "Age of", "volume": "4", "genres": [genre], "finished_on": "2026-12-01"}, "write:media")
        item = got["structuredContent"]
        assert (item["title"], item["authors"], item["year"], item["series"], item["genres"], item["finished_on"]) == (
            "The Age of Extremes", ["Eric Hobsbawm"], "1994", "Age of", [genre], "2026-12-01")
        assert _call(conn, "plack_edit_details", {"uid": uid, "title": " "}, "write:media")["isError"]
        assert _call(conn, "plack_edit_details", {"uid": "nope", "year": "1"}, "write:media")["isError"]
        made = _call(conn, "note_on_plack_item", {"uid": uid, "markdown": "Short twentieth century."}, "write:notes")["structuredContent"]
        note = api_service.get_note(conn, made["uid"])
        assert note["title"] == "Notes on The Age of Extremes" and "Short twentieth century." in note["markdown"]
        assert uid in [c["uid"] for c in note["citations"]]
        assert _call(conn, "note_on_plack_item", {"uid": "nope"}, "write:notes")["isError"]


def test_many_items_get_genres_in_one_call_with_a_short_answer(app_client):
    from src import api_history, db, plack_care, plack_genres

    with _conn(app_client) as conn:
        a, b, c, d = (_call(conn, "plack_save_item", {"entry": {"type": "book", "title": t}}, "write:library")["structuredContent"]["uid"]
                      for t in ("Alpha", "Beta", "Gamma", "Delta"))
        g1, g2 = plack_genres.genre_list(conn)[:2]
        db.set_citation_genres(conn, b, [g2])
        plack_care.set_own(conn, [d], True)
        got = _call(conn, "plack_set_genres", {"items": [{"uid": a, "genres": [g1, g2]}, {"uid": b, "genres": [g2]}, {"uid": c, "genres": ["Not a genre"]},
                                                         {"uid": d, "genres": [g1]}, {"uid": "nope", "genres": [g1]}]}, "write:media")
        out = got["structuredContent"]
        assert not got.get("isError")
        assert (out["changed"], out["already_so"], out["locked"]) == (1, 1, [d])
        assert [f["uid"] for f in out["failed"]] == [c, "nope"]
        assert set(out) == {"changed", "already_so", "locked", "failed", "change_uid"}  # counts only, never the items
        assert db.get_citation_raw(conn, a)["genres"] == [g1, g2] and db.get_citation_raw(conn, d)["genres"] == []
        assert _call(conn, "plack_set_genres", {"items": [{"uid": a, "genres": []}]}, "write:media")["structuredContent"]["changed"] == 1
        assert db.get_citation_raw(conn, a)["genres"] == []
        plack_care.undo(conn, api_history.list_changes(conn, 1)[0]["uid"])
        assert db.get_citation_raw(conn, a)["genres"] == [g1, g2]
        assert _call(conn, "plack_set_genres", {"items": []}, "write:media")["isError"]
        assert "error" in _rpc(conn, "tools/call", {"name": "plack_set_genres", "arguments": {"items": [{"uid": a, "genres": [g1]}]}}, "read:media")


GUIDE_NOTE = """Intro with **bold**, *italic*, ~~gone~~, `code`, ==marked==, [red words]{.red}, [under]{.underline}, H~2~O, x^2^.

## Sources

> [!note] Worth knowing
> A callout.

> [!quote|red]
> A red quote.
> -- Hobsbawm

::: timeline dates
- 1914: War
- 1991: End
:::

- [ ] open
- [x] done

| Year | Event |
|---|---|
| 1914 | War |
{widths=30,70}

See [[Other note]], [[Other note#Part|that part]], @[Ana Pop], $[Read chapter 3] and $[Seminar, 2026-12-21].

Cited.[^1] Again.[^2] Elsewhere.[^3] Through.[^4]

[^1]: [@ITEM, 45]
[^2]: [@ITEM, 46] said so.
[^3]: [cf. @SRC, 3]
[^4]: [apud @SRC in @ITEM, 12]
"""


def test_every_form_in_the_note_guide_survives_a_note_written_through_the_connector(app_client):
    from src import api_calendar, api_contacts, api_service

    with _conn(app_client) as conn:
        guide = _call(conn, "note_guide", {}, "read:notes")["structuredContent"]["guide"]
        assert "[!note]" in guide and "apud" in guide and "[[Note title]]" in guide
        _call(conn, "create_note", {"title": "Other note", "markdown": "## Part\n\nx"}, "write:notes")
        api_contacts.save_contact(conn, uid="", fields={"full_name": "Ana Pop"})
        api_calendar.save_task(conn, uid="", fields={"title": "Read chapter 3"})
        api_calendar.save_event(conn, uid="", fields={"title": "Seminar", "start_at": "2026-12-21T10:00", "end_at": "2026-12-21T12:00"})
        item = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "The Age of Extremes", "authors": ["Eric Hobsbawm"], "year": "1994"}},
                     "write:library")["structuredContent"]["uid"]
        handle = _call(conn, "save_source", {"title": "Nations and Nationalism", "type": "book", "authors": [{"family": "Gellner", "given": "Ernest"}],
                                             "year": "1983"}, "write:notes")["structuredContent"]["handle"]
        made = _call(conn, "note_on_plack_item", {"uid": item, "markdown": GUIDE_NOTE.replace("ITEM", item).replace("SRC", handle)}, "write:notes")
        note = api_service.get_note(conn, made["structuredContent"]["uid"])
        md = note["markdown"]
        for form in ("**bold**", "~~gone~~", "==marked==", "[red words]{.red}", "[under]{.underline}", "H~2~O", "x^2^", "> [!note] Worth knowing",
                     "> [!quote|red]", "> -- Hobsbawm", "::: timeline dates", "- [x] done", "{widths=30,70}", "[[Other note]]",
                     "[[Other note#Part|that part]]", "@[Ana Pop]", "$[Read chapter 3]", "$[Seminar, 2026-12-21]",
                     "[^1]: [@hobsbawm1994, 45]", "[^2]: [@hobsbawm1994, 46] said so.", f"[^3]: [cf. @{handle}, 3]", f"[^4]: [apud @{handle} in @hobsbawm1994, 12]"):
            assert form in md, form
        assert {c["uid"] for c in note["citations"]} >= {item} and [n["title"] for n in note["links_to"]] == ["Other note"]


def test_plack_is_organised_with_its_care_tools(app_client):
    from src import db

    with _conn(app_client) as conn:
        a = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "Age of Revolution", "authors": ["Hobsbawm, E."], "keywords": ["History"]}},
                  "write:library")["structuredContent"]["uid"]
        b = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "Age of Capital", "authors": ["E. Hobsbawm"], "year": "1975"}},
                  "write:library")["structuredContent"]["uid"]
        care = _call(conn, "plack_care", {}, "read:media")["structuredContent"]
        assert {m["uid"] for m in care["lacking"]} >= {a, b}
        listed = {i["uid"]: i for i in _call(conn, "list_plack", {}, "read:notes")["structuredContent"]["items"]}
        assert "Year" in listed[a]["lacks"] and listed[a]["collections"] == [] and listed[a]["has_file"] is False
        merged = _call(conn, "plack_merge_authors", {"names": ["Hobsbawm, E.", "E. Hobsbawm"], "into": "Eric Hobsbawm"}, "write:media")["structuredContent"]
        assert merged["changed"] == 2
        assert {db.get_citation_raw(conn, u)["authors"][0]["family"] for u in (a, b)} == {"Hobsbawm"}
        change = _call(conn, "plack_care", {}, "read:media")["structuredContent"]["changes"][0]["uid"]
        assert not _call(conn, "plack_undo", {"change_uid": change}, "write:media").get("isError")
        shelf = _call(conn, "save_plack_collection", {"name": "Ages", "entries": [b, a]}, "write:media")["structuredContent"]["uid"]
        assert _call(conn, "save_plack_collection", {"uid": shelf, "entries": [a]}, "write:media")["structuredContent"]["uid"] == shelf
        assert [i["uid"] for i in {c["name"]: c for c in _call(conn, "list_plack_collections", {}, "read:media")["structuredContent"]["items"]}["Ages"]["items"]] == [a]
        smart = _call(conn, "save_plack_collection", {"name": "Books", "rules": {"view": "books"}}, "write:media")["structuredContent"]["uid"]
        assert _call(conn, "save_plack_collection", {"uid": smart, "entries": [a]}, "write:media")["isError"]
        assert _call(conn, "save_plack_collection", {"name": "x", "rules": {"colour": "red"}}, "write:media")["isError"]
        edited = _call(conn, "plack_edit_details", {"uid": b, "year": "1976"}, "write:media")
        assert not edited.get("isError")
        from src import api_history
        assert api_history.list_changes(conn, 5)[0]["tool"] == "plack_edit_details"


def test_found_details_wait_in_review_until_accepted(app_client, monkeypatch):
    from src import db, plack_care, plack_genres

    monkeypatch.setattr(plack_care, "find", lambda conn, uids: {"found": 0, "looked": len(uids), "failed": 0})  # no network in tests
    with _conn(app_client) as conn:
        genre = plack_genres.genre_list(conn)[0]
        uid = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "Age of Empire", "keywords": [genre]}}, "write:library")["structuredContent"]["uid"]
        assert _call(conn, "plack_look_up", {"item_uids": [uid], "genres_from_keywords": True}, "write:media")["structuredContent"]["looked"] == 1
        waiting = _call(conn, "plack_review", {}, "read:media")["structuredContent"]["items"]
        assert [(p["uid"], p["fields"]) for p in waiting] == [(uid, {"genres": [genre]})]
        assert _call(conn, "plack_accept", {"picks": [{"uid": uid, "fields": ["genres"]}]}, "write:media")["structuredContent"]["applied"] == 1
        assert db.get_citation_raw(conn, uid)["genres"] == [genre]
        assert _call(conn, "plack_review", {}, "read:media")["structuredContent"]["items"] == []


def test_the_rest_of_library_care_answers_through_the_connector(app_client, monkeypatch):
    from src import plack_care

    started = []
    monkeypatch.setattr(plack_care, "start", lambda db_path, uids=None: started.append((str(db_path), uids)) or {"running": True})
    settings = app_client.app.state.settings
    with _conn(app_client) as conn:
        a = _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "Age of Revolution", "authors": ["Eric Hobsbawm"]}}, "write:library")["structuredContent"]["uid"]
        _call(conn, "plack_save_item", {"entry": {"type": "book", "title": "Age of Capital", "authors": ["E. Hobsbawm"]}}, "write:library")
        assert not _call(conn, "plack_files", {}, "read:media").get("isError")
        tidied = _call(conn, "plack_tidy_folders", {"books": ["nope"]}, "write:media", settings)
        assert tidied.get("isError") or tidied["structuredContent"]["moved"] == 0
        assert not _call(conn, "plack_care_run", {"item_uids": [a]}, "write:media", settings).get("isError")
        assert not _call(conn, "plack_care_run", {}, "write:media", settings).get("isError")
        assert [u for _p, u in started] == [[a], None] and started[0][0] == str(settings.db_path)
        care = _call(conn, "plack_care", {}, "read:media")["structuredContent"]
        keys = [g["key"] for g in care["authors_spelled_differently"]]
        assert keys
        _call(conn, "plack_skip", {"keys": keys}, "write:media")
        assert _call(conn, "plack_care", {}, "read:media")["structuredContent"]["authors_spelled_differently"] == []
        _call(conn, "plack_skip", {"keys": [], "skip": False}, "write:media")
        assert _call(conn, "plack_care", {}, "read:media")["structuredContent"]["authors_spelled_differently"]
