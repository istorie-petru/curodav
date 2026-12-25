"""The hub's offer to the apps beside it (SP-6): spaces and tags over /api/v1, the links registry and the changes feed."""

from __future__ import annotations

from datetime import timedelta

from src import change_feed, clock, db, migrations, tags
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401

PHOTO = "/api/v1/app-links/captures/photo/ab12"


def _headers(client, scopes="write:images read:calendar write:calendar"):
    return _bearer(_personal_token(client, scopes)[1])


def _spaces(client):
    with _conn(client) as conn:
        tags.add_tag(conn, "Holiday", space="Family")
        tags.add_tag(conn, "Thesis", space="University")


def test_spaces_and_tags_are_read_by_any_token(app_client):
    _spaces(app_client)
    h = _headers(app_client, "read:notes")
    assert [s["name"] for s in app_client.get("/api/v1/spaces", headers=h).json()["items"]] == ["Family", "University"]
    family = app_client.get("/api/v1/tags", params={"space": "family"}, headers=h).json()["items"]
    assert family == [{"name": "Holiday", "space": "Family", "color": "gray", "icon": "", "archived": False}]
    assert app_client.get("/api/v1/tags").status_code == 401


def test_an_app_keeps_changes_and_forgets_a_link_with_tags(app_client):
    _spaces(app_client)
    h = _headers(app_client)
    made = app_client.put(PHOTO, json={"title": "Sea at dawn", "url": "/captures/#/photo/ab12", "day": "2026-08-02", "tags": ["holiday"]}, headers=h)
    assert made.status_code == 200, made.text
    link = made.json()
    assert (link["title"], link["day"], link["tags"], link["space"]) == ("Sea at dawn", "2026-08-02", ["Holiday"], "Family")
    again = app_client.put(PHOTO, json={"title": "Sea", "url": "/captures/#/photo/ab12"}, headers=h).json()
    assert again["uid"] == link["uid"] and again["title"] == "Sea" and again["tags"] == ["Holiday"], "tags left out are kept"
    assert app_client.get(PHOTO, headers=h).json()["title"] == "Sea"
    page = app_client.get("/api/v1/app-links/captures", params={"tag": "Holiday"}, headers=h).json()
    assert [i["item"] for i in page["items"]] == ["ab12"] and page["next"] == ""
    assert app_client.delete(PHOTO, headers=h).json() == {"gone": True}
    assert app_client.get(PHOTO, headers=h).status_code == 404
    with _conn(app_client) as conn:
        assert tags.tags_for_object(conn, "link", link["uid"]) == [] and tags.item_space(conn, "link", link["uid"]) is None


def test_a_link_is_refused_with_tags_from_two_spaces_or_an_address_elsewhere(app_client):
    _spaces(app_client)
    h = _headers(app_client)
    two = app_client.put(PHOTO, json={"title": "x", "url": "/captures/x", "tags": ["Holiday", "Thesis"]}, headers=h)
    assert two.status_code == 409 and two.json()["detail"]["error"] == "space_conflict"
    assert app_client.get(PHOTO, headers=h).status_code == 404, "nothing is written when refused"
    for url in ("https://elsewhere.example/x", "/sound/x", "/captures//evil.example"):
        assert app_client.put(PHOTO, json={"title": "x", "url": url}, headers=h).status_code == 422
    assert app_client.put(PHOTO, json={"title": "x", "url": "/captures/x", "tags": ["Nope"]}, headers=h).status_code == 422
    assert app_client.put(PHOTO, json={"title": "x", "url": "/captures/x", "day": "2 Aug"}, headers=h).status_code == 422
    assert app_client.put("/api/v1/app-links/hub/photo/ab12", json={"title": "x", "url": "/hub/x"}, headers=h).status_code == 404


def test_links_follow_the_scope_of_their_app(app_client):
    h = _headers(app_client, "write:media")
    assert app_client.put("/api/v1/app-links/sound/song/s1", json={"title": "Song", "url": "/sound/#/song/s1"}, headers=h).status_code == 200
    assert app_client.put(PHOTO, json={"title": "x", "url": "/captures/x"}, headers=h).status_code == 200, "Captures' pictures accept media too"
    reader = _headers(app_client, "read:calendar")
    assert app_client.get("/api/v1/app-links/sound", headers=reader).status_code == 403
    music = _headers(app_client, "read:media")
    assert app_client.put("/api/v1/app-links/sound/song/s2", json={"title": "x", "url": "/sound/x"}, headers=music).status_code == 403


