"""Captures keeps the hub's links registry in step (src/apps/captures/links.py), with the worker's own token for the hub contract
(src/apps/__init__.py): only the admin's kept photos and albums go, only what changed is sent, and the token reaches nothing else."""

from __future__ import annotations

import pytest

from src import apps
from src.apps.captures import links
from src.apps.kit.hub import Hub, HubDown
from tests.captures_helpers import cap  # noqa: F401
from tests.test_api_access import _bearer, _conn, _personal_token, app_client  # noqa: F401


def _item(conn, uid, owner, day="2026-08-02", **extra):
    values = {"uid": uid, "owner": owner, "hash": uid, "path": f"2026/08/{uid}.jpg", "kind": "photo", "taken_at": day + "T10:00:00", "taken_day": day,
              "added_at": day + "T10:00:00", **extra}
    conn.execute(f"INSERT INTO captures_items ({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})", tuple(values.values()))  # noqa: S608
    conn.commit()


class Recorder:
    """Stands in for the hub: records each batch, or is down."""

    def __init__(self):
        self.app_token, self.batches, self.down = "cdva_captures_x", [], False

    def keep_links(self, app, items, gone):
        if self.down:
            raise HubDown("down")
        self.batches.append((app, items, gone))
        return {"kept": len(items), "gone": len(gone), "refused": []}


@pytest.fixture
def world(cap):  # noqa: F811
    admin, ana = cap.admin(), cap.make("ana")
    conn = cap.conn()
    _item(conn, "p1", admin["id"])
    _item(conn, "p2", admin["id"], deleted_at="2026-09-01")
    _item(conn, "p3", admin["id"], archived=1)
    _item(conn, "a1", ana["id"])
    conn.execute("INSERT INTO captures_albums (uid, owner, name, created_at, updated_at) VALUES ('al1', ?, 'Sea', 'x', 'x')", (admin["id"],))
    conn.execute("INSERT INTO captures_albums (uid, owner, name, created_at, updated_at) VALUES ('al2', ?, 'Ana''s', 'x', 'x')", (ana["id"],))
    conn.commit()
    yield conn, admin
    conn.close()


def test_only_the_admins_kept_photos_and_albums_go_to_the_hub(world):
    conn, _ = world
    hub = Recorder()
    assert links.sync(conn, hub) == {"sent": 2, "gone": 0, "refused": 0}
    (app, items, gone), = hub.batches
    assert app == "captures" and gone == []
    assert sorted((i["kind"], i["item"]) for i in items) == [("album", "al1"), ("photo", "p1")]
    photo = next(i for i in items if i["item"] == "p1")
    assert (photo["title"], photo["day"], photo["url"]) == ("p1.jpg", "2026-08-02", "/captures#/?from=2026-08-02&to=2026-08-02")


def test_a_second_round_sends_only_what_changed_and_what_went(world):
    conn, admin = world
    hub = Recorder()
    links.sync(conn, hub)
    assert links.sync(conn, hub) == {"sent": 0, "gone": 0, "refused": 0} and len(hub.batches) == 1
    conn.execute("UPDATE captures_items SET description = 'Dawn at the sea' WHERE uid = 'p1'")
    conn.execute("UPDATE captures_items SET deleted_at = '2026-12-23' WHERE uid = 'p1'")
    conn.execute("UPDATE captures_albums SET name = 'Sea 2026' WHERE uid = 'al1'")
    conn.commit()
    assert links.sync(conn, hub) == {"sent": 1, "gone": 1, "refused": 0}
    _, items, gone = hub.batches[-1]
    assert [i["title"] for i in items] == ["Sea 2026"] and gone == [{"kind": "photo", "item": "p1"}]


def test_nothing_is_marked_sent_while_the_hub_is_down(world):
    conn, _ = world
    hub = Recorder()
    hub.down = True
    assert links.sync(conn, hub)["sent"] == 0
    hub.down = False
    assert links.sync(conn, hub)["sent"] == 2


def test_the_worker_token_keeps_its_links_in_the_real_hub(app_client, world):
    conn, _ = world
    hub = Hub("http://testserver", transport=app_client._transport, app_token=apps.app_token("captures"))
    assert links.sync(conn, hub)["sent"] == 2
    owner = _bearer(_personal_token(app_client, "read:images")[1])
    found = app_client.get("/api/v1/app-links/captures", headers=owner).json()["items"]
    assert sorted(i["item"] for i in found) == ["al1", "p1"]


