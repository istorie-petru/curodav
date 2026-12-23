"""Every answer of Plack and of its videos is what its route promises, with a full library, an empty one, and entries that lack things.
The comparison itself is api_contract's, which is strict in the tests."""

from __future__ import annotations

import io
import json
import uuid

import pytest
from fastapi.testclient import TestClient

from src import api_discover, db, main, media_books, media_metadata, video
from src.routers import api_plack
from tests.web_api import as_web_app

API = "/api/v1/media"
ORIGIN = {"Origin": "http://testserver"}
READS = ("library", "care/missing", "care/authors", "care/duplicates", "care/review", "care/files", "care/history", "year", "settings", "videos")
SPARE = {"provider": "openlibrary", "title": "Bare"}
FULL = {"provider": "googlebooks", "id": "g1", "type": "book", "title": "Dune", "subtitle": "A novel", "authors": [{"family": "Herbert", "given": "Frank"}], "year": "1965",
        "publisher": "Chilton", "isbn": "9780441013593", "total": 412, "summary": "Sand.", "url": "https://example.test/dune", "cover_url": "https://example.test/dune.jpg"}


def _found(kind, q, *a, **k):
    if kind == "manga":
        raise media_metadata.LookupError_("down")
    return [] if kind == "anime" else [media_metadata._candidate(**FULL), media_metadata._candidate(**SPARE)]


@pytest.fixture
def tmp_path(tmp_path):
    """A folder never used before: pytest gives the next variant of a test the same one, which the last server's threads still write to."""
    home = tmp_path / uuid.uuid4().hex
    home.mkdir()
    return home


@pytest.fixture
def client(monkeypatch, tmp_path):
    for name, value in (("CC_DB_PATH", tmp_path / "c.sqlite"), ("CC_BACKUP_DIR", tmp_path / "bk"), ("CC_FILES_DIR", tmp_path / "files"), ("CC_SKIP_AUTH", "1"),
                        ("CC_MODULES", "library")):
        monkeypatch.setenv(name, str(value))

    def offline(*a, **k):
        raise media_metadata.LookupError_("no network in tests")

    monkeypatch.setattr(media_metadata, "_json", offline)
    monkeypatch.setattr(media_metadata, "search", _found)
    monkeypatch.setattr(media_metadata, "download_cover", lambda *a, **k: None)
    monkeypatch.setattr(api_plack, "_warm_starter", lambda db_path: None)
    monkeypatch.setattr(api_discover, "_kept", {})
    (tmp_path / "files" / "Collections" / "Videos").mkdir(parents=True)
    with TestClient(main.create_app()) as c:
        yield as_web_app(c, "plack")


