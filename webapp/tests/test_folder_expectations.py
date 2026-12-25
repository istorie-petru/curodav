"""What a person expects of the folders (ux-audit-folders-2026-12-02.md): a song put in Music is in the songs library, a book dropped in
Books is in the Library, a refusal says why, Home takes nothing itself, and the header's add button is the folder's own."""

import io
import struct
import time
import wave

from cd_tags import tag
from fastapi.testclient import TestClient

from src import db, files_tree, main, music, music_watch, syncthing_service as st

H = {"X-Requested-With": "fetch"}


def _client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "notebook,library,finance,pineart")
    return TestClient(main.create_app())


def _wav():
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(struct.pack("<h", 0) * 8000)
    return b.getvalue()


def _png():
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (4, 4), (200, 30, 30)).save(b, "PNG")
    return b.getvalue()


def _upload(client, where, name, data, mime="application/octet-stream"):
    return client.post("/explorer/files/upload", data={"path": where}, files={"files": (name, data, mime)}, headers=H)


def _tracks(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as conn:
        return conn.execute("SELECT COUNT(*) FROM music_tracks").fetchone()[0]


def test_a_song_uploaded_into_music_is_scanned_into_the_library(monkeypatch, tmp_path):
    monkeypatch.setattr(music_watch, "DELAY", 0.05)
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        assert _tracks(tmp_path) == 0
        r = _upload(client, "Collections/Music", "01 first.wav", _wav(), "audio/wav")
        assert r.json()["ok"] and (music.place() / "01 first.wav").is_file()  # in the folder the player reads and Syncthing shares
        for _ in range(60):
            if _tracks(tmp_path):
                break
            time.sleep(0.1)
        assert _tracks(tmp_path) == 1
        assert client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Music/01 first.wav"}]}).json()["deleted"] == 1
        for _ in range(60):
            if not _tracks(tmp_path):
                break
            time.sleep(0.1)
        assert _tracks(tmp_path) == 0  # the deleted song leaves the library too


def test_music_opens_sound_and_its_folder_takes_songs(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        assert 'href="/sound"' in client.get("/").text  # Music opens Sound from the profile menu (István 2026-12-24)
        assert client.get("/explorer", params={"folder": "music"}, follow_redirects=False).headers["location"] == "/sound"
        page = client.get("/explorer", params={"folder": "files:Collections/Music"}).text
        assert 'data-upload-path="Collections/Music"' in page and 'id="explorer-dropzone"' in page
        wrong = _upload(client, "Collections/Music", "cat.png", _png(), "image/png")
        assert wrong.status_code == 400 and "Music takes only songs" in wrong.json()["error"] and "belongs in Pictures" in wrong.json()["error"]


def test_files_dropped_into_filled_folders_are_imported(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        assert _upload(client, "Collections/Notes", "Idea.md", b"# Idea\n\nwords\n").json()["saved"][0] == "Collections/Notes/Idea.md"  # a note file is the note
        assert "pictures" in _upload(client, "Collections/Pictures", "red.png", _png(), "image/png").json()["saved"][0]
        with db.connect(tmp_path / "c.sqlite") as conn:
            assert any(d["title"] == "Idea" for d in db.list_notebook_documents(conn, scope="all"))
            files_tree.sync(conn)
            assert any(p.name.startswith("red") for p in (files_tree.root_for(conn) / "Collections" / "Pictures").iterdir())  # one Pictures: the folder shows them
        wrong = _upload(client, "Collections/Books", "virus.exe", b"x")
        assert wrong.status_code == 400 and "Books" in wrong.json()["error"] and "Library" in wrong.json()["error"]


def test_home_is_the_users_and_collections_is_managed(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
            root = files_tree.root_for(conn)
        assert _upload(client, "Home", "loose.txt", b"x").status_code == 200  # Home takes files itself, and any folder
        assert client.post("/explorer/files/new-folder", data={"path": "Home", "name": "Conferinta"}, follow_redirects=False).status_code == 303
        assert (root / "Collections" / "Notes" / "Conferinta").is_dir() and (root / "Collections" / "Notes" / "loose.txt").is_file()
        assert sorted(p.name for p in (root / "Collections").iterdir()) == sorted(files_tree.COLLECTIONS_MADE)
        for managed in ("Collections", "Collections/Library", "System"):
            r = client.post("/explorer/files/new-folder", data={"path": managed, "name": "Mine"}, follow_redirects=False)
            assert "error" in r.headers["location"]
        gone = client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Videos"}]}).json()
        assert gone["deleted"] == 0 and "standard folders" in gone["reason"]
        assert client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Notes"}]}).json()["deleted"] == 0  # α itself stays
        assert _upload(client, "Collections/Videos", "clip.mp4", b"x").status_code == 200  # videos are the user's own files


def test_the_videos_of_an_earlier_layout_move_into_collections(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path):
        with db.connect(tmp_path / "c.sqlite") as conn:
            root = files_tree.root_for(conn)
            (root / "Home" / "Videos").mkdir(parents=True)
            (root / "Home" / "Videos" / "film.mp4").write_bytes(b"v")
            files_tree.sync(conn)
        assert (root / "Collections" / "Videos" / "film.mp4").is_file() and not (root / "Collections" / "Notes" / "Videos").exists()


def test_refusals_say_why(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        gone = client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Library"}]}).json()
        assert gone["deleted"] == 0 and "Library" in gone["reason"]
        renamed = client.post("/explorer/files/rename", data={"path": "Collections/Notes", "name": "Notite"}, follow_redirects=False)
        assert "always there" in renamed.headers["location"].replace("+", " ")


def test_music_takes_songs_and_folders_but_keeps_its_name(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        assert "error" not in client.post("/explorer/files/new-folder", data={"path": "Collections/Music", "name": "Artist"}, follow_redirects=False).headers["location"]
        assert client.post("/explorer/delete", json={"items": [{"type": "file", "uid": "Collections/Music"}]}).json()["deleted"] == 0


def test_the_header_add_button_belongs_to_the_folder(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path) as client:
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
        assert 'class="header-add"' not in client.get("/explorer").text and "header-add-menu" not in client.get("/explorer").text  # nothing is universal
        assert 'title="Add to the library"' in client.get("/explorer", params={"folder": "files:Collections/Books"}).text or 'title="New"' in client.get("/explorer", params={"folder": "files:Collections/Books"}).text
        downloads = client.get("/explorer", params={"folder": "files:Collections/Notes/Documents"}).text
        assert "header-add-menu" in downloads and "Upload files" in downloads  # a folder that takes folders and files has a small menu of its own
        assert client.get("/explorer", params={"folder": "contacts"}, follow_redirects=False).headers["location"] == "/contacts"  # an app of its own


def test_syncthing_shares_only_music_videos_calibre_pineart_and_photos(tmp_path, monkeypatch):
    assert sorted(st.TARGETS) == ["calibre", "music", "notes", "photos", "pineart", "videos"]
    monkeypatch.delenv("CC_FILES_DIR", raising=False)
    assert st.target(tmp_path / "c.sqlite", "videos") == tmp_path / "files" / "Collections" / "Videos"


def test_an_existing_tree_is_rewritten_once_when_the_layout_changes(monkeypatch, tmp_path):
    with _client(monkeypatch, tmp_path):
        with db.connect(tmp_path / "c.sqlite") as conn:
            files_tree.sync(conn)
            root = files_tree.root_for(conn)
            db.set_app_meta(conn, "file_tree_signature", files_tree._signature(conn).replace(files_tree.LAYOUT, "old-layout"))
            (root / "Home" / "Videos").mkdir(parents=True)
            (root / "Home" / "Videos" / "film.mp4").write_bytes(b"v")
            (root / "Spaces" / "University").mkdir(parents=True)
            assert files_tree.sync_if_changed(conn) is not None  # the data did not change, the layout did
        assert (root / "Collections" / "Videos" / "film.mp4").is_file() and not (root / "Spaces").exists()
