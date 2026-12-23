"""One manga from a folder (István 2026-12-17): chapter .cbz files, details.json and a cover become one entry with one
joined .cbz; volumes come from ComicInfo, names or folders, and later chapters join the same file."""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from src import db, main, manga_folder, media_books
from src.routers import api_plack
from tests.web_api import as_web_app

ORIGIN = {"Origin": "http://testserver"}


def _png() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (60, 90), "teal").save(out, "PNG")
    return out.getvalue()


PNG = _png()


def _cbz(pages: int, info: str = "") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for n in range(pages, 0, -1):  # stored out of order: the pages are sorted by name
            z.writestr(f"{n:03d}.png", PNG)
        if info:
            z.writestr("ComicInfo.xml", info)
    return out.getvalue()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    from src import media_metadata

    def offline(*a, **k):
        raise media_metadata.LookupError_("no network in tests")
    monkeypatch.setattr(media_metadata, "_json", offline)


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "library")
    monkeypatch.setattr(api_plack, "_warm_starter", lambda db_path: None)
    with TestClient(main.create_app()) as c:
        yield as_web_app(c, "plack")


def _part(client, name, data):
    got = client.post("/api/v1/media/incoming?part=1", files={"file": (name, data, "application/octet-stream")}, headers=ORIGIN)
    assert got.status_code == 201 and set(got.json()) == {"token", "name"}
    return got.json()["token"]


def _joined(client, uid):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        edition = db.list_editions(conn, uid)
        assert len(edition) == 1
        path = media_books.file_for(conn, edition[0]["uid"], "cbz")[0]
        return path, db.get_citation_raw(conn, uid)


def test_chapter_names_give_number_volume_and_title():
    assert manga_folder.from_name("Scanlator_Vol.01 Ch.003 - Arrival.cbz") == {"volume": "1", "number": "3", "title": "Arrival"}
    assert manga_folder.from_name("Frieren_Ch.12.5.cbz") == {"number": "12.5"}
    assert manga_folder.from_name("c017.cbz") == {"number": "17"}
    assert manga_folder.from_name("Frieren 012.cbz") == {"number": "12"}
    assert manga_folder.from_name("Chapter 12: Arrival") == {"number": "12", "title": "Arrival"}


def test_details_json_is_read_the_mihon_way():
    raw = {"title": " Frieren ", "author": "Kanehito Yamada", "artist": "Tsukasa Abe, Kanehito Yamada", "description": "After the war.",
           "genre": ["Adventure", "Fantasy"], "status": "1"}
    assert manga_folder.read_details(json.dumps(raw).encode()) == {"title": "Frieren", "authors": ["Kanehito Yamada", "Tsukasa Abe"],
                                                                     "summary": "After the war.", "genres": ["Adventure", "Fantasy"]}
    assert manga_folder.read_details(b"[1, 2]") == {} and manga_folder.read_details(b"not json") == {}


