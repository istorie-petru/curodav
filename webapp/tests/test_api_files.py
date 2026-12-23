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
    (root / "Collections" / "Notes" / "Documents").mkdir(parents=True, exist_ok=True)
    (root / "Collections" / "Notes" / "Documents" / "a.txt").write_text("hello world")
    listing = app_client.get("/api/v1/files", params={"path": "Collections/Notes/Documents"}, headers=h).json()
    item = next(i for i in listing["items"] if i["name"] == "a.txt")
    assert item["type"] == "file" and item["size"] == 11 and item["can_change"] and listing["can_add"]
    got = app_client.get("/api/v1/files/content", params={"path": "Collections/Notes/Documents/a.txt"}, headers={**h, "Range": "bytes=0-4"})
    assert got.status_code == 206 and got.content == b"hello"
    saved = app_client.put("/api/v1/files/content", params={"path": "Collections/Notes/Documents/a.txt"}, json={"text": "bye"}, headers=h)
    assert saved.status_code == 200 and (root / "Collections" / "Notes" / "Documents" / "a.txt").read_text() == "bye"


def test_protected_areas_and_traversal_are_closed_and_reads_cannot_write(app_client):
    h = _h(app_client, "read:files")
    (_root(app_client) / "Applications").mkdir(parents=True, exist_ok=True)
    assert app_client.get("/api/v1/files", params={"path": "Applications"}, headers=h).status_code == 404
    assert app_client.get("/api/v1/files/content", params={"path": "../x"}, headers=h).status_code == 404
    assert "Applications" not in [i["name"] for i in app_client.get("/api/v1/files", headers=h).json()["items"]]
    assert app_client.put("/api/v1/files/content", params={"path": "Collections/Notes/Documents/a.txt"}, json={"text": "x"}, headers=h).status_code == 403


