"""Everyone's pictures are their own (canon 23): every route of the Captures worker, walked as account A with account B's item, album,
upload and account ids in the path, the query and the body, never shows A anything of B's and never changes B's rows or files.

The walk takes the routes from the app itself, so a route added later is walked too. It runs four ways: one person against another,
the same with that person's own phone token, the admin (with the phone's hub token and the hub's own secret as well) against a
person, and a person against the admin.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from typing import Any

import pytest
from PIL import Image

from src import api_contract
from src.apps import SECRET_HEADER
from src.apps.captures import schema
from src.apps.captures.ai import vectors
from src.apps.kit import devices
from tests.captures_helpers import ADMIN_TOKEN, PASSWORD, SECRET, cap, jpeg_bytes, upload  # noqa: F401
from tests.route_walk import every_route


@pytest.fixture(autouse=True)
def any_body(monkeypatch):
    """The walk sends every route the same body with every id in it."""
    monkeypatch.delenv(api_contract.STRICT, raising=False)


PLACES = {"admin": ((48.0, 51.0, 36.0), (2.0, 21.0, 0.0)), "ana": ((44.0, 26.0, 36.0), (26.0, 6.0, 9.0)), "bo": ((33.0, 52.0, 0.0), (151.0, 12.0, 0.0))}
PLACE_NAMES = {"admin": "Paris", "ana": "Bucharest", "bo": "Sydney"}


def _picture(username: str) -> bytes:
    """Each account's own picture: its own camera, day and town, so anything of it on another's page is plain to see."""
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = f"{username}maker", f"{username}cam"
    exif[0x8769] = {0x9003: "2025:02:03 04:05:06"}
    lat, lon = PLACES[username]
    exif[0x8825] = {1: "N" if username != "bo" else "S", 2: lat, 3: "E", 4: lon}
    out = io.BytesIO()
    Image.new("RGB", (90, 70), "green").save(out, "JPEG", exif=exif)
    return out.getvalue()


def _fill(cap, account) -> dict[str, Any]:
    """Gives `account` a picture in a folder of its own, an album, a pinned album and an upload left half-way."""
    browser = cap.signed_in(account)
    who = account["username"]
    data = _picture(who)
    item = upload(browser, data, f"{who}secret.jpg")["uid"]
    album = browser.post("/api/v1/captures/albums", json={"name": f"{who}album"}).json()["uid"]
    browser.post(f"/api/v1/captures/albums/{album}/items", json={"add": [item]})
    browser.post(f"/api/v1/captures/albums/{album}/pin", json={"pinned": True})
    half = data + b"x" * 10
    made = browser.post("/api/v1/captures/uploads", json={"name": "half.jpg", "size": len(half), "sha256": hashlib.sha256(half).hexdigest()}).json()
    browser.put(f"/api/v1/captures/uploads/{made['id']}", params={"offset": 0}, content=half[:20])
    conn = cap.conn()
    digest = conn.execute("SELECT hash FROM captures_items WHERE uid = ?", (item,)).fetchone()[0]
    # What the AI worker would have found: a look vector, a face and the person it is, named after the account.
    blob = vectors.pack([1.0] * 8)
    conn.execute("INSERT INTO captures_vectors (owner, uid, model, vector, made_at) VALUES (?, ?, 'test', ?, '2026-01-01')", (account["id"], item, blob))
    person = conn.execute("INSERT INTO captures_people (owner, name, created_at, updated_at) VALUES (?, ?, '2026-01-01', '2026-01-01')", (account["id"], f"{who}person")).lastrowid
    face = conn.execute("INSERT INTO captures_faces (owner, uid, x1, y1, x2, y2, score, vector, person, made_at) VALUES (?, ?, 0.2, 0.2, 0.6, 0.6, 0.9, ?, ?, '2026-01-01')",
                        (account["id"], item, blob, person)).lastrowid
    conn.execute("UPDATE captures_people SET cover = ? WHERE id = ?", (face, person))
    conn.commit()
    token = devices.issue(conn, account["id"], f"{who}phone")  # a phone of its own
    device = devices.listing(conn, account["id"])[0]["id"]
    conn.close()
    return {"item": item, "album": album, "upload": made["id"], "hash": digest, "id": account["id"], "who": who, "person": person, "face": face,
            "token": token, "device": device}


def _snapshot(cap, owner: dict[str, Any], with_account: bool) -> dict[str, Any]:
    conn = cap.conn()
    try:
        rows = {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} WHERE owner = ? ORDER BY 1, 2", (owner["id"],))] for t in schema.TABLES}  # noqa: S608
        if with_account:
            rows["accounts"] = [tuple(r) for r in conn.execute("SELECT * FROM accounts WHERE id = ?", (owner["id"],))]
            rows["sessions"] = [tuple(r) for r in conn.execute("SELECT * FROM sessions WHERE account = ?", (owner["id"],))]
            rows["devices"] = [tuple(r) for r in conn.execute("SELECT id, name, token_hash, created_at FROM devices WHERE account = ?", (owner["id"],))]
    finally:
        conn.close()
    root = cap.owner(owner).root
    rows["files"] = sorted((p.relative_to(root).as_posix(), p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file())
    return rows


def _url(path: str, theirs: dict[str, Any]) -> str:
    values = {"account_id": str(theirs["id"]), "upload_id": theirs["upload"], "uid": theirs["album"] if "/albums/" in path else theirs["item"],
              "person": str(theirs["person"]), "face": str(theirs["face"]), "device_id": str(theirs["device"]),
              "kind": "avatar"}  # /captures/look/{kind}: the admin's own profile picture, nobody else's
    return re.sub(r"\{(\w+)(:\w+)?\}", lambda m: values[m.group(1)], path)


def _hostile(theirs: dict[str, Any]) -> dict[str, Any]:
    """A body that names everything of B's that a route could take."""
    item, album = theirs["item"], theirs["album"]
    return {"uids": [item], "uid": item, "items": [item], "item": item, "add": [item], "remove": [item], "album": album, "cover": item,
            "hashes": [theirs["hash"]], "favourite": True, "archived": True, "bin": True, "binned": True, "pinned": True, "day": "2020-01-01",
            "shift_minutes": 60, "exact": {item: "2020-01-01T00:00:00"}, "name": "taken", "rules": {"places": ["Paris, France"]},
            "keep": [item], "size": 10, "sha256": theirs["hash"], "others": [theirs["person"]], "hidden": True,
            "account": theirs["id"], "role": "contributor"}