def test_a_folder_becomes_one_entry_with_one_file_in_chapter_order_and_volumes(client):
    info = "<ComicInfo><Number>2</Number><Volume>1</Volume><Title>Chapter 2: The Mage</Title></ComicInfo>"
    chapters = [  # sent in the wrong order, the volume of each learnt three ways, one not in a volume yet
        {"token": _part(client, "Ch.10 - Later.cbz", _cbz(1)), "folders": []},
        {"token": _part(client, "c002.cbz", _cbz(3, info)), "folders": []},
        {"token": _part(client, "Vol.1 Ch.1 - Journey.cbz", _cbz(2)), "folders": []},
        {"token": _part(client, "Ch.5.cbz", _cbz(2)), "folders": ["Volume 02"]},
    ]
    details = _part(client, "details.json", json.dumps({"title": "Frieren", "author": "Kanehito Yamada", "description": "After the war.",
                                                        "genre": ["Fantasy"]}).encode())
    cover = _part(client, "cover.png", PNG)
    got = client.post("/api/v1/media/add", json={"chosen": {"title": "Frieren"}, "kind": "manga", "status": "current",
                                               "folder": {"chapters": chapters, "details": details, "cover": cover}}, headers=ORIGIN)
    assert got.status_code == 201, got.text
    body = got.json()
    assert body["chapters"] == 4 and body["added"] == 4 and body["volumes"] == 2
    path, entry = _joined(client, body["uid"])
    assert entry["type"] == "manga" and entry["summary"] == "After the war." and entry["status"] == "current" and entry["cover_custom"]
    rows = manga_folder.contents(path)["chapters"]
    assert [(r["number"], r["volume"], r["title"], r["pages"]) for r in rows] == [
        ("1", "1", "Journey", 2), ("2", "1", "The Mage", 3), ("5", "2", "", 2), ("10", "", "Later", 1)]
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        assert names[:3] == ["0001/0001.png", "0001/0002.png", "0002/0001.png"] and "ComicInfo.xml" in names
        assert 'Bookmark="Chapter 2 · The Mage"' in z.read("ComicInfo.xml").decode()
    assert client.get("/api/v1/media/library").json()["items"][0]["title"] == "Frieren"


def test_later_chapters_join_the_same_file_and_a_volume_learnt_later_moves_a_chapter(client):
    first = [{"token": _part(client, f"Ch.{n}.cbz", _cbz(1)), "folders": []} for n in (1, 2)]
    uid = client.post("/api/v1/media/add", json={"chosen": {"title": "Dandadan"}, "kind": "manga", "folder": {"chapters": first}},
                      headers=ORIGIN).json()["uid"]
    later = [{"token": _part(client, "Vol.1 Ch.2.cbz", _cbz(4)), "folders": []}, {"token": _part(client, "Ch.3.cbz", _cbz(2)), "folders": []}]
    got = client.post("/api/v1/media/add", json={"chosen": {"title": "Dandadan"}, "kind": "manga", "folder": {"chapters": later, "into": uid}},
                      headers=ORIGIN).json()
    assert got == {"uid": uid, "chapters": 3, "added": 1, "moved": 1, "volumes": 1, "placed": 0}
    path, _ = _joined(client, uid)
    rows = manga_folder.contents(path)["chapters"]
    assert [(r["number"], r["volume"], r["pages"]) for r in rows] == [("1", "", 1), ("2", "1", 1), ("3", "", 2)]  # chapter 2 keeps its pages
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        assert len([c for c in db.list_citations(conn) if c.get("type") == "manga"]) == 1


def test_a_folder_without_chapters_or_a_wrong_target_is_refused(client):
    assert client.post("/api/v1/media/add", json={"chosen": {"title": "X"}, "kind": "manga", "folder": {"chapters": []}}, headers=ORIGIN).status_code == 422
    bad = [{"token": _part(client, "Ch.1.cbz", b"not a zip"), "folders": []}]
    assert client.post("/api/v1/media/add", json={"chosen": {"title": "X"}, "kind": "manga", "folder": {"chapters": bad}}, headers=ORIGIN).status_code == 422
    ok = [{"token": _part(client, "Ch.1.cbz", _cbz(1)), "folders": []}]
    assert client.post("/api/v1/media/add", json={"chosen": {"title": "X"}, "kind": "manga", "folder": {"chapters": ok, "into": "nope"}},
                       headers=ORIGIN).status_code == 404


def test_chapters_never_go_into_a_comic_that_was_not_joined_from_chapters(client):
    single = client.post("/api/v1/media/incoming", files={"file": ("Berserk v01.cbz", _cbz(2), "application/octet-stream")}, headers=ORIGIN).json()
    uid = client.post("/api/v1/media/add", json={"chosen": {"title": "Berserk"}, "kind": "manga", "token": single["token"]}, headers=ORIGIN).json()["uid"]
    more = [{"token": _part(client, "Ch.1.cbz", _cbz(1)), "folders": []}]
    got = client.post("/api/v1/media/add", json={"chosen": {"title": "Berserk"}, "kind": "manga", "folder": {"chapters": more, "into": uid}}, headers=ORIGIN)
    assert got.status_code == 422 and "not made of chapters" in got.json()["detail"]["message"]
    with zipfile.ZipFile(_joined(client, uid)[0]) as z:
        assert len([n for n in z.namelist() if n.endswith(".png")]) == 2


