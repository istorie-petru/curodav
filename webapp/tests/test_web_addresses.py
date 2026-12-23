"""Settings > Web apps: the apps' own addresses, their links in the profile menu, switching one off, and each app's own view."""

from src import db, header_views, modules, music_lyrics
from tests.test_music import client  # noqa: F401

ORIGIN = {"Origin": "http://testserver"}


def _post(client, key, what, **form):
    return client.post(f"/settings/web-apps/{key}/{what}", data=form, headers=ORIGIN, follow_redirects=False)


def _address(client, address, key="sound"):
    return _post(client, key, "address", address=address)


def _menu(client, on, key="sound"):
    return _post(client, key, "menu", **({"on": "1"} if on else {}))


def _active(client, on, key="sound"):
    return _post(client, key, "active", **({"on": "1"} if on else {}))


def test_an_app_opens_at_the_root_of_the_address_it_is_given(client):
    assert _address(client, "https://Music.Example.test/").headers["location"] == "/settings/web-apps/sound"
    got = client.get("/", headers={"Host": "music.example.test"}, follow_redirects=False)
    assert got.headers["location"] == "/sound"
    assert client.get("/", headers={"Host": "sound.example.test"}, follow_redirects=False).status_code != 303
    assert "https://music.example.test" in client.get("/settings/web-apps").text
    page = client.get("/settings/web-apps/sound").text
    assert 'value="https://music.example.test"' in page and "Opens at https://music.example.test/sound" in page


def _profile_menu(client) -> str:
    """The profile menu only: the sidebar links Music to Sound's page whatever the menu shows."""
    page = client.get("/settings").text
    start = page.index('<cd-menu class="header-profile"')
    return page[start:page.index("</cd-menu>", start)]


def test_the_profile_menu_links_an_app_until_it_is_turned_off(client):
    assert 'href="/sound"' in _profile_menu(client)
    assert _menu(client, False).status_code == 303
    assert 'href="/sound"' not in _profile_menu(client)
    _menu(client, True)
    assert 'href="/sound"' in _profile_menu(client)


def test_saving_one_app_leaves_the_other_alone(client):
    _address(client, "art.example.test", "pineart")
    _address(client, "music.example.test")
    _menu(client, False)
    assert 'value="art.example.test"' in client.get("/settings/web-apps/pineart").text
    assert 'href="http://art.example.test/pineart"' in _profile_menu(client)


def test_a_deactivated_app_stops_answering_and_keeps_its_address(client):
    _address(client, "music.example.test")
    assert _active(client, False).status_code == 303
    assert client.get("/sound").status_code == 404
    assert client.post("/web-token/sound", headers={"Origin": "http://testserver"}).status_code == 404  # its page gets no token either
    assert client.get("/pineart").status_code == 200
    assert client.get("/", headers={"Host": "music.example.test"}, follow_redirects=False).status_code != 303
    assert 'href="http://music.example.test/sound"' not in client.get("/settings").text
    assert "Turn on" in client.get("/settings/web-apps").text
    assert 'value="music.example.test"' in client.get("/settings/web-apps/sound").text
    assert _post(client, "sound", "active", on="1", back="list").headers["location"] == "/settings/web-apps"
    assert client.get("/sound").status_code == 200
    assert 'href="http://music.example.test/sound"' in client.get("/settings").text


def test_without_a_login_only_local_and_configured_names_are_answered(client):
    assert client.get("/settings/web-apps", headers={"Host": "box.local"}).status_code == 200
    assert client.get("/settings/web-apps", headers={"Host": "anything.test"}).status_code == 421


def test_a_bad_address_or_app_is_refused(client):
    assert "error=" in _address(client, "ftp://x").headers["location"]
    assert _address(client, "x", "nope").status_code == 404
    assert client.get("/settings/web-apps/nope").status_code == 404


def test_each_app_has_a_page_under_apps_in_the_sidebar_order(client):
    apps = next(g for g in header_views.current_settings_groups() if g["name"] == "Apps")["items"]
    urls = [u for _, u in apps]
    assert urls[0] == "/settings/modules" and urls[-1] == "/settings/web-apps"  # the list first, the web addresses last
    assert urls.index("/settings/calendar") < urls.index("/settings/web-apps/plack") < urls.index("/settings/web-apps/sound") < urls.index("/settings/web-apps/pineart")
    assert "/settings/web-apps" not in [u for _, u in modules.settings_items()]
    apps_page = client.get("/settings/modules").text
    assert 'href="/settings/web-apps/sound"' in apps_page and "Services beside Curodav" not in apps_page
    for key, words in (("sound", ("Music folder", "Look for lyrics online", "Recognise songs by sound", "Curodav Sound")),
                       ("plack", ("Online sources", "Reader", "Word lookups", "Ratings", "Curodav Plack")),
                       ("pineart", ("Pictures", "Tidy up", "Curodav Pineart"))):
        page = client.get(f"/settings/web-apps/{key}").text
        assert all(w in page for w in words), key
        assert "In the profile menu" in page and f'action="/settings/web-apps/{key}/address"' in page


def test_the_music_folder_and_lyrics_moved_to_sound(client, tmp_path):
    assert client.get("/settings/music", follow_redirects=False).headers["location"] == "/settings/web-apps/sound"
    plack = client.get("/settings/web-apps/plack").text
    assert "Music folder" not in plack and "Scan the music folder" not in plack
    _post(client, "sound", "lyrics-online", on="1")
    with db.connect(tmp_path / "c.sqlite") as conn:
        assert music_lyrics.online(conn)
    _post(client, "sound", "lyrics-online")
    with db.connect(tmp_path / "c.sqlite") as conn:
        assert not music_lyrics.online(conn)
    back = client.post("/settings/library/sources/acoustid", data={"on": "1", "back": "/settings/web-apps/sound"}, headers=ORIGIN, follow_redirects=False)
    assert back.headers["location"] == "/settings/web-apps/sound"
    elsewhere = client.post("/settings/library/sources/acoustid", data={"on": "1", "back": "https://evil.test/"}, headers=ORIGIN, follow_redirects=False)
    assert elsewhere.headers["location"] == "/settings/web-apps/plack?view=find"
