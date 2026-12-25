"""Courses you teach in Academic (István 2026-12-23): a course is one you study or one you teach, and each class of a course you teach keeps
its lesson plans, worksheet and note. A course you study looks as it always did."""

import pytest
from fastapi.testclient import TestClient

from src import academic_teach as at, db, modules
from src import university_plan as up

FETCH = {"X-Requested-With": "fetch"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        c.root = tmp_path
        assert c.post("/settings/academic/semester", data={"name": "2026-2027", "start_date": "2026-09-01", "end_date": "2027-06-20"}, headers=FETCH).status_code == 201
        assert c.post("/settings/academic/discipline", data={"name": "History91", "role": "teach"}, headers=FETCH).status_code == 201
        assert c.post("/settings/academic/discipline", data={"name": "Latin"}, headers=FETCH).status_code == 201
        assert c.post("/settings/academic/slot", data={"discipline": "History91", "weekday": "0", "start": "10:00", "end": "10:50"}, headers=FETCH).status_code == 201
        yield c


def _conn(client):
    return db.connect(client.root / "t.db")


def test_a_course_is_one_you_study_unless_you_say_you_teach_it(client):
    with _conn(client) as conn:
        sem = up.current_semester(conn)
        assert at.role(conn, sem["uid"], "History91") == "teach" and at.role(conn, sem["uid"], "Latin") == "study"
        assert not conn.execute("SELECT 1 FROM university_sheet WHERE discipline_tag = 'Latin' AND key = 'role'").fetchone()  # study keeps no row
    assert client.post("/settings/academic/discipline", data={"old": "History91", "name": "History92", "role": "teach"}, headers=FETCH).status_code == 200
    with _conn(client) as conn:
        assert at.role(conn, up.current_semester(conn)["uid"], "History92") == "teach"  # the role follows a rename
    assert client.post("/settings/academic/discipline", data={"old": "Latin", "name": "Latin", "role": "nonsense"}, headers=FETCH).status_code == 400


def test_a_course_you_teach_lists_its_lessons_and_hides_attendance_and_grades(client):
    teach = client.get("/university/disciplines/History91?view=lessons&month=2027-01").text
    assert "January 2027" in teach and "/settings/academic/lesson/" in teach
    sheet = client.get("/university/disciplines/History91").text  # the Course view
    assert "Attendance" not in sheet and "Passing grade" not in sheet and "/settings/academic/lesson/" not in sheet and "?view=plan" in sheet
    study = client.get("/university/disciplines/Latin").text
    assert "Attendance" in study and "/settings/academic/lesson/" not in study


def test_a_lesson_keeps_its_plans_worksheet_and_note_and_an_empty_one_keeps_no_row(client):
    with _conn(client) as conn:
        sem = up.current_semester(conn)
        event = up.class_events(conn, sem["uid"], "History91")[0]["uid"]
        conn.execute("INSERT INTO notebook_documents (uid, title, is_template, created_at, updated_at) VALUES ('n1', 'Athens and Sparta', 0, '', '')")
        conn.commit()
    assert client.get(f"/settings/academic/lesson/{event}/edit?discipline=History91").status_code == 200
    assert client.get(f"/settings/academic/lesson/{event}/edit?discipline=Latin").status_code == 404  # not a class of that course
    saved = client.post(f"/settings/academic/lesson/{event}", data={"discipline": "History91", "plans_sent": "1", "plans": ["n1"], "worksheet": "", "note": "Maps"}, headers=FETCH)
    assert saved.status_code == 200
    with _conn(client) as conn:
        kept = at.lesson(conn, up.current_semester(conn), "History91", event)
    assert kept["plans"] == ["n1"] and kept["note"] == "Maps"
    page = client.get("/university/disciplines/History91?view=lessons&month=" + kept["day"][:7]).text
    assert "Athens and Sparta" in page and "Maps" in page
    client.post(f"/settings/academic/lesson/{event}", data={"discipline": "History91", "plans_sent": "1", "worksheet": "", "note": ""}, headers=FETCH)
    with _conn(client) as conn:
        assert not conn.execute("SELECT 1 FROM university_lessons WHERE event_uid = ?", (event,)).fetchone()


def test_units_carry_hours_and_count_the_lessons_linked_to_them(client):
    saved = client.post("/settings/academic/unit", data={"discipline": "History91", "title": "Antiquity", "hours": "6"}, headers=FETCH)
    assert saved.status_code == 201
    unit = saved.json()["uid"]
    assert client.get(saved.json()["view_url"]).status_code == 200
    assert client.post("/settings/academic/unit", data={"discipline": "History91", "title": "Hours", "hours": "many"}, headers=FETCH).status_code == 400
    with _conn(client) as conn:
        sem = up.current_semester(conn)
        events = [e["uid"] for e in up.class_events(conn, sem["uid"], "History91")]
    for e in events[:2]:
        assert client.post(f"/settings/academic/lesson/{e}", data={"discipline": "History91", "unit": unit}, headers=FETCH).status_code == 200
    with _conn(client) as conn:
        sem = up.current_semester(conn)
        u = at.units(conn, sem, "History91")
        assert u["hours"] == 6 and u["rows"][0]["planned"] == 2 and u["classes"] == len(events)
        assert at.lesson(conn, sem, "History91", events[0])["topic"] == "Antiquity"
    page = client.get("/university/disciplines/History91?view=plan").text
    assert "Antiquity" in page and "6 hours planned for" in page
    client.post(f"/settings/academic/unit/{unit}/delete?discipline=History91")
    with _conn(client) as conn:
        assert not conn.execute("SELECT 1 FROM university_topic_classes WHERE topic_uid = ?", (unit,)).fetchone()


def test_an_examination_shows_the_plans_of_the_lessons_since_the_one_before(client):
    with _conn(client) as conn:
        sem = up.current_semester(conn)
        events = up.class_events(conn, sem["uid"], "History91")
        for uid, title in (("n1", "Athens"), ("n2", "Rome")):
            conn.execute("INSERT INTO notebook_documents (uid, title, is_template, created_at, updated_at) VALUES (?, ?, 0, '', '')", (uid, title))
        conn.commit()
        at.save_lesson(conn, sem, "History91", events[0]["uid"], plans=["n1"])
        at.save_lesson(conn, sem, "History91", events[3]["uid"], plans=["n2"])
        first, second = events[1]["start_at"][:10], events[4]["start_at"][:10]
        ways = [{"milestones": [{"uid": "m1", "date": first}, {"uid": "m2", "date": second}, {"uid": "m3", "date": ""}]}]
        got = at.examined_plans(conn, sem, "History91", ways)
    assert [p["title"] for p in got["m1"]] == ["Athens"] and [p["title"] for p in got["m2"]] == ["Rome"] and "m3" not in got


def test_the_soon_card_shows_the_next_lesson_of_each_course_you_teach(client):
    from src import clock
    from datetime import datetime, timezone

    clock.set_override(datetime(2026, 10, 5, 7, 0, tzinfo=timezone.utc))
    try:
        page = client.get("/university").text
        assert "History91" in page and "No plan yet" in page  # in the Soon card, beside exams and work
        with _conn(client) as conn:
            sem = up.current_semester(conn)
            event = next(e for e in up.class_events(conn, sem["uid"], "History91") if e["start_at"] >= "2026-10-05")
            conn.execute("INSERT INTO notebook_documents (uid, title, is_template, created_at, updated_at) VALUES ('n9', 'Greek colonies', 0, '', '')")
            conn.commit()
            at.save_lesson(conn, sem, "History91", event["uid"], plans=["n9"])
        assert "Greek colonies" in client.get("/university").text
    finally:
        clock.set_override(None)


def test_the_academic_page_shows_every_period_running_today_together(client):
    """A university semester you study in and the school year you teach in run at once; the page is one dashboard for both."""
    from src import clock
    from datetime import datetime, timezone

    assert client.post("/settings/academic/semester", data={"name": "Semester 1", "start_date": "2026-10-01", "end_date": "2027-01-31"}, headers=FETCH).status_code == 201
    with _conn(client) as conn:
        assert up.current_semester(conn)["shelf_name"] == "Semester 1"
    assert client.post("/settings/academic/discipline", data={"name": "Archaeology7"}, headers=FETCH).status_code == 201
    assert client.post("/settings/academic/slot", data={"discipline": "Archaeology7", "weekday": "1", "start": "12:00", "end": "13:50"}, headers=FETCH).status_code == 201
    clock.set_override(datetime(2026, 10, 5, 7, 0, tzinfo=timezone.utc))
    try:
        page = client.get("/university").text
        assert "Archaeology7" in page and "History91" in page and "No plan yet" in page  # both timetables, and the lesson of the other period
        with _conn(client) as conn:
            year = next(p for p in up.list_semesters(conn) if p["shelf_name"] == "2026-2027")
        assert f"/university/disciplines/History91?period={year['uid']}" in page  # its windows edit the picked period, so the link picks it
        assert client.get(f"/university/disciplines/History91?period={year['uid']}").status_code == 200
        with _conn(client) as conn:
            assert up.current_semester(conn)["uid"] == year["uid"]
        assert "Archaeology7" in client.get("/university").text  # and the page still shows both
        with _conn(client) as conn:
            up.select_semester(conn, next(p for p in up.list_semesters(conn) if p["shelf_name"] == "Semester 1")["uid"])
        clock.set_override(datetime(2027, 7, 1, 7, 0, tzinfo=timezone.utc))  # the school year is over: only the picked period
        assert "History91" not in client.get("/university").text
    finally:
        clock.set_override(None)
