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


def test_profile_tells_the_theme_and_accent_and_health_tells_the_version(client):
    from src import deps, release

    assert client.get("/health").json() == {"status": "ok", "version": release.VERSION}
    token = _h(client, "read:media")
    mine = client.get("/api/v1/profile", headers=token).json()
    assert mine["theme"] == "fidelity" and mine["accent"].startswith("#") and len(mine["accent"]) == 7
    with db.connect(client.app.state.settings.db_path) as conn:
        db.set_app_meta(conn, deps.COLOR_THEME_KEY, "nord")
        db.set_app_meta(conn, deps.accent_meta_key("nord"), "custom:#AB12CD")
    assert {k: v for k, v in client.get("/api/v1/profile", headers=token).json().items() if k in ("theme", "accent")} == {"theme": "nord", "accent": "#ab12cd"}
    with db.connect(client.app.state.settings.db_path) as conn:
        db.set_app_meta(conn, deps.COLOR_THEME_KEY, "oled")
    assert client.get("/api/v1/profile", headers=token).json()["theme"] == "black"


def test_profile_tells_the_web_interface_language(client):
    from src import i18n
    token = _h(client, "read:media")
    assert client.get("/api/v1/profile", headers=token).json()["language"] == i18n.DEFAULT
    with db.connect(client.app.state.settings.db_path) as conn:
        db.set_app_meta(conn, i18n.INTERFACE_KEY, "ro")
    assert client.get("/api/v1/profile", headers=token).json()["language"] == "ro"
    assert "profile.language" in client.get("/api/v1/server", headers=token).json()["features"]


def test_every_app_token_reads_the_hubs_all_apps(client):
    """GET /api/v1/apps: the sidebar's All apps, for an app that runs on its own (Captures) to show the same panel."""
    groups = client.get("/api/v1/apps", headers=_h(client, "read:media")).json()["groups"]
    apps = [a for g in groups for a in g["apps"]]
    assert groups and all(g["title"] for g in groups)
    assert {"key": "dashboard", "name": "Home", "icon": "home", "href": "/"} in apps
    assert all(a["href"].startswith("/") for a in apps) and "spaces" not in {a["key"] for a in apps}
    assert client.get("/api/v1/apps").status_code == 401
