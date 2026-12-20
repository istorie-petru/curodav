"""Teaching's school years (blocks with a holiday calendar), programmes above the classes and the year plan of a class (2026-12-17)."""

from datetime import date

import pytest
from starlette.testclient import TestClient

from src import db, main, module_kit as kit, teaching as t, teaching_pdf as tpdf, teaching_year as ty


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "t.sqlite") as c:
        yield c


def _programme(conn):
    p = ty.new_programme(conn, "History 9")
    kit.update(conn, p["uid"], {"grade": "9", "tag": "History"})
    t.create(conn, "competence", {"code": "1.1", "text": "Locate events in time"}, parent=p["uid"])
    t.create(conn, "competence", {"code": "2.1", "text": "Read a historical source"}, parent=p["uid"])
    t.create(conn, "unit", {"title": "Antiquity", "hours": 3, "competences": ["1.1"], "contents": "Greece\nRome"}, parent=p["uid"], terms={"keywords": ["polis"]})
    t.create(conn, "unit", {"title": "Middle Ages", "hours": 2, "competences": ["2.1"]}, parent=p["uid"])
    return kit.get(conn, p["uid"])


def _holidays(conn):
    db.upsert_holiday(conn, {"uid": "h1", "calendar_name": "RO 2026", "label": "Vacanța de toamnă", "date_from": "2026-10-24", "date_to": "2026-11-01"})


def _year(conn, prog, count=2):
    _holidays(conn)
    return ty.new_year(conn, "Anul școlar 2026–2027", "2026-09-07", "2026-11-30", "RO 2026", [(prog["uid"], count)])


def test_a_new_school_year_makes_its_classes_from_the_programmes_with_a_copy_of_their_units(conn, frozen_today):
    frozen_today(date(2026, 10, 1))
    old = t.new_course(conn, "Old class")
    prog = _programme(conn)
    year = _year(conn, prog)
    assert t.school_year(conn)["uid"] == year["uid"] and kit.get(conn, old["uid"])["year"] != year["uid"]  # the old class stays in its year
    made = t.courses(conn)
    assert sorted(c["title"] for c in made) == ["History 9 A", "History 9 B"] and all(c["tag"] == "History" and c["programme"] == prog["uid"] for c in made)
    units = t._records(conn, "unit", parent=made[0]["uid"])
    assert [(u["title"], u["hours"], u["competences"]) for u in units] == [("Antiquity", 3, ["1.1"]), ("Middle Ages", 2, ["2.1"])]
    assert units[0]["terms"]["keywords"] == ["polis"] and t._records(conn, "student", parent=made[0]["uid"]) == []
    t.save_part(conn, made[0]["uid"], "unit", units[0]["uid"], {"title": "Ancient world"})  # the class's units are its own
    assert t._records(conn, "unit", parent=prog["uid"])[0]["title"] == "Antiquity"
    assert t.year_title(2027) == "Anul școlar 2027–2028" and ty.next_year(conn)["title"] == "Anul școlar 2027–2028"
    with pytest.raises(t.TeachingError):
        ty.new_year(conn, "X", "2027-09-01", "2027-06-01")
    with pytest.raises(t.TeachingError):
        ty.new_year(conn, "X", "2027-09-01", "2028-06-01", "No such calendar")