def _form(theirs: dict[str, Any]) -> dict[str, str]:
    return {"partner": str(theirs["id"]), "since": "2020-01-01", "shown": "1", "on": "1", "intensity": "strong", "search": "0", "faces": "0", "alike": "day", "username": theirs["who"], "password": "not their password at all", "again": "not their password at all", "current": "not their password at all",
            "recovery": "AAAAA-AAAAA", "code": "000000", "name": "taken", "limit": "0.001", "disabled": "1", "language": "ro", "next": "/captures",
            "url": "http://127.0.0.1:9", "key": "an-immich-key-0123456789", "account": str(theirs["id"])}  # an Immich nobody answers on


QUERY = {"person": "{person}", "look": "{who}", "album": "{album}", "q": "{place}", "place": "{place}", "camera": "{who}maker {who}cam", "name": "{who}secret", "inside": "", "folder": "2025",
         "state": "", "w": "160"}


def _markers(theirs: dict[str, Any]) -> list[str]:
    who = theirs["who"]
    return [theirs["item"], theirs["album"], theirs["upload"], theirs["hash"], f"{who}album", f"{who}secret", f"{who}cam", f"{who}person", PLACE_NAMES[who],
            theirs["token"], f"{who}phone"]


def _walk(cap, me: dict[str, Any], them: dict[str, Any], extra_headers: dict[str, str] | None = None) -> list[str]:
    """Every route as `me` against `them`; returns what went wrong."""
    theirs = cap._filled[them["id"]]
    see_accounts = bool(me["admin"])  # the admin's Settings lists the accounts by design; their pictures never
    before = _snapshot(cap, them, with_account=not see_accounts)
    problems: list[str] = []
    for method, path in every_route(cap.app):
        if path.endswith("/signout"):
            continue  # it only ever signs the caller's own phone out (tested on its own)
        url = _url(path, theirs)
        for query in ({}, {k: v.replace("{album}", theirs["album"]).replace("{place}", PLACE_NAMES[theirs["who"]]).replace("{who}", theirs["who"]).replace("{person}", str(theirs["person"])) for k, v in QUERY.items()}):
            browser = cap.signed_in(me)
            if extra_headers:
                browser.headers.update(extra_headers)
            kwargs: dict[str, Any] = {"params": query, "follow_redirects": False}
            if method in ("POST", "PUT", "PATCH", "DELETE"):
                if "/settings" in path or path.startswith(("/captures/signin", "/captures/setup", "/captures/recover")):
                    kwargs["data"] = _form(theirs)
                elif path.endswith("/files"):
                    kwargs["files"] = {"file": ("x.jpg", jpeg_bytes("blue"), "image/jpeg")}
                elif method == "PUT":
                    kwargs["content"] = b"0123456789"
                else:
                    kwargs["json"] = _hostile(theirs)
            answer = browser.request(method, url, **kwargs)
            body = answer.content.decode("utf-8", "replace")
            for marker in _markers(theirs):
                if marker and marker in body:
                    problems.append(f"{method} {path} {query and 'with query' or ''}: shows {marker!r} ({answer.status_code})")
            if path.endswith(("/rendition", "/file", "/play")) or path.startswith("/api/v1/captures/faces/"):
                if answer.status_code == 200:
                    problems.append(f"{method} {path}: gave B's file")
    after = _snapshot(cap, them, with_account=not see_accounts)
    for key in before:
        if before[key] != after[key]:
            problems.append(f"B's {key} changed: {before[key]} -> {after[key]}")
    return problems


