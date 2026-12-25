"""Teaching's classes move into Academic once (István 2026-12-23, step 3 of the merge): the dry run writes nothing, the move makes a period
and a course you teach for each class with its timetable, units, lessons, examinations and readings, and University's own data is untouched."""

import pytest
from fastapi.testclient import TestClient

from src import academic_merge as am, academic_teach as at, db, modules, module_kit as kit, teaching as t
from src import university_evaluation as ue
from src import university_plan as up


def _teaching(conn):
    """A class in a short school year: two lesson hours, two units, a lesson with a plan and a note, an examination with its own plan."""
    year = t.school_year(conn)
    kit.update(conn, year["uid"], {"title": "Anul școlar 2026–2027", "start": "2026-09-01", "end": "2026-10-31"})
    c = t.new_course(conn, "History91A", "9th A", "", "History")
    for slot in ({"weekday": "Monday", "start": "10:00", "end": "11:00", "room": "12"}, {"weekday": "Wednesday", "start": "12:00", "end": "13:00"}):
        t.save_part(conn, c["uid"], "slot", "", {**slot, "weeks": "every week", "room": slot.get("room", "")})
    t.create(conn, "unit", {"title": "Antiquity", "hours": 4, "contents": "Greece, Rome"}, parent=c["uid"])
    t.create(conn, "unit", {"title": "Middle Ages", "hours": 6}, parent=c["uid"])
    for uid, title in (("n1", "Athens"), ("n2", "Revision")):
        conn.execute("INSERT INTO notebook_documents (uid, title, is_template, created_at, updated_at) VALUES (?, ?, 0, '', '')", (uid, title))
    conn.commit()
    first = t.lessons(conn, c)[0]["uid"]
    t.link_plan(conn, c["uid"], first, "n1")
    t.set_row_field(conn, c["uid"], first, "note", "Bring the map")
    t.create(conn, "evaluation", {"title": "Test", "form": "Written test", "date": "2026-09-23", "start": "12:00", "plans": ["n2"]}, parent=c["uid"])
    t.create(conn, "reading", {"title": "Herodotus", "author": "Herodotus", "category": "Compulsory"}, parent=c["uid"])
    return c


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "t.sqlite") as c:
        sem = up.save_semester(c, uid=None, name="Autumn", shelf_name="Autumn", start_date="2026-10-01", end_date="2027-01-31", class_end_date="2027-01-20")
        up.save_discipline(c, up.get_semester(c, sem), old="", name="Latin", color="blue", icon="", teacher_names=None, colors={})
        yield c


def _teaching_events(conn):
    return conn.execute("SELECT COUNT(*) FROM events WHERE title = 'History91A'").fetchone()[0]


def test_the_dry_run_counts_and_writes_nothing(conn):
    _teaching(conn)
    before = conn.total_changes
    rep = am.run(conn, dry_run=True)
    assert conn.total_changes == before and not am.merged(conn)
    assert rep.courses == ["History91A → History91A in Anul școlar 2026–2027"] and rep.hours == 2 and rep.units == 2 and rep.lessons == 1
    assert rep.evaluations == 1 and rep.moved_exam_plans == 1 and rep.readings == 1 and rep.events_removed > 0
    assert any("contents" in x for x in rep.left)
    assert conn.execute("SELECT COUNT(*) FROM university_semesters").fetchone()[0] == 1


def test_the_move_makes_a_course_you_teach_with_everything_and_runs_once(conn):
    c = _teaching(conn)
    autumn = up.current_semester(conn)["uid"]
    am.run(conn, dry_run=False)
    assert am.merged(conn) and up.current_semester(conn)["uid"] == autumn  # the period shown stays
    sem_uid, name = am.merged_map(conn)["courses"][c["uid"]]
    sem = up.get_semester(conn, sem_uid)
    assert sem["name"] == "Anul școlar 2026–2027" and name == "History91A" and at.role(conn, sem_uid, name) == "teach"
    events = up.class_events(conn, sem_uid, name)
    assert events and events[0]["start_at"].startswith("2026-09-02T12:00")  # Wednesday 2 September, the first lesson
    units = at.units(conn, sem, name)
    assert [(u["title"], u["hours"]) for u in units["rows"]] == [("Antiquity", 4), ("Middle Ages", 6)]
    assert units["rows"][0]["planned"] == 4 and units["rows"][1]["planned"] == 6  # each lesson kept the unit it fell in
    first = at.lesson(conn, sem, name, events[0]["uid"])
    assert first["plans"] == ["n1"] and first["note"] == "Bring the map" and first["topic"] == "Antiquity"
    ways = ue.get_evaluation(conn, sem_uid, name)
    assert [w["name"] for w in ways] == ["Test"] and ways[0]["form"] == "Exam" and ways[0]["milestones"][0]["date"] == "2026-09-23"
    exam_day = [e for e in events if e["start_at"].startswith("2026-09-23")][0]
    assert "n2" in at.lesson(conn, sem, name, exam_day["uid"])["plans"]  # the exam's plan sits on its lesson now
    assert [r["title"] for r in up.list_readings(conn, sem_uid, name)] == ["Herodotus"]
    assert _teaching_events(conn) == 0  # Teaching's own events of the hours are gone; Academic's are titled by the course
    t.ensure_slot_events(conn)
    assert _teaching_events(conn) == 0
    assert kit.get(conn, c["uid"]) and t._records(conn, "unit", parent=c["uid"])  # Teaching's records stay
    assert [d["name"] for d in up.disciplines(conn, up.get_semester(conn, autumn))] == ["Latin"]  # University's course is untouched
    with pytest.raises(up.PlanError):
        am.run(conn, dry_run=False)


def test_the_period_shown_stays_when_none_was_picked(conn):
    """With no period picked Academic shows the newest; the school year moved in is newer and must not take over (seen on István's data)."""
    _teaching(conn)
    autumn = up.current_semester(conn)["uid"]
    conn.execute("DELETE FROM app_meta WHERE key = ?", (up.CURRENT_KEY,))
    conn.commit()
    am.run(conn, dry_run=False)
    assert up.current_semester(conn)["uid"] == autumn


def test_a_class_whose_name_is_taken_gets_another(conn):
    _teaching(conn)
    from src import tags

    tags.add_tag(conn, "History91A", "Teaching")
    rep = am.run(conn, dry_run=True)
    assert rep.courses == ["History91A → History91A 9th A in Anul școlar 2026–2027"] and rep.renamed


def test_after_the_move_teaching_pages_open_academic(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as client:
        with db.connect(tmp_path / "t.db") as conn:
            c = _teaching(conn)
            am.run(conn, dry_run=False)
        home = client.get("/teaching", follow_redirects=False)
        assert home.status_code == 303 and home.headers["location"] == "/university"
        page = client.get(f"/teaching/courses/{c['uid']}", follow_redirects=False)
        assert page.status_code == 303 and page.headers["location"].startswith("/university/disciplines/History91A?period=")
        assert client.get(page.headers["location"]).status_code == 200  # a period other than the one shown
        assert client.get("/teaching?view=programmes").status_code == 200  # programmes stay in Teaching
