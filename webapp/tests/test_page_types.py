"""Page types: Sections, Widget dashboard and Secretariat for Home, groups and labels."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from starlette.requests import Request

from src import clock, db
from src.routers import dashboard as dashboard_router
from src.routers import label_pages
from src.routers import secretariat_page


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


@pytest.fixture(autouse=True)
def pinned_clock(frozen_today):
    from datetime import date

    frozen_today(date(2026, 10, 7))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _request(path="/", query=b""):
    return Request({"type": "http", "method": "GET", "path": path, "query_string": query, "scheme": "http",
                    "server": ("testserver", 80), "root_path": "", "headers": []})


def _task(conn, uid, tags, due="2026-10-07"):
    db.upsert_task(conn, {"uid": uid, "title": f"Task {uid}", "description": "", "status": "active", "tags": tags,
                          "due_at": due, "created_at": _now()})


class TestStorage:
    def test_every_page_is_sections_whatever_the_old_flag(self, conn):
        db.upsert_label_config(conn, {"name": "Old", "has_dashboard": 1})
        db.upsert_label_config(conn, {"name": "Plain"})
        assert db.effective_label_config(conn, "Old")["page_type"] == "sections"
        assert db.effective_label_config(conn, "Plain")["page_type"] == "sections"

    def test_migration_sets_old_page_types_back_to_sections(self, conn):
        db.upsert_label_config(conn, {"name": "Gym"})
        conn.execute("UPDATE label_config SET page_type = 'dashboard' WHERE name = 'Gym'")
        db.ensure_group(conn, "Uni")
        conn.execute("UPDATE label_groups SET page_type = 'secretariat' WHERE name = 'Uni'")
        db.migrate_label_page_type(conn)
        assert db.get_label_config(conn, "Gym")["page_type"] == "sections"
        assert db.get_group(conn, "Uni")["page_type"] == "sections"

    def test_a_space_is_sections_and_the_other_page_types_are_gone(self, conn):
        db.ensure_group(conn, "Uni")
        assert db.get_group_page_type(conn, "Uni") == "sections"
        db.set_group_page_type(conn, "Uni", "secretariat")
        db.rename_group(conn, "Uni", "College")
        assert db.get_group_page_type(conn, "College") == "sections"
        assert list(db.page_types()) == ["sections"]


class TestPages:

    def test_home_secretariat_lists_everything(self, conn):
        _task(conn, "a", ["Gym"])
        _task(conn, "b", ["Work"])
        resp = dashboard_router.dashboard_view(_request(), conn=conn)
        body = resp.body.decode()
        assert resp.template.name == "secretariat.html"
        assert "Task a" in body and "Task b" in body

    @pytest.mark.parametrize("page_type", ["secretariat", "sections", "dashboard"])
    def test_group_page_is_the_overview_whatever_the_old_page_type(self, conn, page_type):
        db.set_group_members(conn, "Uni", [])
        db.upsert_label_config(conn, {"name": "Essay", "label_group": "Uni"})
        db.set_group_page_type(conn, "Uni", page_type)
        assert label_pages.group_page("Uni", _request("/groups/Uni"), conn=conn).template.name == "label_sections.html"

    @pytest.mark.parametrize("view, template", [("agenda", "secretariat.html"), ("board", "scope_board.html")])
    def test_group_and_home_views(self, conn, view, template):
        db.set_group_members(conn, "Uni", [])
        db.upsert_label_config(conn, {"name": "Essay", "label_group": "Uni"})
        query = f"view={view}".encode()
        assert label_pages.group_page("Uni", _request("/groups/Uni", query), conn=conn).template.name == template
        assert dashboard_router.dashboard_view(_request("/", query), conn=conn).template.name == template

    def test_group_sections_cover_the_member_labels_only(self, conn):
        db.upsert_label_config(conn, {"name": "Essay", "label_group": "Uni"})
        db.set_group_page_type(conn, "Uni", "secretariat")
        _task(conn, "in", ["Essay"])
        _task(conn, "out", ["Work"])
        body = label_pages.group_page("Uni", _request("/groups/Uni"), conn=conn).body.decode()
        assert "Task in" in body and "Task out" not in body


class TestSecretariatLayout:
    def _render(self, conn):
        return dashboard_router.dashboard_view(_request(), conn=conn).body.decode()

    def test_empty_sections_are_left_out_and_a_blank_page_says_so(self, conn, monkeypatch):
        monkeypatch.setattr("src.modules.is_enabled", lambda key: False)
        body = self._render(conn)
        assert "Events today" not in body and "Other reminders" not in body
        assert "Nothing planned" in body

    def test_notes_keep_a_journal_button_when_the_notebook_is_on(self, conn, monkeypatch):
        monkeypatch.setattr("src.modules.is_enabled", lambda key: key == "notebook")
        body = self._render(conn)
        assert 'action="/notebook/journal/week"' in body and "Nothing planned" not in body

    def test_only_sections_with_content_appear(self, conn):
        _task(conn, "a", ["Gym"])
        body = self._render(conn)
        assert "Tasks due today" in body
        assert "Tasks due this week" not in body and "Events today" not in body

    def test_a_task_completed_just_now_stays_listed_as_done(self, conn):
        _task(conn, "a", ["Gym"])
        db.upsert_task(conn, {**db.get_task(conn, "a"), "status": "done", "completed_at": clock.now().isoformat()})
        body = self._render(conn)
        assert "Task a" in body and "sec-row is-done" in body

    def test_a_task_completed_long_ago_is_gone(self, conn):
        _task(conn, "a", ["Gym"])
        db.upsert_task(conn, {**db.get_task(conn, "a"), "status": "done"})
        conn.execute("UPDATE tasks SET completed_at = ? WHERE uid = 'a'",
                     ((clock.now() - timedelta(minutes=30)).isoformat(),))
        conn.commit()
        assert "Task a" not in self._render(conn)

    def test_rows_show_the_icon_and_the_date_but_no_label_pill(self, conn):
        _task(conn, "a", ["Gym"])
        body = self._render(conn)
        assert "label-pill-link" not in body and "pill-static" in body and 'data-start="' in body
