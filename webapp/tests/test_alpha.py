"""α, the user's own volume (István 2026-12-17): Home moves into it once, any file goes anywhere in it, and a book, song or photo
put in it goes to its app with Add to Plack, Sound or Photos."""

import json

import pytest
from fastapi.testclient import TestClient

from src import db, explorer_files, files_tree, main, syncthing_service, volumes


@pytest.fixture
def client(monkeypatch, tmp_path):
    for name, value in {"CC_DB_PATH": str(tmp_path / "c.sqlite"), "CC_BACKUP_DIR": str(tmp_path / "bk"), "CC_SKIP_AUTH": "1",
                        "CC_FILES_DIR": str(tmp_path / "files")}.items():
        monkeypatch.setenv(name, value)
    with TestClient(main.create_app()) as c:
        c.root = tmp_path / "files"
        c.alpha = c.root / "Collections" / "Notes"
        c.db = tmp_path / "c.sqlite"
        yield c


def test_home_moves_into_alpha_keeping_its_paths_and_a_record(client):
    home = client.root / "Home"
    (home / "Documents" / "Thesis").mkdir(parents=True)
    (home / "Documents" / "Thesis" / "draft.txt").write_text("draft")
    (home / "Downloads").mkdir()
    (home / "Downloads" / "photo.png").write_bytes(b"x")
    client.alpha.mkdir(parents=True, exist_ok=True)
    (client.alpha / "Documents").mkdir(exist_ok=True)
    (client.alpha / "Documents" / "Old.document.json").write_text("{}")
    (client.alpha / "photo.png").write_text("α's own")
    with db.connect(client.db) as conn:
        files_tree.sync(conn)
    assert not home.exists()
    assert (client.alpha / "Documents" / "Thesis" / "draft.txt").read_text() == "draft"  # same place inside the volume
    assert (client.alpha / "Documents" / "Old.document.json").is_file() and (client.alpha / "Downloads" / "photo.png").is_file()
    record = next((client.root / "System").glob("alpha-move-*.json"))
    assert {"from": "Home/Downloads", "to": "Collections/Notes/Downloads"} in json.loads(record.read_text())


def test_a_name_taken_in_alpha_gets_home_in_it(client):
    (client.root / "Home").mkdir(parents=True)
    (client.root / "Home" / "plan.txt").write_text("from Home")
    client.alpha.mkdir(parents=True, exist_ok=True)
    (client.alpha / "plan.txt").write_text("from α")
    with db.connect(client.db) as conn:
        files_tree.sync(conn)
    assert (client.alpha / "plan.txt").read_text() == "from α" and (client.alpha / "plan (Home).txt").read_text() == "from Home"


def test_home_waits_while_syncthing_should_run_but_does_not_answer(client, monkeypatch):
    (client.root / "Home").mkdir(parents=True)
    (client.root / "Home" / "a.txt").write_text("a")

    def silent(conn):
        raise syncthing_service.SyncthingError("Syncthing is not running")

    monkeypatch.setattr(syncthing_service, "home_folder", silent)
    with db.connect(client.db) as conn:
        assert files_tree.migrate_home(conn, client.root) == []
    assert (client.root / "Home" / "a.txt").is_file()


def test_syncthing_home_folder_is_paused_then_syncs_alpha(client, monkeypatch):
    calls = []
    folder = {"id": syncthing_service.HOME_ID, "path": str(client.root / "Home"), "devices": [{"deviceID": "PC"}]}
    monkeypatch.setattr(syncthing_service, "home_folder", lambda conn: folder)

    def fake(conn, method, path, body=None):
        calls.append((method, path, body))
        return [folder] if path == "/rest/config/folders" else None

    monkeypatch.setattr(syncthing_service, "_call", fake)
    (client.root / "Home").mkdir(parents=True)
    (client.root / "Home" / "a.txt").write_text("a")
    with db.connect(client.db) as conn:
        files_tree.migrate_home(conn, client.root)
    patches = [c[2] for c in calls if c[0] == "PATCH"]
    assert patches[0] == {"paused": True} and patches[-1]["path"].endswith("Collections/Notes") and patches[-1]["paused"] is False
    assert (client.alpha / ".stfolder").is_dir() and (client.alpha / "a.txt").is_file()


