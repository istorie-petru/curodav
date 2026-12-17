"""The Teaching module: courses with their syllabus and calendar, the question bank rules, worksheet designs, lesson plans as notes and the export."""

import io
import zipfile

import pytest

from src import db, module_kit as kit, teaching as t


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "t.sqlite") as c:
        yield c


def _class(conn, title="History91A"):
    c = t.new_course(conn, title, "9th A, Maths and informatics", "", "History")
    t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00", "room": "12"}, parent=c["uid"])
    t.create(conn, "slot", {"weekday": "Wednesday", "start": "12:00", "end": "13:00", "weeks": "odd weeks"}, parent=c["uid"])
    return c


def test_a_class_is_standalone_with_its_own_school_year_and_its_tag_made_in_the_teaching_space(conn):
    c = t.new_course(conn, "History91A", "9th A", "Maths and informatics", "History")
    from src import tags
    assert tags.get_tag(conn, "History")["space"] == "Teaching"
    assert [x["title"] for x in t.courses(conn)] == ["History91A"] and t.new_course(conn, "History91A")["title"] == "History91A 2"
    year = t.school_year(conn)
    assert year["start"].endswith("-09-01") and t.school_year(conn)["uid"] == year["uid"]
    s = t.add_student(conn, c["uid"], "Andrei Popa")
    assert s["class_name"] == "9th A" and t.courses(conn)[0]["students"] == 1
    with pytest.raises(t.TeachingError):
        t.add_student(conn, "nope", "x")


def test_the_timetable_makes_numbered_lessons_and_a_month_calendar_links_plans_and_exams(conn):
    c = _class(conn)
    year = t.school_year(conn)
    kit.update(conn, year["uid"], {"start": "2026-09-01", "end": "2026-09-30"})
    rows = t.lessons(conn, c)
    mondays = [r for r in rows if r["start"] == "10:00"]
    assert [r["date"] for r in mondays] == ["2026-09-07", "2026-09-14", "2026-09-21", "2026-09-28"]
    assert [r["date"] for r in rows if r["start"] == "12:00"] == ["2026-09-09", "2026-09-23"] and [r["number"] for r in rows] == list(range(1, 7))
    plan = t.new_plan(conn, "Cold War overview", tag_names=["History"])
    t.create(conn, "evaluation", {"title": "Test", "date": "2026-09-21", "start": "10:00"}, parent=c["uid"])
    month = t.month_rows(conn, c, "2026-09")
    assert [r["kind"] for r in month].count("exam") == 1 and month[0]["plan_items"] == []
    first = rows[0]["uid"]
    t.link_plan(conn, c["uid"], first, plan)
    t.link_plan(conn, c["uid"], first, plan)
    assert t.month_rows(conn, c, "2026-09")[0]["plan_items"] == [{"uid": plan, "title": "Cold War overview"}]
    t.set_row_field(conn, c["uid"], first, "note", "Bring the map")
    assert t.month_rows(conn, c, "2026-09")[0]["session"]["note"] == "Bring the map"
    with pytest.raises(t.TeachingError):
        t.set_row_field(conn, c["uid"], first, "date", "x")
    card = t.courses(conn)[0]
    assert card["lessons"] == 6 and card["planned"] == 1
    t.unlink_plan(conn, c["uid"], first, plan)
    assert t.courses(conn)[0]["planned"] == 0
    t.create(conn, "unit", {"title": "Ancient civilisations"}, parent=c["uid"], terms={"keywords": ["rome", "greece"]})
    assert t.course_view(conn, c["uid"], "2026-09")["units"][0]["terms"]["keywords"] == ["greece", "rome"]


def test_a_lesson_plan_is_a_plain_note_from_the_template_and_any_note_of_a_class_can_be_linked(conn):
    t.new_course(conn, "History91A", "9th A", "", "History")
    a = t.new_plan(conn, "Cold War overview", tag_names=["History"])
    other = t.new_plan(conn, "Debate: the Iron Curtain", tag_names=["Debate"])
    doc = db.get_notebook_document(conn, a)
    assert doc["note_type"] == "" and "Risks" in doc["content_json"] and "Activity" in doc["content_json"]
    assert not [p for p in doc.get("properties") or [] if p["key"] == "keywords"]
    from src import notes_files
    assert not notes_files.path_of(conn, a).startswith("Collections/Notes/Teaching/Lesson plans")  # a note like any other, in no fixed folder
    assert [p["uid"] for p in t.list_plans(conn)] == [a]  # a class's tag offers it to the class's lessons
    assert [p["uid"] for p in t.list_plans(conn, tag="debate")] == []
    assert [p["uid"] for p in t.list_plans(conn, q="overview")] == [a]
    assert conn.execute("SELECT COUNT(*) FROM notebook_documents WHERE is_template = 1 AND title = 'Lesson plan'").fetchone()[0] == 1


