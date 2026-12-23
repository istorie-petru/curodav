"""Art as Pineart has it: edits from the phone, versions and crops, the library around the pictures, and an import that
keeps what was changed or removed in Curodav while bringing over what changed in Pineart."""

from __future__ import annotations

import io
import shutil
import sqlite3

from PIL import Image

from src import api_contract, art, art_import, db, link_preview, syncthing_service as st
from tests.test_api_art import _h, _pineart, _png, client  # noqa: F401
from tests.test_api_access import app_client  # noqa: F401

API = "/api/v1/media/art"


def _all(client, h):
    return client.get(API, params={"sensitive": True}, headers=h).json()


def _save(client, h, colour, tags="Sky"):
    return client.post(f"{API}/items", files={"file": ("a.png", _png(colour), "image/png")}, data={"title": colour, "tags": tags}, headers=h).json()["uid"]


def test_pictures_keywords_boards_links_and_profile_change_from_the_phone(client, monkeypatch):
    monkeypatch.delenv(api_contract.STRICT, raising=False)  # sends a field the server passes over
    asked = []
    monkeypatch.setattr(link_preview, "fetch", lambda url: asked.append(url) or _png("green"))
    h = _h(client)
    red, blue = _save(client, h, "red"), _save(client, h, "blue")
    assert client.patch(f"{API}/items/{red}", json={"title": "Dawn", "tags": ["Sky", "Warm"]}, headers=h).status_code == 200
    assert client.put(f"{API}/categories/Show", json={"color": "#e63946"}, headers=h).status_code == 200
    assert client.put(f"{API}/keywords/Warm", json={"category": "Show", "sensitive": True, "name": "Heat"}, headers=h).json() == {"name": "Heat"}
    got = _all(client, h)
    assert next(i for i in got["items"] if i["uid"] == red)["tags"] == ["Heat", "Sky"]
    assert [i["uid"] for i in client.get(API, headers=h).json()["items"]] == [blue]
    board = client.post(f"{API}/boards", json={"name": "Hot", "dynamic": True, "query": ["Heat"], "sub_tags": ["Sky"]}, headers=h).json()["uid"]
    hand = client.post(f"{API}/boards", json={"name": "Hand"}, headers=h).json()["uid"]
    client.put(f"{API}/boards/{hand}/items", json={"add": [red, blue]}, headers=h)
    client.put(f"{API}/boards/{hand}/items", json={"order": [blue, red]}, headers=h)
    assert client.put(f"{API}/boards/{board}/items", json={"add": [red]}, headers=h).status_code == 422
    link = client.post(f"{API}/links", json={"url": "https://example.org/shop", "group_name": "Shops"}, headers=h).json()["uid"]
    assert client.post(f"{API}/links", json={"url": "javascript:alert(1)"}, headers=h).status_code == 422
    client.patch(f"{API}/links/{link}", json={"title": "Shop"}, headers=h)
    client.put(f"{API}/profile", json={"display_name": "Me", "description": "Hi", "other": "x"}, headers=h)
    client.post(f"{API}/keywords/Heat/merge", json={"into": "Sky"}, headers=h)
    got = _all(client, h)
    boards = {b["name"]: b for b in got["boards"] if not b["automatic"]}
    assert boards["Hand"]["items"] == [blue, red] and boards["Hot"]["query"] == ["Sky"] and boards["Hot"]["sub_tags"] == ["Sky"]
    assert [k["name"] for k in got["keywords"]] == ["Sky"] and (got["profile"]["display_name"], got["profile"]["description"]) == ("Me", "Hi") and set(got["profile"]) == {"display_name", "description", "avatar", "banner"}
    assert "profile_links" not in got
    assert got["links"][0]["title"] == "Shop" and got["links"][0]["cover"] and asked == ["https://example.org/shop"]
    assert len(got["items"]) == 2  # the link's picture is no picture of the collection
    assert client.put(f"{API}/keywords/Sky", json={}, headers=_h(client, "read:media")).status_code == 403


