"""plans/ui-cleanup-2026-09.md item 14, slice 1 (2026-09-24): one frontend
habit shape (habit_view.habit_items), sourced from habit-labeled tasks --
the standalone Habit entity is gone. Regression guard for the gap that
motivated it: the Dashboard's Habit Check-in widget only read the entity
table, so a habit made through the UI's only creation path (a habit-
labeled task) never appeared there."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from src.deps import templates as deps_templates
from src import db, habit_view
from src.routers import dashboard as dashboard_router


pytestmark = pytest.mark.usefixtures("local_today")


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _habit(conn, uid, title, target=1, status="active", tags=()):
    db.upsert_task(
        conn,
        {"uid": uid, "title": title, "description": "", "status": status, "tags": list(tags), "is_habit": 1,
         "recurrence": "FREQ=DAILY", "target_per_day": target, "created_at": _now()},
    )


class TestHabitItems:
    def test_only_flagged_active_tasks(self, conn):
        _habit(conn, "h1", "Read")
        _habit(conn, "h2", "Stretch", status="done")
        db.upsert_task(conn, {"uid": "t1", "title": "Plain", "description": "", "status": "active",
                              "tags": [], "created_at": _now()})
        assert [h["uid"] for h in habit_view.habit_items(conn)] == ["h1"]

    def test_shape_and_urls(self, conn):
        _habit(conn, "h1", "Water", target=8)
        today = date(2026, 9, 24)
        db.upsert_task_completion(conn, "h1", "2026-09-23", _now(), value=8)
        db.upsert_task_completion(conn, "h1", "2026-09-24", _now(), value=3)
        item = habit_view.habit_items(conn, today)[0]
        assert item["is_quantity"] is True
        assert (item["today_value"], item["next_value"], item["target"]) == (3, 4, 8)
        # 2026-09-25 (UI audit H-01): 3 of 8 is a partial day, not a kept
        # one -- the streak is yesterday's full day only, and the habit is
        # still to do today (this asserted 2 while any value counted).
        assert item["current_streak"] == 1
        assert item["due_today"] is True
        assert (item["done_today"], item["partial_today"], item["remaining_today"]) == (False, True, 5)
        assert item["recurrence_label"] == "Daily"
        assert item["toggle_url"] == "/tasks/h1/completion/2026-09-24/toggle"
        assert item["plus_url"] == "/tasks/h1/completions"
        assert item["detail_url"] == "/tasks/h1"


class TestHabitUrls:
    @pytest.mark.parametrize("path", ["/habits/abc", "/habits/new", "/habits/abc/edit"])
    def test_old_urls_redirect_to_the_habits_page(self, path, tmp_path, monkeypatch):
        monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
        from src.main import app

        resp = TestClient(app).get(path, follow_redirects=False)
        assert resp.status_code == 302
        assert resp.headers["location"] == "/habits"