def _mangadex(answers):
    def get(url):
        for key, value in answers.items():
            if key in url:
                return value
        raise AssertionError(url)
    return get


def test_mangadex_places_only_an_exact_title_and_only_chapters_without_a_volume(tmp_path):
    search = {"data": [{"id": "a" * 8 + "-" + "b" * 4 + "-" + "c" * 4 + "-" + "d" * 4 + "-" + "e" * 12,
                        "attributes": {"title": {"ja-ro": "Sousou no Frieren"}, "altTitles": [{"en": "Frieren: Beyond Journey’s End"}, {"en": "Frieren"}]}},
                       {"id": "other", "attributes": {"title": {"en": "Frieren Fan Book"}}}]}
    aggregate = {"volumes": {"1": {"volume": "1", "chapters": {"1": {"chapter": "1"}, "2": {"chapter": "2"}}},
                             "none": {"volume": "none", "chapters": {"3": {"chapter": "3"}}}}}
    get = _mangadex({"/manga?": search, "/aggregate": aggregate})
    manga, found = manga_folder.mangadex_volumes("Frieren", "", get)
    assert manga == search["data"][0]["id"] and found == {"1": "1", "2": "1"}
    assert manga_folder.mangadex_volumes("Frieren Gaiden", "", _mangadex({"/manga?": search})) == ("", {})
    for n in (1, 2, 3):
        (tmp_path / f"c{n}.cbz").write_bytes(_cbz(1))
    asked = []
    counts = manga_folder.join([(tmp_path / f"c{n}.cbz", f"Ch.{n}.cbz", []) for n in (1, 2, 3)],
                               tmp_path / "out.cbz", "Frieren", ask=lambda title, known: asked.append(known) or manga_folder.mangadex_volumes(title, known, get))
    assert counts["placed"] == 2 and asked == [""]
    joined = manga_folder.contents(tmp_path / "out.cbz")
    assert joined["mangadex"] == manga and [r["volume"] for r in joined["chapters"]] == ["1", "1", ""]
    (tmp_path / "c4.cbz").write_bytes(_cbz(1))
    manga_folder.join([(tmp_path / "c4.cbz", "Ch.4.cbz", [])], tmp_path / "out2.cbz", "Frieren", existing=tmp_path / "out.cbz",
                      ask=lambda title, known: asked.append(known) or (known, {}))
    assert asked[-1] == manga  # the id found once is kept in the file and asked again directly


def test_mangadex_out_of_reach_or_switched_off_adds_the_manga_anyway(client, monkeypatch):
    from src import media_metadata

    def down(*a, **k):
        raise media_metadata.LookupError_("offline")
    monkeypatch.setattr(media_metadata, "_json", down)
    chapters = [{"token": _part(client, f"Ch.{n}.cbz", _cbz(1)), "folders": []} for n in (1, 2)]
    got = client.post("/api/v1/media/add", json={"chosen": {"title": "Offline"}, "kind": "manga", "folder": {"chapters": chapters}}, headers=ORIGIN)
    assert got.status_code == 201 and got.json()["placed"] == 0
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        db.set_source_off(conn, "mangadex", True)
    monkeypatch.setattr(media_metadata, "_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked while off")))
    chapters = [{"token": _part(client, f"Ch.{n}.cbz", _cbz(1)), "folders": []} for n in (1, 2)]
    assert client.post("/api/v1/media/add", json={"chosen": {"title": "Quiet"}, "kind": "manga", "folder": {"chapters": chapters}}, headers=ORIGIN).status_code == 201
