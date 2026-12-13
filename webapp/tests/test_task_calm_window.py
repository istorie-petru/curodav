"""The task window, calm by default (mockups/calm-2026-12-11): a row shows only once it holds a value, the empty ones wait in
"Add a detail", and the heading is the title, typed in place (static/view_form.js)."""
from __future__ import annotations

import re

from src.routers import tasks as tasks_router
from tests.test_detail_modals import _request, _seed_task, conn  # noqa: F401  (the shared database fixture)


def _window(conn, uid):
    return tasks_router.task_detail(uid, _request("/tasks/" + uid), conn=conn).body.decode()


def _row_classes(html, key):
    return re.search(r'<div class="([^"]*)" data-vf-row data-vf-key="' + key + '"', html).group(1).split()


def _offered(html):
    return re.findall(r'data-vf-reveal="([a-z]+)"', html)


class TestOnlyFilledRows:
    def test_a_bare_task_hides_every_empty_row_and_offers_them(self, conn):
        _seed_task(conn, "t1")
        html = _window(conn, "t1")
        for key in ("dates", "status", "tags", "people", "repeats", "links", "notes"):
            assert "is-unset" in _row_classes(html, key)
        assert _offered(html) == ["dates", "status", "tags", "people", "repeats", "links", "notes"]

    def test_filled_rows_show_and_leave_the_list(self, conn):
        _seed_task(conn, "t1", due_at="2026-09-01", status="waiting", description="Bring the notebook", tags=["Home"])
        html = _window(conn, "t1")
        for key in ("dates", "status", "tags", "notes"):
            assert "is-unset" not in _row_classes(html, key)
        assert _offered(html) == ["people", "repeats", "links"]

    def test_a_repeating_task_shows_its_repeats_row(self, conn):
        _seed_task(conn, "t1", recurrence="FREQ=WEEKLY")
        html = _window(conn, "t1")
        assert "is-unset" not in _row_classes(html, "repeats") and "repeats" not in _offered(html)


class TestTitleIsTheHeading:
    def test_a_saved_task_marks_its_form_so_the_heading_takes_the_title(self, conn):
        _seed_task(conn, "t1", title="Pay rent")
        html = _window(conn, "t1")
        assert re.search(r'<form[^>]*id="task-form"[^>]*data-vf-title-heading', html)
        assert 'name="title"' in html  # the field the heading writes into, saved by Done

    def test_a_new_task_keeps_its_title_row(self, conn):
        html = tasks_router.new_task_form(_request("/tasks/new"), conn=conn).body.decode()
        assert "data-vf-title-heading" not in html and 'id="task-title"' in html
