"""Settings, Libraries: Curodav's own Syncthing, pairing the user's computer and two-way folders where Curodav reads them."""

import pytest
from fastapi.testclient import TestClient

from src import db, main, media_books, media_calibre_audit, music
from src import syncthing_service as st


class FakeSyncthing:
    """Answers the few REST calls Curodav makes, like a Syncthing with one computer waiting and one folder offered."""
    def __init__(self):
        self.devices, self.folders, self.calls = [{"deviceID": "SERVER"}], [], []
        self.sequence = 5

    def __call__(self, conn, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/rest/system/status":
            return {"myID": "SERVER"}
        if path == "/rest/system/connections":
            return {"connections": {"PC": {"connected": True}}}
        if path == "/rest/config/devices" and method == "GET":
            return self.devices
        if path.startswith("/rest/config/devices/") and method == "PUT":
            self.devices.append(body)
            return None
        if path == "/rest/cluster/pending/devices":
            return {} if any(d["deviceID"] == "PC" for d in self.devices) else {"PC": {"name": "laptop", "address": "10.0.0.2:22000"}}
        if path == "/rest/cluster/pending/folders":
            return {} if self.folders else {"pc-music": {"offeredBy": {"PC": {"label": "My Music"}}}}
        if path == "/rest/config/folders" and method == "GET":
            return self.folders
        if path.startswith("/rest/config/folders/") and method == "PUT":
            self.folders.append(body)
            return None
        if path.startswith("/rest/db/status"):
            return {"state": "idle", "globalBytes": 10, "needBytes": 0, "localFiles": 1, "sequence": self.sequence}
        return None


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "notebook,library")
    monkeypatch.delenv("CC_MUSIC_DIR", raising=False)
    fake = FakeSyncthing()
    monkeypatch.setattr(st, "_call", fake)
    monkeypatch.setattr(st, "binary", lambda: "syncthing")  # the page needs it installed; nothing is run
    monkeypatch.setattr(st, "running", lambda conn=None: True)
    with TestClient(main.create_app()) as c:
        c.fake = fake
        yield c


def test_pairing_and_a_receive_only_music_folder_where_curodav_reads_it(client, tmp_path, monkeypatch):
    page = client.get("/settings/libraries/sync").text
    assert "SERVER" in page and "laptop" in page and "Accept" in page
    client.post("/settings/libraries/device", data={"device": "PC", "name": "laptop"})
    page = client.get("/settings/libraries/sync").text
    assert "Connected" in page and "My Music" in page
    client.post("/settings/libraries/folder", data={"folder": "pc-music", "device": "PC", "kind": "music"})
    folder = client.fake.folders[0]
    assert folder["versioning"]["type"] == "trashcan" and folder["type"] == "sendreceive" and folder["path"] == str(tmp_path / "libraries" / "Music") and folder["devices"] == [{"deviceID": "PC"}]
    assert music.folder() == (tmp_path / "libraries" / "Music").resolve()

    scans = []
    monkeypatch.setattr(media_calibre_audit, "start_job", lambda conn, job, queue=False: scans.append(job) or True)
    with db.connect(tmp_path / "c.sqlite") as conn:
        assert st.after_sync(conn, str(tmp_path / "c.sqlite")) == ["pc-music"]
        assert st.after_sync(conn, str(tmp_path / "c.sqlite")) == []  # nothing new since the last rescan
        client.fake.sequence = 6
        assert st.after_sync(conn, str(tmp_path / "c.sqlite")) == ["pc-music"]
    assert scans == ["music_scan", "music_scan"]


def test_a_calibre_folder_becomes_the_library_when_none_is_set(client, tmp_path):
    client.post("/settings/libraries/device", data={"device": "PC", "name": "laptop"})
    client.post("/settings/libraries/folder", data={"folder": "pc-music", "device": "PC", "kind": "calibre"})
    with db.connect(tmp_path / "c.sqlite") as conn:
        assert media_books.library_path(conn) == tmp_path / "libraries" / "Calibre"
        assert media_books.library(conn) is None  # nothing is made there before the user's database arrives
    refused = client.post("/settings/libraries/folder", data={"folder": "other", "device": "PC", "kind": "calibre"}, follow_redirects=False)
    assert "error" in refused.headers["location"]


def test_the_page_says_when_syncthing_is_missing(client, monkeypatch):
    monkeypatch.setattr(st, "binary", lambda: None)
    monkeypatch.setattr(st, "running", lambda conn=None: False)
    assert "Syncthing is not installed on the server" in client.get("/settings/libraries/sync").text
    assert "error" in client.post("/settings/libraries/syncthing", data={"on": "1"}, follow_redirects=False).headers["location"]


@pytest.mark.parametrize("help_text, expected", [
    ("--no-port-probing   Don't try to find free ports", ["--no-port-probing"]),
    ("--skip-port-probing   Don't try to find free ports", ["--skip-port-probing"]),
    ("--no-default-folder   Don't create a default folder", []),
])
def test_setup_only_passes_a_port_probing_flag_this_syncthing_knows(monkeypatch, help_text, expected):
    monkeypatch.setattr(st.subprocess, "run", lambda *a, **k: st.subprocess.CompletedProcess(a, 0, help_text.encode(), b""))
    assert st._no_probing("syncthing") == expected
