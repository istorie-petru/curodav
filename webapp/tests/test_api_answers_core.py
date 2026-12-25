"""The core answers of /api/v1 with filled, sparse and empty data: each is checked against its model (tests/conftest.py makes a mismatch an
error), so most tests only have to ask. Tasks, events, habits, notes, citations, entries, files, contacts, University, Teaching, the bell."""

from __future__ import annotations

import base64
import io
import threading
from datetime import date

import pytest
from PIL import Image
from starlette.testclient import TestClient

from src import (access_tokens, api_auth, api_contract, api_discover, api_library, api_university as au, api_write, auto_backups, book_define,
                 book_search, db, feeds, files_tree, main, media_metadata, module_kit as kit, notifications, reminders, syncthing_service,
                 tags, teaching, university_attendance, university_evaluation, user_profile)
from src.routers import (api_contacts, api_crashes, api_habits, api_notebook, api_notifications, api_teaching, api_v1)
from tests.test_api_access import _bearer, _conn
from tests.test_book_search import make_epub, make_pdf

SCOPES = " ".join(access_tokens.SCOPES)
TODAY = date(2026, 11, 18)
HOME = "Collections/Notes/Documents"


@pytest.fixture()
def client(tmp_path, monkeypatch, frozen_today):
    frozen_today(TODAY)
    for key, value in {"CC_DB_PATH": str(tmp_path / "cache.sqlite"), "CC_AUTH_USERNAME": "alice", "CC_AUTH_PASSWORD": "s3cret-pass",
                       "CC_MODULES": "notebook,library,finance,academic,teaching,pineart"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("CC_SKIP_AUTH", raising=False)
    # At a pinned noon the morning backup and the reminders are due at once, and would write to the database beside the test.
    for module in (auto_backups, files_tree, syncthing_service, feeds):
        monkeypatch.setattr(module, "start_scheduler", lambda *a, **k: threading.Event())
    monkeypatch.setattr(reminders, "start_scheduler", lambda *a, **k: (None, threading.Event()))
    api_auth.reset_rate_limits()
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as c:
        with _conn(c) as conn:
            c.headers.update(_bearer(access_tokens.create_personal_token(conn, "Script", SCOPES)[1]))
        yield c
    api_auth.reset_rate_limits()


@pytest.fixture()
def conn(client):
    with _conn(client) as c:
        yield c


def _ask(client, method, route, status=200, **kwargs):
    response = client.request(method, "/api/v1" + route, **kwargs)
    assert response.status_code == status, (route, response.text)
    return response.json() if response.content else None


def _get(client, route, **params):
    return _ask(client, "GET", route, params=params or None)


def test_every_route_names_its_answer():
    for module in (api_v1, api_notebook, api_contacts, api_crashes, api_notifications, api_habits, api_teaching):
        for route in module.router.routes:
            sends_file = getattr(route.response_class, "__name__", "") == "Response"
            assert route.response_model or sends_file or route.status_code == 204, route.path


@pytest.mark.parametrize("path", [
    "/server", "/token", "/profile", "/search?q=nothing", "/notes", "/citations", "/entries", "/entry-kinds", "/entry-subjects", "/tasks", "/events", "/organisation",
    "/library/stats", "/library/stats?range=all", "/university", "/university/exams", "/university/next", "/reminders", "/time-blocks", "/habits", "/files", "/files/recent",
    "/files/trash", "/files/search?q=zz", "/contacts", "/notifications", "/notebook/index", "/notebook/names", "/notebook/library", "/teaching", "/teaching/plans",
    "/teaching/worksheets", "/notes/none/versions", "/media/now", "/media/items", "/media/lookups", "/media/stats", "/media/define"])
def test_a_new_server_answers(client, path):
    assert _get(client, path) is not None


# ---------------------------------------------------------------- the account, the bell

def test_token_profile_and_crashes(client, conn):
    buffer = io.BytesIO()
    Image.new("RGB", (900, 300), "green").save(buffer, "PNG")
    user_profile.set_name(conn, "Ana")
    for kind in ("avatar", "banner"):
        user_profile.set_picture(conn, kind, buffer.getvalue())
    conn.commit()
    profile = _get(client, "/profile")
    assert profile["name"] == "Ana" and profile["avatar"] and profile["banner"]
    assert _ask(client, "POST", "/crashes", json={"reports": [{"app": "mini", "trace": "boom"}]}) == {"written": 1}
    assert _ask(client, "DELETE", "/token") == {"ok": True}


def test_the_bell(client, conn):
    notifications.notify(conn, "problem", "No key", push=False)
    notifications.notify(conn, "reminder", "Keyed", "Body", "/tasks", key="k1", push=False, read=True)
    notifications.quiet(conn, "Saved")
    notifications.report(conn, "scan", "Scanning", done=1, total=4, note="half")
    with notifications.stoppable("scan"):
        assert any(p["stoppable"] for p in _get(client, "/notifications")["processes"])
    notifications.report(conn, "scan", "Scanning", state="failed", message="No disk")
    bell = _get(client, "/notifications")
    assert {i["key"] for i in bell["items"]} == {None, "k1"} and bell["summary"]["ended"]["state"] == "failed" and bell["summary"]["newest"]
    for path in ("read", "clear", "processes/clear"):
        assert _ask(client, "POST", f"/notifications/{path}") == {"ok": True}


def test_reminders_and_time_blocks(client, conn):
    db.set_app_meta(conn, "push_phone_handover_off", "1")
    conn.execute("INSERT INTO time_blocks (uid, kind, start_time, end_time) VALUES ('b1', 'leisure', '18:00', '19:00')")
    conn.commit()
    assert _ask(client, "POST", "/reminders/phone", json={"types": ["tasks"]})["handover"] is False
    assert _get(client, "/time-blocks")["items"][0]["days"] == []


# ---------------------------------------------------------------- tasks, events, habits

def test_tasks_and_events_with_and_without_everything(client, conn):
    tags.add_tag(conn, "home", "Personal")
    conn.execute("INSERT INTO tasks (uid, title) VALUES ('bare', '')")
    conn.execute("INSERT INTO tasks (uid, title, recurrence, progress, due_at, completed_at) VALUES ('full', 'Bins', 'FREQ=DAILY', 33.5, '2026-11-20', '2026-11-18T10:00')")
    conn.execute("INSERT INTO object_spaces (object_type, object_id, space) VALUES ('task', 'bare', 'Personal')")
    conn.execute("INSERT INTO events (uid, title) VALUES ('bare', '')")
    conn.execute("INSERT INTO events (uid, title, start_at, all_day, series_uid, reminders_json) VALUES ('day', 'Fair', '2026-11-20', 1, 's1', '[1440, 10.0]')")
    conn.commit()
    made = _ask(client, "POST", "/tasks", 201, json={"title": "Milk", "tags": ["home"], "due_at": "2026-11-19"})
    assert made["space"] == "Personal" and made["tags"] == ["home"]
    page = _get(client, "/tasks", limit=1)
    assert page["next"] and _get(client, "/tasks", cursor=page["next"])["items"]
    assert _get(client, "/events", limit=1)["next"]
    for kind, uid in (("tasks", "bare"), ("tasks", "full"), ("events", "bare"), ("events", "day")):
        assert _get(client, f"/{kind}/{uid}")["uid"] == uid
        copy = _ask(client, "POST", f"/{kind}/{uid}/duplicate", 201)["uid"] if uid != "bare" else uid
        assert _ask(client, "DELETE", f"/{kind}/{copy}") == {"uid": copy, "deleted": True}
    event = _ask(client, "POST", "/events", 201, json={"title": "Walk", "start_at": "2026-11-20", "all_day": True})
    assert _ask(client, "PATCH", f"/events/{event['uid']}", json={"location": "Park"})["location"] == "Park"
    assert _ask(client, "PATCH", f"/tasks/{made['uid']}", json={"status": "done"})["progress"] == 100
    assert _get(client, "/organisation")["tags"][0] == {"name": "home", "space": "Personal"}


@pytest.mark.parametrize("fields", [
    {}, {"repeat": {"every": "days", "days": ["MO"]}, "tags": ["water"], "icon": "droplet", "color": "blue", "reminder_time": "08:00"},
    {"repeat": {"every": "month", "times": 4}, "target": 2.5, "unit": "km"}, {"avoid": True}])
def test_habits_of_every_sort(client, conn, fields):
    tags.add_tag(conn, "water", "Personal")
    uid = _ask(client, "POST", "/habits", 201, json={"title": "A habit", **fields})["uid"]
    conn.execute("UPDATE tasks SET created_at = '2026-11-01T10:00:00+00:00' WHERE uid = ?", (uid,))
    conn.commit()
    for day, value in (("2026-11-16", 1), ("2026-11-17", 0.5), ("2026-11-18", 3)):
        assert _ask(client, "PUT", f"/habits/{uid}/days/{day}", json={"value": value, "note": "x"})["days"]
    assert _ask(client, "POST", f"/habits/{uid}/pause", json={"end": "2026-11-25"})["is_avoid"] is bool(fields.get("avoid"))
    listed = _get(client, "/habits")["items"][0]
    assert len(listed["week"]) == 7 and (listed["completion_rate"] is None) is (listed["strength"] is None) is (fields.get("target") == 2.5)
    _ask(client, "POST", f"/habits/{uid}/resume")
    assert _ask(client, "PATCH", f"/habits/{uid}", json={"title": "Renamed"})["title"] == "Renamed"
    assert _ask(client, "PATCH", f"/habits/{uid}", json={"archived": True}) == {"uid": uid, "archived": True}
    assert _get(client, f"/habits/{uid}")["title"] == "Renamed"


# ---------------------------------------------------------------- notes, citations, entries

OTHER = "0c0a5b1e-5d0c-4c43-9a52-0f7f6d0e1a11"
MARKDOWN = "# Duty\n\nSee [[Other]] and the **law**.\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n> [!warning] Careful\n> Read it first\n\n```python\nx = 1\n```\n\n***\n"


def _library(conn):
    tags.add_tag(conn, "Kant", "Studies")
    db.upsert_citation(conn, {"uid": "full", "title": "Critique", "type": "book", "authors": [{"family": "Kant", "given": "Immanuel"}, {"family": "Plato", "given": ""}],
                              "year": "1781", "status": "current", "progress": 40, "progress_total": 800, "started_on": "2026-11-01", "score": 90, "keywords": ["ethics"],
                              "summary": "Long", "doi": "10.1/x"})
    db.upsert_citation(conn, {"uid": "bare", "title": ""})
    db.upsert_citation(conn, {"uid": "film", "title": "Ran", "type": "film", "status": "finished", "finished_on": "2026-11-10"})
    db.upsert_citation(conn, {"uid": "odd", "title": "Record", "type": "custom:gone", "status": "planned"})
    db.save_edition(conn, "full", {"year": "1998", "publisher": "CUP", "isbn": "9780521657297"})
    conn.execute("INSERT INTO rating_criteria (uid, name) VALUES ('r1', 'Style')")
    conn.execute("INSERT INTO citation_ratings (citation_uid, criterion_uid, value) VALUES ('full', 'r1', 80)")
    conn.execute("INSERT INTO book_reading_time (citation_uid, day, seconds) VALUES ('full', '2026-11-17', 600), ('full', '2026-11-18', 61)")
    conn.execute("INSERT INTO media_progress_log (citation_uid, day, delta, progress) VALUES ('full', '2026-11-18', 12, 40)")
    conn.commit()


def _notes(conn):
    old = {"document_type": "full", "blocks": []}
    db.upsert_notebook_document(conn, {**old, "uid": "bare", "title": "", "note_type": ""})
    conn.execute("UPDATE notebook_documents SET created_at = NULL, updated_at = NULL WHERE uid = 'bare'")
    db.upsert_notebook_document(conn, {**old, "uid": OTHER, "title": "Other", "note_type": "Lecture", "created_at": "2026-11-01", "updated_at": "2026-11-01"})
    conn.commit()
    uid = api_write.create_note(conn, title="Duty", note_type="Lecture", tag="Kant", markdown=MARKDOWN, source="api")["uid"]
    db.set_notebook_properties(conn, uid, [{"key": "Course", "value": "Ethics"}])
    db.set_notebook_citations(conn, uid, ["full", "bare"])
    db.upsert_glossary_term(conn, {"uid": "e1", "term": "Imperative", "definition": "A command", "aliases": ["Command"], "subject": "Ethics", "wiki_uid": OTHER})
    db.set_glossary_sections(conn, "e1", [("Use", "Often")])
    db.upsert_glossary_term(conn, {"uid": "e2", "term": "", "definition": ""})
    db.save_entry_subject(conn, "", "Ethics", "teal")
    conn.execute("INSERT INTO notebook_glossary_terms (notebook_uid, term_uid) VALUES (?, 'e1')", (uid,))
    conn.commit()
    return uid


def test_notes_their_versions_and_entries(client, conn):
    _library(conn)
    uid = _notes(conn)
    assert _get(client, "/notes", limit=1)["next"]
    for include_blocks in (True, False):
        note = _get(client, f"/notes/{uid}", include_blocks=include_blocks)
        assert note["properties"] == {"Course": "Ethics"} and len(note["citations"]) == 2 and note["entries"] and note["space"] == "Studies"
    assert _get(client, "/notes/bare")["updated_at"] is None
    edited = _ask(client, "PATCH", f"/notes/{uid}/blocks", headers={"If-Match": note["revision"]}, json={"ops": [{"op": "append", "markdown": "The end."}]})
    assert edited["version"] == _get(client, f"/notes/{uid}/versions")["items"][0]["uid"] and edited["blocks"] > 3
    assert _get(client, f"/notes/{uid}")["links_to"] == [{"uid": OTHER, "title": "Other"}] and _get(client, f"/notes/{OTHER}")["linked_from"] == [{"uid": uid, "title": "Duty"}]
    assert "one" in _get(client, f"/note-versions/{edited['version']}")["markdown"]
    assert _ask(client, "POST", f"/note-versions/{edited['version']}/restore")["uid"] == uid
    assert {e["name"] for e in _get(client, "/entries")["items"]} == {"Imperative", ""}
    assert _get(client, "/entries/e1")["wiki_note_uid"] == OTHER and _get(client, "/entries/e2")["subject"] is None
    assert _get(client, "/entry-subjects")["items"] == [{"name": "Ethics", "color": "teal", "entries": 1}] and _get(client, "/entry-kinds")["items"]


def test_the_phones_notebook(client, conn):
    _library(conn)
    uid = _notes(conn)
    db.upsert_contact(conn, {"uid": "p1", "full_name": "Ana Pop"})
    conn.execute("INSERT INTO tasks (uid, title) VALUES ('t1', 'Read')")
    conn.execute("INSERT INTO events (uid, title) VALUES ('e1', 'Fair')")
    conn.execute("INSERT INTO events (uid, title, start_at) VALUES ('e2', 'Fair', '2026-11-20T10:00')")
    conn.commit()
    index = _get(client, "/notebook/index")
    assert {n["uid"] for n in index["notes"]} >= {uid, "bare", OTHER} and index["spaces"] and index["tag_colors"]["Kant"]
    bodies = _ask(client, "POST", "/notebook/bodies", json={"uids": [uid, "bare", "nothing"]})["notes"]
    assert {b["type"] for b in bodies[0]["blocks"]} >= {"header", "paragraph", "list", "table"} and bodies[1]["revision"] == ""
    names = _get(client, "/notebook/names")
    assert names["events"] == {"e1": ["Fair", ""], "e2": ["Fair", "2026-11-20"]} and names["contacts"] == {"p1": "Ana Pop"}
    library = _get(client, "/notebook/library")
    assert len(library["sources"]) == 4 and next(e for e in library["entries"] if e["uid"] == "e1")["sections"] == [{"title": "Use", "text": "Often"}]
    for source in ("full", "bare", "film"):
        assert _get(client, f"/notebook/sources/{source}/citation")["style"]
    week = {"markdown": "Monday", "journal_week": "2026-W47", "properties": {"Mood": "good"}, "pinned": True}
    assert "merged_into" not in _ask(client, "PUT", "/notebook/notes/w1", json=week)
    assert _ask(client, "PUT", "/notebook/notes/w2", json={**week, "markdown": "Tuesday"})["merged_into"] == "w1"
    assert _ask(client, "PUT", "/notebook/notes/w1/sources", json={"sources": ["full"]}) == {"uid": "w1", "sources": ["full"]}
    assert _ask(client, "PUT", "/notebook/sources/s9", json={"fields": {"title": "New", "authors": ["Ana Pop", "Plato"]}}) == {"uid": "s9", "new": True}
    assert _ask(client, "PUT", "/notebook/entries/e9", json={"name": "New"}) == {"uid": "e9"}
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buffer, "PNG")
    picture = _ask(client, "POST", "/notebook/images", 201, content=buffer.getvalue())
    assert client.get(f"/api/v1/notebook/images/{picture['id']}").content == buffer.getvalue()