def test_the_bin_versions_and_crops(client):
    h = _h(client)
    red = _save(client, h, "red")
    version = client.post(f"{API}/items/{red}/versions", files={"file": ("b.png", _png("maroon"), "image/png")}, data={"label": "Dark"}, headers=h).json()["uid"]
    client.put(f"{API}/items/{red}/shown", json={"version": version}, headers=h)
    (item,) = _all(client, h)["items"]
    assert item["shown"] == version and [v["label"] for v in item["versions"]] == ["", "Dark"]
    assert client.get(f"{API}/items/{red}/image", headers=h).content == _png("maroon")
    cut = client.post(f"{API}/items/{red}/crop", json={"box": [0, 0, 0.5, 0.5]}, headers=h).json()["uid"]
    avatar = client.post(f"{API}/items/{red}/crop", json={"box": [0.2, 0.2, 0.6, 0.8], "target": "avatar"}, headers=h).json()["uid"]
    got = _all(client, h)
    assert {i["uid"] for i in got["items"]} == {red, cut} and got["profile"]["avatar"] == avatar
    assert next(i for i in got["items"] if i["uid"] == cut)["width"] == 450
    assert client.get(f"{API}/items/{avatar}/image", headers=h).status_code == 200
    assert client.post(f"{API}/items/{red}/crop", json={"box": [0.5, 0, 0.2, 1]}, headers=h).status_code == 422
    assert client.delete(f"{API}/items/{red}", params={"forever": True}, headers=h).status_code == 404  # only from the bin
    client.delete(f"{API}/items/{red}", headers=h)
    assert [t["uid"] for t in _all(client, h)["trash"]] == [red]
    assert client.get(f"{API}/items/{red}/image", params={"size": 480}, headers=h).status_code == 200  # the bin shows it
    client.post(f"{API}/items/{red}/restore", headers=h)
    assert next(i for i in _all(client, h)["items"] if i["uid"] == red)["versions"]
    client.delete(f"{API}/items/{red}", headers=h)
    path = art.folder()
    files = len([p for p in path.rglob("*.png")])
    assert client.delete(f"{API}/items/{red}", params={"forever": True}, headers=h).status_code == 200
    assert len([p for p in path.rglob("*.png")]) == files - 2 and not _all(client, h)["trash"]


def _theirs(root, sql, *args):
    src = sqlite3.connect(root / "db.sqlite3")
    src.execute(sql, args)
    src.commit()
    src.close()


def test_changes_in_pineart_come_over_unless_changed_here_and_deletions_stay_here(client, tmp_path):
    root = tmp_path / "pineart"
    _pineart(root)
    _theirs(root, "CREATE TABLE link_directory (id INTEGER PRIMARY KEY, title TEXT, url TEXT, category TEXT)")
    _theirs(root, "INSERT INTO link_directory VALUES (1, 'Shop', 'https://example.org', 'Shops')")
    _theirs(root, "INSERT INTO settings VALUES ('profile.display_name', '\"Pine\"')")
    h = _h(client)
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        art_import.run(conn, root)
    got = _all(client, h)
    assert got["profile"]["display_name"] != "Pine" and got["links"][0]["group_name"] == "Shops"
    assert [(c["name"], c["color"]) for c in got["categories"]] == [("Subject", "#000000")]
    p1, p2 = (next(i["uid"] for i in got["items"] if i["title"] == t) for t in ("P1", "P2"))
    # Changed here: a title, a keyword's name. Removed here: a board, a link, a picture for good.
    client.patch(f"{API}/items/{p1}", json={"title": "Mine"}, headers=h)
    client.put(f"{API}/keywords/Sea", json={"name": "Ocean"}, headers=h)
    client.delete(f"{API}/boards/{next(b['uid'] for b in got['boards'] if b['name'] == 'Chosen')}", headers=h)
    client.delete(f"{API}/links/{got['links'][0]['uid']}", headers=h)
    client.delete(f"{API}/items/{p2}", headers=h)
    client.delete(f"{API}/items/{p2}", params={"forever": True}, headers=h)
    # Changed in Pineart.
    _theirs(root, "UPDATE items SET title = 'Theirs' WHERE id = 1")
    _theirs(root, "UPDATE items SET description = 'New words' WHERE id = 1")
    _theirs(root, "UPDATE boards SET name = 'All the sea' WHERE id = 2")
    _theirs(root, "UPDATE tag_categories SET color = '#111111'")
    _theirs(root, "UPDATE items SET is_deleted = 1 WHERE id = 1")
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        report = art_import.run(conn, root)
    assert report["added"] == 0 and report["changed"] >= 3
    got = _all(client, h)
    (one,) = [i for i in got["items"] if i["uid"] == p1]  # the deletion in Pineart is not carried over
    assert (one["title"], one["description"], one["tags"]) == ("Mine", "New words", ["Ocean"])
    assert [k["name"] for k in got["keywords"]] == ["Ocean", "Private"]
    assert [b["name"] for b in got["boards"] if not b["automatic"]] == ["All the sea"]
    assert not got["links"] and p2 not in {i["uid"] for i in got["items"]} and got["categories"][0]["color"] == "#111111"


