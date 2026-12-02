"""Switching from one page to another stays fast: every page answers with a Server-Timing header, and on a realistic amount of data the main pages
stay inside a budget of database queries and time. The number of queries is what grows on a slow server (every query is a round trip to the disk),
so it is the thing held down; a page that asks for something per item instead of once for all items fails here."""

import time

import pytest
from fastapi.testclient import TestClient

from src import db, modules, tags


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    """One app and one seeded database for the whole file: the data is the slow part to make, and a page's cost does not depend on a fresh start."""
    patch = pytest.MonkeyPatch()
    patch.setenv("CC_DB_PATH", str(tmp_path_factory.mktemp("speed") / "t.db"))
    patch.setenv("CC_SKIP_AUTH", "1")
    patch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        _seed(c)
        yield c
    patch.undo()


def _seed(client):
    with db.connect(client.app.state.settings.db_path) as conn:
        conn.execute("INSERT OR IGNORE INTO label_groups (name, color, icon) VALUES ('Study', 'blue', 'book-open'), ('Home', 'green', 'house')")
        for t in ("Greek", "Latin", "Chores", "Garden"):
            conn.execute("INSERT OR IGNORE INTO label_config (name, label_group, color) VALUES (?, ?, 'teal')", (t, "Study" if t in ("Greek", "Latin") else "Home"))
        conn.commit()
        for i in range(120):
            db.upsert_notebook_document(conn, {"uid": f"n{i}", "title": f"Note {i}", "content_json": "{}", "document_type": "simple", "note_type": "", "is_template": 0,
                                               "created_at": "2026-11-01T10:00:00", "updated_at": f"2026-11-{1 + i % 28:02d}T10:00:00"})
            tags.set_object_tags(conn, "notebook", f"n{i}", ["Greek" if i % 2 else "Chores"])
        for i in range(120):
            db.upsert_task(conn, {"uid": f"t{i}", "title": f"Task {i}", "description": "", "status": "active", "due_at": f"2026-12-{1 + i % 28:02d}", "start_at": f"2026-11-{1 + i % 28:02d}",
                                  "created_at": "2026-11-01", "updated_at": "2026-11-01", "progress": 0})
            tags.set_object_tags(conn, "task", f"t{i}", ["Latin" if i % 3 else "Garden"])
        for i in range(150):
            db.upsert_event(conn, {"uid": f"e{i}", "title": f"Event {i}", "description": "", "start_at": f"2026-12-{1 + i % 28:02d}T09:00", "end_at": f"2026-12-{1 + i % 28:02d}T10:00", "all_day": 0, "status": "active", "description": "",
                                   "created_at": "2026-11-01", "updated_at": "2026-11-01"})
            tags.set_object_tags(conn, "event", f"e{i}", ["Greek"])
        for i in range(60):
            conn.execute("INSERT INTO citations (uid, type, title, space, created_at, updated_at) VALUES (?, 'book', ?, 'Study', '2026-11-01', '2026-11-01')", (f"c{i}", f"Book {i}"))
        conn.commit()


# page -> (most queries, most milliseconds on the test machine). About twice what the page needs today.
BUDGETS = {
    "/": (120, 1500), "/tasks": (160, 1500), "/habits": (100, 1500), "/calendar": (80, 1500), "/explorer": (120, 1500), "/explorer?folder=notebook": (120, 1500),
    "/explorer?folder=library": (120, 1500), "/explorer?folder=files": (120, 1500), "/explorer?folder=contacts": (120, 1500), "/search?q=a": (100, 1500),
    "/settings": (320, 2000), "/university": (1300, 2000), "/notebook/n1": (120, 1500),
}


@pytest.mark.parametrize("path", sorted(BUDGETS))
def test_a_page_stays_inside_its_budget_of_queries_and_time(client, path):
    client.get(path)  # the first look builds caches
    started = time.perf_counter()
    r = client.get(path)
    spent = (time.perf_counter() - started) * 1000
    assert r.status_code == 200
    header = r.headers["server-timing"]  # app;dur=..., db;dur=...;desc="N queries"
    queries = int(header.split('desc="')[1].split(" ")[0])
    most_queries, most_ms = BUDGETS[path]
    assert queries <= most_queries, f"{path} ran {queries} queries ({header}); a page must ask for what it lists once, not per item"
    assert spent <= most_ms, f"{path} took {spent:.0f} ms"


def test_every_page_says_how_long_it_took_and_the_browser_shows_it(client):
    r = client.get("/tasks")
    assert "server-timing" in r.headers and r.headers["server-timing"].startswith("app;dur=")
    assert "page_timing.js" in r.text  # the console line and the ?timing=1 badge


def test_the_file_tree_is_not_rebuilt_on_every_look(client):
    from src import files_tree

    with db.connect(client.app.state.settings.db_path) as conn:
        files_tree.sync_if_changed(conn)
        assert files_tree.sync_if_changed(conn) is None  # nothing changed, so nothing is rewritten (it used to run every time)
