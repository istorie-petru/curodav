"""Captures search, folders, pinned albums and the scrubber's jump: suggestions by kind, filters that combine, real folders from disk,
and none of it ever showing one account another's pictures, places, cameras, albums or folders."""

from __future__ import annotations

import pytest

from src.apps.captures import albums as captures_albums, folders as captures_folders, index as captures_index, search as captures_search
from src.apps.captures import store as captures, timeline as captures_timeline
from tests.captures_helpers import cap, jpeg, jpeg_bytes  # noqa: F401


@pytest.fixture
def env(cap):  # noqa: F811
    conn = cap.conn()
    yield conn, cap.owner(cap.admin())
    conn.close()


def _keep(env, tmp_path, name, colour, taken, gps=True, camera=("Google", "Pixel 8")):
    conn, who = env
    return captures.add(conn, who, jpeg(tmp_path / f"src-{name}", colour, taken, gps, camera), name)[0]


def _uids(env, filters):
    conn, who = env
    scope = captures_search.where(conn, who, captures_search.clean(filters))
    return {i["uid"] for i in captures_timeline.page(conn, who, scope=scope, limit=200)["items"]}


def test_filters_combine_and_each_narrows_only_by_what_it_says(env, tmp_path):
    conn, who = env
    march = _keep(env, tmp_path, "beach.jpg", "red", "2025:03:14 10:00:00")
    april = _keep(env, tmp_path, "hills.jpg", "blue", "2025:04:02 10:00:00", gps=False, camera=("Canon", "EOS R6"))
    june = _keep(env, tmp_path, "garden.jpg", "green", "2026:06:01 10:00:00")
    captures.mark(conn, who, june, favourite=True)
    assert _uids(env, {"from": "2025-03-01", "to": "2025-03-31"}) == {march}
    assert _uids(env, {"camera": "Canon EOS R6"}) == {april}
    assert _uids(env, {"place": "Bucharest, Romania"}) == {march, june}
    assert _uids(env, {"place": "Bucharest, Romania", "favourites": True}) == {june}
    assert _uids(env, {"q": "hill"}) == {april}
    assert _uids(env, {"name": "garden.jpg"}) == {june}
    assert _uids(env, {"folder": "2025"}) == {march, april}
    assert _uids(env, {"kind": "video"}) == set()
    album = captures_albums.save(conn, who, "", {"name": "Spring", "kind": "manual"})
    captures_albums.change_items(conn, who, album, add=[march, june])
    assert _uids(env, {"album": album, "from": "2026-01-01"}) == {june}
    assert captures_search.where(conn, who, {}) is None
    scope = captures_search.where(conn, who, captures_search.clean({"folder": "2025"}))
    assert captures_search.count(conn, who, scope) == 2
    assert [m["month"] for m in captures_timeline.months(conn, who, scope)] == ["2025-04", "2025-03"]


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
    conn, who = env
    _keep(env, tmp_path, "march-walk.jpg", "red", "2025:03:14 10:00:00")
    synced = who.root / "Phone" / "Camera"
    synced.mkdir(parents=True)
    jpeg(synced / "IMG_0001.jpg", "white", "2024:03:01 09:00:00", camera=("Samsung", "Galaxy S21"))
    captures_index.scan(conn, who)
    captures_albums.save(conn, who, "", {"name": "March trip", "kind": "auto", "rules": {"month": 3}})
    groups = {g["kind"]: g for g in captures_search.suggest(conn, who, "march")}
    assert [e["label"] for e in groups["date"]["entries"]] == ["March 2025", "March 2024"]
    assert groups["album"]["entries"][0]["auto"] is True and groups["album"]["entries"][0]["count"] == 2
    assert groups["file"]["entries"][0]["filter"] == {"name": "march-walk.jpg"}
    by_kind = {g["kind"]: g["entries"][0] for g in captures_search.suggest(conn, who, "ca")}
    assert by_kind["folder"]["filter"] == {"folder": "Phone/Camera"} and by_kind["folder"]["count"] == 1
    assert captures_search.suggest(conn, who, "galaxy")[0]["entries"][0]["filter"] == {"camera": "Samsung Galaxy S21"}
    assert captures_search.suggest(conn, who, "bucha")[0]["entries"][0] == {"label": "Bucharest, Romania", "filter": {"place": "Bucharest, Romania"}, "count": 2}
    assert captures_search.suggest(conn, who, "   ") == []


