"""File tree over /api/v1: list, read with Range, save a text file, and what stays closed."""

from __future__ import annotations

from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


def _h(client, scopes):
    return _bearer(_personal_token(client, scopes)[1])


def _root(client):
    from src import db, files_tree
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        return files_tree.root_for(conn)


def test_list_read_range_and_save(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Home" / "Documents").mkdir(parents=True, exist_ok=True)
    (root / "Home" / "Documents" / "a.txt").write_text("hello world")
    listing = app_client.get("/api/v1/files", params={"path": "Home/Documents"}, headers=h).json()
    item = next(i for i in listing["items"] if i["name"] == "a.txt")
    assert item["type"] == "file" and item["size"] == 11 and item["can_change"] and listing["can_add"]
    got = app_client.get("/api/v1/files/content", params={"path": "Home/Documents/a.txt"}, headers={**h, "Range": "bytes=0-4"})
    assert got.status_code == 206 and got.content == b"hello"
    saved = app_client.put("/api/v1/files/content", params={"path": "Home/Documents/a.txt"}, json={"text": "bye"}, headers=h)
    assert saved.status_code == 200 and (root / "Home" / "Documents" / "a.txt").read_text() == "bye"


def test_protected_areas_and_traversal_are_closed_and_reads_cannot_write(app_client):
    h = _h(app_client, "read:files")
    (_root(app_client) / "Applications").mkdir(parents=True, exist_ok=True)
    assert app_client.get("/api/v1/files", params={"path": "Applications"}, headers=h).status_code == 404
    assert app_client.get("/api/v1/files/content", params={"path": "../x"}, headers=h).status_code == 404
    assert "Applications" not in [i["name"] for i in app_client.get("/api/v1/files", headers=h).json()["items"]]
    assert app_client.put("/api/v1/files/content", params={"path": "Home/Documents/a.txt"}, json={"text": "x"}, headers=h).status_code == 403


def test_folder_upload_rename_move_delete(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Home" / "Documents").mkdir(parents=True, exist_ok=True)
    made = app_client.post("/api/v1/files/folder", json={"path": "Home/Documents", "name": "Trips"}, headers=h)
    assert made.status_code == 201 and made.json()["path"] == "Home/Documents/Trips"
    up = app_client.post("/api/v1/files/upload", data={"path": "Home/Documents"}, files={"file": ("n.txt", b"abc")}, headers=h)
    assert up.status_code == 201 and (root / "Home/Documents/n.txt").read_bytes() == b"abc"
    renamed = app_client.post("/api/v1/files/rename", json={"path": "Home/Documents/n.txt", "name": "m.txt"}, headers=h).json()
    assert renamed["path"] == "Home/Documents/m.txt"
    moved = app_client.post("/api/v1/files/move", json={"path": "Home/Documents/m.txt", "to": "Home/Documents/Trips"}, headers=h).json()
    assert moved["path"] == "Home/Documents/Trips/m.txt"
    gone = app_client.delete("/api/v1/files", params={"path": "Home/Documents/Trips/m.txt"}, headers=h)
    assert gone.status_code == 200 and gone.json()["trash_id"]
    assert not (root / "Home/Documents/Trips/m.txt").exists()
    assert app_client.post("/api/v1/files/folder", json={"path": "System", "name": "x"}, headers=h).status_code in (403, 404)


def test_search_by_name_skips_protected(app_client):
    h = _h(app_client, "read:files")
    root = _root(app_client)
    (root / "Home/Documents/Trips").mkdir(parents=True, exist_ok=True)
    (root / "Home/Documents/Trips/rome-plan.txt").write_text("x")
    (root / "Applications").mkdir(exist_ok=True)
    (root / "Applications/rome-secret.txt").write_text("x")
    names = [i["name"] for i in app_client.get("/api/v1/files/search", params={"q": "ROME"}, headers=h).json()["items"]]
    assert names == ["rome-plan.txt"]
    assert app_client.get("/api/v1/files/search", params={"q": "r"}, headers=h).status_code == 422


def test_recent_and_thumbnail(app_client):
    import io
    from PIL import Image
    h = _h(app_client, "read:files")
    root = _root(app_client)
    (root / "Collections/Pictures").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (800, 400), "red").save(root / "Collections/Pictures/a.jpg")
    (root / "Home").mkdir(exist_ok=True)
    (root / "Home/b.txt").write_text("x")
    (root / "Applications").mkdir(exist_ok=True)
    (root / "Applications/hidden.txt").write_text("x")
    names = [i["name"] for i in app_client.get("/api/v1/files/recent", headers=h).json()["items"]]
    assert "a.jpg" in names and "b.txt" in names and "hidden.txt" not in names
    thumb = app_client.get("/api/v1/files/thumbnail", params={"path": "Collections/Pictures/a.jpg", "size": 100}, headers=h)
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert max(Image.open(io.BytesIO(thumb.content)).size) == 100
    assert app_client.get("/api/v1/files/thumbnail", params={"path": "Home/b.txt"}, headers=h).status_code == 422


def test_trash_list_restore_purge_and_upload_conflicts(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Home/Documents").mkdir(parents=True, exist_ok=True)
    (root / "Home/Documents/a.txt").write_text("one")
    gone = app_client.delete("/api/v1/files", params={"path": "Home/Documents/a.txt"}, headers=h).json()
    listing = app_client.get("/api/v1/files/trash", headers=h).json()["items"]
    assert [(i["name"], i["origin"]) for i in listing] == [("a.txt", "Home/Documents/a.txt")]
    (root / "Home/Documents/a.txt").write_text("new")  # the name is taken again while the old one is in the trash
    back = app_client.post("/api/v1/files/trash/restore", json={"id": gone["trash_id"]}, headers=h).json()
    assert back["name"] == "a (restored).txt" and (root / "Home/Documents/a (restored).txt").read_text() == "one"
    assert app_client.get("/api/v1/files/trash", headers=h).json()["items"] == []
    # upload conflicts
    up = lambda mode: app_client.post("/api/v1/files/upload", data={"path": "Home/Documents", "conflict": mode}, files={"file": ("a.txt", b"zzz")}, headers=h)
    assert up("skip").json()["skipped"] is True and (root / "Home/Documents/a.txt").read_text() == "new"
    assert up("replace").json()["path"] == "Home/Documents/a.txt" and (root / "Home/Documents/a.txt").read_bytes() == b"zzz"
    assert up("keep_both").json()["path"] == "Home/Documents/a (2).txt"
    assert up("bogus").status_code == 422
    gone2 = app_client.delete("/api/v1/files", params={"path": "Home/Documents/a.txt"}, headers=h).json()
    assert app_client.delete("/api/v1/files/trash", params={"id": gone2["trash_id"]}, headers=h).status_code == 204
    assert app_client.get("/api/v1/files/trash", headers=h).json()["items"] == []


def test_an_old_path_follows_a_rename_or_move_made_in_curodav(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Home" / "Documents" / "Trips").mkdir(parents=True, exist_ok=True)
    (root / "Home" / "Documents" / "Trips" / "plan.txt").write_text("go")
    app_client.post("/api/v1/files/rename", json={"path": "Home/Documents/Trips", "name": "Travel"}, headers=h)
    app_client.post("/api/v1/files/move", json={"path": "Home/Documents/Travel/plan.txt", "to": "Home/Documents"}, headers=h)
    assert app_client.get("/api/v1/files", params={"path": "Home/Documents/Trips"}, headers=h).json()["path"] == "Home/Documents/Travel"
    assert app_client.get("/api/v1/files/content", params={"path": "Home/Documents/Trips/plan.txt"}, headers=h).content == b"go"
    saved = app_client.put("/api/v1/files/content", params={"path": "Home/Documents/Trips/plan.txt"}, json={"text": "stay"}, headers=h).json()
    assert saved["path"] == "Home/Documents/plan.txt" and (root / "Home/Documents/plan.txt").read_text() == "stay"
    up = app_client.post("/api/v1/files/upload", data={"path": "Home/Documents/Trips"}, files={"file": ("n.txt", b"abc")}, headers=h).json()
    assert up["path"] == "Home/Documents/Travel/n.txt"
    assert app_client.get("/api/v1/files/content", params={"path": "Home/Documents/Nowhere.txt"}, headers=h).status_code == 404


def test_the_server_tells_its_version_and_features(app_client):
    got = app_client.get("/api/v1/server", headers=_h(app_client, "read:files")).json()
    from src import release
    assert got["version"] == release.VERSION and "files.follow_moves" in got["features"] and isinstance(got["modules"], list)


def test_a_file_gone_while_it_is_sent_answers_not_found(app_client, monkeypatch):
    from fastapi.testclient import TestClient
    from src import api_files
    h = _h(app_client, "read:files")
    monkeypatch.setattr(api_files, "file_path", lambda conn, rel: _root(app_client) / "Home" / "vanished.txt")
    quiet = TestClient(app_client.app, raise_server_exceptions=False)
    got = quiet.get("/api/v1/files/content", params={"path": "Home/vanished.txt"}, headers=h)
    assert got.status_code == 404 and got.json()["detail"]["error"] == "not_found"


def test_an_old_path_follows_a_rename_made_by_another_program(app_client):
    h = _h(app_client, "read:files")
    root = _root(app_client)
    folder = root / "Home" / "Documents"
    (folder / "Trips").mkdir(parents=True, exist_ok=True)
    (folder / "draft.txt").write_text("the text")
    (folder / "other.txt").write_text("the text")  # same size, other file: the inode tells them apart
    app_client.get("/api/v1/files", params={"path": "Home/Documents"}, headers=h)
    (folder / "draft.txt").rename(folder / "Trips" / "final.txt")  # as Syncthing does, outside Curodav
    got = app_client.get("/api/v1/files/content", params={"path": "Home/Documents/draft.txt"}, headers=h)
    assert got.status_code == 200 and got.content == b"the text"
    assert app_client.get("/api/v1/files/content", params={"path": "Home/Documents/never.txt"}, headers=h).status_code == 404
