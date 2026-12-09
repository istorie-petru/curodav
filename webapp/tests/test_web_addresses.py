"""The web apps' own addresses, their links in the profile menu and switching one off."""

from tests.test_music import client  # noqa: F401

ORIGIN = {"Origin": "http://testserver"}


def _save(client, key="sound", **form):
    return client.post(f"/settings/web-apps/{key}", data=form, headers=ORIGIN, follow_redirects=False)


def _active(client, on, key="sound"):
    return client.post(f"/settings/web-apps/{key}/active", data={"on": on}, headers=ORIGIN, follow_redirects=False)


def test_an_app_opens_at_the_root_of_the_address_it_is_given(client):
    assert _save(client, address="https://Music.Example.test/").status_code == 303
    got = client.get("/", headers={"Host": "music.example.test"}, follow_redirects=False)
    assert got.headers["location"] == "/sound"
    assert client.get("/", headers={"Host": "sound.example.test"}, follow_redirects=False).status_code != 303
    assert 'href="https://music.example.test/sound"' in client.get("/settings/modules").text
    assert 'value="https://music.example.test"' in client.get("/settings/web-apps/sound/edit").text


def _profile_menu(client) -> str:
    """The profile menu only: the sidebar links Music to Sound's page whatever the menu shows."""
    page = client.get("/settings").text
    start = page.index('class="action-menu-panel profile-menu"')
    return page[start:page.index('class="action-menu-panel', start + 1) if 'class="action-menu-panel' in page[start + 1:] else len(page)]


def test_the_profile_menu_links_an_app_until_it_is_turned_off(client):
    assert 'href="/sound"' in _profile_menu(client)
    _save(client)
    assert 'href="/sound"' not in _profile_menu(client)
    _save(client, menu="1")
    assert 'href="/sound"' in _profile_menu(client)


def test_saving_one_app_leaves_the_other_alone(client):
    _save(client, "pineart", address="art.example.test")
    _save(client, address="music.example.test")
    assert "art.example.test" in client.get("/settings/web-apps/pineart/edit").text


def test_a_deactivated_app_stops_answering_and_keeps_its_address(client):
    _save(client, address="music.example.test", menu="1")
    assert _active(client, "0").status_code == 303
    assert client.get("/sound").status_code == 404
    assert client.get("/sound/data/library").status_code == 404
    assert client.get("/pineart").status_code == 200
    assert client.get("/", headers={"Host": "music.example.test"}, follow_redirects=False).status_code != 303
    assert 'href="http://music.example.test/sound"' not in client.get("/settings").text
    page = client.get("/settings/modules").text
    assert "Deactivated" in page and "Activate" in page
    _active(client, "1")
    assert client.get("/sound").status_code == 200
    assert 'href="http://music.example.test/sound"' in client.get("/settings").text


def test_without_a_login_only_local_and_configured_names_are_answered(client):
    assert client.get("/settings/modules", headers={"Host": "box.local"}).status_code == 200
    assert client.get("/settings/modules", headers={"Host": "anything.test"}).status_code == 421


def test_a_bad_address_or_app_is_refused(client):
    assert "error=" in _save(client, address="ftp://x").headers["location"]
    assert _save(client, "nope").status_code == 404