def test_folders_are_read_from_disk_with_counts_and_only_their_own_items(env, tmp_path):
    conn, who = env
    a = _keep(env, tmp_path, "a.jpg", "red", "2025:03:14 10:00:00")
    _keep(env, tmp_path, "b.jpg", "blue", "2026:06:01 10:00:00")
    root = who.root
    (root / "Phone" / "Camera").mkdir(parents=True)
    jpeg(root / "Phone" / "top.jpg", "white", "2024:01:01 09:00:00")
    jpeg(root / "Phone" / "Camera" / "deep.jpg", "black", "2024:01:02 09:00:00")
    (root / ".stversions").mkdir()
    (root / "Empty").mkdir()
    captures_index.scan(conn, who)
    top = captures_folders.listing(conn, who)
    assert [(f["name"], f["count"]) for f in top["folders"]] == [("2026", 1), ("2025", 1), ("Empty", 0), ("Phone", 2)]
    assert top["count"] == 0 and top["crumbs"] == [{"name": "Photos", "path": ""}]
    phone = captures_folders.listing(conn, who, "Phone")
    assert phone["count"] == 1 and [f["path"] for f in phone["folders"]] == ["Phone/Camera"]
    direct = captures_timeline.page(conn, who, scope=captures_folders.scope("Phone"))["items"]
    assert [i["name"] for i in direct] == ["top.jpg"]
    assert captures_folders.listing(conn, who, "2025/03")["crumbs"][-1] == {"name": "03", "path": "2025/03"}
    assert captures_folders.listing(conn, who, "2025")["folders"][0]["cover"] == a
    for bad in ("Nope", "Phone/top.jpg"):
        with pytest.raises(KeyError):
            captures_folders.listing(conn, who, bad)
    with pytest.raises(ValueError):
        captures_folders.listing(conn, who, "../..")


def test_the_sidebar_shows_five_albums_pinned_ones_first(env):
    conn, who = env
    made = [captures_albums.save(conn, who, "", {"name": f"A{i}", "kind": "manual"}) for i in range(8)]
    captures_albums.pin(conn, who, made[0])
    names = [a["name"] for a in captures_albums.sidebar(conn, who)]
    assert names[0] == "A0" and len(names) == 5 and "A1" not in names
    captures_albums.pin(conn, who, made[0], False)
    captures_albums.delete(conn, who, made[1])
    assert conn.execute("SELECT COUNT(*) FROM captures_album_pins").fetchone()[0] == 0
    with pytest.raises(KeyError):
        captures_albums.pin(conn, who, "nope")


def test_a_jump_reaches_back_to_the_month_and_carries_on(env, tmp_path):
    conn, who = env
    for i, day in enumerate(("2026:06:01", "2026:05:01", "2026:04:01", "2026:03:01")):
        _keep(env, tmp_path, f"{i}.jpg", ("red", "blue", "green", "white")[i], day + " 10:00:00")
    first = captures_timeline.page(conn, who, limit=1)
    jumped = captures_timeline.page(conn, who, first["next"], 1, until="2026-04-01")
    assert [i["taken_day"] for i in jumped["items"]] == ["2026-05-01", "2026-04-01"] and jumped["next"]
    assert [i["taken_day"] for i in captures_timeline.page(conn, who, jumped["next"], 10)["items"]] == ["2026-03-01"]


