"""Captures search, folders, pinned albums and the scrubber's jump: suggestions by kind, filters that combine, real folders from disk."""

from __future__ import annotations

import sqlite3

import pytest

from src import captures, captures_albums, captures_folders, captures_index, captures_search, captures_timeline
from tests.test_captures import _jpeg
from tests.test_api_access import app_client  # noqa: F401
from tests.test_captures_web import ORIGIN, client  # noqa: F401
from tests.test_captures_web import _jpeg as _jpeg_bytes


@pytest.fixture
def env(tmp_path):
    db_path = tmp_path / "data" / "c.sqlite"
    db_path.parent.mkdir()
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    captures._schema(conn)
    captures._albums_schema(conn)
    captures._pins_schema(conn)
    captures._pins_schema(conn)  # the migration can run twice
    yield conn, db_path
    conn.close()


def _keep(env, tmp_path, name, colour, taken, gps=True, camera=("Google", "Pixel 8")):
    conn, db_path = env
    return captures.add(conn, db_path, _jpeg(tmp_path / f"src-{name}", colour, taken, gps, camera), name)[0]


def _uids(conn, filters):
    scope = captures_search.where(conn, captures_search.clean(filters))
    return {i["uid"] for i in captures_timeline.page(conn, scope=scope, limit=200)["items"]}


def test_filters_combine_and_each_narrows_only_by_what_it_says(env, tmp_path):
    conn, _ = env
    march = _keep(env, tmp_path, "beach.jpg", "red", "2025:03:14 10:00:00")
    april = _keep(env, tmp_path, "hills.jpg", "blue", "2025:04:02 10:00:00", gps=False, camera=("Canon", "EOS R6"))
    june = _keep(env, tmp_path, "garden.jpg", "green", "2026:06:01 10:00:00")
    captures.mark(conn, june, favourite=True)
    assert _uids(conn, {"from": "2025-03-01", "to": "2025-03-31"}) == {march}
    assert _uids(conn, {"camera": "Canon EOS R6"}) == {april}
    assert _uids(conn, {"place": "Bucharest, Romania"}) == {march, june}
    assert _uids(conn, {"place": "Bucharest, Romania", "favourites": True}) == {june}
    assert _uids(conn, {"q": "hill"}) == {april}
    assert _uids(conn, {"name": "garden.jpg"}) == {june}
    assert _uids(conn, {"folder": "2025"}) == {march, april}
    assert _uids(conn, {"kind": "video"}) == set()
    album = captures_albums.save(conn, "", {"name": "Spring", "kind": "manual"})
    captures_albums.change_items(conn, album, add=[march, june])
    assert _uids(conn, {"album": album, "from": "2026-01-01"}) == {june}
    assert captures_search.where(conn, {}) is None
    scope = captures_search.where(conn, captures_search.clean({"folder": "2025"}))
    assert captures_search.count(conn, scope) == 2
    assert [m["month"] for m in captures_timeline.months(conn, scope)] == ["2025-04", "2025-03"]


def test_bad_filters_are_refused_and_a_folder_cannot_leave_photos():
    for raw in ({"kind": "gif"}, {"shape": "round"}, {"from": "14 March"}, {"from": "2025-05-01", "to": "2025-04-01"}, {"folder": "../secret"}, {"folder": ".stfolder"}):
        with pytest.raises(ValueError):
            captures_search.clean(raw)
    assert captures_search.clean({"q": "  ", "favourites": "true", "folder": "/2025//03/"}) == {"favourites": True, "folder": "2025/03"}


def test_dates_typed_in_words_become_ranges():
    assert captures_search.dates("march 2025") == [{"label": "March 2025", "from": "2025-03-01", "to": "2025-03-31"}]
    assert captures_search.dates("Feb 2024")[0]["to"] == "2024-02-29"
    assert captures_search.dates("2025-11")[0]["label"] == "November 2025"
    assert captures_search.dates("2023") == [{"label": "2023", "from": "2023-01-01", "to": "2023-12-31"}]
    assert captures_search.dates("beach") == [] and captures_search.dates("13 2025") == captures_search.dates("2025")


def test_suggestions_are_grouped_by_kind_and_carry_their_filter(env, tmp_path):
    conn, db_path = env
    _keep(env, tmp_path, "march-walk.jpg", "red", "2025:03:14 10:00:00")
    synced = captures.folder(db_path) / "Phone" / "Camera"
    synced.mkdir(parents=True)
    _jpeg(synced / "IMG_0001.jpg", "white", "2024:03:01 09:00:00", camera=("Samsung", "Galaxy S21"))
    captures_index.scan(conn, db_path)
    captures_albums.save(conn, "", {"name": "March trip", "kind": "auto", "rules": {"month": 3}})
    groups = {g["kind"]: g for g in captures_search.suggest(conn, "march")}
    assert [e["label"] for e in groups["date"]["entries"]] == ["March 2025", "March 2024"]
    assert groups["album"]["entries"][0]["auto"] is True and groups["album"]["entries"][0]["count"] == 2
    assert groups["file"]["entries"][0]["filter"] == {"name": "march-walk.jpg"}
    by_kind = {g["kind"]: g["entries"][0] for g in captures_search.suggest(conn, "ca")}
    assert by_kind["folder"]["filter"] == {"folder": "Phone/Camera"} and by_kind["folder"]["count"] == 1
    assert captures_search.suggest(conn, "galaxy")[0]["entries"][0]["filter"] == {"camera": "Samsung Galaxy S21"}
    assert captures_search.suggest(conn, "bucha")[0]["entries"][0] == {"label": "Bucharest, Romania", "filter": {"place": "Bucharest, Romania"}, "count": 2}
    assert captures_search.suggest(conn, "   ") == []


