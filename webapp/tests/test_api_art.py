"""Art: saving a picture once, boards by hand and by tags, hidden tags, and the Pineart importer on a made-up collection."""

from __future__ import annotations

import hashlib
import io
import sqlite3
from datetime import date

import pytest
from PIL import Image

from src import art, art_import, db
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


@pytest.fixture
def client(app_client, tmp_path, monkeypatch):
    monkeypatch.setattr(art, "folder", lambda: (tmp_path / "Art").resolve() if (tmp_path / "Art").mkdir(exist_ok=True) is None else None)
    return app_client


def _png(colour):
    out = io.BytesIO()
    Image.new("RGB", (900, 600), colour).save(out, format="PNG")
    return out.getvalue()


def _h(client, scopes="write:media"):
    return _bearer(_personal_token(client, scopes)[1])


def test_a_picture_is_saved_once_with_tags_and_served_small(client):
    h = _h(client)
    send = lambda tags: client.post("/api/v1/media/art/items", files={"file": ("a.png", _png("red"), "image/png")}, data={"title": "Red", "tags": tags}, headers=h)
    first = send("Sky, sky ,warm").json()
    assert first["new"] and not send("dusk").json()["new"]
    got = client.get("/api/v1/media/art", headers=h).json()
    assert [(i["title"], i["tags"], i["width"]) for i in got["items"]] == [("Red", ["dusk", "Sky", "warm"], 900)]
    small = client.get(f"/api/v1/media/art/items/{first['uid']}/image", params={"size": 480}, headers=h)
    assert Image.open(io.BytesIO(small.content)).size == (480, 320)
    assert client.get(f"/api/v1/media/art/items/{first['uid']}/image", headers=h).content == _png("red")
    assert client.post("/api/v1/media/art/items", files={"file": ("a.txt", b"words", "text/plain")}, headers=h).status_code == 422
    assert client.post("/api/v1/media/art/items", files={"file": ("a.png", _png("blue"), "image/png")}, headers=_h(client, "read:media")).status_code == 403
    assert client.get("/api/v1/media/art/items/nope/image", headers=h).status_code == 404


def _pineart(root):
    (root / "images").mkdir(parents=True)
    src = sqlite3.connect(root / "db.sqlite3")
    src.executescript("""
        CREATE TABLE items (id INTEGER PRIMARY KEY, hash TEXT, storage_path TEXT, title TEXT, description TEXT, source_url TEXT, width INT, height INT,
            filesize INT, mime_type TEXT, dominant_color TEXT, orientation TEXT, parent_item_id INT, derivative_target TEXT, is_deleted INT, deleted_at TEXT,
            added_at TEXT, updated_at TEXT, version_of_id INT, canonical_version_id INT, variant_label TEXT);
        CREATE TABLE tags (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, color TEXT, category_id INT, link_url TEXT, hide_from_feed INT, icon TEXT);
        CREATE TABLE tag_categories (id INTEGER PRIMARY KEY, name TEXT, color TEXT);
        CREATE TABLE item_tags (item_id INT, tag_id INT);
        CREATE TABLE boards (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, description TEXT, cover_item_id INT, is_dynamic INT, created_at TEXT, position INT);
        CREATE TABLE board_items (board_id INT, item_id INT, position INT);
        CREATE TABLE board_query_tags (board_id INT, tag_id INT, match_mode TEXT);
        CREATE TABLE settings (key TEXT, value TEXT);
        INSERT INTO tag_categories VALUES (1, 'Subject', '#000000');
        INSERT INTO tags VALUES (1, 'Sea', 'sea', NULL, 1, NULL, 0, NULL), (2, 'Private', 'private', NULL, NULL, NULL, 1, NULL);
        INSERT INTO boards VALUES (1, 'Chosen', 'chosen', '', 1, 0, '', 1), (2, 'All sea', 'all-sea', '', NULL, 1, '', 2);
        INSERT INTO board_query_tags VALUES (2, 1, 'any');
        INSERT INTO settings VALUES ('auth.password_hash', 'secret'), ('collection.page_size', '40');
    """)
    for n, colour in enumerate(("navy", "teal", "black", "gray"), 1):
        data = _png(colour)
        (root / "images" / f"{n}.png").write_bytes(data)
        src.execute("INSERT INTO items (id, hash, storage_path, title, width, height, mime_type, dominant_color, is_deleted, added_at, updated_at, version_of_id) "
                    "VALUES (?, ?, ?, ?, 900, 600, 'image/png', '#000000', ?, '2025-11-28 10:00:00', '2025-11-28 10:00:00', ?)",
                    (n, hashlib.sha256(data).hexdigest(), f"images/{n}.png", f"P{n}", 1 if n == 3 else 0, 1 if n == 4 else None))
    src.execute("INSERT INTO item_tags VALUES (1, 1), (2, 1), (2, 2)")
    src.execute("INSERT INTO board_items VALUES (1, 1, 1), (1, 2, 2)")
    src.commit()
    src.close()


def test_pineart_comes_in_whole_again_and_again_without_overwriting(client, tmp_path):
    root = tmp_path / "pineart"
    _pineart(root)
    before = hashlib.sha256((root / "db.sqlite3").read_bytes()).hexdigest()
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        assert art_import.run(conn, root, dry_run=True)["added"] == 4
        assert conn.execute("SELECT COUNT(*) FROM art_items").fetchone()[0] == 0
        first = art_import.run(conn, root)
        assert first["added"] == 4 and not first["missing_files"] and not first["failed_copies"] and first["hash_of_original"] == 0
        conn.execute("UPDATE art_items SET title = 'Mine' WHERE title = 'P1'")
        conn.execute("DELETE FROM art_item_tags WHERE tag = 'Sea' AND item IN (SELECT uid FROM art_items WHERE title = 'Mine')")
        conn.commit()
        again = art_import.run(conn, root)
        assert again["added"] == 0 and again["already_here"] == 4
        shown = art.items(conn)
        assert [i["title"] for i in shown] == ["Mine"] and shown[0]["tags"] == []  # the sensitive one, the binned one and the version stay out
        everything = art.items(conn, sensitive=True)
        assert sorted(i["title"] for i in everything) == ["Mine", "P2"]
        boards = {b["name"]: b for b in art.boards(conn, everything, date(2026, 11, 28))}
        assert len(boards["Chosen"]["items"]) == 2 and len(boards["All sea"]["items"]) == 1 and len(boards["On this day"]["items"]) == 2
        kept = {r["key"] for r in conn.execute("SELECT key FROM art_kept WHERE kind = 'settings'")}
        assert kept == {"collection.page_size"}
    assert hashlib.sha256((root / "db.sqlite3").read_bytes()).hexdigest() == before


def test_nsfw_links_reach_a_phone_only_in_nsfw_mode(client):
    h = _h(client)
    for title, group in (("Shop", "Shops"), ("Adult", "NSFW art")):
        assert client.post("/api/v1/media/art/links", json={"title": title, "url": f"https://{title.lower()}.example/", "group_name": group}, headers=h).status_code == 201
    titles = lambda **p: [link["title"] for link in client.get("/api/v1/media/art", params=p, headers=h).json()["links"]]
    assert titles() == ["Shop"]
    assert sorted(titles(sensitive=True)) == ["Adult", "Shop"]
