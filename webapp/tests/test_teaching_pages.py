"""The Teaching pages render for a course, a student, a question, a worksheet design and its export, and one-field saves reach the record."""

import io
import zipfile

import pytest
from starlette.testclient import TestClient

from src import db, main, module_kit as kit, teaching as t


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "notebook,library,teaching")
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as c:
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


def test_every_teaching_view_opens(client):
    with _conn(client) as conn:
        course = t.new_course(conn, "History91A", "9th A", "", "History")
        t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"}, parent=course["uid"])
        t.create(conn, "unit", {"title": "Rome"}, parent=course["uid"], terms={"keywords": ["empire"]})
        t.create(conn, "evaluation", {"title": "Test"}, parent=course["uid"])
        t.create(conn, "reading", {"title": "Manual"}, parent=course["uid"])
        student = t.add_student(conn, course["uid"], "Andrei")
        q = t.save_question(conn, {"type": "choice", "text": "Capital?", "options": [{"text": "Roma", "correct": True}, {"text": "Atena"}]}, terms={"keywords": ["rome"]})
        exam = t.create(conn, "exam", {"title": "Test"})
        t.add_block(conn, exam["uid"], "choice")
        t.new_plan(conn, "Cold War", tag_names=["History"], keywords=["communism"])
    for url in ("/teaching", "/teaching?view=plans", "/teaching?view=plans&keyword=communism", "/teaching?view=questions", "/teaching?view=exams", "/settings/teaching",
                f"/teaching/courses/{course['uid']}", f"/teaching/courses/{course['uid']}?view=calendar&month=2027-01", f"/teaching/courses/{course['uid']}?view=students",
                f"/teaching/students/{student['uid']}", f"/teaching/exams/{exam['uid']}", f"/teaching/exams/{exam['uid']}/export"):
        assert client.get(url).status_code == 200, url
    page = client.get(f"/teaching/courses/{course['uid']}").text
    assert "Timetable" in page and "Syllabus" in page and "Examination" in page and "Bibliography" in page and "Andrei" not in page
    assert "Andrei" in client.get(f"/teaching/courses/{course['uid']}?view=students").text and "Calendar" in client.get(f"/teaching/courses/{course['uid']}?view=calendar").text
    assert client.get(f"/teaching/courses/{course['uid']}/students").status_code == 303
    assert "Next lesson" in client.get("/teaching").text
    assert client.get(f"/teaching/courses/{course['uid']}/pack.pdf").content.startswith(b"%PDF")


def test_a_row_saves_one_field_and_a_calendar_row_saves_its_note(client):
    with _conn(client) as conn:
        course = t.new_course(conn, "History91A")
        slot = t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"}, parent=course["uid"])
        year = t.school_year(conn)
    assert client.post(f"/teaching/api/{course['uid']}", json={"field": "class_name", "value": "9th A"}).status_code == 200
    assert client.post(f"/teaching/api/{course['uid']}", json={"field": "nonsense", "value": "x"}).status_code == 422
    assert client.post(f"/teaching/api/{slot['uid']}", json={"field": "start", "value": "9am"}).status_code == 422
    assert client.post(f"/teaching/api/{slot['uid']}", json={"field": "start", "value": "09:30"}).status_code == 200
    assert client.post(f"/teaching/api/{year['uid']}", json={"field": "end", "value": "2000-01-01"}).status_code == 422
    row = f"{slot['uid']}:2026-09-07"
    assert client.post(f"/teaching/api/rows/{course['uid']}/{row}", json={"field": "note", "value": "Bring the map"}).status_code == 200
    assert client.post(f"/teaching/api/rows/{course['uid']}/{row}", json={"field": "date", "value": "x"}).status_code == 422
    with _conn(client) as conn:
        assert kit.get(conn, course["uid"])["class_name"] == "9th A" and kit.get(conn, slot["uid"])["start"] == "09:30"
        assert t.session_for(conn, course["uid"], row)["note"] == "Bring the map"