def test_folders_are_read_from_disk_with_counts_and_only_their_own_items(env, tmp_path):
    conn, db_path = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2025:03:14 10:00:00")
    _keep(env, tmp_path, "b.jpg", "blue", "2026:06:01 10:00:00")
    root = captures.folder(db_path)
    (root / "Phone" / "Camera").mkdir(parents=True)
    _jpeg(root / "Phone" / "top.jpg", "white", "2024:01:01 09:00:00")
    _jpeg(root / "Phone" / "Camera" / "deep.jpg", "black", "2024:01:02 09:00:00")
    (root / ".stversions").mkdir()
    (root / "Empty").mkdir()
    captures_index.scan(conn, db_path)
    top = captures_folders.listing(conn, db_path)
    assert [(f["name"], f["count"]) for f in top["folders"]] == [("2026", 1), ("2025", 1), ("Empty", 0), ("Phone", 2)]
    assert top["count"] == 0 and top["crumbs"] == [{"name": "Photos", "path": ""}]
    phone = captures_folders.listing(conn, db_path, "Phone")
    assert phone["count"] == 1 and [f["path"] for f in phone["folders"]] == ["Phone/Camera"]
    direct = captures_timeline.page(conn, scope=captures_folders.scope("Phone"))["items"]
    assert [i["name"] for i in direct] == ["top.jpg"]
    assert captures_folders.listing(conn, db_path, "2025/03")["crumbs"][-1] == {"name": "03", "path": "2025/03"}
    assert captures_folders.listing(conn, db_path, "2025")["folders"][0]["cover"] == a
    for bad in ("Nope", "Phone/top.jpg"):
        with pytest.raises(KeyError):
            captures_folders.listing(conn, db_path, bad)
    with pytest.raises(ValueError):
        captures_folders.listing(conn, db_path, "../..")


def test_the_sidebar_shows_pinned_albums_then_the_five_newest(env):
    conn, _ = env
    made = [captures_albums.save(conn, "", {"name": f"A{i}", "kind": "manual"}) for i in range(8)]
    captures_albums.pin(conn, made[0])
    names = [a["name"] for a in captures_albums.sidebar(conn)]
    assert names[0] == "A0" and len(names) == 6 and "A1" not in names
    captures_albums.pin(conn, made[0], False)
    captures_albums.delete(conn, made[1])
    assert conn.execute("SELECT COUNT(*) FROM captures_album_pins").fetchone()[0] == 0
    with pytest.raises(KeyError):
        captures_albums.pin(conn, "nope")


def test_a_jump_reaches_back_to_the_month_and_carries_on(env, tmp_path):
    conn, _ = env
    for i, day in enumerate(("2026:06:01", "2026:05:01", "2026:04:01", "2026:03:01")):
        _keep(env, tmp_path, f"{i}.jpg", ("red", "blue", "green", "white")[i], day + " 10:00:00")
    first = captures_timeline.page(conn, limit=1)
    jumped = captures_timeline.page(conn, first["next"], 1, until="2026-04-01")
    assert [i["taken_day"] for i in jumped["items"]] == ["2026-05-01", "2026-04-01"] and jumped["next"]
    assert [i["taken_day"] for i in captures_timeline.page(conn, jumped["next"], 10)["items"]] == ["2026-03-01"]


def test_the_web_answers_search_folders_and_pins(client):
    data = _jpeg_bytes("white")
    uid = client.post("/captures/upload", files={"file": ("snow.jpg", data, "image/jpeg")}, headers=ORIGIN).json()["uid"]
    page = client.get("/captures/data/items", params={"q": "snow"}).json()
    assert [i["uid"] for i in page["items"]] == [uid] and page["count"] == 1 and len(page["months"]) == 1
    assert "count" not in client.get("/captures/data/items").json()
    assert client.get("/captures/data/items", params={"kind": "gif"}).status_code == 422
    assert client.get("/captures/data/suggest", params={"q": "snow"}).json()["groups"][0]["kind"] == "file"
    top = client.get("/captures/data/folders").json()
    assert top["folders"][0]["count"] == 1
    month = top["folders"][0]["path"] + "/" + client.get("/captures/data/folders", params={"path": top["folders"][0]["path"]}).json()["folders"][0]["name"]
    assert [i["uid"] for i in client.get("/captures/data/items", params={"inside": month}).json()["items"]] == [uid]
    assert client.get("/captures/data/folders", params={"path": "../.."}).status_code == 422
    assert client.get("/captures/data/folders", params={"path": "nope"}).status_code == 404
    album = client.post("/captures/albums", json={"name": "Winter", "kind": "manual"}, headers=ORIGIN).json()["uid"]
    assert client.post(f"/captures/albums/{album}/pin", json={"pinned": True}, headers=ORIGIN).status_code == 200
    assert client.get("/captures/data/summary").json()["albums"][0]["pinned"] is True
    assert {"years", "places", "cameras", "albums"} <= set(client.get("/captures/data/choices").json())