def test_old_lesson_plans_become_plain_notes_with_their_keywords_as_tags(conn):
    import json as _json
    import uuid as _uuid
    from src import notes_files, tags
    c = t.new_course(conn, "History91A", "9th A", "", "History")
    t.ensure_tag(conn, "History")
    tags.add_tag(conn, "Elsewhere", "Personal") if db.get_group(conn, "Personal") else None
    uid = str(_uuid.uuid4())
    db.upsert_notebook_document(conn, {"uid": uid, "title": "Old plan", "content_json": _json.dumps({"blocks": []}), "document_type": "full", "note_type": t.PLAN_TYPE,
                                       "created_at": "2026-12-01T10:00:00", "updated_at": "2026-12-01T10:00:00", "tags": ["History"],
                                       "properties": [{"key": "keywords", "value": "communism, cold war"}]})
    tags.record(conn, "notebook", uid, ["History"])
    conn.commit()
    t.create(conn, "evaluation", {"title": "Test", "plans": [uid]}, parent=c["uid"])
    notes_files.sync(conn)
    before = notes_files.path_of(conn, uid)
    assert before and "keywords" in (notes_files.files_tree.root_for(conn) / before).read_text()
    assert t.plans_to_notes(conn) == 1 and t.plans_to_notes(conn) == 0
    doc = db.get_notebook_document(conn, uid)
    assert doc["note_type"] == "" and not [p for p in doc.get("properties") or [] if p["key"] == "keywords"]
    assert sorted(tags.tags_for_object(conn, "notebook", uid), key=str.casefold) == ["cold war", "communism", "History"]
    assert {tags.get_tag(conn, w)["space"] for w in ("communism", "cold war")} == {"Teaching"}
    notes_files.sync(conn)
    assert notes_files.path_of(conn, uid) == before  # the file stays where it was
    text = (notes_files.files_tree.root_for(conn) / before).read_text()
    assert "keywords" not in text and "Lesson plan" not in text.split("---")[1] and "communism" in text
    assert [p["uid"] for p in t.list_plans(conn)] == [uid]  # still linked by the examination


def test_questions_are_checked_by_type(conn):
    with pytest.raises(t.TeachingError) as e:
        t.save_question(conn, {"type": "choice", "text": "Q?", "options": [{"text": "a", "correct": True}]})
    assert e.value.field == "options"
    with pytest.raises(t.TeachingError):
        t.save_question(conn, {"type": "choice", "text": "Q?", "options": [{"text": "a"}, {"text": "b"}]})
    with pytest.raises(t.TeachingError):
        t.save_question(conn, {"type": "truefalse", "text": "S", "answer": "maybe"})
    q = t.save_question(conn, {"type": "choice", "text": "Capital?", "options": [{"text": "Roma", "correct": True}, {"text": "Atena"}]}, terms={"keywords": ["rome"]})
    assert q["options"][0]["correct"] and q["terms"]["keywords"] == ["rome"]


def test_a_question_left_under_an_old_text_becomes_its_own_with_the_texts_keywords(conn):
    text = t.save_question(conn, {"type": "text", "text": "A source about the Dacians."}, terms={"keywords": ["dacia"], "tags": ["History"]})
    old = kit.create(conn, "teaching", "question", {"type": "short", "text": "Who wrote it?"}, parent=text["uid"])
    rows = t.bank_overview(conn)
    assert sorted(r["uid"] for r in rows) == sorted([text["uid"], old["uid"]])
    moved = kit.get(conn, old["uid"])
    assert moved["parent"] == "" and moved["terms"]["keywords"] == ["dacia"] and moved["terms"]["tags"] == ["History"]
    assert t.detach_text_questions(conn) == 0


def _bank(conn, n=40):
    for i in range(n):
        t.save_question(conn, {"type": "choice", "text": f"Q{i}", "options": [{"text": "a", "correct": True}, {"text": "b"}]}, terms={"keywords": ["greece", ["easy", "hard"][i % 2]]})


