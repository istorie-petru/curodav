"""Which pages refresh in place after a save (static/smart_region.js): base.html marks main data-smart-main on a page without
scripts of its own, and on a page that says its scripts survive the swap; a page with its own scripts keeps the reload."""

import re
import threading

import pytest
from fastapi.testclient import TestClient

from src import modules


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src import auto_backups, reminders
    from src.main import create_app

    # The morning backup and the reminder tick start with the app and can race the test's own database set-up.
    monkeypatch.setattr(reminders, "start_scheduler", lambda *a: (None, threading.Event()))
    monkeypatch.setattr(auto_backups, "start_scheduler", lambda *a: threading.Event())

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _main(client, url):
    page = client.get(url)
    assert page.status_code == 200, url
    return re.search(r"<main [^>]*>", page.text).group(0)


@pytest.mark.parametrize("url", ["/settings/general", "/settings/notifications", "/accounts", "/feeds"])
def test_a_page_whose_scripts_survive_a_swap_refreshes_in_place(client, url):
    assert "data-smart-main data-smart-post" in _main(client, url)


@pytest.mark.parametrize("url", ["/calendar/week", "/habits", "/search?q=a", "/settings/logs"])
def test_a_page_with_its_own_scripts_keeps_them(client, url):
    assert "data-smart-main" not in _main(client, url)
