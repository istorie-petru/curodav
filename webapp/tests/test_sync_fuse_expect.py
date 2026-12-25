"""A Yes on the computer is one question, not two (src/sync_fuse.py expect, canon 5.1)."""

from __future__ import annotations

from src import sync_fuse
from tests.test_api_access import app_client  # noqa: F401
from tests.test_sync_pairing import fake, home  # noqa: F401


def test_expected_paths_pass_but_others_and_an_emptied_folder_still_stop():
    w = sync_fuse.Window()
    w.expect("f", [f"a{i}" for i in range(40)], now=1000)
    for i in range(40):
        w.add("f", "delete", f"a{i}", at=1001)
    assert w.verdict("f", 960, now=1002) == "", "the computer already asked"
    for i in range(25):
        w.add("f", "delete", f"b{i}", at=1003)
    assert "25 files were deleted" in w.verdict("f", 935, now=1004), "what it did not announce still counts"
    e = sync_fuse.Window()
    e.expect("g", [f"x{i}" for i in range(30)], now=1)
    for i in range(30):
        e.add("g", "delete", f"x{i}", at=2)
    assert "all 30 files" in e.verdict("g", 0, now=3), "an emptied folder stops even when approved"
    late = sync_fuse.Window()
    late.expect("h", [f"y{i}" for i in range(30)], now=1)
    for i in range(30):
        late.add("h", "delete", f"y{i}", at=1000)
    assert late.verdict("h", 1000, now=1000) != "", "an approval runs out after 15 minutes"


def test_the_expect_call_is_sealed_and_only_for_own_folders(app_client, fake, home):  # noqa: F811
    from src import syncthing_service as st
    from tests.test_sync_pairing import DESKTOP, OTHER, _key, _pair, _signed

    private, public = _key()
    computer = _pair(app_client, public).json()["computer_id"]
    fake.folders.append({"id": "curodav-notes", "label": "Notes", "path": "/x", "devices": [{"deviceID": DESKTOP}]})
    fake.folders.append({"id": "theirs", "label": "Theirs", "path": "/x", "devices": [{"deviceID": OTHER}]})
    real = fake.__call__

    def call(conn, method, path, body=None):
        for f in fake.folders:
            if path == "/rest/config/folders/" + f["id"] and method == "GET":
                return f
        return real(conn, method, path, body)

    st._call = call
    ok = _signed(app_client, private, computer, "POST", "/api/v1/sync/expect", {"folder_id": "curodav-notes", "deleted": ["a.md", "b.md"]})[0]
    assert ok.status_code == 200 and ok.json() == {"expected": 2}
    assert _signed(app_client, private, computer, "POST", "/api/v1/sync/expect", {"folder_id": "theirs", "deleted": ["a.md"]})[0].status_code == 404
    assert app_client.post("/api/v1/sync/expect", json={"folder_id": "curodav-notes"}).status_code == 401
    assert {"a.md", "b.md"} <= set(sync_fuse._WINDOW.expected["curodav-notes"])


def test_repeated_bad_signatures_from_one_address_are_dropped(app_client, fake, home):  # noqa: F811
    import base64

    from src import sync_computers
    from tests.test_sync_pairing import _key, _pair, _signed

    sync_computers.reset_failures()
    private, public = _key()
    computer = _pair(app_client, public).json()["computer_id"]
    thief, _ = _key()
    for _ in range(sync_computers.FAIL_MAX):
        assert _signed(app_client, thief, computer, "GET", "/api/v1/sync")[0].status_code == 404
    assert _signed(app_client, private, computer, "GET", "/api/v1/sync")[0].status_code == 404, "this address is dropped for a while"
    sync_computers.reset_failures()


def test_only_the_tunnel_may_name_the_caller():
    from src import sync_computers

    class R:
        def __init__(self, host, headers):
            self.client = type("C", (), {"host": host})()
            self.headers = headers

    assert sync_computers.failure_key(R("127.0.0.1", {"cf-connecting-ip": "203.0.113.5"})) == "203.0.113.5"
    assert sync_computers.failure_key(R("192.168.1.50", {"cf-connecting-ip": "203.0.113.5"})) == "192.168.1.50", "a LAN caller can't rotate it"
