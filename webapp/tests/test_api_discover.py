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


def test_search_over_several_kinds_answers_a_shelf_each(tmp_path, monkeypatch):
    def found(kind, q, *rest, **more):
        if kind == "tv":
            raise media_metadata.LookupError_("timed out")
        return [] if kind == "film" else [{**media_metadata._candidate(provider="x", id="1", type=kind, title=f"{q} {kind}"), "type": kind}]

    monkeypatch.setattr(media_metadata, "search", found)
    with db.connect(tmp_path / "d.db") as conn:
        answer = api_discover.search_many(conn, ["book", "anime", "tv", "film"], "Dune")
    assert [s["key"] for s in answer["sections"]] == ["book", "anime"]  # nothing found leaves a kind out
    assert answer["sections"][0]["items"][0]["title"] == "Dune book" and answer["failed"] == ["tv"]


def test_starter_shelves_are_kept_on_disk_and_shown_when_the_sources_fail(tmp_path, monkeypatch):
    api_discover._kept.clear()

    def answer(url, data=None, headers=None):
        if "anilist" in url:
            return {"data": {key: {"media": [_page(id=n) for n in range(20)]} for key in ("trending", "season", "popular", "top")}}
        if "openlibrary" in url:
            return {"works": [{"key": "/works/1", "title": "Dune", "author_name": ["Frank Herbert"]}]}
        raise media_metadata.LookupError_("offline")

    monkeypatch.setattr(media_metadata, "_json", answer)
    path = api_discover.starter_file(tmp_path / "d.db")
    with db.connect(tmp_path / "d.db") as conn:
        first = api_discover.starter(conn, path)  # no file yet: made now
        assert [s["key"] for s in first["sections"]] == ["book", "manga", "anime"] and first["stale"] is False
        assert len(first["sections"][1]["items"]) == api_discover.STARTER_SHOWN and first["sections"][0]["list"] == "Trending today"
        assert path.exists()

        api_discover._kept.clear()
        monkeypatch.setattr(media_metadata, "_json", lambda *a, **k: (_ for _ in ()).throw(media_metadata.LookupError_("offline")))
        again = api_discover.starter(conn, path)  # read from the file, the sources not asked
        assert [s["key"] for s in again["sections"]] == ["book", "manga", "anime"]
        api_discover.starter_refresh(conn, path)  # nothing answers: the file keeps what it had
        assert [s["key"] for s in api_discover.starter(conn, path)["sections"]] == ["book", "manga", "anime"]


def test_source_tags_map_onto_the_broad_genres():
    from src import plack_genres

    assert plack_genres.from_tags(["Romcom", "Love stories", "Detective and mystery stories"]) == ["Romance", "Comedy", "Mystery"]
    assert plack_genres.from_tags(["Psychological", "Supernatural", "Action", "Drama"]) == ["Thriller", "Horror", "Action"]
    assert plack_genres.from_tags(["History"]) == ["History"] and plack_genres.from_tags(["xyz"]) == []
    assert plack_genres.from_tags(["Science fiction"]) == ["Sci-Fi"] and plack_genres.from_tags(["Popular science"]) == ["Science"]
    # whole words only: no Young adult in "nineteenth", no Poetry in "universe", no Sports in "transportation"
    for tag in ("Nineteenth century", "The universe", "Transportation", "Graphic novels", "Roman Empire", "Tumors", "Mechanics"):
        assert plack_genres.from_tags([tag]) == [], tag
    assert plack_genres.from_tags(["Teenagers"]) == ["Young adult"] and plack_genres.from_tags(["Humorous stories"]) == ["Comedy"]


def test_migration_177_fills_genres_from_keywords_by_whole_words(tmp_path):
    import json

    from src import db, migrations_library

    with db.connect(tmp_path / "c.sqlite") as conn:
        love = db.upsert_citation(conn, {"title": "A", "type": "book", "keywords": ["Love stories", "Nineteenth century"]})
        space = db.upsert_citation(conn, {"title": "B", "type": "book", "keywords": ["The universe", "Transportation"]})
        conn.execute("UPDATE citations SET genres_json = '[]'")
        migrations_library.plack_genres(conn)
        migrations_library.plack_genres(conn)  # safe twice
        got = {uid: json.loads(g) for uid, g in conn.execute("SELECT uid, genres_json FROM citations")}
    assert got[love] == ["Romance"] and got[space] == []
