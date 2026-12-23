"""Every change made through MCP or the API can be undone, exactly, and an undo refuses to overwrite later changes unless forced."""

from __future__ import annotations

import json
from datetime import date

import pytest

from src import api_history, api_service, db, mcp_server, university, university_plan as up
from src.api_write import EditError

assert university

TOKEN = {"uid": "t1", "scopes": "read write:notes write:library write:university"}


@pytest.fixture()
def conn(tmp_path, monkeypatch, frozen_today):
    monkeypatch.setenv("CC_MODULES", "academic")
    frozen_today(date(2026, 9, 20))
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def _call(conn, tool, **arguments):
    reply = mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}, TOKEN)
    result = reply.get("error") or reply["result"]
    assert not result.get("isError"), result
    return result["structuredContent"]


def _latest(conn):
    return api_history.list_changes(conn)[0]


def _snapshot_of_everything(conn):
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND (name LIKE 'university%' OR name IN "
                                         "('events', 'tasks', 'event_series', 'object_tags', 'object_labels', 'citations', 'notebook_documents'))")]
    out = {}
    for t in tables:
        rows = [dict(r) for r in conn.execute(f"SELECT * FROM {t}")]
        for r in rows:
            r.pop("updated_at", None)
            r.pop("completed_at", None)
        out[t] = sorted(json.dumps(r, sort_keys=True, default=str) for r in rows)
    return out