def test_a_synced_folder_is_read_from_a_copy_and_later_when_not_whole(client, tmp_path, monkeypatch):
    folder = tmp_path / "libraries" / "Pineart"
    folder.mkdir(parents=True)
    path = client.app.state.settings.db_path
    with db.connect(path, reuse_schema=True) as conn:
        assert art_import.sync_folder(conn, folder) is None
        (folder / "db.sqlite3").write_bytes(b"half a file" * 100)
        assert art_import.sync_folder(conn, folder) is None
        shutil.rmtree(folder)
        _pineart(folder / "data")
        assert art_import.sync_folder(conn, folder)["added"] == 4
        assert art.library(conn)["synced"]
    assert st.RECEIVE_ONLY == {"pineart", "photos"}


def test_look_alikes_are_paired(client):
    h = _h(client)
    out = []
    for quality in (95, 60):
        img = Image.linear_gradient("L").rotate(90).convert("RGB")
        img.paste((255, 255, 255), (20, 20, 120, 100))
        img.paste((0, 0, 0), (150, 140, 230, 240))
        data = io.BytesIO()
        img.save(data, format="JPEG", quality=quality)
        out.append(client.post(f"{API}/items", files={"file": ("g.jpg", data.getvalue(), "image/jpeg")}, headers=h).json()["uid"])
    _save(client, h, "red")
    assert [sorted(p) for p in client.get(f"{API}/near-duplicates", headers=h).json()["pairs"]] == [sorted(out)]


def test_a_link_preview_only_fetches_public_addresses():
    assert not link_preview.public("http://127.0.0.1/x") and not link_preview.public("file:///etc/passwd") and not link_preview.public("http://192.168.1.1/")
    assert link_preview.public("http://93.184.216.34/")
    html = '<meta content="/pic.jpg" property="og:image">'
    assert link_preview.image_url(html, "https://example.org/page") == "https://example.org/pic.jpg"
    assert link_preview.fetch("http://localhost:1/") is None


def test_importing_pineart_twice_makes_each_link_once_as_a_feeds_link(client, tmp_path):
    from src import feeds
    root = tmp_path / "pineart"
    _pineart(root)
    _theirs(root, "CREATE TABLE link_directory (id INTEGER PRIMARY KEY, title TEXT, url TEXT, category TEXT)")
    _theirs(root, "INSERT INTO link_directory VALUES (1, 'Shop', 'https://example.org', 'Shops')")
    _theirs(root, "INSERT INTO link_directory VALUES (2, 'Gallery', 'https://gallery.example', 'NSFW art')")
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        art_import.run(conn, root)
        art_import.run(conn, root)
        links = feeds.list_links(conn)
    assert sorted((l["title"], tuple(l["keywords"])) for l in links) == [("Gallery", ("NSFW art", "NSFW", "Pineart")), ("Shop", ("Shops", "Pineart"))]
