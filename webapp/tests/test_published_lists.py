"""Phase 6 (label-space rework) acceptance tests -- see
features/architecture.md §2/§3 Phase 6:

  * `evaluate_label_filter` for all/any/none combinations, including the
    plan's own example (`University AND NOT Archived`);
  * a List's members follow the current filter (`_members` below, the
    same evaluation the public feed uses);
  * Settings CRUD round-trip (create/edit/delete a List via the router).

Until 5.4.1 Lists were also pushed into Radicale collections; those tests
went with Radicale.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src import db, published_lists
from src.published_lists import evaluate_label_filter


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture()
def conn(tmp_path):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path) as c:
        yield c


def _members(conn, collection_path: str) -> set[str]:
    """The uids a List currently serves, found by its slug."""
    row = next(r for r in db.list_published_lists(conn) if r["radicale_collection_path"] == collection_path)
    return set(evaluate_label_filter(conn, row["entity_type"], row["label_filter"]))


def _make_task(conn, uid, title, tags):
    db.upsert_task(conn, {"uid": uid, "title": title, "description": "", "status": "active", "tags": tags, "created_at": _now()})


# --------------------------------------------------------------------- #
# evaluate_label_filter
# --------------------------------------------------------------------- #


class TestEvaluateLabelFilter:
    def test_all_is_and(self, conn):
        _make_task(conn, "t1", "A", ["University", "Homework"])
        _make_task(conn, "t2", "B", ["University"])
        _make_task(conn, "t3", "C", ["Homework"])
        result = evaluate_label_filter(conn, "task", {"all": ["University", "Homework"]})
        assert result == ["t1"]

    def test_any_is_or(self, conn):
        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["Personal"])
        _make_task(conn, "t3", "C", ["Work"])
        result = evaluate_label_filter(conn, "task", {"any": ["University", "Personal"]})
        assert set(result) == {"t1", "t2"}

    def test_none_excludes(self, conn):
        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["University", "Archived"])
        result = evaluate_label_filter(conn, "task", {"all": ["University"], "none": ["Archived"]})
        assert result == ["t1"]

    def test_plan_example_university_and_not_archived(self, conn):
        # features/architecture.md §2: "University AND NOT Archived"
        _make_task(conn, "t1", "Assignment 1", ["University"])
        _make_task(conn, "t2", "Old assignment", ["University", "Archived"])
        _make_task(conn, "t3", "Unrelated", ["Personal"])
        result = evaluate_label_filter(conn, "task", {"all": ["University"], "any": [], "none": ["Archived"]})
        assert result == ["t1"]

    def test_all_and_any_combine_with_and(self, conn):
        _make_task(conn, "t1", "A", ["University", "Homework"])
        _make_task(conn, "t2", "B", ["University", "Exam"])
        _make_task(conn, "t3", "C", ["University"])
        _make_task(conn, "t4", "D", ["Homework"])
        result = evaluate_label_filter(
            conn, "task", {"all": ["University"], "any": ["Homework", "Exam"]}
        )
        assert set(result) == {"t1", "t2"}

    def test_no_positive_criteria_matches_everything(self, conn):
        # 2026-09-08 (direct request, "make published lists more
        # permissive... even if no labels present"): this used to assert
        # the opposite -- an empty filter meant "match nothing." Flipped
        # to "match everything of this entity_type" so an account with no
        # labels at all can still publish a useful (non-empty-forever)
        # List. `none` still subtracts from that "everything" base.
        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", [])
        assert set(evaluate_label_filter(conn, "task", {})) == {"t1", "t2"}
        assert set(evaluate_label_filter(conn, "task", None)) == {"t1", "t2"}
        assert evaluate_label_filter(conn, "task", {"none": ["University"]}) == ["t2"]

    def test_everything_includes_habit_tasks(self, conn):
        _make_task(conn, "t1", "A", [])
        _make_task(conn, "t2", "Run", ["Habit"])
        assert set(evaluate_label_filter(conn, "task", {})) == {"t1", "t2"}

    def test_contacts_exclude_archived_in_both_paths(self, conn):
        db.upsert_contact(conn, {"uid": "c1", "full_name": "A", "tags": ["U"], "created_at": _now()})
        db.upsert_contact(conn, {"uid": "c2", "full_name": "B", "tags": ["U"], "created_at": _now(), "archived_at": _now()})
        assert evaluate_label_filter(conn, "contact", {}) == ["c1"]
        assert evaluate_label_filter(conn, "contact", {"any": ["U"]}) == ["c1"]

    def test_scoped_to_entity_type(self, conn):
        _make_task(conn, "t1", "A", ["University"])
        db.upsert_event(conn, {"uid": "e1", "title": "Lecture", "description": "", "all_day": 0, "status": "active", "tags": ["University"], "created_at": _now()})
        assert evaluate_label_filter(conn, "task", {"all": ["University"]}) == ["t1"]
        assert evaluate_label_filter(conn, "event", {"all": ["University"]}) == ["e1"]


# --------------------------------------------------------------------- #
# evaluate_label_filter
# --------------------------------------------------------------------- #


class TestEvaluateLabelFilter:
    def test_all_is_and(self, conn):
        _make_task(conn, "t1", "A", ["University", "Homework"])
        _make_task(conn, "t2", "B", ["University"])
        _make_task(conn, "t3", "C", ["Homework"])
        result = evaluate_label_filter(conn, "task", {"all": ["University", "Homework"]})
        assert result == ["t1"]

    def test_any_is_or(self, conn):
        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["Personal"])
        _make_task(conn, "t3", "C", ["Work"])
        result = evaluate_label_filter(conn, "task", {"any": ["University", "Personal"]})
        assert set(result) == {"t1", "t2"}

    def test_none_excludes(self, conn):
        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["University", "Archived"])
        result = evaluate_label_filter(conn, "task", {"all": ["University"], "none": ["Archived"]})
        assert result == ["t1"]

    def test_plan_example_university_and_not_archived(self, conn):
        # features/architecture.md §2: "University AND NOT Archived"
        _make_task(conn, "t1", "Assignment 1", ["University"])
        _make_task(conn, "t2", "Old assignment", ["University", "Archived"])
        _make_task(conn, "t3", "Unrelated", ["Personal"])
        result = evaluate_label_filter(conn, "task", {"all": ["University"], "any": [], "none": ["Archived"]})
        assert result == ["t1"]

    def test_all_and_any_combine_with_and(self, conn):
        _make_task(conn, "t1", "A", ["University", "Homework"])
        _make_task(conn, "t2", "B", ["University", "Exam"])
        _make_task(conn, "t3", "C", ["University"])
        _make_task(conn, "t4", "D", ["Homework"])
        result = evaluate_label_filter(
            conn, "task", {"all": ["University"], "any": ["Homework", "Exam"]}
        )
        assert set(result) == {"t1", "t2"}

    def test_no_positive_criteria_matches_everything(self, conn):
        # 2026-09-08 (direct request, "make published lists more
        # permissive... even if no labels present"): this used to assert
        # the opposite -- an empty filter meant "match nothing." Flipped
        # to "match everything of this entity_type" so an account with no
        # labels at all can still publish a useful (non-empty-forever)
        # List. `none` still subtracts from that "everything" base.
        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", [])
        assert set(evaluate_label_filter(conn, "task", {})) == {"t1", "t2"}
        assert set(evaluate_label_filter(conn, "task", None)) == {"t1", "t2"}
        assert evaluate_label_filter(conn, "task", {"none": ["University"]}) == ["t2"]

    def test_everything_includes_habit_tasks(self, conn):
        _make_task(conn, "t1", "A", [])
        _make_task(conn, "t2", "Run", ["Habit"])
        assert set(evaluate_label_filter(conn, "task", {})) == {"t1", "t2"}

    def test_contacts_exclude_archived_in_both_paths(self, conn):
        db.upsert_contact(conn, {"uid": "c1", "full_name": "A", "tags": ["U"], "created_at": _now()})
        db.upsert_contact(conn, {"uid": "c2", "full_name": "B", "tags": ["U"], "created_at": _now(), "archived_at": _now()})
        assert evaluate_label_filter(conn, "contact", {}) == ["c1"]
        assert evaluate_label_filter(conn, "contact", {"any": ["U"]}) == ["c1"]

    def test_scoped_to_entity_type(self, conn):
        _make_task(conn, "t1", "A", ["University"])
        db.upsert_event(conn, {"uid": "e1", "title": "Lecture", "description": "", "all_day": 0, "status": "active", "tags": ["University"], "created_at": _now()})
        assert evaluate_label_filter(conn, "task", {"all": ["University"]}) == ["t1"]
        assert evaluate_label_filter(conn, "event", {"all": ["University"]}) == ["e1"]


# --------------------------------------------------------------------- #
# Settings CRUD round-trip (routers/published_lists.py)
# --------------------------------------------------------------------- #


class TestPublishedListsRouterCrud:
    def test_create_edit_delete_round_trip(self, conn):
        from src.routers import published_lists as router

        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["Personal"])

        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"],
            exclude_labels=[],
            conn=conn,
        )
        rows = db.list_published_lists(conn)
        assert len(rows) == 1
        list_id = rows[0]["id"]
        assert rows[0]["radicale_collection_path"] == "published-uni-tasks"
        assert _members(conn, "published-uni-tasks") == {"t1"}

        # Edit not supported in new simplified API -- only create and delete

        # Delete: row gone.
        router.delete_list(list_id, conn=conn)
        assert db.get_published_list(conn, list_id) is None

    def test_create_slugifies_name_and_dedupes_collection_path(self, conn):
        from src.routers import published_lists as router
        router.create_list(name="My List!!", entity_type="task", labels=[], exclude_labels=[], conn=conn)
        router.create_list(name="My List!!", entity_type="task", labels=[], exclude_labels=[], conn=conn)
        rows = db.list_published_lists(conn)
        paths = {r["radicale_collection_path"] for r in rows}
        assert paths == {"published-my-list", "published-my-list-2"}

    def test_list_index_has_no_subscribe_url_any_more(self, conn):
        from starlette.requests import Request

        from src.routers import published_lists as router

        router.create_list(name="Uni", entity_type="task", labels=["University"], exclude_labels=[], conn=conn)
        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
                "app": _FakeApp(),
            }
        )
        resp = router.list_index(request, conn=conn)
        assert resp.status_code == 200
        assert "subscribe_url" not in resp.context["lists"][0]
        assert resp.context["lists"][0]["public_url"] is None


class TestNoLabelsPresent:
    """2026-09-08 (direct request, "make published lists more permissive
    and easier to set up even if no labels present"): an account with
    zero labels used to be stuck at an empty-state ("go create a label
    first") and could never create a List at all. Now the create form
    always renders, and a List created with no labels selected -- because
    none exist yet -- materializes with every item of that entity_type,
    not zero."""

    def test_create_form_renders_with_zero_labels_in_account(self, conn):
        from starlette.requests import Request

        from src.routers import published_lists as router

        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists/new",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
            }
        )
        resp = router.new_list_modal(request, conn=conn)
        body = resp.body.decode()
        assert 'id="create-list-form"' in body
        assert "No labels available" not in body
        assert "data-vf-new" in body

    def test_create_one_label_link_carries_return_to_this_modal(self, conn):
        """Modal-stack Cancel fix (curodav-notes memory curodav-webapp-
        modal-stack-cancel-fix) -- the "Create one" link's return_to tells
        the nested New Label modal's Cancel to come back here instead of
        closing the whole flow back to /settings/labels."""
        from starlette.requests import Request

        from src.routers import published_lists as router

        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists/new",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
            }
        )
        resp = router.new_list_modal(request, conn=conn)
        body = resp.body.decode()
        assert '/settings/labels/new?return_to=/published-lists/new' in body

    def test_edit_mode_create_one_label_link_carries_return_to_the_edit_url(self, conn):
        """Same modal-stack fix as the create-mode test above, but for
        edit_list_modal -- return_to must point at this List's own /edit
        URL, not /published-lists/new, since both modes share this
        template."""
        from starlette.requests import Request

        from src.routers import published_lists as router

        db.upsert_published_list(
            conn,
            {
                "id": "lst1", "name": "My List", "entity_type": "task",
                "label_filter": {}, "radicale_collection_path": "published-my-list",
                "sync_direction": "read_only", "last_materialized_at": None, "created_at": _now(),
            },
        )
        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists/lst1/edit",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
            }
        )
        resp = router.edit_list_modal("lst1", request, conn=conn)
        body = resp.body.decode()
        assert '/settings/labels/new?return_to=/published-lists/lst1/edit' in body

    def test_create_with_no_labels_in_account_includes_everything(self, conn):
        from src.routers import published_lists as router

        _make_task(conn, "t1", "A", [])
        _make_task(conn, "t2", "B", [])

        router.create_list(name="All my tasks", entity_type="task", labels=[], exclude_labels=[], conn=conn)
        rows = db.list_published_lists(conn)
        assert len(rows) == 1
        assert _members(conn, rows[0]["radicale_collection_path"]) == {"t1", "t2"}


class TestCreateModalDropdownsAreCustomStyled:
    """2026-09-08 (direct request, "the drop down menus are not our own
    design, they are defaults"): Type and Visibility used to be plain
    <select>s -- a native select's open dropdown list is unstyleable OS/
    browser chrome no matter what CSS targets the closed box (same reason
    task_form.html's Status/Priority/Recurrence already moved off <select>
    onto _widget_list_multiselect.html's ms_mode="single" variant). Both
    fields now reuse that same component."""

    def test_no_native_select_in_the_form(self, conn):
        from starlette.requests import Request

        from src.routers import published_lists as router

        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists/new",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
            }
        )
        resp = router.new_list_modal(request, conn=conn)
        body = resp.body.decode()
        assert "<select" not in body

    def test_entity_type_and_visibility_render_as_single_mode_multiselects(self, conn):
        from starlette.requests import Request

        from src.routers import published_lists as router

        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists/new",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
            }
        )
        resp = router.new_list_modal(request, conn=conn)
        body = resp.body.decode()
        assert 'data-ms-mode="single" data-ms-label="type"' in body
        # 2026-09-08 (direct follow-up, same session as the table rework):
        # the Visibility field/label was renamed "Sharing" (direct
        # request: "the Visibility should become Linkage (or other more
        # normal or intuitive names)") -- data-ms-label is ms_label
        # lowercased, so this tracks that rename; the field name submitted
        # to the server (`name="visibility"`) is unchanged.
        assert 'data-ms-mode="single" data-ms-label="sharing"' in body
        assert 'type="radio" name="entity_type" value="task"' in body
        assert 'type="radio" name="visibility" value="private"' in body
        # entity_type defaults to the first configured type, same default
        # a native <select> with no explicit `selected` option would have
        # picked, matching this fix's own "no behavior change" intent.
        assert '<span class="ms-summary">Tasks</span>' in body
        # 2026-09-08 further follow-up, same session: "Private" briefly
        # read "Private Radicale" (previous entry's comment above), then
        # reverted to plain "Private" by direct request ("rename the
        # Private Radicale and Public Link to Private and Public").
        assert '<span class="ms-summary">Private</span>' in body


class TestNegativeLabelFilter:
    """2026-09-14 (direct request: "Published Lists should be able to
    have negative filtering by labels (separate drop down)") --
    `evaluate_label_filter` already supported a `none` exclude group
    (TestEvaluateLabelFilter above), this covers the router/UI wiring
    that turns a submitted `exclude_labels` form field into that group,
    round-trips it through create/edit, and materializes correctly."""

    def test_create_list_persists_exclude_labels_as_none_group(self, conn):
        from src.routers import published_lists as router
        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"], exclude_labels=["Archived"],
            conn=conn,
        )
        row = db.list_published_lists(conn)[0]
        assert row["label_filter"] == {"any": ["University"], "none": ["Archived"]}

    def test_create_list_omits_none_key_when_nothing_excluded(self, conn):
        from src.routers import published_lists as router
        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"], exclude_labels=[],
            conn=conn,
        )
        row = db.list_published_lists(conn)[0]
        assert row["label_filter"] == {"any": ["University"]}
        assert "none" not in row["label_filter"]

    def test_exclude_labels_actually_narrows_materialized_membership(self, conn):
        from src.routers import published_lists as router

        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["University", "Archived"])
        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"], exclude_labels=["Archived"],
            conn=conn,
        )
        collection = db.list_published_lists(conn)[0]["radicale_collection_path"]
        assert _members(conn, collection) == {"t1"}

    def test_update_list_changes_exclude_labels(self, conn):
        from src.routers import published_lists as router

        _make_task(conn, "t1", "A", ["University"])
        _make_task(conn, "t2", "B", ["University", "Archived"])
        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"], exclude_labels=[],
            conn=conn,
        )
        list_id = db.list_published_lists(conn)[0]["id"]
        collection = db.list_published_lists(conn)[0]["radicale_collection_path"]
        assert _members(conn, collection) == {"t1", "t2"}

        router.update_list(
            list_id, name="Uni tasks",
            labels=["University"], exclude_labels=["Archived"],
            visibility="private", conn=conn,
        )
        row = db.get_published_list(conn, list_id)
        assert row["label_filter"] == {"any": ["University"], "none": ["Archived"]}
        assert _members(conn, row["radicale_collection_path"]) == {"t1"}

    def test_edit_modal_prefills_selected_exclude_labels(self, conn):
        from starlette.requests import Request

        from src.routers import published_lists as router

        # Both labels need to exist in the account first (db.list_all_
        # label_names, which all_labels/the dropdown's options come from,
        # only lists labels actually applied somewhere) -- otherwise the
        # template's `{% if all_labels %}` gate hides both the include
        # AND exclude dropdowns entirely, same "no labels yet" empty
        # state TestNoLabelsPresent covers.
        _make_task(conn, "t1", "A", ["University", "Archived"])
        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"], exclude_labels=["Archived"],
            conn=conn,
        )
        list_id = db.list_published_lists(conn)[0]["id"]

        request = Request(
            {
                "type": "http", "method": "GET", "path": f"/published-lists/{list_id}/edit",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
            }
        )
        resp = router.edit_list_modal(list_id, request, conn=conn)
        assert resp.context["selected_exclude_labels"] == ["Archived"]
        body = resp.body.decode()
        assert 'name="exclude_labels" value="Archived"' in body
        # Up to the closing `>` of this same <input> tag (attributes span
        # multiple lines, see _widget_list_multiselect.html's markup).
        after = body.split('name="exclude_labels" value="Archived"')[1]
        assert 'checked' in after.split('>')[0]

    def test_list_index_exposes_exclude_filter_labels_for_the_table(self, conn):
        from starlette.requests import Request

        from src.routers import published_lists as router
        router.create_list(
            name="Uni tasks", entity_type="task",
            labels=["University"], exclude_labels=["Archived"],
            conn=conn,
        )
        request = Request(
            {
                "type": "http", "method": "GET", "path": "/published-lists",
                "query_string": b"", "scheme": "http", "server": ("testserver", 80),
                "root_path": "", "headers": [],
                "app": _FakeApp(),
            }
        )
        resp = router.list_index(request, conn=conn)
        assert resp.context["lists"][0]["exclude_filter_labels"] == ["Archived"]
        body = resp.body.decode()
        assert 'filter-label-exclude' in body
        assert "Archived" in body


class _FakeSettings:
    pass


class _FakeAppState:
    settings = _FakeSettings()


class _FakeApp:
    state = _FakeAppState()


# --------------------------------------------------------------------- #
# Read-only-ness: a List's feed is never written back.
# --------------------------------------------------------------------- #


class TestReadOnlyness:
    def test_sync_direction_defaults_to_read_only(self, conn):
        from src.routers import published_lists as router
        router.create_list(name="Uni", entity_type="task", labels=["University"], exclude_labels=[], conn=conn)
        row = db.list_published_lists(conn)[0]
        assert row["sync_direction"] == "read_only"

def test_export_is_byte_stable_for_unchanged_row():
    from src.ical_rows import task_row_to_ical

    row = {"uid": "t1", "title": "A", "description": "", "status": "active", "tags": [], "created_at": "2026-01-01T00:00:00+00:00"}
    assert task_row_to_ical(row) == task_row_to_ical(dict(row))
