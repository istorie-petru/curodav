"""The Media app's API: scopes, the catalogue, a book file with Range, and reading records that stay safe when sent late or twice."""

from __future__ import annotations

from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


def _h(client, scopes):
    return _bearer(_personal_token(client, scopes)[1])


def _book(client, tmp_path, pdf=b"%PDF-1.4 test book"):
    from src import db
    from src.db import citation_library
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        uid = db.upsert_citation(conn, {"title": "A book", "type": "book", "authors": [{"given": "Ana", "family": "Pop"}]})
        edition = db.save_edition(conn, uid, {})
        citation_library.files_dir(conn).mkdir(parents=True, exist_ok=True)
        (citation_library.files_dir(conn) / "t.pdf").write_bytes(pdf)
        conn.execute("UPDATE citation_editions SET file_name = 't.pdf' WHERE uid = ?", (edition,))
        conn.commit()
    return uid, edition


def test_catalogue_and_file_need_the_media_scope(app_client, tmp_path):
    uid, edition = _book(app_client, tmp_path)
    assert app_client.get("/api/v1/media/items", headers=_h(app_client, "read:notes")).status_code == 403
    h = _h(app_client, "read:media")
    item = next(i for i in app_client.get("/api/v1/media/items", headers=h).json()["items"] if i["uid"] == uid)
    assert item["authors"] == ["Ana Pop"] and item["files"] == [{"edition": edition, "format": "PDF"}]
    got = app_client.get(f"/api/v1/media/items/{uid}/file", params={"edition": edition, "format": "pdf"}, headers={**h, "Range": "bytes=0-3"})
    assert got.status_code == 206 and got.content == b"%PDF"
    for params in ({"edition": edition, "format": "epub"}, {"edition": "nope", "format": "pdf"}):
        assert app_client.get(f"/api/v1/media/items/{uid}/file", params=params, headers=h).status_code == 404
    assert app_client.put(f"/api/v1/media/items/{uid}/position", json={"fraction": 1}, headers=h).status_code == 403


def test_an_older_place_never_replaces_a_newer_one(app_client, tmp_path):
    uid, _ = _book(app_client, tmp_path)
    h = _h(app_client, "write:media")
    url = f"/api/v1/media/items/{uid}/position"
    assert app_client.put(url, json={"cfi": "b", "fraction": 0.6, "at": "2026-10-02T10:00:00Z"}, headers=h).json()["saved"]
    late = app_client.put(url, json={"cfi": "a", "fraction": 0.2, "at": "2026-10-01T10:00:00Z"}, headers=h).json()
    assert not late["saved"] and late["position"]["cfi"] == "b"
    assert app_client.put(url, json={"at": "yesterday"}, headers=h).status_code == 422
    assert app_client.put(url, json={"at": "2026-10-03T10:00:00"}, headers=h).status_code == 422


def test_highlights_and_bookmarks_sent_twice_make_one(app_client, tmp_path):
    uid, _ = _book(app_client, tmp_path)
    h = _h(app_client, "write:media")
    base = f"/api/v1/media/items/{uid}"
    for _ in range(2):
        assert app_client.post(base + "/highlights", json={"uid": "h1", "quote": "words", "cfi": "x", "color": "pink"}, headers=h).status_code == 201
        assert app_client.post(base + "/bookmarks", json={"uid": "b1", "label": "p. 3"}, headers=h).status_code == 201
    assert app_client.patch(base + "/highlights/h1", json={"note": "mine"}, headers=h).status_code == 200
    got = app_client.get(base + "/reading", headers=h).json()
    assert [(a["uid"], a["note"], a["color"]) for a in got["highlights"]] == [("h1", "mine", "pink")] and len(got["bookmarks"]) == 1
    for _ in range(2):
        assert app_client.delete(base + "/highlights/h1", headers=h).status_code == 204
    assert app_client.patch(base + "/highlights/h1", json={"note": "x"}, headers=h).status_code == 404
    assert app_client.post(base + "/highlights", json={"quote": " "}, headers=h).status_code == 422
    assert app_client.post(base + "/time", json={"seconds": 60}, headers=h).json()["seconds"] == 60
    assert app_client.patch(base + "/tracking", json={"status": "current"}, headers=h).status_code == 200
    assert app_client.patch(base + "/tracking", json={"title": "x"}, headers=h).status_code == 422


def test_citation_templates_take_a_page_or_a_chapter(app_client, tmp_path):
    uid, edition = _book(app_client, tmp_path)
    h = _h(app_client, "read:media")
    got = app_client.get(f"/api/v1/media/items/{uid}/citation", params={"edition": edition}, headers=h).json()
    assert "{page}" in got["page_template"] and "<" not in got["page_template"] and "Ana Pop" in got["footnote"]
    assert "p. {locator}" not in got["chapter_template"] and "{locator}" in got["chapter_template"]
    assert app_client.get(f"/api/v1/media/items/{uid}/citation", params={"edition": "x"}, headers=h).status_code == 404
    assert "seconds" in app_client.get("/api/v1/media/stats", headers=h).json()
    assert app_client.get(f"/api/v1/media/items/{uid}/cover", params={"size": 200}, headers=h).status_code == 404


def test_rating_is_read_and_set_in_the_users_scale(app_client, tmp_path):
    uid, _ = _book(app_client, tmp_path)
    h = _h(app_client, "read:media write:media")
    base = f"/api/v1/media/items/{uid}"
    start = app_client.get(base + "/rating", headers=h).json()
    assert (start["scale"]["top"], start["rating"], start["overall"]) == (5, None, None)
    assert app_client.patch(base + "/tracking", json={"rating": 4}, headers=h).status_code == 200
    assert app_client.get(base + "/rating", headers=h).json()["rating"] == 4
    app_client.patch(base + "/tracking", json={"rating": 0}, headers=h)
    assert app_client.get(base + "/rating", headers=h).json()["rating"] is None
    assert app_client.get("/api/v1/media/items/nope/rating", headers=h).status_code == 404


def test_lookups_lists_the_sources_switched_on(app_client):
    items = app_client.get("/api/v1/media/lookups", headers=_h(app_client, "read:media")).json()["items"]
    assert "Wikipedia" in [i["name"] for i in items] and all("%s" in i["url"] for i in items)


def test_define_asks_the_web_readers_dictionary(app_client, monkeypatch):
    from src import book_define

    monkeypatch.setattr(book_define, "define", lambda q, lang="en": {"title": q, "source": "Dictionary", "url": "", "entries": [], "summary": lang})
    found = app_client.get("/api/v1/media/define?q=entropy&lang=ro", headers=_h(app_client, "read:media")).json()
    assert (found["title"], found["summary"]) == ("entropy", "ro")
