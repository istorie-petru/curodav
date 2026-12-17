"""The Teaching pages render for a course, a student, a question, a worksheet design and its export, and one-field saves reach the record."""


import pytest
from starlette.testclient import TestClient

from src import db, main, module_kit as kit, teaching as t


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setenv("CC_MODULES", "notebook,library,teaching,texign")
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
        t.new_plan(conn, "Cold War", tag_names=["History"], keywords=["communism"])
    for url in ("/teaching", "/teaching?view=plans", "/teaching?view=plans&keyword=communism", "/teaching?view=questions", "/settings/teaching",
                f"/teaching/courses/{course['uid']}", f"/teaching/courses/{course['uid']}?view=calendar&month=2027-01", f"/teaching/courses/{course['uid']}?view=students",
                f"/teaching/students/{student['uid']}"):
        assert client.get(url).status_code == 200, url
    assert client.get("/teaching?view=exams").headers["location"] == "/documents/all"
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
    assert client.post(f"/teaching/api/{q['uid']}", json={"field": "options", "value": "* Roma\n* Sparta\nAtena"}).status_code == 200
    assert client.post(f"/teaching/api/{q['uid']}", json={"field": "options", "value": "only one"}).status_code == 422
    assert client.post(f"/teaching/api/{q['uid']}", json={"field": "keywords", "value": "rome, empire"}).status_code == 200
    with _conn(client) as conn:
        assert [o["correct"] for o in kit.get(conn, q["uid"])["options"]] == [True, True, False]


