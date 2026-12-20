"""FS-4: Syncthing folders stay paused while Curodav moves files, follow a moved folder, and stay paused (with a notification)
when files left them, so no device takes a move for deletions (the books loss of 2026-12-08)."""

import os
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from src import db, main, migrations, syncthing_hold as sh
from src import syncthing_service as st


class FakeInstance:
    """A Syncthing seen through the two things a hold uses: its folders, and changing `paused` and `path`."""
    def __init__(self, folders, name=sh.OWN):
        self.name, self.config, self.live = name, None, True
        self._folders, self.changes = folders, []

    def folders(self):
        return [dict(f) for f in self._folders]

    def patch(self, folder_id, change):
        self.changes.append((folder_id, change))
        next(f for f in self._folders if f["id"] == folder_id).update(change)


def _fill(folder, n=3):
    folder.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (folder / f"book{i}.pdf").write_bytes(b"x" * 1000)


@pytest.fixture
def conn(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def test_a_moved_folder_is_paused_during_the_move_then_follows_it_and_syncs_again(conn, tmp_path, monkeypatch):
    old, new, other = tmp_path / "Calibre", tmp_path / "Books", tmp_path / "Music"
    _fill(old), _fill(other)
    fake = FakeInstance([{"id": "books", "label": "Books", "path": str(old)}, {"id": "music", "label": "Music", "path": str(other)}])
    monkeypatch.setattr(sh, "instances", lambda c: [fake])
    with sh.hold(conn, [old, new], "Books leave the Calibre library") as held:
        held.moved(old, new)
        assert fake.changes == [("books", {"paused": True})]  # paused before the first file moves; Music is left alone
        assert sh.held_folders(conn)["books"]["reason"] == "Books leave the Calibre library"
        shutil.move(str(old), str(new))
    assert fake.changes[1:] == [("books", {"path": str(new.resolve())}), ("books", {"paused": False})]
    assert (new / ".stfolder").is_dir() and sh.held_folders(conn) == {}
    assert not conn.execute("SELECT 1 FROM notifications").fetchone()


def test_files_moved_out_keep_the_folder_paused_and_the_user_is_told(conn, tmp_path, monkeypatch):
    synced = tmp_path / "Calibre"
    _fill(synced)
    fake = FakeInstance([{"id": "books", "label": "Books", "path": str(synced)}])
    monkeypatch.setattr(sh, "instances", lambda c: [fake])
    with sh.hold(conn, [synced], "Books leave the Calibre library"):
        shutil.move(str(synced / "book0.pdf"), str(tmp_path / "book0.pdf"))
    assert fake.changes == [("books", {"paused": True})]  # never resumed: the other devices would delete book0
    assert sh.held_folders(conn)["books"]["kept"] is True
    title, body, url = conn.execute("SELECT title, body, url FROM notifications").fetchone()
    assert title == "Syncing paused: Books" and "moved 1 of 3 files" in body and url == "/settings/connections"


def test_small_tidying_resumes_and_a_folder_paused_already_is_left_paused(conn, tmp_path, monkeypatch):
    synced, paused = tmp_path / "Calibre", tmp_path / "Other"
    _fill(synced, 60), _fill(paused)
    (synced / "metadata.opf").write_bytes(b"x" * 500)
    fake = FakeInstance([{"id": "books", "label": "Books", "path": str(synced)}, {"id": "other", "label": "Other", "path": str(paused), "paused": True}])
    monkeypatch.setattr(sh, "instances", lambda c: [fake])
    with sh.hold(conn, [tmp_path], "Tidy"):
        (synced / "metadata.opf").unlink()  # under 2% of the bytes
    assert fake.changes == [("books", {"paused": True}), ("books", {"paused": False})]


def test_a_dry_run_on_a_copy_leaves_syncthing_alone(conn, tmp_path, monkeypatch):
    fake = FakeInstance([{"id": "books", "label": "Books", "path": str(tmp_path)}])
    monkeypatch.setattr(sh, "instances", lambda c: [fake])
    monkeypatch.setattr(migrations, "DRY_RUN", True)
    with sh.hold(conn, [tmp_path], "Dry run"):
        pass
    assert fake.changes == []


def test_a_stopped_syncthing_is_paused_in_its_settings_file(conn, tmp_path, monkeypatch):
    old, new = tmp_path / "Calibre", tmp_path / "Books"
    _fill(old)
    config = tmp_path / "config.xml"
    config.write_text(f'<configuration version="51"><folder id="books" label="Books" path="{old}" type="sendreceive"><paused>false</paused></folder></configuration>')
    instance = sh.Instance(sh.MACHINE, config)
    assert not instance.live
    monkeypatch.setattr(sh, "instances", lambda c: [instance])
    held = sh.Held(conn, "Books leave the Calibre library")
    held._pause([old, new])
    assert ET.parse(config).getroot().find("folder").findtext("paused") == "true"
    held.moved(old, new)
    shutil.move(str(old), str(new))
    held._release()
    folder = ET.parse(config).getroot().find("folder")
    assert (folder.get("path"), folder.findtext("paused")) == (str(new.resolve()), "false")


def test_a_move_cut_short_is_found_at_the_next_start(conn):
    db.set_app_meta(conn, sh.HELD_META, '{"curodav|books": {"label": "Books", "path": "/x", "reason": "Books leave", "since": "t", "kept": false}}')
    sh.recover(conn)
    sh.recover(conn)
    assert sh.held_folders(conn)["books"]["kept"] is True
    assert [r[0] for r in conn.execute("SELECT title FROM notifications")] == ["Syncing paused: Books"]


class PageSyncthing:
    def __init__(self, folders):
        self.folders, self.calls = folders, []

    def __call__(self, conn, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/rest/system/status":
            return {"myID": "SERVER"}
        if path == "/rest/config/devices":
            return [{"deviceID": "SERVER"}, {"deviceID": "PC", "name": "laptop"}]
        if path == "/rest/config/folders":
            return self.folders
        if path.startswith("/rest/db/status"):
            return {"state": "idle", "globalBytes": 10, "needBytes": 0, "localFiles": 1}
        return {}


def test_settings_shows_a_held_folder_and_resume_syncs_it_again(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    fake = PageSyncthing([{"id": "books", "label": "Books", "path": str(tmp_path / "libraries" / "Calibre"), "paused": True, "devices": [{"deviceID": "PC"}]}])
    monkeypatch.setattr(st, "_call", fake)
    monkeypatch.setattr(st, "binary", lambda: "syncthing")
    monkeypatch.setattr(st, "running", lambda conn=None: True)
    with TestClient(main.create_app()) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            db.set_app_meta(conn, sh.HELD_META, '{"curodav|books": {"label": "Books", "path": "x", "reason": "r", "kept": true}}')
        page = client.get("/settings/libraries/sync").text
        assert "Paused: files moved" in page and "Resume syncing" in page
        done = client.post("/settings/libraries/resume", data={"folder": "books"}, follow_redirects=False)
        assert done.status_code == 303 and "Syncing+again" in done.headers["location"]
        assert ("PATCH", "/rest/config/folders/books", {"paused": False}) in fake.calls
        with db.connect(tmp_path / "c.sqlite") as conn:
            assert sh.held_folders(conn) == {}


@pytest.mark.live
def test_a_real_syncthing_is_paused_moved_and_resumed(conn, tmp_path, monkeypatch):
    exe = os.environ.get("CC_SYNCTHING_BIN") or shutil.which("syncthing")
    if not exe:
        pytest.skip("Syncthing is not installed")
    home, old, new = tmp_path / "st", tmp_path / "Calibre", tmp_path / "Books"
    _fill(old)
    (old / ".stfolder").mkdir()
    subprocess.run([exe, "generate", f"--home={home}"], check=True, capture_output=True)
    config = home / "config.xml"
    tree = ET.parse(config)
    gui = tree.getroot().find("gui")
    gui.find("address").text = "127.0.0.1:18395"
    ET.SubElement(tree.getroot(), "folder", {"id": "books", "label": "Books", "path": str(old), "type": "sendreceive", "paused": "false"})
    tree.write(config)
    monkeypatch.setenv("CC_MACHINE_SYNCTHING", str(config))
    sh.Instance(sh.MACHINE, config).patch("books", {"paused": True})  # while it is stopped: in its settings file
    proc = subprocess.Popen([exe, "serve", f"--home={home}", "--no-browser", "--no-restart"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if sh._machine(None).live:
                break
            time.sleep(0.5)
        machine = sh._machine(None)
        assert machine.live and next(f for f in machine.folders() if f["id"] == "books")["paused"] is True  # it started paused
        machine.patch("books", {"paused": False})
        with sh.hold(conn, [old, new], "Books leave the Calibre library") as held:
            held.moved(old, new)
            assert next(f for f in machine.folders() if f["id"] == "books")["paused"] is True
            shutil.move(str(old), str(new))
        folder = next(f for f in machine.folders() if f["id"] == "books")
        assert (folder["path"], folder["paused"]) == (str(new.resolve()), False)
    finally:
        proc.terminate()
        proc.wait(timeout=20)