def test_a_question_and_a_block_are_edited_from_text(client):
    with _conn(client) as conn:
        q = t.save_question(conn, {"type": "choice", "text": "Capital?", "options": [{"text": "Roma", "correct": True}, {"text": "Atena"}]})
        exam = t.create(conn, "exam", {"title": "Test"})
        block = t.add_block(conn, exam["uid"], "choice")["blocks"][0]
    assert client.post(f"/teaching/api/{q['uid']}", json={"field": "options", "value": "* Roma\n* Sparta\nAtena"}).status_code == 200
    assert client.post(f"/teaching/api/{q['uid']}", json={"field": "options", "value": "only one"}).status_code == 422
    assert client.post(f"/teaching/api/{q['uid']}", json={"field": "keywords", "value": "rome, empire"}).status_code == 200
    base = f"/teaching/api/exams/{exam['uid']}/blocks/{block['id']}"
    assert client.post(base, json={"field": "count", "value": "20"}).status_code == 200
    assert client.post(base, json={"field": "split", "value": "easy 25\nmedium 50\nhard 25"}).status_code == 200
    assert client.post(base, json={"field": "split", "value": "easy lots"}).status_code == 422
    assert client.post(base, json={"field": "multi", "value": "1"}).status_code == 200
    assert client.post(base, json={"field": "title", "value": "Part A: sources"}).status_code == 200
    assert client.post(base, json={"field": "instruction", "value": "Tick every right answer."}).status_code == 200
    assert client.post(base, json={"field": "lines", "value": "99"}).status_code == 422
    assert client.post(f"/teaching/api/{exam['uid']}", json={"field": "minutes", "value": "45"}).status_code == 200
    assert client.post(f"/teaching/api/{exam['uid']}", json={"field": "fields", "value": "0"}).status_code == 200
    assert client.post(f"/teaching/api/{exam['uid']}", json={"field": "overlap", "value": "blocks"}).status_code == 200
    assert client.post(f"/teaching/api/{exam['uid']}", json={"field": "single", "value": "1"}).status_code == 200
    with _conn(client) as conn:
        stored = kit.get(conn, exam["uid"])
    assert stored["overlap"] == "blocks" and stored["single"] is True
    with _conn(client) as conn:
        assert [o["correct"] for o in kit.get(conn, q["uid"])["options"]] == [True, True, False]
        saved = kit.get(conn, exam["uid"])["blocks"][0]
        assert saved["title"] == "Part A: sources" and saved["instruction"].startswith("Tick") and kit.get(conn, exam["uid"])["minutes"] == 45 and kit.get(conn, exam["uid"])["fields"] is False
        assert saved["count"] == 20 and saved["multi"] and [s["percent"] for s in saved["split"]] == [25, 50, 25]


def test_the_export_window_warns_and_the_download_still_comes(client):
    with _conn(client) as conn:
        for i in range(4):
            t.save_question(conn, {"type": "short", "text": f"Q{i}"}, terms={"keywords": ["rome"]})
        exam = t.create(conn, "exam", {"title": "Test", "variants": 3})
        block = t.add_block(conn, exam["uid"], "short")["blocks"][0]
        t.change_block(conn, exam["uid"], block["id"], {"count": 3, "keywords": ["rome"]})
    warn = client.get(f"/teaching/exams/{exam['uid']}/shortage?variants=3&overlap=none").json()["shortages"]
    assert warn[0]["missing"] == 5
    zipped = client.get(f"/teaching/exams/{exam['uid']}/export.zip?variants=3&overlap=none&scores=0")
    assert zipped.status_code == 200 and "Test - Alpaca 1 - worksheet.pdf" in zipfile.ZipFile(io.BytesIO(zipped.content)).namelist()


def test_new_makes_a_draft_and_opens_it(client):
    r = client.post("/teaching/new/course")
    assert r.status_code == 303 and r.headers["location"].startswith("/teaching/courses/")
    plan = client.post("/teaching/new/plan")
    assert plan.headers["location"].startswith("/notebook/")