def test_citations_and_reading(client, conn):
    _library(conn)
    _notes(conn)
    page = _get(client, "/citations", limit=2)
    assert page["total"] == 4 and page["next"] and _get(client, "/citations", cursor=page["next"], limit=2)["next"] == ""
    full = _get(client, "/citations/full")
    assert full["media"]["criteria"] == {"Style": 4} and full["editions"][0]["publisher"] == "CUP" and full["notes"][0]["title"] == "Duty" and full["cited_work"]
    for uid in ("bare", "film", "odd"):
        assert _get(client, f"/citations/{uid}")["media"]["criteria"] == {}
    api_library.set_tracking(conn, uid="film", rating=3.5)
    assert _get(client, "/citations/film")["media"]["rating"] is not None
    assert [c["uid"] for c in _get(client, "/media/now")["current"]] == ["full"]
    for span in ("week", "month", "year", "all"):
        stats = _get(client, "/library/stats", range=span)
        assert stats["seconds"] == 661 and stats["finished"]["by_kind"] == ({} if span == "week" else {"film": 1}) and stats["top_books"][0]["uid"] == "full"


def test_the_library_on_the_phone(client, conn):
    _library(conn)
    made = "/media/items/full"
    assert _get(client, f"{made}/reading") == {"position": None, "highlights": [], "bookmarks": []}
    place = {"cfi": "x", "fraction": 0.25, "at": "2026-11-18T10:00:00Z"}
    assert _ask(client, "PUT", f"{made}/position", json=place)["saved"] is True
    assert _ask(client, "PUT", f"{made}/position", json={**place, "fraction": 1, "at": "2026-11-17T10:00:00Z"})["position"]["fraction"] == 0.25
    assert _ask(client, "POST", f"{made}/time", json={"seconds": 60, "day": "2026-11-16"}) == {"day": "2026-11-16", "seconds": 60}
    highlight = _ask(client, "POST", f"{made}/highlights", 201, json={"quote": "Words", "section": 2})["uid"]
    assert _ask(client, "PATCH", f"{made}/highlights/{highlight}", json={"note": "mine"}) == {"uid": highlight}
    _ask(client, "POST", f"{made}/bookmarks", 201, json={"label": "p. 3", "fraction": 0.5})
    reading = _get(client, f"{made}/reading")
    assert reading["highlights"][0]["note"] == "mine" and reading["bookmarks"][0]["label"] == "p. 3"
    assert _ask(client, "PATCH", f"{made}/tracking", json={"rating": 4, "criteria": {"Style": 3}}) == {"uid": "full"}
    assert _get(client, f"{made}/rating")["criteria"] == [{"name": "Style", "value": 3}] and _get(client, "/media/items/bare/rating")["overall"] is None
    edition = conn.execute("SELECT uid FROM citation_editions").fetchone()[0]
    for uid, asked in (("full", ""), ("full", edition), ("bare", "")):
        assert _get(client, f"/media/items/{uid}/citation", edition=asked)["chapter_prefix"]
    entries = {e["uid"]: e for e in _get(client, "/media/items")["items"]}
    assert entries["full"]["read_fraction"] == 0.25 and entries["bare"]["read_at"] is None and entries["odd"]["kind_name"] == "Other"