def test_the_feed_starts_with_a_reset_then_gives_each_change_once(app_client):
    _spaces(app_client)
    h = _headers(app_client)
    first = app_client.get("/api/v1/changes", headers=h).json()
    assert first["reset"] and first["items"] == []
    app_client.put(PHOTO, json={"title": "Sea", "url": "/captures/x", "tags": ["Holiday"]}, headers=h)
    app_client.put(PHOTO, json={"title": "Sea again", "url": "/captures/x"}, headers=h)
    with _conn(app_client) as conn:
        db.upsert_task(conn, {"uid": "t1", "title": "Pack", "description": "", "status": "active", "created_at": clock.now().isoformat()})
        conn.execute("UPDATE label_config SET name = 'Trip' WHERE name = 'Holiday'")
        conn.commit()
    after = app_client.get("/api/v1/changes", params={"since": first["cursor"]}, headers=h).json()
    seen = [(i["area"], i["key"], i["action"]) for i in after["items"]]
    assert ("link", "captures/photo/ab12", "set") in seen and seen.count(("link", "captures/photo/ab12", "set")) == 1
    assert ("task", "t1", "set") in seen and ("tag", "Holiday", "gone") in seen and ("tag", "Trip", "set") in seen
    assert not after["reset"] and not after["more"]
    quiet = app_client.get("/api/v1/changes", params={"since": after["cursor"]}, headers=h).json()
    assert quiet == {"cursor": after["cursor"], "reset": False, "more": False, "items": []}


def test_the_feed_answers_only_what_the_token_may_read(app_client):
    h = _headers(app_client)
    start = app_client.get("/api/v1/changes", headers=h).json()["cursor"]
    app_client.put(PHOTO, json={"title": "Sea", "url": "/captures/x"}, headers=h)
    app_client.put("/api/v1/app-links/sound/song/s1", json={"title": "Song", "url": "/sound/x"}, headers=_headers(app_client, "write:media"))
    with _conn(app_client) as conn:
        db.upsert_task(conn, {"uid": "t1", "title": "Pack", "description": "", "status": "active", "created_at": clock.now().isoformat()})
    notes = app_client.get("/api/v1/changes", params={"since": start}, headers=_headers(app_client, "read:notes")).json()
    assert notes["items"] == [] and int(notes["cursor"]) > int(start), "the cursor still moves past what it may not see"
    images = app_client.get("/api/v1/changes", params={"since": start}, headers=_headers(app_client, "read:images")).json()
    assert [i["key"] for i in images["items"]] == ["captures/photo/ab12"]
    tasks = app_client.get("/api/v1/changes", params={"since": start, "areas": "task"}, headers=h).json()
    assert [i["key"] for i in tasks["items"]] == ["t1"]


def test_a_task_moved_to_the_bin_is_gone_and_pages_follow_each_other(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        start = change_feed.read(conn)["cursor"]
        for n in range(5):
            db.upsert_task(conn, {"uid": f"t{n}", "title": "x", "description": "", "status": "active", "created_at": clock.now().isoformat()})
        conn.execute("UPDATE tasks SET deleted_at = ? WHERE uid = 't0'", (clock.now().isoformat(),))
        conn.commit()
        first = change_feed.read(conn, start, limit=3)
        assert first["more"] and len(first["items"]) <= 3
        rest = change_feed.read(conn, first["cursor"], limit=100)
        keys = [(i["key"], i["action"]) for i in first["items"] + rest["items"]]
        assert ("t0", "gone") in keys and {k for k, _ in keys} == {f"t{n}" for n in range(5)}


def test_a_cursor_older_than_the_rows_kept_starts_again(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        start = change_feed.read(conn)["cursor"]
        tags.add_tag(conn, "Old", space="Personal")
        clock.set_override(clock.now() + timedelta(days=change_feed.KEEP_DAYS + 1))
        assert change_feed.prune(conn) >= 1
        conn.commit()
        assert change_feed.read(conn, start)["reset"]
        assert change_feed.read(conn, "not a number")["reset"] and change_feed.read(conn, "999999")["reset"]


def test_the_migration_adds_the_tables_and_leaves_the_rest(tmp_path):
    with db.connect(tmp_path / "a.sqlite") as conn:
        db.upsert_task(conn, {"uid": "t1", "title": "Kept", "description": "", "status": "active", "created_at": clock.now().isoformat()})
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'feed_%'").fetchall():
            conn.execute(f"DROP TRIGGER {name}")
        conn.execute("DROP TABLE app_links")
        conn.execute("DROP TABLE change_feed")
        conn.execute("DELETE FROM schema_migrations WHERE number = 190")
        conn.commit()
        assert migrations.run(conn) == [190] and conn.execute("SELECT title FROM tasks").fetchone()[0] == "Kept"
        triggers = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'feed_%'").fetchone()[0]
        assert triggers == len(change_feed.TRIGGERS)
        assert conn.execute("SELECT COUNT(*) FROM app_links").fetchone()[0] == 0


def test_the_minute_tick_lets_old_changes_go(tmp_path, monkeypatch):
    from src import reminders

    path = tmp_path / "a.sqlite"
    with db.connect(path) as conn:
        tags.add_tag(conn, "Old", space="Personal")
        conn.commit()
    clock.set_override(clock.now() + timedelta(days=change_feed.KEEP_DAYS + 1))
    monkeypatch.setattr(reminders, "run_once", lambda conn: 0)

    class Once:
        def __init__(self):
            self.ticks = 0

        def is_set(self):
            self.ticks += 1
            return self.ticks > 1

        def wait(self, _seconds):
            return True

    reminders._loop(path, Once())
    with db.connect(path) as conn:
        assert [tuple(r) for r in conn.execute("SELECT at, area, key FROM change_feed")] == []