@pytest.fixture
def people(cap):
    admin, ana, bo = cap.admin(), cap.make("ana"), cap.make("bo")
    cap._filled = {}
    for person in (admin, ana, bo):
        cap._filled[person["id"]] = _fill(cap, person)
    return admin, ana, bo


def test_the_walk_finds_every_route_of_the_app(cap):
    paths = {p for _, p in every_route(cap.app)}
    for needed in ("/captures", "/api/v1/captures", "/captures/settings/accounts/{account_id}", "/api/v1/captures/{uid}/file",
                   "/captures/internal/search", "/api/v1/captures/uploads/{upload_id}", "/captures/signin", "/api/v1/captures/albums/{uid}/share",
                   "/captures/settings/partners", "/captures/settings/partners/{account_id}/shown", "/captures/settings/immich", "/captures/settings/immich/stop"):
        assert needed in paths, needed
    assert len(paths) > 70


def test_one_person_never_reaches_anothers_pictures(cap, people):
    _admin, ana, bo = people
    assert _walk(cap, ana, bo) == []


def test_the_admin_with_the_phone_token_and_the_hubs_secret_never_reaches_a_persons_pictures(cap, people):
    admin, _ana, bo = people
    assert _walk(cap, admin, bo, {"Authorization": f"Bearer {ADMIN_TOKEN}", SECRET_HEADER: SECRET}) == []


def test_a_persons_phone_never_reaches_anothers_pictures(cap, people):
    _admin, ana, bo = people
    assert _walk(cap, ana, bo, {"Authorization": f"Bearer {cap._filled[ana['id']]['token']}"}) == []


def test_a_person_never_reaches_the_admins_pictures(cap, people):
    admin, ana, _bo = people
    problems = _walk(cap, ana, admin)
    assert problems == []


def test_every_route_but_sign_in_needs_an_account(cap):
    open_routes = []
    for method, path in every_route(cap.app):
        if path.startswith(("/captures/signin", "/captures/setup", "/captures/recover", "/captures/signout")) or path in ("/captures/health", "/api/v1/captures/signin", "/api/v1/captures/signout"):
            continue
        url = re.sub(r"\{(\w+)(:\w+)?\}", "x", path)
        answer = cap.client().request(method, url, headers={"Accept": "text/html"}, follow_redirects=False)
        signin = answer.status_code == 303 and "/captures/signin" in answer.headers.get("location", "")
        if not (signin or answer.status_code in (401, 403)):
            open_routes.append((method, path, answer.status_code))
    assert open_routes == []


def test_the_hubs_own_calls_need_its_secret_and_act_only_for_the_admin(cap, people):
    admin, ana, bo = people
    browser = cap.signed_in(ana)
    assert browser.get("/captures/internal/stats").status_code == 403, "a signed-in person is not the hub"
    assert cap.client().get("/captures/internal/search", params={"q": "Paris"}, headers={SECRET_HEADER: "wrong"}).status_code == 403
    hits = cap.client().get("/captures/internal/search", params={"q": "Paris"}, headers={SECRET_HEADER: SECRET}).json()["hits"]
    assert hits == [] or "Sydney" not in json.dumps(hits), "the hub's search shows the admin's pictures only"
    sydney = cap.client().get("/captures/internal/search", params={"q": "Sydney"}, headers={SECRET_HEADER: SECRET}).json()["hits"]
    assert sydney == [], "bo's town is not in the admin's search"
    paris = cap.client().get("/captures/internal/search", params={"q": "Paris"}, headers={SECRET_HEADER: SECRET}).json()["hits"]
    assert paris, "the admin's own town is found"