def test_a_calendar_row_links_and_unlinks_a_plan_and_picks_a_worksheet(client):
    with _conn(client) as conn:
        course = t.new_course(conn, "History91A")
        slot = t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"}, parent=course["uid"])
        year = t.school_year(conn)
        kit.update(conn, year["uid"], {"start": "2026-09-01", "end": "2026-09-30"})
        plan = t.new_plan(conn, "Cold War overview")
        exam = t.create(conn, "exam", {"title": "Worksheet one"})
    row = f"{slot['uid']}:2026-09-07"
    base = f"/teaching/courses/{course['uid']}/rows/{row}"
    assert client.post(base + "/plans", data={"plan": plan, "month": "2026-09"}).status_code == 303
    assert client.post(base + "/worksheet", data={"worksheet": exam["uid"], "month": "2026-09"}).status_code == 303
    page = client.get(f"/teaching/courses/{course['uid']}?view=calendar&month=2026-09").text
    assert "Cold War overview" in page and "Worksheet one" in page
    assert client.post(base + f"/plans/{plan}/remove", data={"month": "2026-09"}).status_code == 303
    assert client.post(base + "/worksheet", data={"worksheet": "", "month": "2026-09"}).status_code == 303
    with _conn(client) as conn:
        s = t.session_for(conn, course["uid"], row)
        assert s["plans"] == [] and s["exam"] == ""


def test_each_part_of_a_class_opens_in_a_window_and_saves_from_it(client):
    fetch = {"X-Requested-With": "fetch"}
    assert client.get("/teaching/courses/new").status_code == 200
    made = client.post("/teaching/courses/new/parts/course", data={"uid": "", "title": "History91B", "class_name": "9th B", "tag": "History"}, headers=fetch)
    assert made.status_code == 201
    course = made.json()["uid"]
    assert made.json()["save_url"] == f"/teaching/courses/{course}/parts/course"
    for kind, data in (("slot", {"weekday": "Tuesday", "start": "09:00", "end": "09:50", "weeks": "odd weeks", "room": "4"}), ("unit", {"title": "Dacia", "keywords": "dacians, romans"}),
                       ("evaluation", {"title": "Test", "date": "2027-01-12", "start": "09:00", "exam": ""}), ("reading", {"title": "Atlas", "category": "Recommended"}),
                       ("student", {"name": "Ioana"})):
        assert client.get(f"/teaching/courses/{course}/parts/{kind}/new").status_code == 200, kind
        r = client.post(f"/teaching/courses/{course}/parts/{kind}", data={"uid": "", **data}, headers=fetch)
        assert r.status_code == 201, (kind, r.text)
        assert client.get(r.json()["view_url"]).status_code == 200
    page = client.get(f"/teaching/courses/{course}").text
    assert "Tuesday" in page and "09:00 to 09:50" in page and "Dacia" in page and "dacians" in page and "Atlas" in page and "/parts/slot/new" in page
    with _conn(client) as conn:
        student = kit.list_records(conn, "teaching", "student", parent=course)[0]
    assert student["class_name"] == "9th B"
    assert client.get(f"/teaching/students/{student['uid']}").status_code == 200
    edited = client.post(f"/teaching/courses/{course}/parts/student", data={"uid": student["uid"], "name": "Ioana Pop", "school": "CN"}, headers=fetch)
    assert edited.status_code == 200 and "Ioana Pop" in client.get(f"/teaching/courses/{course}?view=students").text
    bad = client.post(f"/teaching/courses/{course}/parts/slot", data={"uid": "", "weekday": "Monday", "start": "9am", "end": "10:00"}, headers=fetch)
    assert bad.status_code == 400 and bad.json()["field"] == "start"
    backwards = client.post(f"/teaching/courses/{course}/parts/slot", data={"uid": "", "weekday": "Monday", "start": "11:00", "end": "10:00"}, headers=fetch)
    assert backwards.status_code == 400
    assert client.post(f"/teaching/courses/{course}/parts/student", data={"uid": "", "name": " "}, headers=fetch).status_code == 400
    assert client.post(f"/teaching/courses/{course}/parts/question", data={"uid": ""}, headers=fetch).status_code == 400


def test_the_sidebar_shows_teaching_when_the_module_is_on(client):
    page = client.get("/teaching").text
    assert 'href="/teaching" data-tab="teaching"' in page and 'class="tab-btn active"' in page.split('data-tab="teaching"')[1][:60]