def _db(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


def _ask(client, method, path, status=200, **kwargs):
    got = client.request(method, f"{API}/{path}", headers=ORIGIN, **kwargs)
    assert got.status_code == status, got.text
    return got.json()


@pytest.fixture
def shelf(client, tmp_path):
    """A library with a filled and a bare entry, a custom kind, criteria, a film with a subtitle, two episodes and a loose video."""
    videos = tmp_path / "files" / "Collections" / "Videos"
    season = videos / "Northern Line" / "Season 1"
    season.mkdir(parents=True)
    for name in ("Orchard (2019).mkv", "Orchard (2019).en.srt", "Loose.avi"):
        (videos / name).write_bytes(b"1\n")
    for n in (1, 2):
        (season / f"S01E0{n}.mp4").write_bytes(b"x")
    with _db(client) as conn:
        kind = db.save_media_kind(conn, {"name": "Podcast", "verb": "listen", "unit": "hours"})
        story = db.save_rating_criterion(conn, "Story", 2, [])
        db.save_rating_criterion(conn, "Art", 1, ["manga"])
        uids = {"dune": db.upsert_citation(conn, {"type": "book", "title": "Dune", "authors": [{"family": "Herbert", "given": "Frank"}, {"family": "Homer"}], "year": "1965",
                                                  "status": "finished", "score": 83, "series": "Dune", "volume": "1", "keywords": ["science fiction"]}),
                "bare": db.upsert_citation(conn, {"title": ""}),
                "podcast": db.upsert_citation(conn, {"type": f"custom:{kind}", "title": "Voices"}),
                "gone_kind": db.upsert_citation(conn, {"type": "custom:gone", "title": "Orphan"}),
                "film": db.upsert_citation(conn, {"type": "film", "title": "Orchard", "year": "2019"}),
                "show": db.upsert_citation(conn, {"type": "tv", "title": "Northern Line"})}
        db.set_citation_ratings(conn, uids["dune"], {story: 70.0})
        conn.execute("UPDATE citations SET created_at = NULL, updated_at = NULL WHERE uid = ?", (uids["bare"],))
        conn.commit()
    return uids


@pytest.mark.parametrize("path", READS)
def test_an_empty_library_answers(client, path):
    found = _ask(client, "GET", path)
    assert not found.get("items")


@pytest.mark.parametrize("path", READS)
def test_a_full_library_answers(shelf, client, path):
    _ask(client, "GET", path)


@pytest.mark.parametrize("scale", ["stars5", "stars5half", "points10", "points100"])
def test_every_kind_of_entry_answers_in_every_scale(shelf, client, scale):
    assert _ask(client, "PUT", "settings", json={"scale": scale})["scale"] == scale
    for uid in shelf.values():
        _ask(client, "GET", f"items/{uid}")
    assert [c["value"] is None for c in _ask(client, "GET", f"items/{shelf['dune']}")["rating"]["criteria"]] == [False]
    assert _ask(client, "GET", "library")["scale"]["key"] == scale
    assert _ask(client, "PUT", f"items/{shelf['bare']}/mark", json={"rating": 3.5})["rating"]["rating"]
    assert _ask(client, "PUT", f"items/{shelf['bare']}/mark", json={"rating": None})["rating"]["criteria"] == [{"name": "Story", "value": None}]


def test_videos_watched_in_part_and_whole(shelf, client):
    by_entry = {(v["entry"], v["episode"]): v for v in _ask(client, "GET", "videos")["items"]}
    film, loose, first = by_entry[shelf["film"], 0], by_entry["", 0], by_entry[shelf["show"], 1]
    assert film["subtitles"] == [{"id": "file-0", "label": "en"}] and loose["year"] == ""
    assert _ask(client, "PUT", f"videos/{first['id']}/place", json={"position": 12.5, "duration": 100.25})["position"] == 12.5
    screen = {i["uid"]: i["screen"] for i in _ask(client, "GET", "library")["items"]}[shelf["show"]]
    assert screen["next"]["position"] == 12.5 and screen["played_at"]
    for n in (1, 2):
        assert _ask(client, "PUT", f"videos/{by_entry[shelf['show'], n]['id']}/place", json={"watched": True})["watched"]
    screen = {i["uid"]: i["screen"] for i in _ask(client, "GET", "library")["items"]}[shelf["show"]]
    assert screen["next"] is None and screen["watched"] == 2
    assert _ask(client, "GET", f"items/{shelf['show']}")["videos"][0]["watched"]
    assert _ask(client, "PUT", f"videos/{first['id']}/place", json={"watched": False})["position"] == 0


@pytest.mark.parametrize("probe", [{}, {"duration": 61.5, "video": "hevc", "audio": "ac3", "subtitles": [{"n": 0, "label": "Track 1"}]},
                                   {"duration": 0.0, "video": "mpeg4", "audio": "", "subtitles": []}])
def test_a_video_read_inside_and_prepared(shelf, client, monkeypatch, probe):
    monkeypatch.setattr(video, "probe", lambda path: probe)
    monkeypatch.setattr(video, "prepare", lambda conn, video_id: "running")
    monkeypatch.setattr(video, "prepared", lambda conn, video_id: (None, "this server has no ffmpeg"))
    with _db(client) as conn:
        video.scan(conn)
        film = next(v["id"] for v in video.listing(conn) if v["title"] == "Orchard")
        conn.execute("UPDATE video_files SET probe = ''")
        conn.commit()
    found = _ask(client, "GET", f"videos/{film}")
    assert found["state"] == "this server has no ffmpeg" and found["hevc"] is (probe.get("video") == "hevc") and not found["reading"]
    assert _ask(client, "POST", f"videos/{film}/prepare") == {"state": "running"}


def test_preparing_a_playable_video_answers_ready(shelf, client):
    first = next(v for v in _ask(client, "GET", "videos")["items"] if v["episode"] == 1)
    assert _ask(client, "POST", f"videos/{first['id']}/prepare") == {"state": "ready"}


def test_an_entry_changes_and_goes(shelf, client):
    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (20, 30), "teal").save(png, "PNG")
    uid = shelf["bare"]
    _ask(client, "PATCH", f"items/{uid}", json={"title": "Ion", "authors": ["Homer"], "year": "", "genres": ["History"], "finished_on": "2026-12-01"})
    assert _ask(client, "PUT", f"items/{uid}/cover", files={"file": ("c.png", png.getvalue(), "image/png")})["own_cover"]
    assert not _ask(client, "DELETE", f"items/{uid}/cover")["own_cover"]
    for gone in (uid, shelf["show"]):
        assert _ask(client, "DELETE", f"items/{gone}/position") == {"uid": gone}
    assert _ask(client, "DELETE", f"items/{uid}") == {"uid": uid, "binned": 0}