def test_a_worksheet_design_edits_by_block_and_reports_what_the_bank_is_missing(conn):
    _bank(conn, 10)
    exam = t.create(conn, "exam", {"title": "Test", "variants": 3, "overlap": "none"})
    t.add_block(conn, exam["uid"], "choice")
    block = kit.get(conn, exam["uid"])["blocks"][0]
    t.change_block(conn, exam["uid"], block["id"], {"count": 6, "keywords": ["greece"], "split": [{"keyword": "easy", "percent": 50}, {"keyword": "hard", "percent": 50}]})
    exam = kit.get(conn, exam["uid"])
    summary = t.block_summary(exam["blocks"][0], t.question_bank(conn))
    assert [(r["need"], r["available"]) for r in summary["rows"]] == [(3, 5), (3, 5)]
    assert t.preview_shortages(conn, exam["uid"], 3, "none") == [{"block": 1, "keyword": "easy", "needed": 9, "available": 5, "missing": 4}, {"block": 1, "keyword": "hard", "needed": 9, "available": 5, "missing": 4}]
    with pytest.raises(t.TeachingError):
        t.change_block(conn, exam["uid"], block["id"], {"type": "nonsense"})
    t.add_block(conn, exam["uid"], "short")
    t.move_block(conn, exam["uid"], kit.get(conn, exam["uid"])["blocks"][1]["id"], -1)
    assert [b["type"] for b in kit.get(conn, exam["uid"])["blocks"]] == ["short", "choice"]


def test_an_export_is_a_zip_of_pdfs_and_moves_the_worksheet_to_printed(conn):
    _bank(conn, 40)
    exam = t.create(conn, "exam", {"title": "Test", "variants": 3})
    t.add_block(conn, exam["uid"], "choice")
    t.change_block(conn, exam["uid"], kit.get(conn, exam["uid"])["blocks"][0]["id"], {"count": 5, "keywords": ["greece"]})
    data, name, shortages = t.export_exam(conn, exam["uid"], variants=3, overlap="none", single=False, duplex=True, answers=True, scores=True)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert name == "Test.zip" and "Test - Alpaca 1 - worksheet.pdf" in names and "Test - Cobalt 3 - scoresheet.pdf" in names and shortages == []
    assert kit.get(conn, exam["uid"])["stage"] == "printed"
    with pytest.raises(t.TeachingError):
        t.generate(conn, t.create(conn, "exam", {"title": "Empty"})["uid"])


def test_the_course_pack_and_the_module_export_exclude_students(conn):
    c = _class(conn)
    t.create(conn, "unit", {"title": "Rome"}, parent=c["uid"], terms={"keywords": ["empire"]})
    t.add_student(conn, c["uid"], "Andrei Popa")
    pack, name = t.course_pack(conn, c["uid"])
    assert pack.startswith(b"%PDF") and name == "History91A - course pack.pdf" and b"Andrei" not in pack
    z = zipfile.ZipFile(io.BytesIO(kit.export_zip(conn, "teaching")))
    assert "History91A - course pack.pdf" in z.namelist() and "student.json" in z.namelist()


def _events(conn):
    return sorted((e["start_at"], e["title"], e.get("location") or "") for e in db.list_events(conn))


def test_a_lesson_hour_becomes_calendar_events_that_follow_the_hour_the_class_and_the_school_year(conn):
    year = t.school_year(conn)
    kit.update(conn, year["uid"], {"start": "2026-09-01", "end": "2026-09-30"})
    c = t.new_course(conn, "History91A", "9th A", "", "History")
    slot = t.save_part(conn, c["uid"], "slot", "", {"weekday": "Monday", "start": "10:00", "end": "11:00", "room": "12", "weeks": "every week"})
    assert _events(conn) == [(f"2026-09-{d:02d}T10:00", "History91A", "12") for d in (7, 14, 21, 28)]
    assert slot["series_uid"] and all(e["tags"] for e in db.list_events(conn))
    t.save_part(conn, c["uid"], "slot", slot["uid"], {"weekday": "Wednesday", "start": "12:00", "end": "13:00", "room": "", "weeks": "odd weeks"})
    assert [e[0] for e in _events(conn)] == ["2026-09-09T12:00", "2026-09-23T12:00"]
    t.save_part(conn, c["uid"], "course", c["uid"], {"title": "History92B"})
    assert {e[1] for e in _events(conn)} == {"History92B"}
    kit.update(conn, year["uid"], {"end": "2026-09-15"})
    t.sync_course_events(conn)
    assert [e[0] for e in _events(conn)] == ["2026-09-09T12:00"]
    t.delete_record(conn, slot["uid"])
    assert _events(conn) == []


def test_hours_made_before_events_existed_get_them_and_deleting_the_class_removes_them(conn):
    year = t.school_year(conn)
    kit.update(conn, year["uid"], {"start": "2026-09-01", "end": "2026-09-30"})
    c = _class(conn)
    assert _events(conn) == []
    t.ensure_slot_events(conn)
    assert len(_events(conn)) == 6
    t.ensure_slot_events(conn)
    assert len(_events(conn)) == 6
    t.delete_record(conn, c["uid"])
    assert _events(conn) == []
