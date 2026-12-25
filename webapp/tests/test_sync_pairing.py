"""In-person pairing and signed calls for folder sync (src/sync_computers.py, api_sync.sealed; canon 5.1, FS-8), and the server's
own delete fuse (src/sync_fuse.py, FS-6)."""

from __future__ import annotations

import base64

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from src import sync_computers, sync_fuse, syncthing_service as st
from tests.test_api_access import _conn, app_client  # noqa: F401
from tests.test_syncthing_libraries import FakeSyncthing

DESKTOP = "ABCDEFG-HIJKLMN-OPQRSTU-VWXYZ23-4567ABC-DEFGHIJ-KLMNOPQ-RSTUVWX"
OTHER = "BBCDEFG-HIJKLMN-OPQRSTU-VWXYZ23-4567ABC-DEFGHIJ-KLMNOPQ-RSTUVWX"


@pytest.fixture
def fake(monkeypatch):
    fake = FakeSyncthing()
    monkeypatch.setattr(st, "_call", fake)
    monkeypatch.setattr(st, "running", lambda conn=None: True)
    return fake


@pytest.fixture
def home(monkeypatch):
    """The test client's address counts as the home network unless a tunnel header says otherwise."""
    from src import auth

    auth.reset_rate_limits()
    real = sync_computers.at_home
    monkeypatch.setattr(sync_computers, "at_home", lambda request: not any(request.headers.get(h) for h in sync_computers.TUNNEL_HEADERS))
    yield real
    auth.reset_rate_limits()  # the failed pairings count as failed logins; the next test signs in from the same address
    sync_computers.reset_failures()  # and the refused signatures count against the address