def test_old_worksheets_move_into_documents_with_their_questions_and_links(client):
    from src import teaching_docs, teaching_sheet as ts
    from src.texign import designer

    with _conn(client) as conn:
        course = t.new_course(conn, "History91A")
        slot = t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"}, parent=course["uid"])
        sheet = ts.new_sheet(conn, "Dacia", ["History"])
        ts.set_sheet(conn, sheet["uid"], "keywords", "dacia")
        block = sheet["blocks"][0]["id"]
        ts.change(conn, sheet["uid"], block, "text", "Who was Decebal?")
        ts.add_block(conn, sheet["uid"], "callout")
        q = kit.get(conn, sheet["blocks"][0]["ref"])
        exam = t.create(conn, "exam", {"title": "Paper", "variants": 4, "instructions": "Write clearly."})
        t.add_block(conn, exam["uid"], "short")
        row = f"{slot['uid']}:2026-09-07"
        t.set_row_field(conn, course["uid"], row, "exam", exam["uid"])
        loose = t.save_question(conn, {"type": "short", "text": "Where is Sarmizegetusa?"})
    assert client.get("/teaching?view=questions").status_code == 200  # opening Teaching moves them
    with _conn(client) as conn:
        docs = {d["title"]: d for d in designer.listing(conn)}
        assert docs["Dacia"]["kind"]["key"] == "worksheet" and docs["Paper"]["kind"]["label"] == "Exam · 4"
        moved = designer.load(conn, docs["Dacia"]["path"])
        first = moved["modules"][1]  # its questions are Question parts, in a section when there were several
        item = (first["item"] if first["type"] == "question" else first["children"][0]["item"])
        assert item["q"] == "Who was Decebal?" and moved["keywords"] == ["dacia"] and moved["modules"][2]["type"] == "section"
        assert kit.get(conn, q["uid"])["origin"] == f"{moved['uid']}:{item['id']}"
        paper = designer.load(conn, docs["Paper"]["path"])
        assert [m["type"] for m in paper["modules"]] == ["title", "text", "bank"] and paper["exam"]["variants"] == 4
        assert t.session_for(conn, course["uid"], row)["exam"] == paper["uid"]
        assert teaching_docs.migrate(conn) == 0
        assert kit.get(conn, loose["uid"])["origin"].startswith(designer.load(conn, docs["Loose questions"]["path"])["uid"] + ":")
        designer.save(conn, docs["Dacia"]["path"], moved)
        assert len([x for x in t._records(conn, "question") if x["text"] == "Who was Decebal?"]) == 1  # the question kept its bank record
    opened = client.get(f"/teaching/sheets/{sheet['uid']}")
    assert opened.status_code == 303 and opened.headers["location"].startswith("/documents/edit?path=Collections/Notes/Documents/Dacia")
    assert client.get(f"/teaching/exams/{exam['uid']}").headers["location"].startswith("/documents/edit?path=Collections/Notes/Documents/Paper")
    found = client.get(f"/teaching/questions/{q['uid']}")
    assert found.status_code == 303 and found.headers["location"].endswith("&question=" + item["id"])
    page = client.get(f"/teaching/courses/{course['uid']}?view=calendar&month=2026-09").text
    assert "Paper" in page and "/documents/edit?path=" in page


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
        from src.texign import designer
        exam = designer.load(conn, designer.create(conn, "Worksheet one", "worksheet"))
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
    made = client.post(base + "/worksheet/new", data={"month": "2026-09"})
    assert made.status_code == 303 and made.headers["location"].startswith("/documents/edit?path=Collections/Notes/Documents/History91A")
    with _conn(client) as conn:
        assert t.session_for(conn, course["uid"], row)["exam"]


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
    assert 'href="/teaching" data-tab="teaching"' in page and 'class="tab-btn tab-btn-app active"' in page.split('data-tab="teaching"')[1][:60]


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
        from src.texign import designer
        path = designer.create(conn, "Semester paper", "exam")
        exam = designer.load(conn, path)
        exam["exam"]["variants"] = 35
        designer.save(conn, path, exam)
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
    assert "30% of the grade, thesis" in page and "Semester paper</a> · Exam · 35" in page and "Revision two" in page
    window = client.get(f"/teaching/parts/{saved['uid']}").text
    assert "Semester paper (Exam · 35)" in window and "Revision one" in window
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
    page = client.get("/teaching?view=plans&keyword=communism").text
    assert "Cold War" in page and "Dacia</a>" not in page and 'id="teach-filters"' in page and "Not used yet" in page
    assert client.post(f"/teaching/plans/{p}/duplicate").status_code == 303
    assert "Cold War (copy)" in client.get("/teaching?view=plans").text
    assert client.post(f"/teaching/plans/{p}/delete").status_code == 303
    assert "Cold War</a>" not in client.get("/teaching?view=plans").text


def test_teaching_settings_live_in_the_settings_hub_and_the_old_address_leads_there(client):
    page = client.get("/settings/teaching")
    assert page.status_code == 200 and "School year" in page.text
    assert 'href="/settings/teaching"' in client.get("/settings/modules").text
    moved = client.get("/teaching/settings")
    assert moved.status_code == 307 and moved.headers["location"] == "/settings/teaching"


def test_a_lesson_plans_keywords_show_on_its_property_line_and_save_from_it(client):
    with _conn(client) as conn:
        plan = t.new_plan(conn, "Cold War", tag_names=["History"], keywords=["communism"])
    page = client.get(f"/notebook/{plan}").text
    assert 'data-vi-field="prop:keywords"' in page and "communism" in page
    saved = client.post(f"/notebook/{plan}/field", json={"field": "prop:keywords", "value": "communism, iron curtain"})
    assert saved.status_code == 200
    with _conn(client) as conn:
        assert t.list_plans(conn, keyword="iron curtain")[0]["uid"] == plan


def test_new_worksheets_and_exams_open_in_documents(client):
    for what, kind in (("sheet", "Worksheet"), ("exam", "Exam")):
        made = client.post(f"/teaching/new/{what}")
        assert made.status_code == 303 and made.headers["location"].startswith("/documents/edit?path=Collections/Notes/Documents/New")
    page = client.get("/teaching?view=questions").text
    assert "New worksheet" in page and "New exam from the bank" in page