@pytest.mark.parametrize("rules", [{"view": "books", "genre": "x", "status": "none", "author": "h", "year_from": 1900, "year_to": 2000, "order": "rating", "limit": 3}, {"order": "recent"}, None])
def test_a_collection_from_making_it_to_deleting_it(shelf, client, rules):
    uid = _ask(client, "POST", "collections", 201, json={"name": "Shelf", **({"rules": rules} if rules else {"entries": [shelf["dune"]]})})["uid"]
    (kept,) = _ask(client, "GET", "library")["collections"]
    assert kept["rules"] == rules
    _ask(client, "PATCH", f"collections/{uid}", json={"rules": None, "description": "Kept", "icon": "star"})
    assert _ask(client, "POST", f"collections/{uid}/add", json={"entries": [shelf["film"]]})["added"] == 1
    _ask(client, "POST", f"collections/{uid}/remove", json={"entries": [shelf["film"]]})
    _ask(client, "PUT", f"collections/{uid}/picture", files={"file": ("p.png", b"\x89PNG\r\n\x1a\n0", "image/png")})
    assert _ask(client, "GET", "library")["collections"][0]["picture"]
    _ask(client, "PUT", f"collections/{uid}/picture")
    assert _ask(client, "GET", "library")["collections"][0]["picture"] == ""
    assert _ask(client, "DELETE", f"collections/{uid}") == {"uid": uid}


def test_care_finds_applies_undoes_and_keeps_its_history(client):
    with _db(client) as conn:
        dune, manga, _ = (db.upsert_citation(conn, {"type": t, "title": n}) for t, n in (("book", "Dune"), ("manga", "Orb"), ("book", "dune")))
        tagged = db.upsert_citation(conn, {"title": "Night", "keywords": ["romance"]})
    assert _ask(client, "POST", "care/find", json={"uids": [dune, manga]}) == {"found": 1, "looked": 2, "failed": 1}
    assert _ask(client, "POST", "care/find", json={}) == {"found": 0, "looked": 0, "failed": 0}
    assert _ask(client, "POST", "care/suggest-genres", json={"uids": [tagged, "nope"]})["found"] == 1
    fields = {p["uid"]: p["fields"] for p in _ask(client, "GET", "care/review")["items"]}
    assert set(fields[dune]) == {"authors", "year", "publisher", "isbn", "summary", "cover_url"} and set(fields[tagged]) == {"genres"}
    done = _ask(client, "POST", "care/apply", json={"picks": [{"uid": dune, "fields": list(fields[dune])}]})
    assert done["applied"] == 1 and _ask(client, "POST", "care/apply", json={"picks": []}) == {"applied": 0, "change": ""}
    assert _ask(client, "POST", "care/dismiss", json={"uids": [tagged]}) == {"left": 0}
    assert len(_ask(client, "GET", "care/duplicates")["items"]) == 1 and _ask(client, "GET", "care/missing")["items"]
    undone = _ask(client, "POST", f"care/undo/{done['change']}")["change"]
    history = _ask(client, "GET", "care/history")["items"]
    assert [(c["uid"], c["undoes"], c["undone_at"] is None) for c in history] == [(undone, done["change"], True), (done["change"], "", False)]
    assert _ask(client, "POST", "care/merge-authors", json={"names": ["Nobody"], "into": "Someone"})["changed"] == 0


def test_care_of_the_files_on_disk(client, monkeypatch, tmp_path):
    from src import calibre_library

    monkeypatch.setattr(media_books, "pull_soon", lambda conn, force=False: None)
    assert _ask(client, "POST", "care/files/add") == {"started": True}
    with _db(client) as conn:
        db.set_app_meta(conn, "books_store", "own")
        media_books.library(conn).add_book(calibre_library.BookMeta(title="Loose", authors=[]))
    (row,) = _ask(client, "GET", "care/files")["items"]
    assert row["kind"] == "new" and "edition" not in row
    assert _ask(client, "POST", "care/files/tidy", json={"books": ["nope"]}) == {"moved": 0, "change": ""}
    assert _ask(client, "POST", "care/files/forget", json={"editions": ["nope"]}) == {"forgotten": 0}


def test_searching_several_kinds_marks_what_the_library_holds(shelf, client):
    found = _ask(client, "GET", "search/kinds", params={"kinds": "book,manga,anime,film", "q": "Dune"})
    assert found["failed"] == ["manga"] and [s["key"] for s in found["sections"]] == ["book", "film"]
    assert found["sections"][0]["items"][0]["in_library"] == shelf["dune"] and found["sections"][0]["items"][1]["type"] == "book"
    assert _ask(client, "GET", "search/kinds", params={"kinds": "", "q": ""}) == {"sections": [], "failed": []}