def test_the_worker_token_reaches_only_the_hub_contract(app_client):
    worker = _bearer(apps.app_token("captures"))
    body = {"items": [{"kind": "photo", "item": "x", "title": "x", "url": "/captures"}]}
    assert app_client.post("/api/v1/app-links/captures/batch", json=body, headers=worker).json()["kept"] == 1
    assert app_client.get("/api/v1/changes", headers=worker).status_code == 200
    assert app_client.post("/api/v1/app-links/sound/batch", json=body, headers=worker).status_code == 403, "another app's links"
    assert app_client.get("/api/v1/tasks", headers=worker).status_code == 403
    assert app_client.get("/api/v1/captures/stats", headers=worker).status_code in (403, 404, 503)
    assert app_client.get("/api/v1/changes", headers=_bearer("cdva_captures_forged")).status_code == 401
    assert app_client.get("/api/v1/changes", headers=_bearer("cdva_sound_" + apps.app_token("captures").split("_", 2)[2])).status_code == 401


def test_a_batch_keeps_each_link_on_its_own(app_client):
    h = _bearer(_personal_token(app_client, "write:images")[1])
    body = {"items": [{"kind": "photo", "item": "good", "title": "Good", "url": "/captures"},
                      {"kind": "photo", "item": "bad", "title": "Bad", "url": "https://elsewhere.example"}], "gone": [{"kind": "photo", "item": "never"}]}
    answer = app_client.post("/api/v1/app-links/captures/batch", json=body, headers=h).json()
    assert (answer["kept"], answer["gone"], [r["item"] for r in answer["refused"]]) == (1, 0, ["bad"])
    many = {"items": [{"kind": "photo", "item": f"p{n}", "title": "x", "url": "/captures"} for n in range(501)]}
    assert app_client.post("/api/v1/app-links/captures/batch", json=many, headers=h).status_code == 422


def test_an_app_tells_the_bell_once_and_only_inside_itself(app_client):
    worker = Hub("http://testserver", transport=app_client._transport, app_token=apps.app_token("captures"))
    assert worker.notify("captures", "import:1", "reminder", "The import is done", url="/captures#/") is True
    assert worker.notify("captures", "import:1", "reminder", "The import is done") is False, "the same key is stored once"
    h = _bearer(apps.app_token("captures"))
    bad = {"key": "x", "kind": "reminder", "title": "Elsewhere", "url": "https://elsewhere.example"}
    assert app_client.post("/api/v1/app-notifications/captures", json=bad, headers=h).status_code == 422
    assert app_client.post("/api/v1/app-notifications/captures", json={**bad, "kind": "quiet", "url": ""}, headers=h).status_code == 422
    assert app_client.post("/api/v1/app-notifications/sound", json={**bad, "url": ""}, headers=h).status_code == 403
    owner = _bearer(_personal_token(app_client, "read:notes")[1])
    told = app_client.get("/api/v1/notifications", headers=owner).json()
    assert [(n["title"], n["url"]) for n in told["items"] if n["title"] == "The import is done"] == [("The import is done", "/captures#/")]


def test_search_names_what_the_worker_last_sent_while_it_does_not_answer(app_client, world, monkeypatch):
    from src import captures, modules, search_more

    conn, _ = world
    links.sync(conn, Hub("http://testserver", transport=app_client._transport, app_token=apps.app_token("captures")))
    monkeypatch.setattr(modules, "is_enabled", lambda name: True)
    monkeypatch.setattr(captures, "search", lambda *a, **k: None)
    with _conn(app_client) as hub:
        found = search_more.search(hub, "photo", "p1 jpg", 10)
        assert [(h["title"], h["url"]) for h in found] == [("p1.jpg", "/captures#/?from=2026-08-02&to=2026-08-02")]
        assert search_more.search(hub, "photo", "100%", 10) == [], "a % in the query is a letter, not a wildcard"
        from src import hub_links

        assert [x["item"] for x in hub_links.on_day(hub, "2026-08-02", app="captures")] == ["p1"]
    monkeypatch.setattr(captures, "search", lambda *a, **k: [])
    with _conn(app_client) as hub:
        assert search_more.search(hub, "photo", "p1", 10) == [], "a worker that answers is believed, even with nothing"
