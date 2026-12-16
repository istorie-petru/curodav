"""The phone's browse, search and add: sources asked only when allowed, results marked when already held, and adding."""

from src import api_discover, db, media, media_metadata


def _page(kind="anime", **more):
    return {"id": 7, "title": {"english": "Frieren"}, "startDate": {"year": 2023}, "episodes": 28, "genres": ["Fantasy"],
            "coverImage": {"large": "https://s4.anilist.co/x.jpg"}, "studios": {"nodes": [{"name": "Madhouse"}]}, **more}


def test_browse_search_and_add(tmp_path, monkeypatch):
    api_discover._kept.clear()
    asked = []

    def answer(url, data=None, headers=None):
        asked.append(url)
        return {"data": {key: {"media": [_page()]} for key in ("trending", "season", "top")}}

    monkeypatch.setattr(media_metadata, "_json", answer)
    monkeypatch.setattr(media_metadata, "download_cover", lambda url, thumbnail=False: None)
    with db.connect(tmp_path / "d.db") as conn:
        found = api_discover.browse(conn, "anime")
        assert [s["key"] for s in found["sections"]] == ["trending", "season", "top"]
        item = found["sections"][0]["items"][0]
        assert item["title"] == "Frieren" and item["in_library"] == "" and item["genres"] == ["Fantasy"]
        api_discover.browse(conn, "anime")
        assert len(asked) == 1  # kept for an hour

        db.set_rating_scale(conn, "points10")
        uid = api_discover.add(conn, {**item, "status": "planned", "stars": 4})["uid"]
        entry = db.get_citation_raw(conn, uid)
        assert entry["title"] == "Frieren" and entry["status"] == "planned" and entry["progress_total"] == 28
        assert entry["keywords"] == ["Fantasy"]
        assert entry["score"] == media.from_scale(8, "points10")
        assert api_discover.browse(conn, "anime")["sections"][0]["items"][0]["in_library"] == uid
        # A film cannot be browsed without a key, and says so.
        assert "TMDB" in api_discover.browse(conn, "film")["note"]


def test_a_wrong_kind_is_refused(tmp_path):
    import pytest

    from src.api_write import EditError

    with db.connect(tmp_path / "d.db") as conn:
        for call in (lambda: api_discover.browse(conn, "game"), lambda: api_discover.add(conn, {"type": "game", "title": "x"}),
                     lambda: api_discover.browse(conn, "anime", genre='"}')):
            with pytest.raises(EditError):
                call()


def test_a_book_list_that_does_not_answer_is_left_out(tmp_path, monkeypatch):
    api_discover._kept.clear()

    def answer(url, data=None, headers=None):
        if "yearly" in url:
            raise media_metadata.LookupError_("timed out")
        return {"works": [{"key": "/works/1", "title": "Dune", "author_name": ["Frank Herbert"]}]}

    monkeypatch.setattr(media_metadata, "_json", answer)
    with db.connect(tmp_path / "d.db") as conn:
        assert [s["key"] for s in api_discover.browse(conn, "book")["sections"]] == ["daily", "weekly"]


def test_a_browse_picture_is_fetched_once(tmp_path, monkeypatch):
    fetched = []
    monkeypatch.setattr(media_metadata, "download_cover", lambda url, thumbnail=False: fetched.append(url) or b"webp")
    for _ in range(2):
        assert api_discover.cover("https://image.tmdb.org/t/p/w500/x.jpg", tmp_path / "browse_covers") == b"webp"
    assert fetched == ["https://image.tmdb.org/t/p/w500/x.jpg"]
    monkeypatch.setattr(api_discover, "COVERS_KEPT", 2)
    for name in ("a", "b", "c"):
        api_discover.cover(f"https://image.tmdb.org/t/p/w500/{name}.jpg", tmp_path / "browse_covers")
    assert len(list((tmp_path / "browse_covers").glob("*.webp"))) == 2