def _key():
    private = Ed25519PrivateKey.generate()
    public = base64.b64encode(private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    return private, public


def _pair(client, public, code=None, password="s3cret-pass", headers=None):
    with _conn(client) as conn:
        code = code or sync_computers.new_code(conn)
    return client.post("/api/v1/sync/pair", json={"code": code, "password": password, "name": "Laptop", "public_key": public,
                                                  "syncthing_id": DESKTOP, "folders": ["music", "notes"]}, headers=headers or {})


def _signed(client, private, computer_id, method, path, json_body=None):
    import json as _json

    nonce = client.get("/api/v1/sync/challenge", headers={"X-Curodav-Computer": computer_id}).json()["challenge"]
    raw = _json.dumps(json_body).encode() if json_body is not None else b""
    sig = base64.b64encode(private.sign(sync_computers.signed_message(nonce, method, path, raw))).decode()
    headers = {"X-Curodav-Computer": computer_id, "X-Curodav-Challenge": nonce, "X-Curodav-Signature": sig}
    if json_body is not None:
        headers["Content-Type"] = "application/json"
    return client.request(method, path, content=raw or None, headers=headers), nonce, sig


def test_pairing_needs_home_code_and_password_and_then_signed_calls_work(app_client, fake, home):
    private, public = _key()
    missing = app_client.get("/api/v1/no-such-thing").json()
    any_address = app_client.get("/api/v1/tasks")
    for refused in (_pair(app_client, public, password="wrong"), _pair(app_client, public, code="00000000"),
                    _pair(app_client, public, headers={"Cf-Connecting-Ip": "203.0.113.9"})):
        assert (refused.status_code, refused.json()) == (any_address.status_code, any_address.json()), "never through the tunnel, never why"
    answer = _pair(app_client, public)
    assert answer.status_code == 200, answer.text
    computer = answer.json()["computer_id"]
    assert any(d.get("deviceID") == DESKTOP for d in fake.devices), "its Syncthing is paired"
    with _conn(app_client) as conn:
        stored = sync_computers.computers(conn)[computer]
    assert stored["public_key"] == public and "password" not in str(stored)

    ok, nonce, sig = _signed(app_client, private, computer, "POST", "/api/v1/sync/share", {"kind": "music", "device_id": DESKTOP})
    assert ok.status_code == 200, ok.text
    assert ok.json()["folder_id"] == "curodav-music"
    # the same challenge again (a replay) is refused
    again = app_client.post("/api/v1/sync/share", content=b'{"kind": "music", "device_id": "%s"}' % DESKTOP.encode(),
                            headers={"X-Curodav-Computer": computer, "X-Curodav-Challenge": nonce, "X-Curodav-Signature": sig, "Content-Type": "application/json"})
    assert again.status_code == 404 and again.json() == missing
    # least access: not listed, not someone else's device
    assert _signed(app_client, private, computer, "POST", "/api/v1/sync/share", {"kind": "photos", "device_id": DESKTOP})[0].status_code == 404
    assert _signed(app_client, private, computer, "POST", "/api/v1/sync/share", {"kind": "music", "device_id": OTHER})[0].status_code == 404
    # another key, or a changed body, gets nothing
    thief, _ = _key()
    assert _signed(app_client, thief, computer, "GET", "/api/v1/sync")[0].status_code == 404
    assert _signed(app_client, private, computer, "GET", "/api/v1/sync")[0].status_code == 200
    # strangers can't even get a challenge
    assert app_client.get("/api/v1/sync/challenge", headers={"X-Curodav-Computer": "pc-nope"}).status_code == 401
    # removing it cuts it at once
    with _conn(app_client) as conn:
        sync_computers.remove(conn, computer)
    assert app_client.get("/api/v1/sync/challenge", headers={"X-Curodav-Computer": computer}).status_code == 401


def test_a_code_works_once_and_too_many_tries_are_dropped(app_client, fake, home):
    _, public = _key()
    with _conn(app_client) as conn:
        code = sync_computers.new_code(conn)
    assert _pair(app_client, public, code=code).status_code == 200
    assert _pair(app_client, public, code=code).status_code == 401, "used once"
    for _ in range(12):
        _pair(app_client, public, password="nope")
    assert _pair(app_client, public).status_code == 401, "rate limited like failed logins"


def test_home_network_means_private_address_and_no_tunnel_header(home):
    class R:
        def __init__(self, host, headers=None):
            self.client = type("C", (), {"host": host})()
            self.headers = headers or {}

    at_home = home
    assert at_home(R("192.168.1.20")) and at_home(R("127.0.0.1"))
    assert not at_home(R("127.0.0.1", {"cf-connecting-ip": "1.2.3.4"}))
    assert not at_home(R("8.8.8.8")) and not at_home(R("testclient"))


def test_server_fuse_window_rule():
    w = sync_fuse.Window()
    for i in range(15):
        w.add("f", "delete", f"a{i}", at=1000)
    assert w.verdict("f", 985, now=1001) == "", "under 20 files"
    for i in range(15, 30):
        w.add("f", "delete", f"a{i}", at=1100)
    assert "30 files were deleted" in w.verdict("f", 970, now=1101)
    assert w.verdict("f", 970, now=1000 + 601 + 100) == "", "older than ten minutes no longer counts (15 left)"
    big = sync_fuse.Window()
    for i in range(25):
        big.add("g", "delete", f"x{i}", at=1)
    assert big.verdict("g", 5000, now=2) == "", "25 of 5025 is under 2%"
    rw = sync_fuse.Window()
    for i in range(30):
        rw.add("h", "update", f"x{i}", at=1)
    assert "rewritten" in rw.verdict("h", 200, now=2)


def test_server_fuse_trips_pauses_rings_and_restores_from_the_bin(app_client, fake, tmp_path):
    folder = tmp_path / "Music"
    (folder / ".stversions" / "Enescu").mkdir(parents=True)
    for i in range(40):
        (folder / ".stversions" / "Enescu" / f"{i:02}~20261223-101010.flac").write_text("x")
    fake.folders.append({"id": "curodav-music", "label": "Music", "path": str(folder), "versioning": {"type": "trashcan"}})
    real = fake.__call__

    def call(conn, method, path, body=None):
        if path.startswith("/rest/config/folders/curodav-music") and method == "GET":
            return fake.folders[0]
        if path.startswith("/rest/db/status"):
            return {"localFiles": 60}
        return real(conn, method, path, body)

    import src.syncthing_service as svc

    svc._call = call
    events = [{"id": i, "data": {"folder": "curodav-music", "item": f"Enescu/{i:02}.flac", "action": "delete", "type": "file"}} for i in range(40)]
    with _conn(app_client) as conn:
        assert sync_fuse.feed(conn, events, sync_fuse.Window()) == ["curodav-music"]
        trip = sync_fuse.trips(conn)["curodav-music"]
        assert trip["deleted_count"] == 40
        assert any(c[0] == "PATCH" and c[2] == {"paused": True} for c in fake.calls)
        bell = conn.execute("SELECT title FROM notifications WHERE kind = 'problem'").fetchall()
        assert bell and "Music" in bell[-1][0]
        said = sync_fuse.resolve(conn, "curodav-music", "restore")
    assert "40 files brought back" in said
    assert len(list((folder / "Enescu").glob("*.flac"))) == 40
    assert any(c[0] == "PATCH" and c[2] == {"paused": False} for c in fake.calls)


def test_bin_keeps_ninety_days():
    assert st.VERSIONS["params"]["cleanoutDays"] == "90"


def test_settings_shows_a_code_lists_computers_and_answers_a_trip(app_client, fake, home, monkeypatch):
    from tests.test_api_access import _login

    monkeypatch.setattr(st, "binary", lambda: "syncthing")
    _login(app_client)
    origin = {"Origin": "http://testserver"}
    note = app_client.post("/settings/libraries/pair-code", headers=origin)
    assert note.status_code == 303 and "note=" not in note.headers["location"], "the code never travels in an address"
    shown = app_client.get("/settings/connections").text
    code = sync_computers.shown_code()["code"]
    assert "Code " in shown and code in shown and "curodav folders pair" not in shown
    _, public = _key()
    answer = _pair(app_client, public)
    assert answer.status_code == 200
    with _conn(app_client) as conn:
        sync_fuse._save_trips(conn, {"curodav-notes": {"label": "Notes", "reason": "30 files were deleted from a device within 10 minutes",
                                                      "deleted": [], "deleted_count": 30, "rewritten": 0, "at": 1}})
    page = app_client.get("/settings/connections")
    assert page.status_code == 200
    assert "Laptop" in page.text and "Notes is paused" in page.text and "Show a code" in page.text
    assert app_client.post("/settings/libraries/fuse", data={"folder": "curodav-notes", "answer": "yes"}, headers=origin).status_code == 303
    gone = app_client.post("/settings/libraries/computer-remove", data={"computer": answer.json()["computer_id"]}, headers=origin)
    assert gone.status_code == 303
    with _conn(app_client) as conn:
        assert sync_computers.computers(conn) == {} and sync_fuse.trips(conn) == {}



def test_signature_covers_the_query_and_a_computer_sees_only_its_own_folders(app_client, fake, home):
    private, public = _key()
    computer = _pair(app_client, public).json()["computer_id"]
    fake.folders.append({"id": "curodav-notes", "label": "Notes", "path": "/nonexistent", "devices": [{"deviceID": DESKTOP}], "versioning": {"type": "trashcan"}})
    fake.folders.append({"id": "theirs", "label": "Theirs", "path": "/nonexistent", "devices": [{"deviceID": OTHER}], "versioning": {"type": "trashcan"}})
    real = fake.__call__

    def call(conn, method, path, body=None):
        for f in fake.folders:
            if path == "/rest/config/folders/" + f["id"] and method == "GET":
                return f
        return real(conn, method, path, body)

    st._call = call
    with _conn(app_client) as conn:
        sync_fuse._save_trips(conn, {k: {"label": k, "reason": "r", "deleted": [], "deleted_count": 30, "rewritten": 0, "at": 1} for k in ("curodav-notes", "theirs")})
    trips, _, _ = _signed(app_client, private, computer, "GET", "/api/v1/sync/trips")
    assert [t["folder_id"] for t in trips.json()["items"]] == ["curodav-notes"]
    assert _signed(app_client, private, computer, "GET", "/api/v1/sync/bin?folder_id=curodav-notes")[0].status_code == 200
    assert _signed(app_client, private, computer, "GET", "/api/v1/sync/bin?folder_id=theirs")[0].status_code == 404
    assert _signed(app_client, private, computer, "POST", "/api/v1/sync/trips/theirs/yes", {})[0].status_code == 404
    # a signature made for one query does not open another
    nonce = app_client.get("/api/v1/sync/challenge", headers={"X-Curodav-Computer": computer}).json()["challenge"]
    sig = base64.b64encode(private.sign(sync_computers.signed_message(nonce, "GET", "/api/v1/sync/bin?folder_id=curodav-notes", b""))).decode()
    swapped = app_client.get("/api/v1/sync/bin?folder_id=theirs", headers={"X-Curodav-Computer": computer, "X-Curodav-Challenge": nonce, "X-Curodav-Signature": sig})
    assert swapped.status_code == 404


def test_a_computer_with_no_folders_listed_may_sync_none():
    assert not sync_computers.may_sync({"folders": []}, "music")
    assert sync_computers.may_sync({"folders": ["music"]}, "music") and not sync_computers.may_sync({"folders": ["music"]}, "notes")


def test_music_books_films_made_for_a_desktop_send_only(app_client, fake):
    with _conn(app_client) as conn:
        fake.devices.append({"deviceID": DESKTOP})
        st.share_kind(conn, app_client.app.state.settings.db_path, "music", DESKTOP)
        st.share_kind(conn, app_client.app.state.settings.db_path, "notes", DESKTOP)
    types = {f["id"]: f["type"] for f in fake.folders}
    assert types == {"curodav-music": "sendonly", "curodav-notes": "sendreceive"}


def test_one_code_also_connects_the_api_and_either_side_ends_both(app_client, fake, home):
    """FS-16: the pairing answers with the computer's own API connection; Leave on the computer, Remove in Settings, or revoking
    that connection under Connections each end the folder sync and the API connection together."""
    from src import access_tokens
    from tests.test_api_access import _login

    private, public = _key()
    answer = _pair(app_client, public).json()
    token = answer["token"]
    assert token and app_client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    with _conn(app_client) as conn:
        assert sync_computers.of_token(conn, sync_computers.computers(conn)[answer["computer_id"]]["token_uid"]) == answer["computer_id"]
    left, _, _ = _signed(app_client, private, answer["computer_id"], "POST", "/api/v1/sync/leave")
    assert left.json() == {"left": True}
    assert app_client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {token}"}).status_code == 401, "its connection went too"

    private, public = _key()
    answer = _pair(app_client, public).json()
    _login(app_client)
    origin = {"Origin": "http://testserver"}
    page = app_client.get("/settings/connections").text
    assert "Curodav on Laptop" not in page, "listed under Computers, not as a tool"
    with _conn(app_client) as conn:
        uid = sync_computers.computers(conn)[answer["computer_id"]]["token_uid"]
    assert app_client.post(f"/settings/api-access/tokens/{uid}/revoke", headers=origin).status_code == 303
    with _conn(app_client) as conn:
        assert sync_computers.computers(conn) == {} and access_tokens.check_token(conn, answer["token"]) is None


def test_the_same_computer_connecting_again_replaces_itself(app_client, fake, home):
    """Connecting again (a new key, the same Syncthing) leaves one entry; the old API connection stops working."""
    _, public = _key()
    first = _pair(app_client, public).json()
    _, public = _key()
    second = _pair(app_client, public).json()
    with _conn(app_client) as conn:
        assert list(sync_computers.computers(conn)) == [second["computer_id"]]
    assert app_client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {first['token']}"}).status_code == 401
    assert app_client.get("/api/v1/tasks", headers={"Authorization": f"Bearer {second['token']}"}).status_code == 200