# ---------------------------------------------------------------- sharing: exactly what is shared, and gone the moment it is not

def _sees(browser, uid: str) -> dict[str, int]:
    return {"image": browser.get(f"/api/v1/captures/{uid}/rendition", params={"w": 160}).status_code, "file": browser.get(f"/api/v1/captures/{uid}/file").status_code}


def _two(cap):
    """Ana with two photos (one before and one after 2026-06-01) in an album, and Bo with one photo of his own."""
    ana, bo = cap.make("ana"), cap.make("bo")
    a, b = cap.signed_in(ana), cap.signed_in(bo)
    early = upload(a, jpeg_bytes("red", "2026:05:04 10:20:30"), "early.jpg")["uid"]
    late = upload(a, jpeg_bytes("blue", "2026:07:04 10:20:30"), "late.jpg")["uid"]
    album = a.post("/api/v1/captures/albums", json={"name": "Holiday", "kind": "manual"}).json()["uid"]
    a.post(f"/api/v1/captures/albums/{album}/items", json={"add": [late]})
    mine = upload(b, jpeg_bytes("green"), "bo.jpg")["uid"]
    return ana, bo, a, b, early, late, album, mine


def test_an_album_shared_as_viewer_shows_its_photos_and_nothing_else(cap):
    ana, bo, a, b, early, late, album, mine = _two(cap)
    assert _sees(b, late) == {"image": 404, "file": 404}
    assert b.get(f"/api/v1/captures/albums/{album}").status_code == 404
    assert a.post(f"/api/v1/captures/albums/{album}/share", json={"account": bo["id"], "role": "viewer"}).status_code == 200
    listed = {x["uid"]: x for x in b.get("/api/v1/captures/albums").json()["albums"]}
    assert listed[album]["role"] == "viewer" and listed[album]["owner_name"] == "Ana"
    page = b.get("/api/v1/captures", params={"album": album}).json()["items"]
    assert [(i["uid"], i["theirs"], i["by"]) for i in page] == [(late, True, "Ana")]
    assert _sees(b, late) == {"image": 200, "file": 200}
    assert _sees(b, early) == {"image": 404, "file": 404}, "a photo of hers outside the album stays hers"
    assert late not in json.dumps(b.get("/api/v1/captures").json()), "a shared album is not the timeline"
    # A viewer changes nothing: not the album, not her photo, and adds nothing to it.
    assert b.patch(f"/api/v1/captures/albums/{album}", json={"name": "Mine now"}).status_code == 404
    assert b.post(f"/api/v1/captures/albums/{album}/items", json={"add": [mine]}).status_code == 422
    assert b.post(f"/api/v1/captures/albums/{album}/items", json={"remove": [late]}).status_code == 422
    assert b.post(f"/api/v1/captures/albums/{album}/share", json={"account": bo["id"], "role": "contributor"}).status_code == 404
    assert b.delete(f"/api/v1/captures/albums/{album}").status_code == 404
    assert b.post("/api/v1/captures/items", json={"uids": [late], "bin": True}).json()["changed"] == 0
    assert b.post("/api/v1/captures/items", json={"uids": [late], "favourite": True}).json()["changed"] == 0
    assert b.get(f"/api/v1/captures/{late}/people").status_code == 404, "another's faces are never shown"
    assert a.get(f"/api/v1/captures", params={"album": album}).json()["items"][0]["uid"] == late
    # Taken off: gone at once, the files by their address too.
    a.post(f"/api/v1/captures/albums/{album}/unshare", json={"account": bo["id"]})
    assert _sees(b, late) == {"image": 404, "file": 404}
    assert b.get(f"/api/v1/captures/albums/{album}").status_code == 404
    assert album not in json.dumps(b.get("/api/v1/captures/albums").json())


