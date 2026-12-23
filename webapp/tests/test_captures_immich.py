"""Bringing photos from Immich (immich.py), against a fake Immich shaped like its OpenAPI description (no real Immich needed):
each person into their own account only, originals with Immich's details, duplicates skipped but kept in albums, the trash and
other people's assets skipped, named faces kept as hints, carrying on after a dropped connection, stopping when the account is full,
the key encrypted and gone at the end, and nothing but reads sent to Immich."""

from __future__ import annotations

import base64
import hashlib
import json
import logging

import httpx
import pytest

from src.apps.captures import immich
from src.apps.captures.ai import work as ai_work
from tests.captures_helpers import cap, jpeg_bytes, upload  # noqa: F401

ME, OTHER = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
KEY = "immich-test-key-0123456789abcdef"
URL = "https://photos.test"


def _sha1(data: bytes) -> str:
    return base64.b64encode(hashlib.sha1(data).digest()).decode()  # noqa: S324  Immich's checksum shape


class FakeImmich:
    """The few routes the importer reads, with the shapes of Immich's API: /users/me, /server/version, /people, /search/metadata
    (cursor pages), /assets/{id}/original, /faces and /albums. Every request is kept to check nothing but reads were sent."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.assets: list[dict] = []
        self.albums: list[dict] = []
        self.requests: list[tuple[str, str]] = []
        self.drop_once: set[str] = set()
        self.redirect_to = ""

    def asset(self, aid: str, data: bytes, name: str = "a.jpg", owner: str = ME, **extra) -> dict:
        self.files[aid] = data
        exif = {"latitude": 45.75, "longitude": 21.23, "make": "Canon", "model": "Canon EOS R6", "description": "At the lake",
                "dateTimeOriginal": "2019-07-01T10:00:00.000Z", "timeZone": "Europe/Bucharest", "fileSizeInByte": len(data), **extra.pop("exif", {})}
        row = {"id": aid, "ownerId": owner, "checksum": _sha1(data), "originalFileName": name, "type": "IMAGE", "isTrashed": False,
               "isFavorite": False, "isArchived": False, "visibility": "timeline", "localDateTime": "2019-07-01T13:00:00.000Z",
               "exifInfo": exif, "people": [], "faces": [], "albums": [], **extra}
        self.assets.append(row)
        return row

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        if request.headers.get("x-api-key") != KEY:
            return httpx.Response(401, json={"message": "Invalid API key"})
        path = request.url.path.removeprefix("/api")
        if self.redirect_to:
            return httpx.Response(302, headers={"location": self.redirect_to})
        if path == "/users/me":
            return httpx.Response(200, json={"id": ME, "name": "Ana", "email": "ana@photos.test"})
        if path == "/server/version":
            return httpx.Response(200, json={"major": 3, "minor": 2, "patch": 1})
        if path == "/people":
            return httpx.Response(200, json={"people": [{"id": "p-ion", "name": "Ion", "isHidden": False}, {"id": "p-x", "name": "", "isHidden": False}],
                                             "hasNextPage": False, "total": 2, "hidden": 0})
        if path == "/search/metadata" and request.method == "POST":
            return self._search(json.loads(request.content))
        if path.startswith("/assets/") and path.endswith("/original"):
            aid = path.split("/")[2]
            if aid in self.drop_once:
                self.drop_once.discard(aid)
                raise httpx.ReadError("connection dropped")
            return httpx.Response(200, content=self.files[aid], headers={"content-type": "application/octet-stream"})
        if path == "/faces":
            row = next(a for a in self.assets if a["id"] == request.url.params["id"])
            return httpx.Response(200, json=row["faces"])
        if path == "/albums":
            owned = request.url.params.get("isOwned") == "true"
            return httpx.Response(200, json=[{k: v for k, v in a.items() if k != "assets"} for a in self.albums if a["owned"] == owned])
        return httpx.Response(404, json={"message": "Not found"})

    def _search(self, body: dict) -> httpx.Response:
        if body.get("albumIds"):
            album = next(a for a in self.albums if a["id"] == body["albumIds"][0])
            rows = [a for a in self.assets if a["id"] in album["assets"]]
        else:
            rows = [a for a in self.assets if a["visibility"] == body.get("visibility", "timeline") and not a.get("in_trash_only")]
        start = int(body.get("cursor") or 0)
        size = int(body.get("size") or 250)
        page = rows[start:start + size]
        nxt = str(start + size) if start + size < len(rows) else None
        return httpx.Response(200, json={"assets": {"items": page, "count": len(page), "nextCursor": nxt, "nextPage": None}})


@pytest.fixture
def fake(monkeypatch):
    immich_fake = FakeImmich()
    monkeypatch.setattr(immich, "TRANSPORT", httpx.MockTransport(immich_fake.handler))
    monkeypatch.setattr(immich, "PAGE", 2)  # several pages with a handful of photos
    monkeypatch.setattr(immich, "PAUSE", {"light": 0, "normal": 0, "strong": 0})
    return immich_fake


def _run(cap, steps: int = 50) -> None:
    conn = cap.conn()
    try:
        for _ in range(steps):
            if not immich.step(conn, cap.data):
                break
    finally:
        conn.close()


def _row(cap, sql: str, *args):
    conn = cap.conn()
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def test_brings_originals_with_their_details_into_the_own_account_only(cap, fake, caplog):
    ana, bob = cap.make("ana"), cap.make("bob")
    browser = cap.signed_in(ana)
    kept = jpeg_bytes("blue")
    uid_kept = upload(browser, kept, "kept.jpg")["uid"]
    first = jpeg_bytes("red")
    fake.asset("a1", first, "lake.jpg", isFavorite=True,
                       faces=[{"id": "f1", "boundingBoxX1": 10, "boundingBoxY1": 10, "boundingBoxX2": 50, "boundingBoxY2": 60, "imageWidth": 120, "imageHeight": 80,
                               "person": {"id": "p-ion", "name": "Ion"}}], people=[{"id": "p-ion", "name": "Ion"}])
    fake.asset("a2", jpeg_bytes("green"), "hill.jpg", visibility="archive", isArchived=True)
    fake.asset("a3", kept, "kept-again.jpg")  # already kept: skipped, still put in the album
    fake.asset("a4", jpeg_bytes("yellow"), "theirs.jpg", owner=OTHER)
    fake.asset("a5", jpeg_bytes("white"), "binned.jpg", isTrashed=True)
    fake.asset("a6", b"not a picture", "notes.txt", type="OTHER")
    fake.albums = [{"id": "al1", "albumName": "Summer", "description": "Lakes", "order": "asc", "albumThumbnailAssetId": "a1", "owned": True, "assets": ["a1", "a3"]},
                   {"id": "al2", "albumName": "Bob's trip", "owned": False, "assets": ["a4"]}]

    caplog.set_level(logging.DEBUG)
    answer = browser.post("/captures/settings/immich", data={"url": URL, "key": KEY}, follow_redirects=False)
    assert answer.status_code == 303, answer.text
    sealed = _row(cap, "SELECT secret FROM captures_imports WHERE owner = ?", ana["id"])[0]["secret"]
    assert sealed and KEY.encode() not in sealed, "the key is kept encrypted"
    _run(cap)

    state = _row(cap, "SELECT * FROM captures_imports WHERE owner = ?", ana["id"])[0]
    assert state["state"] == "done" and state["secret"] is None, "the key is deleted at the end"
    assert KEY not in caplog.text, "the key is never logged"
    assert {m for m, _ in fake.requests} <= {"GET", "POST"} and all(p == "/api/search/metadata" for m, p in fake.requests if m == "POST"), "only reads"

    items = {r["uid"]: r for r in _row(cap, "SELECT * FROM captures_items WHERE owner = ?", ana["id"])}
    assert len(items) == 3, "the kept photo, a1 and a2; not the duplicate, the other's, the binned or the text file"
    lake = next(r for r in items.values() if r["path"].endswith("lake.jpg"))
    assert lake["favourite"] == 1 and lake["description"] == "At the lake" and lake["camera"] == "Canon EOS R6"
    assert lake["taken_at"] == "2019-07-01T13:00:00" and abs(lake["lat"] - 45.75) < 1e-6
    hill = next(r for r in items.values() if r["path"].endswith("hill.jpg"))
    assert hill["archived"] == 1
    assert (cap.owner(ana).root / lake["path"]).read_bytes() == first, "the original, byte for byte"

    album = _row(cap, "SELECT * FROM captures_albums WHERE owner = ?", ana["id"])
    assert [(a["name"], a["description"], a["sort"], a["cover"]) for a in album] == [("Summer", "Lakes", "oldest", lake["uid"])]
    in_album = {r["item"] for r in _row(cap, "SELECT item FROM captures_album_items WHERE album = ?", album[0]["uid"])}
    assert in_album == {lake["uid"], uid_kept}, "the duplicate is in the album as the photo already kept"

    ion = _row(cap, "SELECT id, name FROM captures_people WHERE owner = ?", ana["id"])
    assert [p["name"] for p in ion] == ["Ion"], "named people only"
    hint = _row(cap, "SELECT * FROM captures_face_hints WHERE owner = ?", ana["id"])
    assert len(hint) == 1 and hint[0]["uid"] == lake["uid"] and hint[0]["person"] == ion[0]["id"]
    assert abs(hint[0]["x2"] - 50 / 120) < 1e-6 and abs(hint[0]["y2"] - 60 / 80) < 1e-6

    page = browser.get("/captures/settings").text
    assert "Bob&#39;s trip" in page or "Bob's trip" in page, "albums shared with the person are listed, not brought"
    assert _row(cap, "SELECT COUNT(*) AS n FROM captures_items WHERE owner = ?", bob["id"])[0]["n"] == 0


def test_carries_on_after_a_dropped_connection_and_a_restart(cap, fake):
    ana = cap.make("ana")
    for n in range(5):
        fake.asset(f"b{n}", jpeg_bytes((n * 40, 10, 10)), f"p{n}.jpg")
    fake.drop_once = {"b3"}
    browser = cap.signed_in(ana)
    browser.post("/captures/settings/immich", data={"url": URL, "key": KEY})
    _run(cap)  # stops at the dropped download: it waits for the next round
    state = _row(cap, "SELECT state, note FROM captures_imports WHERE owner = ?", ana["id"])[0]
    assert state["state"] == "running" and "reached" in state["note"]
    fetched = len([p for m, p in fake.requests if p.endswith("/original")])
    _run(cap)  # as after a restart: the same rows, where it stopped
    assert _row(cap, "SELECT state FROM captures_imports WHERE owner = ?", ana["id"])[0]["state"] == "done"
    assert _row(cap, "SELECT COUNT(*) AS n FROM captures_items WHERE owner = ?", ana["id"])[0]["n"] == 5
    again = [p for m, p in fake.requests if p.endswith("/original")][fetched:]
    assert again == ["/api/assets/b3/original", "/api/assets/b4/original"], "only what was left is downloaded again"


def test_stops_when_the_account_is_full_and_carries_on_later(cap, fake):
    one = jpeg_bytes("red")
    ana = cap.make("ana", limit=len(one) + 10)
    fake.asset("c1", one, "c1.jpg")
    fake.asset("c2", jpeg_bytes("blue"), "c2.jpg")
    browser = cap.signed_in(ana)
    browser.post("/captures/settings/immich", data={"url": URL, "key": KEY})
    _run(cap)
    state = _row(cap, "SELECT state, secret FROM captures_imports WHERE owner = ?", ana["id"])[0]
    assert state["state"] == "full" and state["secret"] is None
    assert browser.get("/api/v1/captures/summary").json()["immich"] == "full"
    assert "Stopped: no room left" in browser.get("/captures/settings").text
    assert browser.post("/captures/settings/immich", data={"url": URL, "key": KEY}, follow_redirects=False).status_code == 303
    assert _row(cap, "SELECT state FROM captures_imports WHERE owner = ?", ana["id"])[0]["state"] == "running"


def test_refuses_bad_addresses_keys_and_other_hosts(cap, fake):
    ana = cap.make("ana")
    browser = cap.signed_in(ana)
    for url in ("ftp://photos.test", "file:///etc/passwd", "https://user:pw@photos.test", "photos.test"):
        assert browser.post("/captures/settings/immich", data={"url": url, "key": KEY}).status_code == 400
    assert "did not accept" in browser.post("/captures/settings/immich", data={"url": URL, "key": "wrong-key-0123456789"}).text
    fake.redirect_to = "https://elsewhere.test/api/users/me"
    assert "another address" in browser.post("/captures/settings/immich", data={"url": URL, "key": KEY}).text
    assert not _row(cap, "SELECT * FROM captures_imports")
    assert immich.clean_url("https://photos.test/api/") == "https://photos.test/api"
    assert immich.clean_url("http://192.168.1.5:2283") == "http://192.168.1.5:2283/api"


def test_stop_deletes_the_key(cap, fake):
    ana = cap.make("ana")
    fake.asset("d1", jpeg_bytes("red"), "d1.jpg")
    browser = cap.signed_in(ana)
    browser.post("/captures/settings/immich", data={"url": URL, "key": KEY})
    assert "Stop the import" in browser.get("/captures/settings").text
    browser.post("/captures/settings/immich/stop")
    state = _row(cap, "SELECT state, secret FROM captures_imports WHERE owner = ?", ana["id"])[0]
    assert state == {"state": "stopped", "secret": None}
    _run(cap)
    assert not [p for m, p in fake.requests if p.endswith("/original")], "a stopped import reads nothing more"


def test_an_imported_name_finds_its_face(cap):
    """When the AI worker finds a face where Immich had a named box, that face is the named person's."""
    ana = cap.make("ana")
    who = cap.owner(ana)
    conn = cap.conn()
    try:
        conn.execute("INSERT INTO captures_people (owner, name, created_at, updated_at) VALUES (?, 'Ion', '', '')", (ana["id"],))
        person = conn.execute("SELECT id FROM captures_people").fetchone()[0]
        conn.execute("INSERT INTO captures_items (uid, owner, hash, path, kind, taken_at, taken_day, added_at) VALUES ('u1', ?, 'h', 'p', 'photo', '', '', '')", (ana["id"],))
        conn.execute("INSERT INTO captures_face_hints (owner, uid, x1, y1, x2, y2, person) VALUES (?, 'u1', 0.1, 0.1, 0.4, 0.5, ?)", (ana["id"], person))
        far = conn.execute("INSERT INTO captures_faces (owner, uid, x1, y1, x2, y2, score, vector, made_at) VALUES (?, 'u1', 0.6, 0.6, 0.9, 0.9, 1, x'00', '')", (ana["id"],)).lastrowid
        near = conn.execute("INSERT INTO captures_faces (owner, uid, x1, y1, x2, y2, score, vector, made_at) VALUES (?, 'u1', 0.12, 0.1, 0.42, 0.48, 1, x'00', '')", (ana["id"],)).lastrowid
        ai_work._take_hints(conn, who, "u1", [(far, (0.6, 0.6, 0.9, 0.9)), (near, (0.12, 0.1, 0.42, 0.48))])
        faces = dict(conn.execute("SELECT id, person FROM captures_faces").fetchall())
        assert faces == {far: None, near: person}
        assert conn.execute("SELECT COUNT(*) FROM captures_face_hints").fetchone()[0] == 0
    finally:
        conn.close()
