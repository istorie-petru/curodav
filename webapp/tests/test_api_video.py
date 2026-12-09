"""Films and series over the REST API, as Plack plays them: each file with its Library entry, and finishing marks it on."""

from __future__ import annotations

import pytest

from src import db
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401

API = "/api/v1/media/videos"


@pytest.fixture()
def shelf(app_client, tmp_path, monkeypatch):
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    folder = tmp_path / "files" / "Collections" / "Videos"
    (folder / "Northern Line" / "Season 1").mkdir(parents=True)
    (folder / "A.Quiet.Orchard.2019.1080p.mp4").write_bytes(b"x" * 10)
    for n in (1, 2):
        (folder / "Northern Line" / "Season 1" / f"S01E0{n}.mp4").write_bytes(b"x" * 10)
    with db.connect(app_client.app.state.settings.db_path, reuse_schema=True) as conn:
        film = db.upsert_citation(conn, {"type": "film", "title": "A Quiet Orchard", "year": "2019", "status": "planned"})
        show = db.upsert_citation(conn, {"type": "tv", "title": "Northern Line", "progress_total": 2})
    secret = _personal_token(app_client, "write:media")[1]
    return app_client, _bearer(secret), film, show


def _entry(client, uid):
    with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
        return db.get_citation_raw(conn, uid)


def test_reading_needs_a_media_scope(shelf):
    client, _, _, _ = shelf
    assert client.get(API, headers=_bearer(_personal_token(client, "read:notes")[1])).status_code == 403


def test_each_file_names_its_library_entry(shelf):
    client, h, film, show = shelf
    items = client.get(API, headers=h).json()["items"]
    by_title = {(i["show"] or i["title"], i["episode"]): i["entry"] for i in items}
    assert by_title[("A Quiet Orchard", 0)] == film
    assert by_title[("Northern Line", 1)] == show and by_title[("Northern Line", 2)] == show
    assert [i["episode"] for i in client.get(API, params={"entry": show}, headers=h).json()["items"]] == [1, 2]


def test_finishing_a_film_marks_its_entry_finished(shelf):
    client, h, film, _ = shelf
    (item,) = client.get(API, params={"entry": film}, headers=h).json()["items"]
    assert client.put(f"{API}/{item['id']}/place", json={"position": 30, "duration": 100}, headers=h).json()["position"] == 30
    assert _entry(client, film)["status"] == "planned"
    done = client.put(f"{API}/{item['id']}/place", json={"position": 99, "duration": 100}, headers=h).json()
    assert done["watched"] and _entry(client, film)["status"] == "finished"


def test_an_episode_moves_the_series_on_and_never_back(shelf):
    client, h, _, show = shelf
    first, second = client.get(API, params={"entry": show}, headers=h).json()["items"]
    client.put(f"{API}/{second['id']}/place", json={"watched": True}, headers=h)
    entry = _entry(client, show)
    assert (entry["season"], entry["progress"], entry["status"]) == (1, 2, "finished")
    client.put(f"{API}/{first['id']}/place", json={"watched": True}, headers=h)
    assert _entry(client, show)["progress"] == 2


def test_a_gone_video_answers_not_found(shelf):
    client, h, _, _ = shelf
    client.get(API, headers=h)
    assert client.get(f"{API}/999", headers=h).status_code == 404
    assert client.put(f"{API}/999/place", json={"position": 1}, headers=h).json()["detail"]["error"] == "not_found"


def test_the_original_file_is_sent_for_players_that_open_any_container(shelf):
    client, h, film, _ = shelf
    (item,) = client.get(API, params={"entry": film}, headers=h).json()["items"]
    part = client.get(f"{API}/{item['id']}/file", params={"original": "true"}, headers={**h, "Range": "bytes=0-3"})
    assert part.status_code == 206 and part.content == b"xxxx"