def test_a_contributors_photos_stay_theirs_and_leave_with_them(cap):
    ana, bo, a, b, early, late, album, mine = _two(cap)
    a.post(f"/api/v1/captures/albums/{album}/share", json={"account": bo["id"], "role": "contributor"})
    assert b.post(f"/api/v1/captures/albums/{album}/items", json={"add": [mine, early]}).json() == {"added": 1, "removed": 0}, "only his own"
    assert _sees(a, mine) == {"image": 200, "file": 200}
    shown = {i["uid"]: i.get("theirs", False) for i in a.get("/api/v1/captures", params={"album": album}).json()["items"]}
    assert shown == {late: False, mine: True}
    conn = cap.conn()
    try:
        assert conn.execute("SELECT owner FROM captures_items WHERE uid = ?", (mine,)).fetchone()[0] == bo["id"], "his photo stays his"
    finally:
        conn.close()
    assert a.get("/captures/settings").status_code == 200
    used = {who: cap.signed_in(x).get("/api/v1/captures/summary").json()["total"] for who, x in (("ana", ana), ("bo", bo))}
    assert used == {"ana": 2, "bo": 1}, "only one's own photos count"
    # The owner takes his photo out of her album: it is not deleted, and he no longer shares it with her.
    assert a.post(f"/api/v1/captures/albums/{album}/items", json={"remove": [mine]}).json()["removed"] == 1
    assert _sees(a, mine) == {"image": 404, "file": 404}
    assert _sees(b, mine) == {"image": 200, "file": 200}
    b.post(f"/api/v1/captures/albums/{album}/items", json={"add": [mine]})
    assert b.post("/api/v1/captures/items", json={"uids": [late], "bin": True}).json()["changed"] == 0, "only the owner bins"
    assert b.post(f"/api/v1/captures/albums/{album}/leave").status_code == 200
    assert _sees(a, mine) == {"image": 404, "file": 404}
    assert _sees(b, late) == {"image": 404, "file": 404}
    assert a.post(f"/api/v1/captures/albums/{album}/leave").status_code == 422, "the owner deletes instead"


def test_a_partner_sees_from_the_day_on_in_their_timeline_only_when_they_choose(cap):
    ana, bo, a, b, early, late, album, mine = _two(cap)
    assert b.post("/captures/settings/partners/%d/shown" % ana["id"], data={"shown": "1"}).status_code == 404, "no one shares with him yet"
    assert a.post("/captures/settings/partners", data={"partner": str(bo["id"]), "since": "2026-06-01"}, follow_redirects=False).status_code == 303
    assert _sees(b, late) == {"image": 200, "file": 200}
    assert _sees(b, early) == {"image": 404, "file": 404}, "before the day she chose"
    assert [i["uid"] for i in b.get("/api/v1/captures").json()["items"]] == [mine], "not in his timeline until he says so"
    assert "Show Ana" in b.get("/captures/settings").text
    b.post("/captures/settings/partners/%d/shown" % ana["id"], data={"shown": "1"})
    got = {i["uid"]: i.get("by") for i in b.get("/api/v1/captures").json()["items"]}
    assert got == {late: "Ana", mine: None}
    assert any(m["month"] == "2026-07" for m in b.get("/api/v1/captures/summary").json()["months"])
    assert b.get("/api/v1/captures", params={"q": "late"}).json()["items"] == [], "his search is his own photos"
    assert b.get("/api/v1/captures/summary").json()["total"] == 1, "her photos are not his to count"
    assert b.post("/api/v1/captures/items", json={"uids": [late], "archived": True}).json()["changed"] == 0
    a.post("/captures/settings/partners/%d/stop" % bo["id"])
    assert _sees(b, late) == {"image": 404, "file": 404}
    assert [i["uid"] for i in b.get("/api/v1/captures").json()["items"]] == [mine]
    # Archived or binned photos are never shared.
    a.post("/captures/settings/partners", data={"partner": str(bo["id"])})
    a.post("/api/v1/captures/items", json={"uids": [early], "archived": True})
    assert _sees(b, early) == {"image": 404, "file": 404}