def test_an_author_with_works_without_an_answer_and_with_the_source_off(client, monkeypatch):
    assert _ask(client, "GET", "author", params={"name": "Eco"})["note"]
    docs = [{"key": "/works/1", "title": "Baudolino", "author_name": ["Umberto Eco"], "first_publish_year": 2000, "cover_i": 5, "subject": ["History"]}, {"title": "Bare"}, {}]
    monkeypatch.setattr(media_metadata, "_json", lambda *a, **k: {"docs": docs})
    assert [i["year"] for i in _ask(client, "GET", "author", params={"name": "Eco"})["items"]] == ["2000", "", ""]
    _ask(client, "PUT", "settings", json={"source": {"key": "openlibrary", "on": False}})
    assert _ask(client, "GET", "author", params={"name": "Eco"})["items"] == []


def _sources(url, body=None, headers=None):
    """What each source answers for its lists: one work with everything, one with nulls."""
    if "openlibrary" in url:
        return {"works": [{"key": "/works/1", "title": "Dune", "author_name": ["Frank Herbert"], "first_publish_year": 1965, "cover_i": 7}, {"title": "Bare"}]}
    if "tvmaze" in url:
        return [{"id": 1, "name": "Severance", "premiered": "2022-02-18", "network": {"name": "Apple"}, "genres": ["Drama"], "weight": 9, "rating": {"average": 8.5},
                 "image": {"original": "https://example.test/s.jpg"}, "summary": "<p>Work.</p>", "url": "https://example.test/s"},
                {"id": 2, "name": "Bare", "premiered": None, "network": None, "webChannel": None, "genres": None, "image": None, "summary": None, "rating": None}]
    if "themoviedb" in url:
        return {"results": [{"id": 1, "title": "Stalker", "release_date": "1979-05-25", "overview": "A zone.", "poster_path": "/s.jpg"}, {"id": 2, "title": "Bare", "poster_path": None}]}
    works = [{"id": 1, "siteUrl": "https://example.test/a", "title": {"romaji": "Orb", "english": None}, "startDate": {"year": 2024}, "episodes": 25, "chapters": 60,
              "genres": ["Drama"], "description": "Stars.", "coverImage": {"large": "https://example.test/o.jpg"}, "studios": {"nodes": [{"name": "Madhouse"}]}},
             {"id": 2, "siteUrl": None, "title": {"romaji": "Bare", "english": None}, "startDate": {"year": None}, "episodes": None, "chapters": None, "genres": [],
              "description": None, "coverImage": None, "studios": {"nodes": []}}]
    return {"data": {"trending": {"media": works}}} if "anilist" in url else {}


def test_the_starter_shelves_new_kept_and_without_an_answer(client, monkeypatch):
    assert _ask(client, "GET", "starter") == {"sections": [], "note": "The sources could not be reached. Try again in a moment."}
    monkeypatch.setattr(media_metadata, "_json", _sources)
    monkeypatch.setattr(api_discover.db, "tmdb_key", lambda conn: "key")
    made = _ask(client, "GET", "starter")
    assert [(s["key"], len(s["items"])) for s in made["sections"]] == [(k, 2) for k in ("book", "manga", "anime", "tv", "film")]
    assert _ask(client, "GET", "starter") == made
    kept = api_discover.starter_file(client.app.state.settings.db_path)
    kept.write_text(json.dumps({**json.loads(kept.read_text()), "at": 0}))
    assert _ask(client, "GET", "starter") == made


@pytest.mark.parametrize(("name", "kind", "chosen"), [("Orwell - Animal Farm.txt", "book", {}), ("Severance S01E03.mkv", "tv", {}), ("Stalker (1979).mp4", "film", {"year": "1979"}),
                                                      ("Berserk v02.cbz", "manga", {})])
def test_a_file_is_sent_read_and_added(client, name, kind, chosen):
    sent = _ask(client, "POST", "incoming", 201, files={"file": (name, b"Text.", "application/octet-stream")})
    assert sent["kind"] == kind and ("season" in sent) is (kind in ("tv", "film"))
    made = _ask(client, "POST", "add", 201, json={"chosen": {"title": sent["title"], **chosen}, "kind": kind, "token": sent["token"], "status": "planned"})
    assert ("file" in made) is (kind in ("tv", "film"))
    _ask(client, "GET", f"items/{made['uid']}")
    part = _ask(client, "POST", "incoming?part=1", 201, files={"file": (name, b"Text.", "application/octet-stream")})
    assert set(part) == {"token", "name"} and _ask(client, "DELETE", f"incoming/{part['token']}") == {"token": part["token"]}


def test_the_years_reading(shelf, client):
    from src import book_stats, clock

    with _db(client) as conn:
        book_stats.add_time(conn, shelf["dune"], clock.today().isoformat(), 90)
        conn.execute("UPDATE citations SET finished_on = ? WHERE uid = ?", (clock.today().isoformat(), shelf["dune"]))
        conn.commit()
    assert _ask(client, "GET", "year") == {"seconds": 90, "finished": 1}