def test_finding_something_to_add(client, conn, monkeypatch):
    _library(conn)
    found = [media_metadata._candidate(provider="openlibrary", id="1", type="book", title="Critique", authors=[{"family": "Kant", "given": "Immanuel"}], year="1781"),
             {**media_metadata._candidate(provider="tvmaze", id="2", title="Show", total=12), "genres": ["Drama"]}]
    monkeypatch.setattr(api_discover, "_lists", lambda *a: [("top", "Highest rated", found), ("none", "Empty", [])])
    monkeypatch.setattr(media_metadata, "search", lambda *a: found)
    monkeypatch.setattr(media_metadata, "tvmaze_episode_count", lambda _id: 0)
    lists = _get(client, "/media/browse", kind="manga", genre="Drama")
    assert len(lists["sections"]) == 1 and "Drama" in lists["genres"]
    assert _get(client, "/media/browse", kind="film")["note"]
    assert [i["type"] for i in _get(client, "/media/search", kind="book", q="x")["items"]] == ["book", "book"]
    assert _ask(client, "POST", "/media/items", 201, json={"type": "tv", "title": "Show", "status": "planned", "stars": 4})["uid"]

    def silent(*_a):
        raise media_metadata.LookupError_("no answer")

    monkeypatch.setattr(media_metadata, "search", silent)
    assert _get(client, "/media/search", kind="book", q="x")["items"] == []
    answers = {"dictionaryapi": [{"meanings": [{"partOfSpeech": "noun", "definitions": [{"definition": "A word"}]}]}], "wikipedia": {"extract": "Long", "title": "Two words"}}
    monkeypatch.setattr(book_define, "_get", lambda url: next((a for host, a in answers.items() if host in url), None))
    assert _get(client, "/media/define", q="word")["entries"] == [{"pos": "noun", "defs": ["A word"]}] and _get(client, "/media/define", q="two words")["summary"] == "Long"
    assert _get(client, "/media/define", q="rien", lang="fr")["source"] == "Wikipedia"