def test_folder_upload_rename_move_delete(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Collections" / "Notes" / "Documents").mkdir(parents=True, exist_ok=True)
    made = app_client.post("/api/v1/files/folder", json={"path": "Collections/Notes/Documents", "name": "Trips"}, headers=h)
    assert made.status_code == 201 and made.json()["path"] == "Collections/Notes/Documents/Trips"
    up = app_client.post("/api/v1/files/upload", data={"path": "Collections/Notes/Documents"}, files={"file": ("n.txt", b"abc")}, headers=h)
    assert up.status_code == 201 and (root / "Collections/Notes/Documents/n.txt").read_bytes() == b"abc"
    renamed = app_client.post("/api/v1/files/rename", json={"path": "Collections/Notes/Documents/n.txt", "name": "m.txt"}, headers=h).json()
    assert renamed["path"] == "Collections/Notes/Documents/m.txt"
    moved = app_client.post("/api/v1/files/move", json={"path": "Collections/Notes/Documents/m.txt", "to": "Collections/Notes/Documents/Trips"}, headers=h).json()
    assert moved["path"] == "Collections/Notes/Documents/Trips/m.txt"
    gone = app_client.delete("/api/v1/files", params={"path": "Collections/Notes/Documents/Trips/m.txt"}, headers=h)
    assert gone.status_code == 200 and gone.json()["trash_id"]
    assert not (root / "Collections/Notes/Documents/Trips/m.txt").exists()
    assert app_client.post("/api/v1/files/folder", json={"path": "System", "name": "x"}, headers=h).status_code in (403, 404)


def test_search_by_name_skips_protected(app_client):
    h = _h(app_client, "read:files")
    root = _root(app_client)
    (root / "Collections/Notes/Documents/Trips").mkdir(parents=True, exist_ok=True)
    (root / "Collections/Notes/Documents/Trips/rome-plan.txt").write_text("x")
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
    (root / "Collections" / "Notes").mkdir(exist_ok=True)
    (root / "Collections/Notes/b.txt").write_text("x")
    (root / "Applications").mkdir(exist_ok=True)
    (root / "Applications/hidden.txt").write_text("x")
    names = [i["name"] for i in app_client.get("/api/v1/files/recent", headers=h).json()["items"]]
    assert "a.jpg" in names and "b.txt" in names and "hidden.txt" not in names
    thumb = app_client.get("/api/v1/files/thumbnail", params={"path": "Collections/Pictures/a.jpg", "size": 100}, headers=h)
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert max(Image.open(io.BytesIO(thumb.content)).size) == 100
    assert app_client.get("/api/v1/files/thumbnail", params={"path": "Collections/Notes/b.txt"}, headers=h).status_code == 422


def test_trash_list_restore_purge_and_upload_conflicts(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Collections/Notes/Documents").mkdir(parents=True, exist_ok=True)
    (root / "Collections/Notes/Documents/a.txt").write_text("one")
    gone = app_client.delete("/api/v1/files", params={"path": "Collections/Notes/Documents/a.txt"}, headers=h).json()
    listing = app_client.get("/api/v1/files/trash", headers=h).json()["items"]
    assert [(i["name"], i["origin"]) for i in listing] == [("a.txt", "Collections/Notes/Documents/a.txt")]
    (root / "Collections/Notes/Documents/a.txt").write_text("new")  # the name is taken again while the old one is in the trash
    back = app_client.post("/api/v1/files/trash/restore", json={"id": gone["trash_id"]}, headers=h).json()
    assert back["name"] == "a (restored).txt" and (root / "Collections/Notes/Documents/a (restored).txt").read_text() == "one"
    assert app_client.get("/api/v1/files/trash", headers=h).json()["items"] == []
    # upload conflicts
    up = lambda mode: app_client.post("/api/v1/files/upload", data={"path": "Collections/Notes/Documents", "conflict": mode}, files={"file": ("a.txt", b"zzz")}, headers=h)
    assert up("skip").json()["skipped"] is True and (root / "Collections/Notes/Documents/a.txt").read_text() == "new"
    assert up("replace").json()["path"] == "Collections/Notes/Documents/a.txt" and (root / "Collections/Notes/Documents/a.txt").read_bytes() == b"zzz"
    assert up("keep_both").json()["path"] == "Collections/Notes/Documents/a (2).txt"
    assert up("bogus").status_code == 422
    gone2 = app_client.delete("/api/v1/files", params={"path": "Collections/Notes/Documents/a.txt"}, headers=h).json()
    assert app_client.delete("/api/v1/files/trash", params={"id": gone2["trash_id"]}, headers=h).status_code == 204
    assert app_client.get("/api/v1/files/trash", headers=h).json()["items"] == []


def test_an_old_path_follows_a_rename_or_move_made_in_curodav(app_client):
    h = _h(app_client, "write:files")
    root = _root(app_client)
    (root / "Collections" / "Notes" / "Documents" / "Trips").mkdir(parents=True, exist_ok=True)
    (root / "Collections" / "Notes" / "Documents" / "Trips" / "plan.txt").write_text("go")
    app_client.post("/api/v1/files/rename", json={"path": "Collections/Notes/Documents/Trips", "name": "Travel"}, headers=h)
    app_client.post("/api/v1/files/move", json={"path": "Collections/Notes/Documents/Travel/plan.txt", "to": "Collections/Notes/Documents"}, headers=h)
    assert app_client.get("/api/v1/files", params={"path": "Collections/Notes/Documents/Trips"}, headers=h).json()["path"] == "Collections/Notes/Documents/Travel"
    assert app_client.get("/api/v1/files/content", params={"path": "Collections/Notes/Documents/Trips/plan.txt"}, headers=h).content == b"go"
    saved = app_client.put("/api/v1/files/content", params={"path": "Collections/Notes/Documents/Trips/plan.txt"}, json={"text": "stay"}, headers=h).json()
    assert saved["path"] == "Collections/Notes/Documents/plan.txt" and (root / "Collections/Notes/Documents/plan.txt").read_text() == "stay"
    up = app_client.post("/api/v1/files/upload", data={"path": "Collections/Notes/Documents/Trips"}, files={"file": ("n.txt", b"abc")}, headers=h).json()
    assert up["path"] == "Collections/Notes/Documents/Travel/n.txt"
    assert app_client.get("/api/v1/files/content", params={"path": "Collections/Notes/Documents/Nowhere.txt"}, headers=h).status_code == 404


def test_the_server_tells_its_version_and_features(app_client):
    got = app_client.get("/api/v1/server", headers=_h(app_client, "read:files")).json()
    from src import release
    assert got["version"] == release.VERSION and "files.follow_moves" in got["features"] and isinstance(got["modules"], list)


def test_a_file_gone_while_it_is_sent_answers_not_found(app_client, monkeypatch):
    from fastapi.testclient import TestClient
    from src import api_files
    h = _h(app_client, "read:files")
    monkeypatch.setattr(api_files, "file_path", lambda conn, rel: _root(app_client) / "Collections" / "Notes" / "vanished.txt")
    quiet = TestClient(app_client.app, raise_server_exceptions=False)
    got = quiet.get("/api/v1/files/content", params={"path": "Collections/Notes/vanished.txt"}, headers=h)
    assert got.status_code == 404 and got.json()["detail"]["error"] == "not_found"


def test_an_old_path_follows_a_rename_made_by_another_program(app_client):
    h = _h(app_client, "read:files")
    root = _root(app_client)
    folder = root / "Collections" / "Notes" / "Documents"
    (folder / "Trips").mkdir(parents=True, exist_ok=True)
    (folder / "draft.txt").write_text("the text")
    (folder / "other.txt").write_text("the text")  # same size, other file: the inode tells them apart
    app_client.get("/api/v1/files", params={"path": "Collections/Notes/Documents"}, headers=h)
    (folder / "draft.txt").rename(folder / "Trips" / "final.txt")  # as Syncthing does, outside Curodav
    got = app_client.get("/api/v1/files/content", params={"path": "Collections/Notes/Documents/draft.txt"}, headers=h)
    assert got.status_code == 200 and got.content == b"the text"
    assert app_client.get("/api/v1/files/content", params={"path": "Collections/Notes/Documents/never.txt"}, headers=h).status_code == 404


def test_a_change_from_an_older_copy_is_refused_with_the_file_as_it_is(app_client):
    import os
    h = _h(app_client, "write:files")
    docs, base = _root(app_client) / "Collections" / "Notes" / "Documents", "Collections/Notes/Documents"
    (docs / "Trips").mkdir(parents=True, exist_ok=True)
    (docs / "c.txt").write_text("one")
    old = app_client.get("/api/v1/files/content", params={"path": f"{base}/c.txt"}, headers=h).headers["etag"]
    listed = next(i for i in app_client.get("/api/v1/files", params={"path": base}, headers=h).json()["items"] if i["name"] == "c.txt")
    assert old == f'"{listed["modified"]}"'
    (docs / "c.txt").write_text("two")
    os.utime(docs / "c.txt", (1_800_000_000, 1_800_000_000))
    match, said = {**h, "If-Match": old}, {"expected_updated": listed["modified"]}
    for refused in (app_client.delete("/api/v1/files", params={"path": f"{base}/c.txt"}, headers=match),
                    app_client.post("/api/v1/files/rename", json={"path": f"{base}/c.txt", "name": "d.txt"}, headers=match),
                    app_client.post("/api/v1/files/rename", json={"path": f"{base}/c.txt", "name": "d.txt", **said}, headers=h),
                    app_client.post("/api/v1/files/move", json={"path": f"{base}/c.txt", "to": f"{base}/Trips", **said}, headers=h)):
        assert refused.status_code == 409 and refused.json()["detail"]["error"] == "conflict"
        assert refused.json()["detail"]["current"]["modified"].startswith("2027-01-15") and refused.json()["detail"]["current"]["size"] == 3
    now = refused.json()["detail"]["current"]["modified"]
    renamed = app_client.post("/api/v1/files/rename", json={"path": f"{base}/c.txt", "name": "d.txt", "expected_updated": now}, headers=h)
    assert renamed.status_code == 200 and renamed.headers["etag"] == f'"{now}"'
    # Renamed since the phone listed it: its content is the same, its place is not.
    elsewhere = app_client.delete("/api/v1/files", params={"path": f"{base}/c.txt"}, headers={**h, "If-Match": now})
    assert elsewhere.status_code == 409 and elsewhere.json()["detail"]["current"]["path"] == f"{base}/d.txt"
    assert app_client.delete("/api/v1/files", params={"path": f"{base}/d.txt"}, headers={**h, "If-Match": now}).status_code == 200
    assert not (docs / "d.txt").exists()


def test_saving_text_from_an_older_copy_is_refused_with_the_file_as_it_is(app_client):
    import os
    h = _h(app_client, "write:files")
    path = "Collections/Notes/Documents/plan.txt"
    (_root(app_client) / "Collections" / "Notes" / "Documents").mkdir(parents=True, exist_ok=True)
    file = _root(app_client) / path
    file.write_text("one")
    first = app_client.put("/api/v1/files/content", params={"path": path}, json={"text": "two"}, headers=h)
    assert first.status_code == 200 and file.read_text() == "two"
    read = first.headers["etag"]  # the answer to a save names the file as saved, for the next save
    assert read == f'"{first.json()["modified"]}"'
    file.write_text("changed on the PC")  # Syncthing brings an edit made elsewhere
    os.utime(file, (1_800_000_000, 1_800_000_000))
    for refused in (app_client.put("/api/v1/files/content", params={"path": path}, json={"text": "mine"}, headers={**h, "If-Match": read}),
                    app_client.put("/api/v1/files/content", params={"path": path}, json={"text": "mine", "expected_updated": read.strip('"')}, headers=h)):
        assert refused.status_code == 409 and refused.json()["detail"]["error"] == "conflict"
        assert refused.json()["detail"]["current"]["size"] == len("changed on the PC")
    assert file.read_text() == "changed on the PC"
    now = refused.json()["detail"]["current"]["modified"]
    assert app_client.put("/api/v1/files/content", params={"path": path}, json={"text": "mine"}, headers={**h, "If-Match": f'"{now}"'}).status_code == 200
    assert app_client.put("/api/v1/files/content", params={"path": path}, json={"text": "again"}, headers=h).status_code == 200  # no If-Match: as before
    assert file.read_text() == "again"
