"""The one profile Curodav owns: its stored links, its pictures, who may read it and where it shows."""

from __future__ import annotations

import pytest

from src import db, user_profile
from tests.test_api_access import app_client  # noqa: F401
from tests.test_api_art import _h, _png, client  # noqa: F401

ART = "/api/v1/media/art"


def test_links_are_cleaned_and_scripts_refused(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        _check_links(conn)


def _check_links(conn):
    user_profile.set_links(conn, [{"name": "", "url": "www.example.org/a"}, {"name": "", "url": ""}, {"name": "Mail", "url": "mailto:a@b.org"}])
    assert user_profile.links(conn) == [{"name": "example.org", "url": "https://www.example.org/a"}, {"name": "Mail", "url": "mailto:a@b.org"}]
    for bad in ("javascript:alert(1)", "javascript://%0aalert(1)", "has space.org", ""):
        with pytest.raises(ValueError):
            user_profile.set_links(conn, [{"name": "x", "url": bad}])
    assert len(user_profile.links(conn)) == 2


def test_every_app_token_reads_it_and_a_pineart_crop_sets_the_pictures(client):
    h = _h(client)
    uid = client.post(f"{ART}/items", files={"file": ("a.png", _png("red"), "image/png")}, headers=h).json()["uid"]
    assert client.get("/api/v1/profile/banner", headers=h).status_code == 404
    for target in ("avatar", "banner"):
        made = client.post(f"{ART}/items/{uid}/crop", json={"box": [0, 0, 1, 1], "target": target}, headers=h).json()["uid"]
        assert made.startswith(f"profile-{target}-")
        assert client.get(f"{ART}/items/{made}/image?size=480", headers=h).headers["content-type"] == "image/webp"
    for scopes in ("read:finance", "read:media", "read:calendar"):
        token = _h(client, scopes)
        mine = client.get("/api/v1/profile", headers=token).json()
        assert mine["avatar"] and mine["banner"] and "links" not in mine
        assert client.get("/api/v1/profile/avatar", headers=token).status_code == 200
    assert client.get("/api/v1/profile").status_code == 401
    assert client.put(f"{ART}/profile", json={"display_name": "x"}, headers=_h(client, "read:media")).status_code == 403
    assert len(client.get(ART, headers=h).json()["items"]) == 1