def test_the_phone_sees_what_is_shared_until_it_is_taken_away(cap):
    """The phone shows shared albums and a partner's photos (when chosen) like the browser, read-only, and loses them at once."""
    admin, ana = cap.admin(), cap.make("ana")
    a = cap.signed_in(ana)
    late = upload(a, jpeg_bytes("blue"), "late.jpg")["uid"]
    album = a.post("/api/v1/captures/albums", json={"name": "Holiday", "kind": "manual"}).json()["uid"]
    a.post(f"/api/v1/captures/albums/{album}/items", json={"add": [late]})
    phone = cap.client()
    head = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
    assert phone.get(f"/api/v1/captures/{late}/rendition", headers=head).status_code == 404
    a.post(f"/api/v1/captures/albums/{album}/share", json={"account": admin["id"], "role": "viewer"})
    listed = phone.get("/api/v1/captures/albums", headers=head).json()["albums"]
    assert [(x["uid"], x["role"]) for x in listed if x["uid"] == album] == [(album, "viewer")]
    page = phone.get("/api/v1/captures", params={"album": album}, headers=head).json()
    assert [(i["uid"], i.get("theirs")) for i in page["items"]] == [(late, True)]
    shown = phone.get(f"/api/v1/captures/{late}/rendition", headers=head)
    assert shown.status_code == 200 and "no-cache" in shown.headers["cache-control"]
    assert phone.get(f"/api/v1/captures/{late}", headers=head).json()["by"] == "Ana"
    assert phone.post("/api/v1/captures/items", json={"uids": [late], "favourite": True}, headers=head).json() != {"changed": 1}
    assert late not in phone.get("/api/v1/captures", headers=head).text, "not in the timeline: no partner share"
    a.post(f"/api/v1/captures/albums/{album}/unshare", json={"account": admin["id"]})
    assert phone.get(f"/api/v1/captures/{late}/rendition", headers=head).status_code == 404, "gone at once"
    a.post("/captures/settings/partners", data={"partner": str(admin["id"])})
    assert late not in phone.get("/api/v1/captures", headers=head).text, "off until the admin chooses to show them"
    cap.signed_in(admin).post(f"/captures/settings/partners/{ana['id']}/shown", data={"shown": "1"})
    assert late in phone.get("/api/v1/captures", headers=head).text
    assert phone.get(f"/api/v1/captures/{late}/file", headers=head).status_code == 200


def test_a_phone_signs_in_to_its_own_account_and_out(cap):
    ana = cap.make("ana")
    phone = cap.client()
    assert phone.post("/api/v1/captures/signin", json={"username": "ana", "password": "wrong password here"}).json()["error"] == "wrong"
    made = phone.post("/api/v1/captures/signin", json={"username": "ana", "password": PASSWORD, "device": "Pixel 8"}).json()
    head = {"Authorization": f"Bearer {made['token']}"}
    assert made["account"]["username"] == "ana"
    mine = upload(cap.signed_in(ana), jpeg_bytes("red"), "mine.jpg")["uid"]
    assert mine in phone.get("/api/v1/captures", headers=head).text
    assert "Pixel 8" in cap.signed_in(ana).get("/captures/settings").text
    assert phone.post("/api/v1/captures/signout", headers=head).status_code == 204
    assert phone.get("/api/v1/captures", headers=head).status_code == 401
    again = phone.post("/api/v1/captures/signin", json={"username": "ana", "password": PASSWORD, "device": "Tablet"}).json()["token"]
    browser = cap.signed_in(ana)
    device = re.search(r"/captures/settings/devices/(\d+)/remove", browser.get("/captures/settings").text).group(1)
    browser.post(f"/captures/settings/devices/{device}/remove")
    assert phone.get("/api/v1/captures", headers={"Authorization": f"Bearer {again}"}).status_code == 401, "signed out from Settings"
    for _ in range(12):
        phone.post("/api/v1/captures/signin", json={"username": "ana", "password": "still wrong"})
    assert phone.post("/api/v1/captures/signin", json={"username": "ana", "password": PASSWORD}).status_code == 429, "rate-limited"


def test_an_import_from_immich_is_only_ever_the_own_accounts(cap):
    """The admin cannot start or stop one for someone else; a person's import shows on their Settings only."""
    admin, ana = cap.admin(), cap.make("ana")
    conn = cap.conn()
    try:
        conn.execute("INSERT INTO captures_imports (owner, state, url, phase, started_at, updated_at) VALUES (?, 'running', 'https://anas.test/api', 'timeline', '', '')", (ana["id"],))
        conn.commit()
    finally:
        conn.close()
    boss = cap.signed_in(admin)
    assert "anas.test" not in boss.get("/captures/settings").text
    boss.post("/captures/settings/immich/stop", data={"account": str(ana["id"])})
    assert "anas.test" in cap.signed_in(ana).get("/captures/settings").text
    conn = cap.conn()
    try:
        assert conn.execute("SELECT state FROM captures_imports WHERE owner = ?", (ana["id"],)).fetchone()[0] == "running"
        assert conn.execute("SELECT COUNT(*) FROM captures_imports WHERE owner = ?", (admin["id"],)).fetchone()[0] == 0
    finally:
        conn.close()