@pytest.mark.parametrize("fmt", ["epub", "pdf"])
def test_the_text_of_a_book(client, conn, tmp_path, monkeypatch, fmt):
    path = tmp_path / f"book.{fmt}"
    make_epub(path) if fmt == "epub" else make_pdf(path, ["The harbour keeper", "Apples in the orchard"])
    monkeypatch.setattr(book_search, "locate", lambda c, u, e="", f="": (f"ed1:{fmt}", path, fmt))
    book = "/citations/any/book"
    for mode in ("words", "phrase", "regex"):
        hits = _get(client, book + "/search", q="harbour", mode=mode)["hits"]
        assert hits and (hits[0]["page"] == 1 if fmt == "pdf" else hits[0]["page"] is None)
    assert _get(client, book + "/search", q="zebra")["hits"] == []
    contents = _get(client, book + "/contents")
    assert ("note" in contents) is (fmt == "pdf") and ("items" in contents) is (fmt == "epub")
    assert _get(client, book + "/read", hit=0, after=0)["next_hit"] == 1
    assert "next_hit" not in _get(client, book + "/read", hit=contents["passages"] - 1)


def test_search_over_every_kind(client, conn):
    _library(conn)
    _notes(conn)
    api_write.create_note(conn, title="On Kant", source="api")
    db.upsert_contact(conn, {"uid": "p1", "full_name": "Kant Society"})
    conn.execute("INSERT INTO tasks (uid, title) VALUES ('t1', 'Read Kant')")
    conn.execute("INSERT INTO events (uid, title) VALUES ('v1', 'Kant evening')")
    conn.execute("INSERT INTO music_tracks (path, title, added_at) VALUES ('k.mp3', 'Kant song', '2026-11-18')")
    conn.execute("INSERT INTO feed_sources (uid, url, title, created_at) VALUES ('fs', 'https://f.example/rss', 'Journal', '2026-11-18')")
    conn.execute("INSERT INTO feed_items (uid, source_uid, guid, title, link, fetched_at) VALUES ('a1', 'fs', 'g', 'Kant today', 'https://f.example/1', '2026-11-18'), ('a2', 'fs', 'g2', 'Kant without a link', '', '2026-11-18')")
    conn.execute("INSERT INTO finance_accounts (uid, name, type, currency, opening_date) VALUES ('ac', 'Cash', 'cash', 'EUR', '2026-01-01')")
    conn.execute("INSERT INTO art_items (uid, hash, file, title, added_at, updated_at) VALUES ('ar', 'h', 'a.png', 'Kant portrait', '2026-11-18', '2026-11-18')")
    conn.execute("INSERT INTO finance_transactions (uid, date, description, account_uid, type, amount) VALUES ('tx', '2026-11-10', 'Kant book', 'ac', 'expense', 1200)")
    feeds.save_link(conn, fields={"url": "https://kant.example/", "title": "Kant page"}, get=lambda *a, **k: None)
    conn.commit()
    folder = files_tree.root_for(conn) / HOME
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kant.txt").write_text("x")
    found = _get(client, "/search", q="kant", limit=100)["results"]
    assert {h["kind"] for h in found} >= {"note", "citation", "task", "event", "contact", "song", "article", "transaction", "link", "file", "picture"}
    assert _get(client, "/search", q="imperative", kinds=["entry"])["results"][0]["status"] == "Term"


