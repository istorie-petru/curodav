"""The apps' own pages beside the explorer (2026-12-09): the sidebar chosen in Settings, Appearance; the Notebook and Feeds pages; the
explorer's volumes and what each folder of Curodav's own volume takes."""

import pytest
from cd_tags import tag
from fastapi.testclient import TestClient

from src import db, modules, sidebar_apps, volumes


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path)


def _tabs(page: str) -> list[str]:
    nav = page.split('id="mobile-nav-drawer"', 1)[1].split("</nav>", 1)[0]
    return [part.split('"', 1)[0] for part in nav.split('data-tab="')[1:]]


def test_the_sidebar_follows_the_order_and_the_apps_chosen(client):
    assert _tabs(client.get("/").text)[:5] == ["dashboard", "calendar", "tasks", "notebook", "contacts"]
    apps = [{"key": "dashboard", "shown": False}, {"key": "contacts", "shown": True}, {"key": "tasks", "shown": False}, {"key": "nonsense"}]
    saved = client.post("/settings/appearance/sidebar", json={"apps": apps}).json()["apps"]
    assert saved[0] == {"key": "dashboard", "shown": True} and all(a["key"] != "nonsense" for a in saved)  # Home always shows
    tabs = _tabs(client.get("/").text)
    assert tabs[:2] == ["dashboard", "contacts"] and "tasks" not in tabs and "calendar" in tabs  # an app the list leaves out keeps showing
    client.post("/settings/appearance/sidebar", json={"apps": [{"key": "spaces", "shown": False}]})
    with _conn(client) as conn:
        assert next(a for a in sidebar_apps.layout(conn) if a["key"] == "spaces")["shown"] is False
    assert "Sidebar" in client.get("/settings/appearance").text and 'data-key="contacts"' in client.get("/settings/appearance").text
    client.post("/settings/appearance/sidebar/reset")
    assert _tabs(client.get("/").text)[:3] == ["dashboard", "calendar", "tasks"]
    assert client.post("/settings/appearance/sidebar", json={"apps": []}).status_code == 400


def test_volume_letters():
    assert [volumes.letter(i, "c") for i in range(3)] == ["C:", "D:", "E:"]
    assert [volumes.letter(i, "a") for i in range(2)] == ["A:", "B:"]
    assert [volumes.letter(i, "greek") for i in range(3)] == ["α", "β", "γ"]


def test_each_folder_of_curodavs_volume_takes_only_its_kind():
    assert volumes.refusal("Collections/Books/Seminar", "Arendt.pdf") == ""
    assert "Pictures" in volumes.refusal("Collections/Music", "cat.jpg")
    assert volumes.refusal("Collections/Notes/Uni", "paper.pdf") == ""  # α takes any file
    assert volumes.refusal("Collections/Notes", "Idea.md") == ""
    assert volumes.refusal("Collections", "loose.txt")  # nothing loose in the volume itself
    assert volumes.refusal("Volumes/Laptop", "anything.xyz") == "" and volumes.refusal("Collections/Notes", "a.exe") == ""  # a volume of your own takes anything
    assert "in α" in volumes.refusal("Collections/Videos", "setup.exe")


def test_the_volume_names_setting(client):
    assert client.post("/settings/appearance/volumes", data={"names": "greek"}, follow_redirects=False).status_code == 303
    with _conn(client) as conn:
        assert volumes.style(conn) == "greek"
    assert client.post("/settings/appearance/volumes", data={"names": "roman"}).status_code == 400


def test_a_moved_file_keeps_to_the_kinds(client):
    from src import explorer_files, files_tree

    with _conn(client) as conn:
        files_tree.sync(conn)
        root = files_tree.root_for(conn)
        (root / "Collections" / "Notes" / "song.mp3").write_bytes(b"ID3")
        (root / "Collections" / "Notes" / "cat.png").write_bytes(b"x")
        assert explorer_files.move(conn, "Collections/Notes/song.mp3", "Collections/Music") == "Collections/Music/song.mp3"
        with pytest.raises(PermissionError, match="Music takes only songs"):
            explorer_files.move(conn, "Collections/Notes/cat.png", "Collections/Music")
        assert explorer_files.copy(conn, "Collections/Notes/cat.png", "Collections/Notes/Documents") == "Collections/Notes/Documents/cat.png"  # α takes any file


