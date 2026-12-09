"""The AI connector writes tasks and events and reads and saves contacts, under the same rules as the REST API."""

from __future__ import annotations

import pytest

from src import db, mcp_server


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _call(conn, name, args, scopes):
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    return mcp_server.handle(conn, msg, {"uid": "t1", "scopes": scopes})


def _names(conn, scopes):
    return {t["name"] for t in mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"uid": "t1", "scopes": scopes})["result"]["tools"]}


def test_write_tools_show_only_with_their_scope(conn):
    assert not {"save_task", "save_event", "save_contact", "list_contacts"} & _names(conn, "read:notes")
    assert {"save_task", "save_event"} <= _names(conn, "write:calendar")
    assert {"list_contacts", "get_contact", "save_contact"} <= _names(conn, "write:contacts")


def test_a_task_is_added_changed_and_ticked_off(conn):
    made = _call(conn, "save_task", {"title": "Return the atlas", "due_at": "2026-12-20"}, "write:calendar")["result"]["structuredContent"]
    uid = made["uid"]
    done = _call(conn, "save_task", {"uid": uid, "status": "done"}, "write:calendar")["result"]["structuredContent"]
    assert done["title"] == "Return the atlas" and db.get_task(conn, uid)["status"] == "done"
    bad = _call(conn, "save_task", {"title": ""}, "write:calendar")["result"]
    assert bad["isError"]


def test_an_event_is_added_and_moved(conn):
    made = _call(conn, "save_event", {"title": "Seminar", "start_at": "2026-12-15T10:00", "end_at": "2026-12-15T12:00"}, "write:calendar")
    uid = made["result"]["structuredContent"]["uid"]
    _call(conn, "save_event", {"uid": uid, "start_at": "2026-12-16T10:00", "end_at": "2026-12-16T12:00"}, "write:calendar")
    assert db.get_event(conn, uid)["start_at"].startswith("2026-12-16")


def test_contacts_are_read_and_saved_but_never_deleted(conn):
    made = _call(conn, "save_contact", {"full_name": "Ana Pop", "emails": [{"type": "work", "value": "ana@example.org"}]}, "write:contacts")
    uid = made["result"]["structuredContent"]["uid"]
    listed = _call(conn, "list_contacts", {"q": "ana"}, "read:contacts")["result"]["structuredContent"]["items"]
    assert [c["uid"] for c in listed] == [uid]
    assert _call(conn, "get_contact", {"uid": uid}, "read:contacts")["result"]["structuredContent"]["full_name"] == "Ana Pop"
    assert not any("delete" in name for name in _names(conn, "write:contacts write:calendar"))


def test_search_finds_contacts_only_with_the_contacts_scope(conn):
    from src import api_service
    _call(conn, "save_contact", {"full_name": "Ana Pop"}, "write:contacts")
    hits = api_service.search(conn, "ana", api_service.kinds_for({"scopes": "read:contacts"}))
    assert [(h["kind"], h["title"]) for h in hits] == [("contact", "Ana Pop")]
    assert api_service.kinds_for({"scopes": "read:notes"}, ["contact"]) == []