def test_several_students_are_added_one_per_line_and_known_names_are_skipped(client):
    with _conn(client) as conn:
        course = t.new_course(conn, "History91A", "9th A")
        t.add_student(conn, course["uid"], "Andrei Popa")
    assert client.get(f"/teaching/courses/{course['uid']}/students/import").status_code == 200
    r = client.post(f"/teaching/courses/{course['uid']}/students/import", data={"names": "Maria Ionescu\n\n  andrei popa \nIoana  Pop\nMaria Ionescu\n"})
    assert r.status_code == 303 and "2%20students%20added" in r.headers["location"]
    with _conn(client) as conn:
        names = sorted(s["name"] for s in kit.list_records(conn, "teaching", "student", parent=course["uid"]))
        classes = {s["class_name"] for s in kit.list_records(conn, "teaching", "student", parent=course["uid"])}
    assert names == ["Andrei Popa", "Ioana Pop", "Maria Ionescu"] and classes == {"9th A"}


def test_an_examination_has_type_weight_eliminatory_lesson_plans_and_one_worksheet_design(client):
    fetch = {"X-Requested-With": "fetch"}
    with _conn(client) as conn:
        course = t.new_course(conn, "History91A", "9th A")
        old = t.create(conn, "evaluation", {"title": "Old test", "form": "Quiz"}, parent=course["uid"])
        exam = t.create(conn, "exam", {"title": "Semester paper", "variants": 35})
        p1, p2 = t.new_plan(conn, "Revision one"), t.new_plan(conn, "Revision two")
    assert client.get(f"/teaching/parts/{old['uid']}").status_code == 200
    assert client.get(f"/teaching/courses/{course['uid']}").status_code == 200
    data = {"uid": "", "title": "Thesis", "form": "Thesis", "weight": "30", "exam": exam["uid"], "plans": [p1, p2]}
    r = client.post(f"/teaching/courses/{course['uid']}/parts/evaluation", data=data, headers=fetch)
    assert r.status_code == 201, r.text
    with _conn(client) as conn:
        saved = kit.get(conn, r.json()["uid"])
    assert saved["weight"] == 30 and saved["elimination"] is False and saved["plans"] == [p1, p2] and saved["exam"] == exam["uid"]
    page = client.get(f"/teaching/courses/{course['uid']}").text
    assert "30% of the grade, thesis" in page and "Semester paper</a>, 35 exams" in page and "Revision two" in page
    window = client.get(f"/teaching/parts/{saved['uid']}").text
    assert "Semester paper (35 exams)" in window and "Revision one" in window
    elim = client.post(f"/teaching/courses/{course['uid']}/parts/evaluation", data={"uid": saved["uid"], "title": "Thesis", "weight": "30", "elimination": "1"}, headers=fetch)
    assert elim.status_code == 200
    with _conn(client) as conn:
        again = kit.get(conn, saved["uid"])
    assert again["elimination"] is True and again["weight"] is None and again["plans"] == []
    assert "Eliminatory" in client.get(f"/teaching/courses/{course['uid']}").text
    for bad in ("abc", "150"):
        r = client.post(f"/teaching/courses/{course['uid']}/parts/evaluation", data={"uid": "", "title": "X", "weight": bad}, headers=fetch)
        assert r.status_code == 400 and r.json()["field"] == "weight"
    assert client.get(f"/teaching/courses/{course['uid']}/pack.pdf").content.startswith(b"%PDF")


def test_lists_filter_from_the_header_and_lesson_plans_duplicate_and_delete(client):
    with _conn(client) as conn:
        p = t.new_plan(conn, "Cold War", tag_names=["History"], keywords=["communism"])
        t.new_plan(conn, "Dacia", keywords=["dacia"])
        exam = t.create(conn, "exam", {"title": "Paper"})
    page = client.get("/teaching?view=plans&keyword=communism").text
    assert "Cold War" in page and "Dacia</a>" not in page and 'id="teach-filters"' in page and "Not used yet" in page
    assert client.post(f"/teaching/plans/{p}/duplicate").status_code == 303
    assert "Cold War (copy)" in client.get("/teaching?view=plans").text
    assert client.post(f"/teaching/plans/{p}/delete").status_code == 303
    assert "Cold War</a>" not in client.get("/teaching?view=plans").text
    assert "Paper" in client.get("/teaching?view=exams&stage=draft").text and "Paper" not in client.get("/teaching?view=exams&stage=printed").text
    assert client.post(f"/teaching/duplicate/{exam['uid']}").status_code == 303
    assert "Paper (copy)" in client.get("/teaching?view=exams").text
    assert client.get(f"/teaching/exams/{exam['uid']}/export.zip").status_code in (200, 422)