def test_old_home_paths_find_their_files_in_alpha(client):
    with db.connect(client.db) as conn:
        files_tree.sync(conn)
        (client.alpha / "Documents" / "x.txt").write_text("x")
        assert explorer_files.resolve(conn, "Home/Documents/x.txt") == client.alpha / "Documents" / "x.txt"
        assert explorer_files.alias("Home") == volumes.ROOT


def test_any_file_goes_anywhere_in_alpha_and_the_apps_folders_are_not_listed(client):
    with db.connect(client.db) as conn:
        files_tree.sync(conn)
    for name in ("song.mp3", "setup.exe", "paper.pdf"):
        r = client.post("/explorer/files/upload", data={"path": "Collections/Notes/Documents"}, files={"files": (name, b"x")}, headers={"X-Requested-With": "fetch"})
        assert r.status_code == 200, r.text
    names = [n["name"] for n in client.get("/explorer/tree.json", params={"path": "Collections/Notes"}).json()["nodes"]]
    assert "Music" not in names and "Books" not in names


def test_a_song_in_alpha_goes_to_sound_and_a_note_cannot(client):
    with db.connect(client.db) as conn:
        files_tree.sync(conn)
    (client.alpha / "song.mp3").write_bytes(b"ID3")
    page = client.get("/explorer", params={"folder": "files:Collections/Notes"}).text
    assert 'data-send="Sound"' in page and 'data-explorer-cmd="send-Sound"' in page
    done = client.post("/explorer/files/send", json={"path": "Collections/Notes/song.mp3", "app": "Sound"})
    assert done.status_code == 200 and done.json()["message"] == "Added to Sound"
    assert (client.root / "Collections" / "Music" / "song.mp3").is_file() and not (client.alpha / "song.mp3").exists()
    refused = client.post("/explorer/files/send", json={"path": "Collections/Notes/Documents", "app": "Sound"})
    assert refused.status_code == 400
    (client.alpha / "cat.png").write_bytes(b"x")
    assert client.post("/explorer/files/send", json={"path": "Collections/Notes/cat.png", "app": "Sound"}).status_code == 400


def test_a_note_made_in_a_folder_of_alpha_starts_there(client):
    (client.alpha / "Teaching").mkdir(parents=True)
    form = client.get("/notebook/new", params={"folder": "Collections/Notes/Teaching"}).text
    assert 'name="folder" value="Collections/Notes/Teaching"' in form
    made = client.post("/notebook", data={"title": "Mesopotamia", "folder": "Collections/Notes/Teaching"}, headers={"X-Requested-With": "fetch"})
    assert made.status_code == 201
    assert (client.alpha / "Teaching" / "Mesopotamia.md").is_file()


def test_a_notes_space_follows_its_tags(client):
    from src import notebook_props, tags

    with db.connect(client.db) as conn:
        tags.add_tag(conn, "History", space="Teaching")
        tags.add_tag(conn, "Thesis", space="University")
        db.upsert_notebook_document(conn, {"uid": "n1", "title": "Sumer", "content_json": '{"blocks": []}', "document_type": "full", "note_type": "",
                                           "created_at": "2026-12-17T10:00:00", "updated_at": "2026-12-17T10:00:00"})
        conn.commit()
        notebook_props.set_field(conn, "n1", "tags", ["History"])
        assert tags.item_space(conn, "notebook", "n1") == "Teaching"
        assert notebook_props.context(conn, "n1")["space_given"]
        with pytest.raises(ValueError, match="different spaces"):
            notebook_props.set_field(conn, "n1", "tags", ["History", "Thesis"])
        with pytest.raises(ValueError, match="tags give it its space"):
            notebook_props.set_field(conn, "n1", "space", "University")
        notebook_props.set_field(conn, "n1", "tags", ["Thesis"])
        assert tags.item_space(conn, "notebook", "n1") == "University"