def test_the_old_feeds_addresses_open_pineart(client):  # Feeds moved into Pineart (István 2026-12-24)
    where = lambda url: client.get(url, follow_redirects=False).headers["location"]
    assert where("/feeds") == "/pineart#/articles" and where("/feeds?show=starred") == "/pineart#/articles/saved"
    assert where("/feeds?show=links") == "/pineart#/bookmarks" and where("/feeds/article/i1") == "/pineart#/articles/all"
    assert where("/settings/feeds") == "/settings/web-apps/pineart#feeds"

def test_the_notebook_page_opens_notes_in_their_window(client):
    with _conn(client) as conn:
        now = "2026-12-09T10:00:00"
        db.upsert_notebook_document(conn, {"uid": "n1", "title": "Thesis outline", "blocks": [], "document_type": "full",
                                           "note_type": "", "created_at": now, "updated_at": now, "tags": [], "properties": []})
    page = client.get("/notebook").text
    assert 'href="/notebook/n1/window" data-modal' in page and 'data-tab="notebook" class="tab-btn tab-btn-app active"' in page
    assert "Thesis outline" not in client.get("/notebook", params={"q": "nothing like it"}).text


def test_articles_have_their_own_folder_and_take_article_files(client):
    assert volumes.refusal("Collections/Articles", "paper.pdf") == "" and volumes.refusal("Collections/Articles/Seminar", "notes.html") == ""
    assert "Music" in volumes.refusal("Collections/Articles", "song.mp3")
    r = client.post("/explorer/files/upload", data={"path": "Collections/Articles"}, files={"files": ("Arendt - On violence.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
                    headers={"Origin": "http://localhost", "X-Requested-With": "fetch"})
    assert r.status_code == 200, r.text
    with _conn(client) as conn:
        row = conn.execute("SELECT type, title FROM citations").fetchone()
        assert (row["type"], row["title"]) == ("article-journal", "On violence")
        from src import files_tree
        files_tree.sync(conn)
        root = files_tree.root_for(conn)
        assert any(p.suffix == ".pdf" for p in (root / "Collections" / "Articles").rglob("*"))  # the article's file is in Articles
    names = [f["name"] for f in client.get("/explorer/tree.json?path=Collections/Notes").json()["nodes"]]
    assert "Templates" in names and "Articles" not in names and "Books" not in names  # α: the apps' folders are not in it


def test_templates_show_inside_alpha(client):
    page = client.get("/explorer?folder=files:Templates").text
    assert "Templates" in page
    from src import explorer_files

    assert explorer_files.parent("files:Templates").endswith("Collections%2FNotes")
    with _conn(client) as conn:
        assert [name for name, _ in explorer_files._shown(conn, "Templates/Notes")] == ["α", "Templates", "Notes"]
    assert volumes.refusal("Templates", "anything.xyz") == ""  # any file, as in 5.4.0


def test_curodav_offers_home_to_a_device_by_itself(client, monkeypatch):
    from src import syncthing_service as st

    calls, folders = [], []

    def fake(conn, method, path, body=None):
        calls.append((method, path, body))
        if path == "/rest/config/devices":
            return [{"deviceID": "PHONE"}]
        if path == "/rest/config/folders":
            return folders
        if method == "PUT" and path == "/rest/config/folders/" + st.HOME_ID:
            folders.append({**body})
        return None

    monkeypatch.setattr(st, "_call", fake)
    with _conn(client) as conn:
        st.share_home(conn, "PHONE")
        put = next(c for c in calls if c[0] == "PUT")
        assert put[2]["label"] == "α" and put[2]["path"].endswith("Collections/Notes") and put[2]["devices"] == [{"deviceID": "PHONE"}]
        with pytest.raises(st.SyncthingError):
            st.share_home(conn, "STRANGER")  # only a paired device


def test_the_sidebar_holds_every_app_and_there_is_no_all_apps(client):
    """István 2026-12-24: every app that is on sits in the sidebar on its own colour, the spaces under them; no All apps, no pins.
    The web apps (Plack's parts, Sound, Pineart, Captures) are opened from the profile menu."""
    page = client.get("/").text
    expected = [a.key for a in map(sidebar_apps.BY_KEY.get, sidebar_apps.ORDER) if a.key != "spaces" and (not a.module or modules.is_enabled(a.module))]
    assert _tabs(page) == expected and 'class="app-square cd-app-color" data-app="calendar"' in page
    assert "cd-all-apps" not in page and "data-all-apps" not in page
    assert client.post("/settings/appearance/sidebar/pin", json={"key": "contacts", "shown": True}).status_code in (404, 405)
    for key in sidebar_apps.WEB_APPS:
        assert f'data-tab="{key}"' not in page
    assert "contacts" in _tabs(client.get("/contacts").text)