def test_one_accounts_search_never_shows_another_accounts_places_cameras_albums_or_folders(cap, tmp_path):  # noqa: F811
    conn = cap.conn()
    alice, bob = cap.owner(cap.make("alice")), cap.owner(cap.make("bob"))
    (alice.root / "Secret").mkdir()
    jpeg(alice.root / "Secret" / "hidden.jpg", "red", "2025:03:14 10:00:00", camera=("Leica", "Q3"))
    captures_index.scan(conn, alice)
    hers = captures.add(conn, alice, jpeg(tmp_path / "beach.jpg", "blue", "2025:03:15 10:00:00", camera=("Leica", "Q3")), "beach.jpg")[0]
    album = captures_albums.save(conn, alice, "", {"name": "Secret trip", "kind": "manual"})
    captures_albums.change_items(conn, alice, album, add=[hers])
    captures.add(conn, bob, jpeg(tmp_path / "own.jpg", "green", "2026:01:01 10:00:00", gps=False, camera=("Apple", "iPhone 15")), "own.jpg")
    for text in ("bucha", "leica", "secret", "hidden", "beach", "march", "2025"):
        groups = captures_search.suggest(conn, bob, text)
        assert {g["kind"] for g in groups} <= {"date"}, (text, groups)  # a typed year is still offered as a date, with nothing in it
        assert all(e["count"] == 0 for g in groups for e in g["entries"]), (text, groups)
        assert all(h["kind"] == "date" for h in captures_search.hits(conn, bob, text)), text
    for filters in ({"place": "Bucharest, Romania"}, {"camera": "Leica Q3"}, {"q": "beach"}, {"name": "hidden.jpg"}, {"folder": "Secret"}, {"from": "2025-01-01", "to": "2025-12-31"}):
        scope = captures_search.where(conn, bob, captures_search.clean(filters))
        assert captures_timeline.page(conn, bob, scope=scope)["items"] == [] and captures_search.count(conn, bob, scope) == 0, filters
    with pytest.raises(KeyError):
        captures_search.where(conn, bob, {"album": album})
    choices = captures_search.choices(conn, bob)
    assert choices["places"] == [] and choices["cameras"] == ["Apple iPhone 15"] and choices["albums"] == [] and choices["years"] == [2026]
    assert choices["folders"] and all(f.startswith("2026") for f in choices["folders"]) and choices["people"] == []
    assert "Secret" in captures_search.choices(conn, alice)["folders"], "her own Filters panel offers her folder"
    assert [f["name"] for f in captures_folders.listing(conn, bob)["folders"]] == ["2026"]
    with pytest.raises(KeyError):
        captures_folders.listing(conn, bob, "Secret")
    assert captures_timeline.page(conn, bob, scope=captures_folders.scope("Secret"))["items"] == []
    assert captures_search.suggest(conn, alice, "secret"), "her own search still finds them"
    assert any(h["url"] == "/captures#/?folder=Secret" for h in captures_search.hits(conn, alice, "secret")), "a folder opens as a filter"
    conn.close()

    browser = cap.signed_in(cap.make("carol"))
    for text in ("bucha", "leica", "secret", "beach"):
        assert browser.get("/api/v1/captures/suggest", params={"q": text}).json() == {"groups": []}, text
    assert browser.get("/api/v1/captures", params={"camera": "Leica Q3"}).json()["items"] == []
    assert browser.get("/api/v1/captures", params={"album": album}).status_code == 404
    assert browser.get("/api/v1/captures", params={"inside": "Secret"}).json()["items"] == []
    assert browser.get("/api/v1/captures/folders", params={"path": "Secret"}).status_code == 404
    assert browser.get("/api/v1/captures/choices").json() == {"years": [], "places": [], "countries": [], "cameras": [], "albums": [], "folders": [], "people": []}


def test_the_web_answers_search_folders_and_pins(cap):  # noqa: F811
    client = cap.signed_in(cap.make("alice"))
    data = jpeg_bytes("white")
    uid = client.post("/api/v1/captures/files", files={"file": ("snow.jpg", data, "image/jpeg")}).json()["uid"]
    page = client.get("/api/v1/captures", params={"q": "snow"}).json()
    assert [i["uid"] for i in page["items"]] == [uid] and page["count"] == 1 and len(page["months"]) == 1
    assert "count" not in client.get("/api/v1/captures").json()
    assert client.get("/api/v1/captures", params={"kind": "gif"}).status_code == 422
    assert client.get("/api/v1/captures/suggest", params={"q": "snow"}).json()["groups"][0]["kind"] == "file"
    top = client.get("/api/v1/captures/folders").json()
    assert top["folders"][0]["count"] == 1
    month = top["folders"][0]["path"] + "/" + client.get("/api/v1/captures/folders", params={"path": top["folders"][0]["path"]}).json()["folders"][0]["name"]
    assert [i["uid"] for i in client.get("/api/v1/captures", params={"inside": month}).json()["items"]] == [uid]
    assert client.get("/api/v1/captures/folders", params={"path": "../.."}).status_code == 422
    assert client.get("/api/v1/captures/folders", params={"path": "nope"}).status_code == 404
    album = client.post("/api/v1/captures/albums", json={"name": "Winter", "kind": "manual"}).json()["uid"]
    assert client.post(f"/api/v1/captures/albums/{album}/pin", json={"pinned": True}).status_code == 200
    assert client.get("/api/v1/captures/summary").json()["albums"][0]["pinned"] is True
    offered = client.get("/api/v1/captures/choices").json()
    assert {"years", "places", "cameras", "albums", "folders", "people"} <= set(offered)
    # A folder is a filter of the one timeline now (István 2026-12-23), taking in its subfolders.
    assert top["folders"][0]["path"] in offered["folders"] and month in offered["folders"]
    assert [i["uid"] for i in client.get("/api/v1/captures", params={"folder": top["folders"][0]["path"]}).json()["items"]] == [uid]