def test_lessons_skip_the_holidays_and_the_year_plan_lays_the_units_over_them(conn, frozen_today):
    frozen_today(date(2026, 10, 1))
    prog = _programme(conn)
    _year(conn, prog, 1)
    c = t.courses(conn)[0]
    slot = t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"}, parent=c["uid"])
    t.sync_slot_events(conn, slot)
    rows = t.lessons(conn, c)
    assert "2026-10-26" not in [r["date"] for r in rows] and len(rows) == 12
    plan = ty.year_plan(conn, c)
    units = [r for r in plan["rows"] if r["kind"] == "unit"]
    assert [(u["lessons"], u["status"], u["weeks"]) for u in units] == [(3, "done", "S1–S3"), (2, "now", "S4–S5")]
    sept = plan["months"][0]
    assert sept["key"] == "2026-09" and [(r["n"], r["from"], r["to"], r["hours"], r["continued"]) for r in sept["rows"]] == [(1, "2026-09-07", "2026-09-21", 3, False), (2, "2026-09-28", "2026-09-28", 1, False)]
    octo = plan["months"][1]
    assert [(r["kind"], r.get("continued")) for r in octo["rows"]] == [("unit", True), ("holiday", None)] and octo["hours"] == 1
    assert [r["label"] for r in plan["rows"] if r["kind"] == "holiday"] == ["Vacanța de toamnă"]
    assert plan["hours"] == 12 and plan["planned"] == 5 and plan["unplaced"] == 7 and [x["code"] for x in plan["competences"]] == ["1.1", "2.1"]
    where = ty.where(conn, c)
    assert where["n"] == 2 and where["lesson"] == 1 and where["of"] == 2 and where["pace"] == "on"
    t.set_row_field(conn, c["uid"], rows[3]["uid"], "unit", units[0]["unit"]["uid"])  # lesson 4 moved back to unit 1 by hand
    assert ty.where(conn, c)["pace"] == "behind"
    with pytest.raises(t.TeachingError):
        t.set_row_field(conn, c["uid"], rows[3]["uid"], "unit", prog["uid"])
    assert tpdf.year_plan(c, ty.year_plan(conn, c)).save().startswith(b"%PDF")
    weeks = ty.school_weeks(conn, t.year_of(conn, c))
    assert "2026-10-26" not in weeks and weeks["2026-11-02"] == 8


def test_a_programme_tag_reaches_its_classes_and_removing_years_and_programmes_is_safe(conn, frozen_today):
    frozen_today(date(2026, 10, 1))
    prog = _programme(conn)
    year = _year(conn, prog, 1)
    c = t.courses(conn)[0]
    t.save_part(conn, "", "programme", prog["uid"], {"tag": "Istorie"})
    assert kit.get(conn, c["uid"])["tag"] == "Istorie"
    with pytest.raises(t.TeachingError):
        t.delete_record(conn, year["uid"])  # it has classes
    t.delete_record(conn, prog["uid"])
    assert kit.get(conn, c["uid"])["programme"] == "" and len(t._records(conn, "unit", parent=c["uid"])) == 2
    with pytest.raises(t.TeachingError):
        t.save_part(conn, c["uid"], "unit", "", {"title": "U", "hours": "many"})


def test_the_year_pages_and_windows_open(tmp_path, monkeypatch, frozen_today):
    frozen_today(date(2026, 10, 1))
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "notebook,library,teaching,texign")
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as client:
        with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
            prog = _programme(conn)
            _holidays(conn)
        r = client.post("/teaching/years", data={"title": "Anul școlar 2026–2027", "start": "2026-09-07", "end": "2026-11-30", "holidays": "RO 2026",
                                                  f"count:{prog['uid']}": "1"})
        assert r.status_code == 303
        with db.connect(client.app.state.settings.db_path, reuse_schema=True) as conn:
            c = t.courses(conn)[0]
            unit = t._records(conn, "unit", parent=c["uid"])[0]
            comp = t._records(conn, "competence", parent=prog["uid"])[0]
        for url in ("/teaching", "/teaching?view=programmes", "/teaching/years/new", f"/teaching/programmes/{prog['uid']}", f"/teaching/programmes/{prog['uid']}/edit",
                    f"/teaching/programmes/{prog['uid']}/parts/unit/new", f"/teaching/programmes/{prog['uid']}/parts/competence/new", f"/teaching/parts/{unit['uid']}",
                    f"/teaching/parts/{comp['uid']}", f"/teaching/courses/{c['uid']}?view=plan", f"/teaching/courses/{c['uid']}?view=calendar&month=2026-09",
                    f"/teaching/courses/{c['uid']}/edit", "/settings/teaching"):
            assert client.get(url).status_code == 200, url
        assert "Anul școlar 2026–2027" in client.get("/teaching").text and "Vacanța de toamnă" in client.get(f"/teaching/courses/{c['uid']}?view=plan").text
        assert client.get(f"/teaching/courses/{c['uid']}/plan.pdf").content.startswith(b"%PDF")
        saved = client.post(f"/teaching/courses/{prog['uid']}/parts/unit", data={"uid": "", "title": "Modern times", "hours": "4", "competences": ["1.1"]},
                            headers={"X-Requested-With": "fetch"})
        assert saved.status_code == 201
        assert client.post("/teaching/years", data={"title": "", "start": "2027-09-01", "end": "2028-06-01"}).status_code == 400