def _semester_with_biology(conn):
    _call(conn, "academic_save_semester", name="Autumn 2026", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18")
    _call(conn, "academic_save_discipline", name="Biology")


def test_a_note_edit_is_undone_and_the_undo_can_be_undone(conn):
    created = _call(conn, "create_note", title="Kant", markdown="First line")
    note = api_service.get_note(conn, created["uid"])
    _call(conn, "rename_note", uid=created["uid"], revision=note["revision"], title="Kant on duty")
    api_history.undo(conn, _latest(conn)["uid"])
    assert api_service.get_note(conn, created["uid"])["title"] == "Kant"
    api_history.undo(conn, _latest(conn)["uid"])
    assert api_service.get_note(conn, created["uid"])["title"] == "Kant on duty"


def test_undoing_a_new_note_removes_it(conn):
    created = _call(conn, "create_note", title="Scratch")
    api_history.undo(conn, _latest(conn)["uid"])
    assert db.get_notebook_document(conn, created["uid"]) is None


def test_a_library_change_is_undone_with_its_ratings(conn):
    uid = _call(conn, "plack_save_item", entry={"type": "film", "title": "Stalker"})["uid"]
    _call(conn, "plack_set_tracking", uid=uid, status="finished", rating=5)
    api_history.undo(conn, _latest(conn)["uid"])
    assert api_service.get_citation(conn, uid)["media"]["status"] is None


def test_replacing_exams_is_undone_with_their_events_and_tasks(conn):
    _semester_with_biology(conn)
    _call(conn, "academic_save_class_slot", discipline="Biology", weekday="Monday", start="10:00", end="12:00")
    _call(conn, "academic_save_evaluation", discipline="Biology",
          way={"name": "Exam", "weight": "100", "exams": [{"title": "Written", "day": "2027-01-20", "start": "09:00", "end": "11:00"}]})
    before = _snapshot_of_everything(conn)
    way = api_service.get_discipline(conn, "Biology")["evaluation"][0]
    _call(conn, "academic_save_evaluation", discipline="Biology", way={"id": way["id"], "name": "Exam", "weight": "100", "exams": []})
    assert api_service.get_discipline(conn, "Biology")["exams"] == []
    api_history.undo(conn, _latest(conn)["uid"])
    assert _snapshot_of_everything(conn) == before


def test_a_rebuilt_timetable_is_undone_exactly(conn):
    _semester_with_biology(conn)
    series = _call(conn, "academic_save_class_slot", discipline="Biology", weekday="Monday", start="10:00", end="12:00")["series_uid"]
    before = _snapshot_of_everything(conn)
    _call(conn, "academic_save_class_slot", discipline="Biology", weekday="Tuesday", start="14:00", end="16:00", series_uid=series)
    api_history.undo(conn, _latest(conn)["uid"])
    assert _snapshot_of_everything(conn) == before


def test_undo_refuses_to_overwrite_a_later_change_unless_forced(conn):
    _semester_with_biology(conn)
    _call(conn, "academic_set_course_sheet", discipline="Biology", fields={"credits": "5"})
    change = _latest(conn)["uid"]
    sem = up.current_semester(conn)
    up.save_sheet(conn, sem["uid"], "Biology", {"credits": "6"})
    with pytest.raises(EditError) as err:
        api_history.undo(conn, change)
    assert err.value.code == "conflict"
    api_history.undo(conn, change, force=True)
    assert up.get_sheet(conn, sem["uid"], "Biology")["values"]["credits"] == ""


def test_a_renamed_discipline_is_renamed_back(conn):
    _semester_with_biology(conn)
    _call(conn, "academic_save_discipline", name="Botany", old_name="Biology")
    api_history.undo(conn, _latest(conn)["uid"])
    names = [d["name"] for d in up.disciplines(conn, up.current_semester(conn))]
    assert "Biology" in names and "Botany" not in names


def test_a_new_discipline_with_details_asks_to_undo_the_details_first(conn):
    _semester_with_biology(conn)
    added = api_history.list_changes(conn)[0]["uid"]
    _call(conn, "academic_save_class_slot", discipline="Biology", weekday="Monday", start="10:00", end="12:00")
    with pytest.raises(EditError) as err:
        api_history.undo(conn, added, force=True)
    assert "first" in str(err.value)


def test_changes_older_than_a_week_are_dropped(conn, frozen_today):
    _call(conn, "create_note", title="Old")
    frozen_today(date(2026, 9, 30))
    _call(conn, "create_note", title="New")
    assert [c["summary"] for c in api_history.list_changes(conn)] == ["Created note New"]


def test_a_discipline_snapshot_reads_its_classes_in_a_few_queries(conn):
    from src import perf

    _semester_with_biology(conn)
    _call(conn, "academic_save_class_slot", discipline="Biology", weekday="Monday", start="10:00", end="12:00")
    sem = up.current_semester(conn)
    stats = {"queries": 0, "db_ms": 0.0}
    token = perf.request_stats.set(stats)
    try:
        snap = api_history.take(conn, "discipline", [sem["uid"], "Biology"])
    finally:
        perf.request_stats.reset(token)
    assert len(snap["events"]) > 5  # a class every week of the term
    assert snap["events"] == [db.get_event(conn, e["uid"]) for e in snap["events"]]
    assert stats["queries"] < 20  # was several queries for each class


def test_exam_items_are_known_in_one_query_and_get_their_menu(conn):
    from src import university_context

    _semester_with_biology(conn)
    _call(conn, "academic_save_evaluation", discipline="Biology",
          way={"name": "Exam", "weight": "100", "exams": [{"title": "Written", "day": "2027-01-20", "start": "09:00", "end": "11:00"}]})
    known = university_context.exam_item_uids(conn)
    uid, kind = (next(iter(known["event"])), "event") if known["event"] else (next(iter(known["task"])), "task")
    assert university_context.menu_for(conn, kind, uid)
    assert university_context.menu_for(conn, kind, "not-an-exam") == []


def test_every_discipline_read_at_once_is_the_snapshot_of_each(conn):
    """A backup's window reads all disciplines at once (api_history.disciplines); each must be exactly what take() reads alone."""
    _semester_with_biology(conn)
    _call(conn, "academic_save_discipline", name="Chemistry")
    for name, day in (("Biology", "Monday"), ("Chemistry", "Tuesday")):
        _call(conn, "academic_save_class_slot", discipline=name, weekday=day, start="10:00", end="12:00")
        _call(conn, "academic_save_evaluation", discipline=name,
              way={"name": "Exam", "weight": "100", "exams": [{"title": "Written", "day": "2027-01-20", "start": "09:00", "end": "11:00"}]})
    db.upsert_task(conn, {"uid": "loose", "title": "Read ch. 2", "description": "", "status": "active", "created_at": "x", "updated_at": "x"})
    conn.execute("INSERT INTO object_labels (object_type, object_id, label_name) VALUES ('task', 'loose', 'biology'), ('contact', 'c1', 'BIOLOGY')")
    conn.commit()
    keys = sorted({(r[0], r[1]) for r in conn.execute("SELECT semester_uid, discipline_tag FROM university_slots")}) + [("nowhere", "Nothing")]
    at_once = api_history.disciplines(conn, keys)
    for key in keys:
        alone = api_history.take(conn, "discipline", list(key))
        assert json.dumps(at_once[key], sort_keys=True, default=str) == json.dumps(alone, sort_keys=True, default=str)
    assert at_once[keys[0]]["tables"]["teacher_tags"] and any(t["uid"] == "loose" for t in at_once[keys[0]]["tasks"])
