"""Long lists answer only what changed since a cursor (feature changes.since): new and changed entries, the keys of those gone,
and the whole list again for a cursor the server cannot serve."""
from __future__ import annotations

from src import db, list_changes
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


def _items(*pairs):
    return [{"uid": uid, "title": title} for uid, title in pairs]


def test_only_what_changed_comes_back_and_what_is_gone_is_named(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as conn:
        first = list_changes.answer(conn, "things", _items(("a", "A"), ("b", "B"), ("c", "C")), "uid")
        assert first["partial"] is False and len(first["items"]) == 3 and first["removed"] == []
        assert list_changes.answer(conn, "things", _items(("a", "A"), ("b", "B"), ("c", "C")), "uid")["cursor"] == first["cursor"]
        later = list_changes.answer(conn, "things", _items(("a", "A"), ("b", "B again"), ("d", "D")), "uid", since=first["cursor"])
        assert later["partial"] is True
        assert later["items"] == _items(("b", "B again"), ("d", "D")) and later["removed"] == ["c"]
        same = list_changes.answer(conn, "things", _items(("a", "A"), ("b", "B again"), ("d", "D")), "uid", since=later["cursor"])
        assert same["partial"] is True and same["items"] == [] and same["removed"] == [] and same["cursor"] == later["cursor"]


def test_a_cursor_that_cannot_be_served_gets_the_whole_list(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as conn:
        whole = _items(("a", "A"), ("b", "B"))
        for since in ("nonsense", "1.000000000000000000000000", "9.something"):
            got = list_changes.answer(conn, "things", whole, "uid", since=since)
            assert got["partial"] is False and got["items"] == whole and got["removed"] == []
        oldest = list_changes.answer(conn, "things", _items(("a", "0")), "uid")["cursor"]
        for n in range(list_changes.KEEP + 1):  # the oldest list falls out of those kept
            list_changes.answer(conn, "things", _items(("a", str(n + 1))), "uid")
        assert list_changes.answer(conn, "things", whole, "uid", since=oldest)["partial"] is False
        assert conn.execute("SELECT COUNT(*) FROM list_snapshots WHERE list = 'things'").fetchone()[0] <= list_changes.KEEP
        other = list_changes.answer(conn, "others", _items(("z", "Z")), "uid")["cursor"]  # each list keeps its own cursors
        assert list_changes.answer(conn, "things", whole, "uid", since=other)["partial"] is False


def test_the_media_list_answers_with_a_cursor_and_then_only_changes(app_client):
    h = _bearer(_personal_token(app_client, "read:media")[1])
    with db.connect(app_client.app.state.settings.db_path, reuse_schema=True) as conn:
        kept = db.upsert_citation(conn, {"title": "Kept", "type": "book"})
        gone = db.upsert_citation(conn, {"title": "Gone", "type": "book"})
    first = app_client.get("/api/v1/media/items", headers=h).json()
    assert first["partial"] is False and {kept, gone} <= {i["uid"] for i in first["items"]} and first["cursor"]
    with db.connect(app_client.app.state.settings.db_path, reuse_schema=True) as conn:
        conn.execute("UPDATE citations SET title = 'Kept, renamed' WHERE uid = ?", (kept,))
        conn.execute("DELETE FROM citations WHERE uid = ?", (gone,))
        conn.commit()
        new = db.upsert_citation(conn, {"title": "New", "type": "book"})
    later = app_client.get("/api/v1/media/items", params={"since": first["cursor"]}, headers=h).json()
    assert later["partial"] is True and later["removed"] == [gone]
    assert sorted(i["uid"] for i in later["items"]) == sorted([kept, new])
    assert app_client.get("/api/v1/media/items", params={"since": "stale"}, headers=h).json()["partial"] is False


def test_the_server_says_it_can(app_client):
    h = _bearer(_personal_token(app_client, "read:media")[1])
    assert "changes.since" in app_client.get("/api/v1/server", headers=h).json()["features"]