# ---------------------------------------------------------------- files

def test_files_through_their_life(client, conn):
    folder = files_tree.root_for(conn) / HOME
    folder.mkdir(parents=True, exist_ok=True)
    assert {i["kind"] for i in _get(client, "/files")["items"]} >= {"managed"}
    _get(client, "/files", path=HOME)
    made = _ask(client, "POST", "/files/folder", 201, json={"path": HOME, "name": "Trips"})
    assert made["type"] == "folder" and made["size"] == 0
    send = {"files": {"file": ("a.txt", b"abc")}}
    kept = _ask(client, "POST", "/files/upload", 201, data={"path": HOME}, **send)
    assert kept["size"] == 3 and _ask(client, "POST", "/files/upload", 201, data={"path": HOME, "conflict": "skip"}, **send) == {"skipped": True, "name": "a.txt"}
    assert _ask(client, "PUT", "/files/content", params={"path": kept["path"]}, json={"text": "hello"})["size"] == 5
    renamed = _ask(client, "POST", "/files/rename", json={"path": kept["path"], "name": "b.txt"})
    moved = _ask(client, "POST", "/files/move", json={"path": renamed["path"], "to": made["path"]})
    assert _get(client, "/files/search", q="b.txt")["items"][0]["path"] == moved["path"] and _get(client, "/files/recent")["items"]
    for path in (moved["path"], made["path"]):
        binned = _ask(client, "DELETE", "/files", params={"path": path})["trash_id"]
        assert binned in {i["id"] for i in _get(client, "/files/trash")["items"]}
    assert _ask(client, "POST", "/files/trash/restore", json={"id": binned})["name"] == "Trips"
    assert _ask(client, "DELETE", "/files/trash", 204, params={"id": _get(client, "/files/trash")["items"][0]["id"]}) is None


