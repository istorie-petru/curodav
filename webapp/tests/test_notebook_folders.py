"""Notebook folders: the home, a folder's list and paging, bulk edit and delete."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest
from starlette.requests import Request

from src import db
from src.routers import notebook as notebook_router


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _request(path="/notebook"):
    return Request({"type": "http", "method": "GET", "path": path, "query_string": b"", "scheme": "http",
                    "server": ("testserver", 80), "root_path": "", "headers": []})


def _doc(conn, uid, title=None, **overrides):
    now = datetime.now(timezone.utc).isoformat()
    row = {"uid": uid, "title": title or uid, "blocks": [], "document_type": "full",
           "note_type": "", "created_at": now, "updated_at": now, "tags": []}
    row.update(overrides)
    for name in row["tags"]:  # each tag sits in a space of the same name
        db.ensure_group(conn, name)
        db.upsert_label_config(conn, {"name": name, "label_group": name})
    db.upsert_notebook_document(conn, row)


def _json_request(payload):
    request = _request("/notebook/bulk-delete")

    async def receive():
        return {"type": "http.request", "body": json.dumps(payload).encode(), "more_body": False}

    request._receive = receive
    return request


class TestHome:
    def test_the_home_shows_space_folders_and_the_library(self, conn):
        _doc(conn, "a", tags=["Thesis"])
        _doc(conn, "b", tags=["Reading"])
        _doc(conn, "c")
        body = notebook_router.list_documents(_request(), conn=conn).body.decode()
        for text in ("Thesis", "Reading", "Unfiled"):
            assert text in body
        for empty in ('href="/notebook?view=entries"', 'href="/notebook?view=templates"', 'href="/notebook?view=journal"'):
            assert empty not in body  # a view shows once it holds something (calm by default)
        tree = body[body.index('class="nbp-tree"'):]
        assert "Thesis" in tree[:tree.index("</nav>")]  # each space is a row in the right-hand tree (István 2026-12-12)

    def test_an_empty_notebook_shows_the_empty_state(self, conn):
        body = notebook_router.list_documents(_request(), conn=conn).body.decode()
        assert "No notes yet" in body and "New note" in body



class TestFolder:
    def test_a_folder_lists_only_its_notes_with_selection_boxes(self, conn):
        _doc(conn, "a", title="Thesis note", note_type="notes", tags=["Uni"])
        _doc(conn, "b", title="Other", tags=["Elsewhere"])
        resp = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn)
        body = resp.body.decode()
        assert "Thesis note" in body and "Other" not in body and 'data-uid="a"' in body and "row-select" in body

    def test_the_type_filter_narrows_a_folder(self, conn):
        _doc(conn, "a", note_type="notes", tags=["Uni"])
        _doc(conn, "b", note_type="wiki", tags=["Uni"])
        resp = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", note_type="wiki", conn=conn)
        assert [d["uid"] for d in resp.context["documents"]] == ["b"]

    def test_a_folder_sorts_by_title_on_request(self, conn):
        _doc(conn, "a", title="Zed", tags=["Uni"])
        _doc(conn, "b", title="Alpha", tags=["Uni"])
        resp = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", sort="title", conn=conn)
        assert [d["title"] for d in resp.context["documents"]] == ["Alpha", "Zed"]

    def test_first_page_is_thirty_rows_with_a_load_more_link(self, conn):
        for n in range(45):
            _doc(conn, f"d{n:02d}", tags=["Uni"])
        resp = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn)
        assert len(resp.context["documents"]) == 30
        assert 'id="notebook-load-more"' in resp.body.decode()

    def test_no_button_when_everything_fits(self, conn):
        for n in range(5):
            _doc(conn, f"d{n}", tags=["Uni"])
        body = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn).body.decode()
        assert 'id="notebook-load-more"' not in body

    def test_the_rows_endpoint_returns_the_rest(self, conn):
        for n in range(45):
            _doc(conn, f"d{n:02d}", title=f"Doc {n:02d}", tags=["Uni"])
        data = json.loads(notebook_router.folder_rows(_request("/notebook/folder/rows"), kind="space", name="Uni", sort="title", offset=30, conn=conn).body)
        assert data["has_more"] is False
        assert data["html"].count('class="contact-row-wrap"') == 15 and "Doc 44" in data["html"]

    def test_an_unfiled_folder_holds_notes_without_a_label_or_project(self, conn):
        _doc(conn, "a")
        _doc(conn, "b", tags=["Uni"])
        resp = notebook_router.folder_view(_request("/notebook/folder"), kind="unfiled", conn=conn)
        assert [d["uid"] for d in resp.context["documents"]] == ["a"]


class TestBulk:
    def test_bulk_delete_removes_the_selected_documents(self, conn):
        for uid in ("a", "b", "c"):
            _doc(conn, uid)
        resp = asyncio.run(notebook_router.bulk_delete(_json_request({"uids": ["a", "b"]}), conn=conn))
        assert resp.status_code == 200
        assert [d["uid"] for d in db.list_notebook_documents(conn)] == ["c"]

    def test_bulk_delete_with_nothing_selected_is_refused(self, conn):
        resp = asyncio.run(notebook_router.bulk_delete(_json_request({"uids": []}), conn=conn))
        assert resp.status_code == 400

    def test_bulk_edit_sets_the_tag_and_the_type(self, conn):
        _doc(conn, "a", tags=["Old"], note_type="notes")
        _doc(conn, "b", tags=["Other"])
        db.upsert_label_config(conn, {"name": "New", "label_group": "Old"})
        db.upsert_label_config(conn, {"name": "Old", "label_group": "Old"})
        db.upsert_label_config(conn, {"name": "Other", "label_group": "Old"})
        notebook_router.bulk_edit(uids=["a", "b"], tag="New", note_type="wiki", x_requested_with=None, conn=conn)
        for uid in ("a", "b"):
            doc = db.get_notebook_document(conn, uid)
            assert doc["tags"] == ["New"] and doc["note_type"] == "wiki"

    def test_bulk_edit_can_clear_the_tag(self, conn):
        _doc(conn, "a", tags=["Old"])
        notebook_router.bulk_edit(uids=["a"], tag="__none__", note_type="", x_requested_with=None, conn=conn)
        assert db.get_notebook_document(conn, "a")["tags"] == []

    def test_blank_fields_change_nothing(self, conn):
        _doc(conn, "a", tags=["Old"], note_type="notes")
        notebook_router.bulk_edit(uids=["a"], tag="", note_type="", x_requested_with=None, conn=conn)
        doc = db.get_notebook_document(conn, "a")
        assert doc["tags"] == ["Old"] and doc["note_type"] == "notes"

    def test_modal_lists_the_fields(self, conn):
        body = notebook_router.bulk_edit_modal("a,b", _request("/notebook/bulk-edit-modal"), conn=conn).body.decode()
        assert "Edit 2 documents" in body
        for name in ("tag", "note_type"):
            assert f'name="{name}"' in body


class TestPinned:
    def test_a_pinned_note_shows_on_the_home_and_an_unpinned_one_does_not(self, conn):
        _doc(conn, "a", title="Keep close", tags=["Uni"])
        _doc(conn, "b", title="Elsewhere", tags=["Uni"])
        notebook_router.pin_document("a", pinned="1", x_requested_with=None, conn=conn)
        body = notebook_router.list_documents(_request(), conn=conn).body.decode()
        pinned = body.split('id="notebook-pinned"', 1)[1].split('class="nbp-bar', 1)[0]
        assert "Keep close" in pinned and "Elsewhere" not in pinned
        notebook_router.pin_document("a", pinned="0", x_requested_with=None, conn=conn)
        assert 'id="notebook-pinned"' not in notebook_router.list_documents(_request(), conn=conn).body.decode()

    def test_saving_a_note_does_not_unpin_it(self, conn):
        _doc(conn, "a", tags=["Uni"])
        notebook_router.pin_document("a", pinned="1", x_requested_with=None, conn=conn)
        doc = db.get_notebook_document(conn, "a")
        db.upsert_notebook_document(conn, {k: doc[k] for k in ("uid", "title", "document_type", "note_type", "created_at", "updated_at")})
        assert db.get_notebook_document(conn, "a")["pinned"] == 1

    def test_a_pinned_note_still_lives_in_its_folder(self, conn):
        _doc(conn, "a", tags=["Uni"])
        notebook_router.pin_document("a", pinned="1", x_requested_with=None, conn=conn)
        assert [d["uid"] for d in notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn).context["documents"]] == ["a"]


class TestBackToTheFolder:
    def test_a_folder_page_has_a_back_arrow_to_the_notebook_home(self, conn):
        _doc(conn, "a", tags=["Uni"])
        ctx = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn).context
        assert ctx["crumbs"] == [{"url": "/notebook", "name": "Notebook"}]

    def test_a_note_opened_from_a_folder_goes_back_to_that_folder(self, conn):
        _doc(conn, "a", tags=["Uni"])
        body = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn).body.decode()
        assert "back_to=/notebook/folder%3Fkind%3Dspace%26name%3DUni" in body


    def test_pin_is_in_the_note_menu(self, conn):
        _doc(conn, "a", tags=["Uni"])
        page = notebook_router.document_page("a", _request("/notebook/a"), conn=conn).body.decode()
        assert 'action="/notebook/a/pin"' in page and 'action="/notebook/a/delete"' in page


class TestFolderReadmeAndAgenda:
    def test_a_folder_has_no_readme_and_shows_its_pinned_notes_in_the_agenda(self, conn):
        _doc(conn, "a", title="Syllabus", tags=["Uni"], pinned=1)
        _doc(conn, "b", title="Loose note", tags=["Uni"])
        body = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="Uni", conn=conn).body.decode()
        assert 'id="notebook-readme"' not in body and "/notebook/folder/readme" not in body
        agenda = body[body.index('id="notebook-agenda"'):]
        agenda = agenda[:agenda.index("</section>")]
        assert "Agenda and pinned" in agenda and "Syllabus" in agenda and "Loose note" not in agenda

    def test_an_empty_readme_is_removed_and_other_labels_are_untouched(self, conn):
        db.set_folder_readme(conn, "Uni", "one")
        db.set_folder_readme(conn, "Work", "two")
        db.set_folder_readme(conn, "Uni", "")
        assert db.get_folder_readme(conn, "Uni") == "" and db.get_folder_readme(conn, "Work") == "two"

    def test_the_readme_follows_a_label_rename(self, conn):
        db.upsert_label_config(conn, {"name": "Uni"})
        db.set_folder_readme(conn, "Uni", "notes")
        db.rename_label(conn, "Uni", "College")
        assert db.get_folder_readme(conn, "College") == "notes" and db.get_folder_readme(conn, "Uni") == ""

    def test_unfiled_and_journal_folders_have_no_readme_or_agenda(self, conn):
        for kind in ("unfiled", "journal"):
            body = notebook_router.folder_view(_request("/notebook/folder"), kind=kind, conn=conn).body.decode()
            assert 'id="notebook-readme"' not in body and 'id="notebook-agenda"' not in body

    def test_the_agenda_shows_the_next_event_and_three_upcoming_tasks(self, conn, frozen_today):
        from datetime import date

        frozen_today(date(2026, 10, 9))
        db.upsert_label_config(conn, {"name": "Uni"})
        db.upsert_event(conn, {"uid": "e-late", "description": "", "all_day": 0, "status": "confirmed", "title": "Later exam", "start_at": "2026-10-20T09:00:00", "end_at": "2026-10-20T10:00:00", "tags": ["Uni"]})
        db.upsert_event(conn, {"uid": "e-soon", "description": "", "all_day": 0, "status": "confirmed", "title": "Lecture", "start_at": "2026-10-12T09:00:00", "end_at": "2026-10-12T10:00:00", "tags": ["Uni"]})
        db.upsert_event(conn, {"uid": "e-past", "description": "", "all_day": 0, "status": "confirmed", "title": "Old", "start_at": "2026-10-01T09:00:00", "end_at": "2026-10-01T10:00:00", "tags": ["Uni"]})
        for i, day in enumerate(("2026-10-15", "2026-10-11", "2026-10-13", "2026-10-14", "2026-10-30")):
            db.upsert_task(conn, {"uid": f"t{i}", "title": f"Task {day}", "description": "", "status": "active", "created_at": "2026-10-01T00:00:00+00:00", "due_at": f"{day}T00:00:00", "tags": ["Uni"]})
        db.upsert_task(conn, {"uid": "t-none", "title": "No date", "description": "", "status": "active", "created_at": "2026-10-01T00:00:00+00:00", "tags": ["Uni"]})
        agenda = notebook_router._folder_agenda(conn, "Uni")
        assert agenda["event"]["title"] == "Lecture"
        assert [t["title"] for t in agenda["tasks"]] == ["Task 2026-10-11", "Task 2026-10-13", "Task 2026-10-14"]


class TestTagSubfolders:
    def _shelf(self, conn):
        from src import tags
        db.ensure_group(conn, "School")
        db.upsert_label_config(conn, {"name": "Lectures", "color": "blue", "label_group": "School"})
        db.upsert_label_config(conn, {"name": "Exams", "color": "red", "label_group": "School"})
        for uid, tag in (("a", "Lectures"), ("b", "Lectures"), ("c", "Exams")):
            _doc(conn, uid, tags=["School"])
            tags.set_object_tags(conn, "note", uid, [tag])

    def test_a_shelf_folder_lists_one_subfolder_per_tag_with_counts(self, conn):
        self._shelf(conn)
        subs = db.list_notebook_subfolders(conn, "School")
        assert [(s["name"], s["count"]) for s in subs] == [("Exams", 1), ("Lectures", 2)]

    def test_a_tag_subfolder_lists_only_its_notes(self, conn):
        self._shelf(conn)
        ctx = notebook_router._folder_context(conn, _request(), "label", "School", "", "created", 30, 0, "Lectures")
        assert {d["uid"] for d in ctx["documents"]} == {"a", "b"}
        assert ctx["folder_name"] == "Lectures" and ctx["subfolders"] == [] and ctx["agenda"] is None

    def test_subfolders_are_listed_as_rows_above_the_notes(self, conn):
        self._shelf(conn)
        body = notebook_router.folder_view(_request("/notebook/folder"), kind="space", name="School", conn=conn).body.decode()
        assert "notebook-folder-row" in body and 'class="folder-grid notebook-subfolders"' not in body
        assert body.index("notebook-folder-row") < body.index('id="notebook-rows"')

    def test_the_shelf_folder_still_lists_every_note_of_the_shelf(self, conn):
        self._shelf(conn)
        ctx = notebook_router._folder_context(conn, _request(), "label", "School", "", "created", 30, 0)
        assert {d["uid"] for d in ctx["documents"]} == {"a", "b", "c"} and len(ctx["subfolders"]) == 2

    def test_a_space_lists_the_tags_its_notes_carry_as_subfolders(self, conn):
        _doc(conn, "x", tags=["Reading"])
        assert [f["name"] for f in db.list_notebook_subfolders(conn, "Reading")] == ["Reading"]


def test_a_long_list_comes_a_part_at_a_time(conn):
    """3,000 notes made 3.6 MB of page at once: the page sends the first part and an empty marker row that fetches the next."""
    count = notebook_router.ROWS_AT_ONCE + 30
    for i in range(count):
        _doc(conn, f"n{i:04d}", f"Note {i:04d}")
    first = notebook_router.list_documents(_request(), conn=conn).body.decode()
    assert first.count('class="nbp-row"') == notebook_router.ROWS_AT_ONCE
    assert f'data-nbp-more="/notebook?start={notebook_router.ROWS_AT_ONCE}"' in first
    rest = notebook_router.list_documents(_request(), start=notebook_router.ROWS_AT_ONCE, conn=conn).body.decode()
    assert rest.count('class="nbp-row"') == 30
    assert "data-nbp-more" not in rest and "<html" not in rest
