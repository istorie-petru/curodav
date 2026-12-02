"""University items edit in their views: each save answers the item's key, and saving again changes the same item."""

import pytest
from fastapi.testclient import TestClient

from src import modules

FETCH = {"X-Requested-With": "fetch"}
D = "Biology"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        assert c.post("/settings/academic/semester", data={"name": "Autumn", "start_date": "2026-10-01", "end_date": "2027-01-31"},
                      headers=FETCH).status_code == 201
        assert c.post("/settings/academic/discipline", data={"name": D}, headers=FETCH).status_code == 201
        yield c


def _save(client, url, data):
    resp = client.post(url, data=data, headers=FETCH)
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    assert client.get(body["view_url"]).status_code == 200
    return body


def test_a_way_of_evaluating_saved_twice_keeps_one_of_each_new_row(client):
    data = {"discipline": D, "way_id": "", "name": "Exam", "tk_uid": [""], "tk_title": ["Essay"], "tk_due": ["2026-12-10"],
            "sub_id": [""], "sub_name": ["Oral"], "sub_weight": ["40"]}
    first = _save(client, "/settings/academic/evaluation", data)
    keys = first["row_keys"]
    assert first["form_values"] == {"way_id": first["uid"]} and all(keys["tk_uid"]) and all(keys["sub_id"])
    again = _save(client, "/settings/academic/evaluation", {**data, "way_id": first["uid"], "tk_uid": keys["tk_uid"], "sub_id": keys["sub_id"],
                                                             "tk_title": ["Essay draft"]})
    assert again["row_keys"] == keys
    view = client.get(first["view_url"]).text
    assert view.count('name="tk_uid"') == 1 and view.count('name="sub_id"') == 2  # one task; one component, plus its template
    assert "Essay draft" in view


def test_homework_book_and_item_answer_their_keys(client):
    hw = _save(client, "/settings/academic/homework", {"discipline": D, "title": "Read ch. 1", "due": "2026-12-05", "status": "active"})
    assert _save(client, "/settings/academic/homework", {"discipline": D, "task_uid": hw["uid"], "title": "Read ch. 2", "status": "done"})["uid"] == hw["uid"]
    book = _save(client, "/settings/academic/reading", {"discipline": D, "title": "Cells", "author": "Ana", "category": "obligatory"})
    assert book["form_values"] == {"task_uid": book["uid"]}
    way = _save(client, "/settings/academic/evaluation", {"discipline": D, "name": "Exam"})
    item = _save(client, "/settings/academic/milestone", {"discipline": D, "way_id": way["uid"], "title": "Final", "day": "2027-01-20"})
    assert _save(client, "/settings/academic/milestone", {"discipline": D, "way_id": way["uid"], "uid": item["uid"], "title": "Final",
                                                          "day": "2027-01-21"})["uid"] == item["uid"]


def test_a_weekly_class_asks_before_losing_class_contents(client, monkeypatch):
    from src import university_plan as up

    slot = _save(client, "/settings/academic/slot", {"discipline": D, "weekday": "1", "start": "10:00", "end": "12:00", "kind": "lecture"})
    real = up.plan_slot
    monkeypatch.setattr(up, "plan_slot", lambda *a, **k: {**real(*a, **k), "lost": ["x", "y"]})
    data = {"discipline": D, "series_uid": slot["uid"], "weekday": "2", "start": "10:00", "end": "12:00", "kind": "lecture"}
    ask = client.post("/settings/academic/slot", data=data, headers=FETCH)
    assert ask.status_code == 409 and ask.json()["confirm_field"] == "confirm_lost"
    assert client.post("/settings/academic/slot", data={**data, "confirm_lost": "1"}, headers=FETCH).status_code == 200


def test_the_discipline_view_saves_what_the_course_has_and_its_notes(client):
    from src import university_plan as up

    _save(client, "/settings/academic/discipline", {"old": D, "name": D, "abbreviation": "Bio", "code": "B1", "credits": "5", "type": "Compulsory",
                                                     "kinds": ["lecture", "lab"], "kinds_field": "1", "summary": "Bring a lab coat"})
    page = client.get(up.discipline_url(D)).text
    assert "Lectures, Labs" in page and "Bring a lab coat" in page


def test_odd_and_even_classes_in_one_timeslot_split_the_cell_diagonally():
    from src import study_page

    def block(weeks, start=600, end=720):
        return {"weeks": weeks, "from": start, "to": end}

    same = [block("odd"), block("even")]
    study_page.layout_day(same, 480, 600)
    assert [(b["diagonal"], b["left"], b["width"]) for b in same] == [("odd", 0.0, 100.0), ("even", 0.0, 100.0)]
    other = [block("odd"), block("even", 660, 780)]
    study_page.layout_day(other, 480, 600)
    assert not any("diagonal" in b for b in other)


def test_a_class_view_opens_the_move_and_the_weekly_slot_editors(client):
    saved = _save(client, "/settings/academic/slot", {"discipline": D, "weekday": "0", "start": "09:00", "end": "11:00", "kind": "lecture", "weeks": "all"})
    html = client.get(f"/events/{_class_uid_from_db()}").text
    assert "/makeup" in html and f"/settings/academic/slot/{saved['uid']}/edit" in html


def _class_uid_from_db():
    import os
    import sqlite3

    row = sqlite3.connect(os.environ["CC_DB_PATH"]).execute(
        "SELECT e.uid FROM events e JOIN university_slots s ON s.series_uid = e.series_uid ORDER BY e.start_at LIMIT 1").fetchone()
    return row[0]


def test_a_weekly_class_changes_its_weeks_rule_and_keeps_one_slot(client):
    from src import university_plan as up

    slot = _save(client, "/settings/academic/slot", {"discipline": D, "weekday": "1", "start": "10:00", "end": "12:00", "kind": "lecture", "weeks": "all"})
    for weeks in ("odd", "even", "all"):
        slot = _save(client, "/settings/academic/slot", {"discipline": D, "series_uid": slot["uid"], "weekday": "1", "start": "10:00", "end": "12:00",
                                                         "kind": "lecture", "weeks": weeks})
    import os
    import sqlite3

    con = sqlite3.connect(os.environ["CC_DB_PATH"])
    con.row_factory = sqlite3.Row
    sem = up.current_semester(con)
    slots = up.list_slots(con, sem["uid"])
    assert [(s["weeks"], s["weekday"]) for s in slots] == [("all", 1)]


def test_saving_the_same_time_change_twice_with_the_old_window_moves_nothing_twice(client, monkeypatch):
    """The window posts the series it was opened with; a second save of the same values (a blur and then Done) must change nothing."""
    import os
    import sqlite3
    from datetime import date

    from src import clock

    monkeypatch.setattr(clock, "today", lambda: date(2026, 10, 14))
    slot = _save(client, "/settings/academic/slot", {"discipline": D, "weekday": "2", "start": "09:00", "end": "11:00", "kind": "lecture", "weeks": "all"})
    data = {"discipline": D, "series_uid": slot["uid"], "weekday": "2", "start": "13:00", "end": "15:00", "kind": "lecture", "weeks": "all"}
    for _ in range(2):
        assert client.post("/settings/academic/slot", data=data, headers=FETCH).status_code == 200
    rows = sqlite3.connect(os.environ["CC_DB_PATH"]).execute("SELECT DISTINCT substr(start_at, 12, 5) FROM events WHERE start_at >= '2026-10-14'").fetchall()
    assert rows == [("13:00",)]
