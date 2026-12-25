"""The /search page (search_page.py, search.html): matches grouped by kind in the Secretariat look."""

from __future__ import annotations

from datetime import date

import pytest

from src import api_university, db, search_page, university  # noqa: F401  (university registers the Academic module)


@pytest.fixture()
def conn(tmp_path, monkeypatch, frozen_today):
    monkeypatch.setenv("CC_MODULES", "academic,notebook,library,pineart")
    frozen_today(date(2026, 9, 20))
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def _task(conn, uid, title, due="", status="active", habit=False):
    db.upsert_task(conn, {"uid": uid, "title": title, "description": "", "status": status, "tags": [], "due_at": due or None,
                          "created_at": "2026-09-01T00:00:00Z"})
    if habit:
        conn.execute("UPDATE tasks SET is_habit = 1 WHERE uid = ?", (uid,))
        conn.commit()


def _keys(sections):
    return [s["key"] for s in sections]


def test_tasks_are_open_by_date_then_undated_then_done_and_overdue_ones_are_marked(conn):
    _task(conn, "a", "Essay later", "2026-10-01")
    _task(conn, "b", "Essay late", "2026-09-10")
    _task(conn, "c", "Essay someday")
    _task(conn, "d", "Essay handed in", "2026-09-01", status="done")
    rows = search_page.build(conn, "essay", "")[0]["rows"]
    assert [r["item"]["uid"] for r in rows] == ["b", "a", "c", "d"]
    assert [r["overdue"] for r in rows] == [True, False, False, False]


def test_habits_have_their_own_section_and_leave_tasks(conn):
    _task(conn, "h", "Read daily", habit=True)
    _task(conn, "t", "Read the syllabus", "2026-09-25")
    sections = search_page.build(conn, "read", "")
    assert _keys(sections) == ["task", "habit"]
    assert [r["item"]["uid"] for r in sections[1]["rows"]] == ["h"]


def test_a_few_of_each_kind_and_the_rest_counted_and_one_kind_shows_more(conn):
    for n in range(search_page.FEW + 3):
        _task(conn, f"t{n}", f"Chore {n}", f"2026-10-{n + 1:02d}")
    every = search_page.build(conn, "chore", "")
    assert len(every[0]["rows"]) == search_page.FEW and every[0]["more"] == 3
    one = search_page.build(conn, "chore", "task")
    assert len(one[0]["rows"]) == search_page.FEW + 3 and one[0]["more"] == 0
    assert search_page.build(conn, "chore", "event") == []
    assert search_page.build(conn, "  ", "") == []


def test_disciplines_ways_of_evaluating_and_exams_are_found(conn):
    sem = api_university.save_semester(conn, name="Autumn", start_date="2026-10-05", end_date="2027-02-14")["semester_uid"]
    api_university.save_discipline(conn, name="Medieval history", color="blue", icon="book-open", semester_uid=sem)
    api_university.save_evaluation_way(conn, discipline="Medieval history", semester_uid=sem,
                                       way={"name": "Written exam", "weight": 60, "exams": [{"title": "Final", "day": "2027-01-20"}]})
    rows = search_page.build(conn, "medieval", "academic")[0]["rows"]
    assert [r["kind"] for r in rows][:1] == ["discipline"]
    assert "exam" in [r["kind"] for r in rows]
    ways = search_page.build(conn, "written", "academic")[0]["rows"]
    assert [(r["kind"], r["item"]["name"]) for r in ways if r["kind"] == "way"] == [("way", "Written exam")]