def test_a_file_dropped_on_a_filled_folder_is_taken_in(client, monkeypatch):
    from src import drops, explorer_files

    monkeypatch.setattr(explorer_files, "save_upload", lambda *a, **k: drops.Imported("Added to the Library: a.epub"))
    got = _ask(client, "POST", "/files/upload", 201, data={"path": "Collections/Books"}, files={"file": ("a.epub", b"x")})
    assert got == {"imported": "Added to the Library: a.epub", "name": "a.epub"}


# ---------------------------------------------------------------- contacts

def test_contacts_filled_and_bare(client, conn):
    org = _ask(client, "POST", "/contacts", 201, json={"kind": "org", "full_name": "Academy"})
    full = _ask(client, "POST", "/contacts", 201, json={
        "full_name": "Ana Pop", "org": "Academy", "title": "Dr", "role": "Historian", "birthday": "--02-29", "phones": [{"type": "Mobile", "value": "1"}],
        "emails": [{"value": "a@b.example"}], "websites": [{"type": "Home", "url": "https://a.example"}], "addresses": [{"city": "Iași"}]})
    assert full["org_uid"] == org["uid"] and full["addresses"][0]["street"] == ""
    conn.execute("INSERT INTO contacts (uid, full_name, archived_at, photo_b64, photo_type) VALUES ('bare', '', '2026-01-01', ?, 'png')", (base64.b64encode(b"x").decode(),))
    conn.commit()
    assert _get(client, "/contacts/bare")["archived"] is True
    assert len(_get(client, "/contacts", include_archived=True)["items"]) == 3
    assert _ask(client, "PATCH", f"/contacts/{full['uid']}", json={"phones": []})["phones"] == []
    assert _ask(client, "DELETE", f"/contacts/{full['uid']}") == {"deleted": full["uid"]}