def test_blocks_move_up_and_down_from_the_address(client):
    with _conn(client) as conn:
        exam = t.create(conn, "exam", {"title": "Order"})
        t.add_block(conn, exam["uid"], "choice")
        blocks = t.add_block(conn, exam["uid"], "short")["blocks"]
    assert client.post(f"/teaching/exams/{exam['uid']}/blocks/{blocks[1]['id']}/move?step=-1").status_code == 303
    with _conn(client) as conn:
        assert [b["type"] for b in kit.get(conn, exam["uid"])["blocks"]] == ["short", "choice"]


def test_teaching_settings_live_in_the_settings_hub_and_the_old_address_leads_there(client):
    page = client.get("/settings/teaching")
    assert page.status_code == 200 and "School year" in page.text
    assert 'href="/settings/teaching"' in client.get("/settings/modules").text
    moved = client.get("/teaching/settings")
    assert moved.status_code == 307 and moved.headers["location"] == "/settings/teaching"


def test_a_lesson_plan_window_shows_its_keywords_as_a_row_and_saves_them_from_it(client):
    with _conn(client) as conn:
        plan = t.new_plan(conn, "Cold War", tag_names=["History"], keywords=["communism"])
    page = client.get(f"/notebook/{plan}/properties").text
    assert "Keywords" in page and 'id="note-plan-keywords"' in page and "keywords:" not in page
    saved = client.post(f"/notebook/{plan}", data={"title": "Cold War", "note_type": "Lesson plan", "property_key": ["keywords", "room"],
                                                    "property_value": ["communism, iron curtain", "12"]}, headers={"X-Requested-With": "fetch"})
    assert saved.status_code < 400
    with _conn(client) as conn:
        assert t.list_plans(conn, keyword="iron curtain")[0]["uid"] == plan
    page = client.get(f"/notebook/{plan}/properties").text
    assert 'class="vi-prop-key">room</span>' in page


def test_a_worksheet_page_adds_changes_moves_and_prints_its_blocks(client):
    made = client.post("/teaching/new/sheet")
    assert made.status_code == 303
    url = made.headers["location"]
    uid = url.rsplit("/", 1)[1]
    assert client.get(url).status_code == 200
    added = client.post(f"{url}/blocks", json={"kind": "callout"}).json()
    assert added["ok"] and f'data-block="{added["id"]}"' in added["html"]
    changed = client.post(f"{url}/blocks/{added['id']}", json={"field": "text", "value": "Read **twice**"}).json()
    assert "<strong>twice</strong>" in changed["view"] and "is-active" in changed["card"]
    assert client.post(f"{url}/blocks/{added['id']}", json={"field": "color", "value": "chartreuse"}).status_code == 422
    assert client.post(f"{url}/blocks/{added['id']}/move?step=-1").json()["html"].index(added["id"]) < 2000
    assert client.post(f"{url}/set", json={"field": "title", "value": "Dacia"}).json()["ok"]
    assert client.get(f"{url}/worksheet.pdf").content.startswith(b"%PDF")
    with _conn(client) as conn:
        q = next(b["ref"] for b in kit.get(conn, uid)["blocks"] if b["kind"] == "item")
    opened = client.get(f"/teaching/questions/{q}")
    assert opened.status_code == 303 and opened.headers["location"].startswith(url + "?block=")
    assert "Dacia" in client.get("/teaching?view=exams").text and client.get("/teaching?view=questions").status_code == 200
    text = client.post(f"{url}/blocks", json={"kind": "item", "type": "text"}).json()["id"]
    shown = client.post(f"{url}/blocks/{text}", json={"field": "text", "value": "# Getae\nThe **bravest**.\n\n- <b>raw</b>"}).json()["view"]
    assert "<strong>bravest</strong>" in shown and "<li>&lt;b&gt;raw&lt;/b&gt;</li>" in shown
