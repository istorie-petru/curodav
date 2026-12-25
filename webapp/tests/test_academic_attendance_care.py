"""Attendance that asks for care (István 2026-12-24, "attendance might still be weak"): the course's Attendance view, the Soon card's
warnings and the classes of the last week left to check, and exams that cancel only the classes of their own period."""

from datetime import date, datetime, timezone

import pytest
from starlette.requests import Request

from src import academic_teach as at
from src import clock, db
from src import university_attendance as ua
from src import university_plan as up
from src.routers.labels import COLORS
from src.university_discipline import discipline_page
from tests.university_helpers import add_exam

TODAY = date(2026, 10, 26)  # a Monday: seminars were held on Wednesdays 7, 14 and 21 October


def _request():
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"", "scheme": "http", "server": ("testserver", 80), "root_path": "", "headers": []})


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "academic")
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


@pytest.fixture()
def sem(conn):
    uid = up.save_semester(conn, uid=None, name="Autumn 2026", shelf_name="", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18")
    s = up.get_semester(conn, uid)
    up.save_discipline(conn, s, old="", name="Biology", color="green", icon="leaf", teacher_names="", colors=COLORS)
    up.save_slot(conn, s, "Biology", {"weekday": 0, "start": "10:00", "end": "12:00", "kind": "lecture", "weeks": "all"})
    up.save_slot(conn, s, "Biology", {"weekday": 2, "start": "08:00", "end": "10:00", "kind": "seminar", "weeks": "all"})
    return s


def _seminars(conn, sem):
    return [c for c in up.list_classes(conn, sem["uid"], "Biology", TODAY) if c["kind"] == "seminar"]


def test_soon_warns_when_a_course_nears_or_passes_its_absence_limit(conn, sem):
    up.save_sheet(conn, sem["uid"], "Biology", {"absences_seminar": "1"})
    ua.set_checked(conn, sem["uid"], "Biology", TODAY)
    assert [a["sub"] for a in ua.alerts(conn, sem, TODAY)] == ["One absence left: seminars"]
    first, second = _seminars(conn, sem)[:2]
    ua.set_status(conn, first["uid"], "missed")
    assert [a["sub"] for a in ua.alerts(conn, sem, TODAY)] == ["No absences left: seminars"]
    ua.set_status(conn, second["uid"], "missed")
    alert = ua.alerts(conn, sem, TODAY)[0]
    assert alert["sub"] == "Over the absence limit: seminars" and alert["url"].endswith(f"?view=attendance&period={sem['uid']}")


def test_at_risk_grows_with_the_limit(conn, sem):
    up.save_sheet(conn, sem["uid"], "Biology", {"absences_seminar": "8"})
    seminar = next(k for k in ua.discipline_attendance(conn, sem["uid"], "Biology", TODAY)["kinds"] if k["kind"] == "seminar")
    assert seminar["left"] == 8 and not seminar["at_risk"]
    for c in _seminars(conn, sem)[:3]:
        ua.set_status(conn, c["uid"], "missed")
    seminar = next(k for k in ua.discipline_attendance(conn, sem["uid"], "Biology", TODAY)["kinds"] if k["kind"] == "seminar")
    assert seminar["left"] == 5 and not seminar["at_risk"]


def test_the_classes_of_the_last_week_nobody_marked_are_asked_about_until_all_checked(conn, sem):
    data = ua.discipline_attendance(conn, sem["uid"], "Biology", TODAY)
    assert [c["date"] for c in ua.unchecked(data, TODAY)] == ["2026-10-21"]  # the week before: older classes are not asked about
    assert [a["sub"] for a in ua.alerts(conn, sem, TODAY)] == ["Check the attendance of one class"]
    ua.set_status(conn, _seminars(conn, sem)[2]["uid"], "missed")  # marking the class answers it too
    assert ua.alerts(conn, sem, TODAY) == []
    ua.set_status(conn, _seminars(conn, sem)[2]["uid"], "attended")
    ua.set_checked(conn, sem["uid"], "Biology", TODAY)
    assert ua.alerts(conn, sem, TODAY) == []


def test_a_course_you_teach_asks_nothing_and_its_lesson_is_not_cancelled_by_its_own_test(conn, sem):
    at.set_role(conn, sem["uid"], "Biology", "teach")
    up.save_sheet(conn, sem["uid"], "Biology", {"absences_seminar": "0"})
    assert ua.alerts(conn, sem, TODAY) == []
    add_exam(conn, sem, title="Test", day="2026-11-02", start="10:00", end="11:00")
    lesson = next(c for c in up.list_classes(conn, sem["uid"], "Biology", TODAY) if c["date"] == "2026-11-02")
    assert ua.statuses_of(conn, [lesson["uid"]]) == {}


def test_an_exam_cancels_the_class_it_overlaps_only_in_its_own_period(conn, sem):
    other = up.get_semester(conn, up.save_semester(conn, uid=None, name="Spring", shelf_name="", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18"))
    up.save_discipline(conn, other, old="", name="Chemistry", color="blue", icon="flask", teacher_names="", colors=COLORS)
    up.save_slot(conn, other, "Chemistry", {"weekday": 0, "start": "10:00", "end": "12:00", "kind": "lecture", "weeks": "all"})
    add_exam(conn, sem, title="Final", day="2026-11-02", start="10:00", end="11:00")
    biology = next(c for c in up.list_classes(conn, sem["uid"], "Biology", TODAY) if c["date"] == "2026-11-02" and c["kind"] == "lecture")
    chemistry = next(c for c in up.list_classes(conn, other["uid"], "Chemistry", TODAY) if c["date"] == "2026-11-02")
    assert ua.statuses_of(conn, [biology["uid"]])[biology["uid"]]["status"] == "cancelled"
    assert ua.statuses_of(conn, [chemistry["uid"]]) == {}


def test_a_course_you_study_has_an_attendance_view_with_every_class_held(conn, sem):
    clock.set_override(datetime(2026, 10, 26, 7, 0, tzinfo=timezone.utc))
    try:
        ua.set_status(conn, _seminars(conn, sem)[0]["uid"], "missed", "Ana lent the notes")
        page = discipline_page("Biology", _request(), view="attendance", conn=conn).body.decode()
        assert "Classes held" in page and "Ana lent the notes" in page and "?view=attendance" in page
        assert page.count('/attendance?back=attendance"') == 6  # three lectures and three seminars, newest first
        assert "All checked" in page and "/settings/academic/class/new?discipline=Biology&back=attendance" in page
        from src import university
        made = university.class_create(discipline="Biology", day="2026-10-24", kind="seminar", start="12:00", end="14:00", back="attendance", conn=conn)
        assert made.headers["location"].endswith("?view=attendance")
        assert discipline_page("Biology", _request(), view="attendance", conn=conn).body.decode().count('/attendance?back=attendance"') == 7  # the extra class was held
        assert "Classes held" not in discipline_page("Biology", _request(), conn=conn).body.decode()
    finally:
        clock.set_override(None)