# ---------------------------------------------------------------- University

def _semester(conn):
    sem = au.save_semester(conn, name="Autumn 2026", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18")["semester_uid"]
    for name in ("Archaeology", "Empty"):
        au.save_discipline(conn, name=name)
    return sem


def test_university_with_everything(client, conn):
    sem, name = _semester(conn), "Archaeology"
    au.set_course_sheet(conn, discipline=name, fields={"code": "IA1", "credits": "5", "absences_seminar": "2"}, extra=[{"section": "content", "label": "Notes", "value": "x"}])
    au.set_teachers(conn, discipline=name, lecture=["Dr Popescu"], seminar=[])
    au.save_class_slot(conn, discipline=name, weekday="Monday", start="10:00", end="12:00", room="A2")
    au.save_class_slot(conn, discipline=name, weekday="Tuesday", start="10:00", end="12:00", kind="seminar")
    way = {"name": "Final", "weight": "70", "min_grade": "5", "exams": [{"title": "Written", "day": "2027-01-20", "start": "09:00", "end": "11:00", "location": "Aula"},
                                                                        {"title": "", "due": "2026-12-01"}, {"title": "Undated"}]}
    au.save_evaluation_way(conn, discipline=name, way=way)
    au.save_evaluation_way(conn, discipline=name, way={"name": "Project", "weight": "30", "parts": [{"name": "Text", "weight": "100"}]})
    au.save_evaluation_way(conn, discipline=name, way={"name": "Attendance", "elimination": True, "exams": [{"title": "Check", "day": "2026-10-20"}]})
    ways = university_evaluation._ways_as_input(conn, sem, name)
    ways[0]["conditions"] = [{"kind": "attendance", "target": "seminar"}, {"kind": "attendance", "target": "lab"}, {"kind": "other", "value": "Signed", "met": True},
                             {"kind": "grade", "target": ways[1]["id"], "value": "5"}, {"kind": "done", "target": "gone"}]
    university_evaluation.save_evaluation(conn, sem, name, [{**w, "milestones": None} for w in ways])
    book = db.upsert_citation(conn, {"title": "Manual", "authors": [{"family": "Renfrew", "given": "Colin"}]})
    au.save_reading(conn, discipline=name, citation_uid=book, category="obligatory")
    au.save_reading(conn, discipline=name, title="Typed", due="2026-12-01")
    au.save_homework(conn, discipline=name, title="Essay", due="2026-11-20")
    first = conn.execute("SELECT uid FROM events WHERE series_uid IS NOT NULL ORDER BY start_at LIMIT 1").fetchone()[0]
    university_attendance.set_status(conn, first, "missed", "ill")
    detail = _get(client, f"/university/disciplines/{name}")
    assert len(detail["evaluation"]) == 3 and len(detail["timetable"]) == 2 and len(detail["readings"]) == 2 and detail["grade"] is None
    assert {c["met"] for w in detail["evaluation"] for c in w["conditions"]} == {True, None}
    exams = _get(client, "/university/exams")["items"]
    assert len(exams) == 4 and any(e["days_left"] is None for e in exams) and all(e["days_left"] >= 0 for e in _get(client, "/university/exams", upcoming=True)["items"])
    university_evaluation.set_grades(conn, sem, name, {w["id"]: "8,5" for w in ways})
    assert _get(client, f"/university/disciplines/{name}", semester_uid=sem)["grade"] == 8.5
    overview = _get(client, "/university")
    assert {d["name"]: d["grade"] for d in overview["disciplines"]} == {name: 8.5, "Empty": None}
    assert {a["kind"]: a["limit"] for a in overview["disciplines"][0]["attendance"]} == {"lecture": None, "seminar": 2}
    following = _get(client, "/university/next")
    assert following["next_due"]["kind"] == "homework" and following["next_class"]["discipline"] == name
    assert _get(client, "/university/disciplines/Empty")["classes"] == []


def test_a_semester_without_dates(client, conn):
    conn.execute("INSERT INTO university_semesters (uid, shelf_name, name) VALUES ('s0', 'S0', 'Someday')")
    conn.commit()
    assert _get(client, "/university")["semester"]["start_date"] is None and _get(client, "/university/next")["next_class"] is None


# ---------------------------------------------------------------- Teaching

def test_teaching_with_everything(client, conn):
    year = teaching.school_year(conn)["uid"]
    course = teaching.new_course(conn, "History", "9th A", tag="History")["uid"]
    teaching.new_course(conn, "Bare")

    def make(kind, values, **kw):
        return kit.create(conn, "teaching", kind, values, parent=course, **kw)["uid"]

    teaching.sync_slot_events(conn, kit.get(conn, make("slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"})))
    make("unit", {"title": "Rome", "hours": 1.5, "competences": ["1.1"]}, terms={"keywords": ["rome"]})
    make("unit", {"title": "Bare"})
    make("evaluation", {"title": "Test", "date": "2026-11-25", "start": "10:00", "weight": 30, "exam": "x"})
    make("evaluation", {"title": "Undated"})
    make("reading", {"title": "Handbook"})
    make("student", {"name": "Andrei Popa"})
    kit.create(conn, "teaching", "exam", {"title": "Sheet"})
    kit.create(conn, "teaching", "exam", {"title": "Odd", "minutes": 50, "total": 12.5, "shuffle": False})
    lesson = teaching.lessons(conn, kit.get(conn, course))
    lesson = next(row for row in lesson if row["date"] >= TODAY.isoformat())
    teaching.new_plan_for_row(conn, course, lesson["uid"], lesson["label"])
    teaching.link_plan(conn, course, lesson["uid"], teaching.new_plan(conn, "Loose"))
    overview = _get(client, "/teaching")
    assert overview["year"]["uid"] == year and overview["next_lesson"]["plans"] and overview["next_exam"]["worksheet"] is True and overview["plans"] == 2
    assert next(c for c in overview["classes"] if c["title"] == "Bare")["next_lesson"] is None
    for month in ("", "2026-11", "2026-10"):
        detail = _get(client, f"/teaching/courses/{course}", month=month)
        assert ("exam" in {row["kind"] for row in detail["lessons"]}) is (month != "2026-10")
    assert {len(p["tags"]) for p in _get(client, "/teaching/plans")["items"]} == {0, 1}
    assert {w["total"] for w in _get(client, "/teaching/worksheets")["items"]} == {100, 12.5}


def test_the_contract_is_strict_here(monkeypatch):
    from src.api_models.organiser import HabitDetail

    assert api_contract.mismatch(HabitDetail, b'{"uid": "h1", "surprise": 1}')
