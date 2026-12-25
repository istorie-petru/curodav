"""Time allocations on the web calendar (canon: Calendar, 2026-12-22): made from a slot, opened in their window, changed there,
dragged to other hours or another day, freed for one day of a rule, deleted, and a task ticked inside one."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

import pytest
from starlette.testclient import TestClient

from src import db, main

MONDAY, TUESDAY = "2026-12-21", "2026-12-22"
JSON = {"X-Requested-With": "fetch"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    with TestClient(main.create_app(), follow_redirects=False) as c:
        yield c


def _conn(client):
    return db.connect(client.app.state.settings.db_path, reuse_schema=True)


def _task(client, uid="t1", title="Essay", **extra):
    with _conn(client) as conn:
        db.upsert_task(conn, {"uid": uid, "title": title, "description": "", "status": "active",
                              "created_at": datetime.now(timezone.utc).isoformat(), **extra})


def _rule(client, kind="work", start="09:00", end="12:00", days="Monday,Tuesday"):
    with _conn(client) as conn:
        db.upsert_time_block(conn, {"uid": "r1", "kind": kind, "start_time": start, "end_time": end, "days": days})


def _hours(client, *days):
    with _conn(client) as conn:
        found = db.day_allocations(conn, [date.fromisoformat(d) for d in days])
    return {d: [(i["kind"], i["start"], i["end"], i["from_rule"]) for i in found[d]] for d in days}


def _make(client, kind="work", day=MONDAY, start="14:00", end="16:00"):
    answer = client.post("/calendar/time", data={"kind": kind, "day": day, "start_time": start, "end_time": end}, headers=JSON)
    assert answer.status_code == 201, answer.text
    return answer.json()


def test_a_slot_picked_on_the_calendar_becomes_time_that_opens_and_shows_on_the_plan(client):
    made = _make(client)
    assert made["view_url"] == f"/calendar/time/{made['uid']}"
    assert _hours(client, MONDAY)[MONDAY] == [("work", "14:00", "16:00", False)]
    assert client.get(made["view_url"]).status_code == 200
    page = client.get("/calendar/plan", params={"date_": MONDAY}).text
    drawn = re.search(r'data-url="/calendar/time/%s"[^>]*data-start="([\d:]+)" data-end="([\d:]+)"' % made["uid"], page)
    assert drawn and drawn.groups() == ("14:00", "16:00")


def test_time_with_hours_that_do_not_end_after_they_start_or_an_unknown_kind_is_refused(client):
    for data in ({"kind": "work", "start_time": "16:00", "end_time": "14:00"}, {"kind": "nap", "start_time": "14:00", "end_time": "16:00"},
                 {"kind": "work", "start_time": "25:00", "end_time": "26:00"}):
        assert client.post("/calendar/time", data={"day": MONDAY, **data}, headers=JSON).status_code == 400
    assert client.post("/calendar/time", data={"kind": "work", "day": "not-a-day", "start_time": "14:00", "end_time": "16:00"},
                       headers=JSON).status_code == 404
    assert _hours(client, MONDAY)[MONDAY] == []


def test_the_windows_done_keeps_its_hours_aim_kind_and_tasks(client):
    _task(client)
    _task(client, "t2", "Slides")
    uid = _make(client)["uid"]
    answer = client.post(f"/calendar/time/{uid}/update", headers=JSON, data={
        "kind": "leisure", "start_time": "15:00", "end_time": "17:00", "aim": "  Chapter 2 ", "task_uids": ["t1", "t2"], "tasks_present": "1"})
    assert answer.status_code == 200 and "note" not in answer.json()
    with _conn(client) as conn:
        row = db.get_allocation(conn, uid)
        tasks = [t["uid"] for t in db.allocation_tasks(conn, [uid])[uid]]
    assert (row["kind"], row["start_time"], row["end_time"], row["aim"]) == ("leisure", "15:00", "17:00", "Chapter 2")
    assert tasks == ["t1", "t2"]
    client.post(f"/calendar/time/{uid}/update", headers=JSON, data={"start_time": "15:00", "end_time": "17:00", "aim": "Chapter 2"})
    with _conn(client) as conn:  # a Done without the task list leaves the tasks
        assert [t["uid"] for t in db.allocation_tasks(conn, [uid])[uid]] == ["t1", "t2"]
    assert client.post(f"/calendar/time/{uid}/update", headers=JSON, data={"start_time": "17:00", "end_time": "15:00"}).status_code == 400


def test_one_day_of_a_rule_changed_in_its_window_keeps_the_rules_kind_and_the_other_days(client):
    _rule(client)
    answer = client.post(f"/calendar/time/rule/r1/{MONDAY}/update", headers=JSON,
                         data={"kind": "leisure", "start_time": "10:00", "end_time": "12:00", "aim": "Proofs"})
    assert answer.json()["note"] == "Changed for this day only"
    assert answer.json()["note_window"]["url"] == "/settings/time-blocks/r1/edit"
    assert _hours(client, MONDAY, TUESDAY) == {MONDAY: [("work", "10:00", "12:00", True)], TUESDAY: [("work", "09:00", "12:00", True)]}
    assert client.get(f"/calendar/time/rule/r1/{MONDAY}").status_code == 200
    with _conn(client) as conn:
        assert db.list_time_blocks(conn)[0]["start_time"] == "09:00"


def test_a_drag_moves_time_to_other_hours_or_another_day(client):
    uid = _make(client)["uid"]
    assert client.post(f"/calendar/time/{uid}/move", headers=JSON, data={"to_day": TUESDAY, "start_time": "08:00", "end_time": "09:30"}).json()["uid"] == uid
    assert _hours(client, MONDAY, TUESDAY) == {MONDAY: [], TUESDAY: [("work", "08:00", "09:30", False)]}


def test_a_rule_day_dragged_to_another_day_frees_its_day_and_takes_its_aim_and_tasks_along(client):
    _task(client)
    _rule(client, days="Monday")
    client.post(f"/calendar/time/rule/r1/{MONDAY}/update", headers=JSON,
                data={"start_time": "09:00", "end_time": "12:00", "aim": "Proofs", "task_uids": ["t1"], "tasks_present": "1"})
    moved = client.post(f"/calendar/time/rule/r1/{MONDAY}/move", headers=JSON,
                        data={"to_day": TUESDAY, "start_time": "13:00", "end_time": "15:00"}).json()["uid"]
    assert _hours(client, MONDAY, TUESDAY) == {MONDAY: [], TUESDAY: [("work", "13:00", "15:00", False)]}
    with _conn(client) as conn:
        assert db.get_allocation(conn, moved)["aim"] == "Proofs"
        assert [t["uid"] for t in db.allocation_tasks(conn, [moved])[moved]] == ["t1"]


def test_freeing_a_rule_day_or_deleting_time_takes_only_that_away(client):
    _rule(client)
    uid = _make(client, kind="leisure", day=TUESDAY, start="18:00", end="19:00")["uid"]
    assert client.post(f"/calendar/time/rule/r1/{MONDAY}/clear", headers=JSON).status_code == 200
    assert client.post(f"/calendar/time/{uid}/delete", headers=JSON).status_code == 200
    assert _hours(client, MONDAY, TUESDAY) == {MONDAY: [], TUESDAY: [("work", "09:00", "12:00", True)]}
    with _conn(client) as conn:  # a rule day deleted from its own address is freed, the rule stays
        rule_day = db.rule_day_uid(conn, "r1", TUESDAY)
    client.post(f"/calendar/time/{rule_day}/delete", headers=JSON)
    assert _hours(client, TUESDAY)[TUESDAY] == []
    with _conn(client) as conn:
        assert len(db.list_time_blocks(conn)) == 1


def test_what_does_not_exist_is_not_found(client):
    for url in ("/calendar/time/nope", f"/calendar/time/rule/nope/{MONDAY}", "/calendar/time/rule/r1/not-a-day"):
        assert client.get(url).status_code == 404
    assert client.post("/calendar/time/nope/delete", headers=JSON).status_code == 404
    assert client.post("/calendar/time/nope/move", headers=JSON, data={"to_day": MONDAY, "start_time": "08:00", "end_time": "09:00"}).status_code == 404
    assert client.post("/calendar/time/tick", headers=JSON, data={"task_uid": "nope", "done": "1"}).status_code == 404


def test_a_task_ticked_inside_time_is_done_and_unticked_is_open_again(client):
    _task(client)
    assert client.post("/calendar/time/tick", headers=JSON, data={"task_uid": "t1", "done": "1"}).json()["done"] is True
    with _conn(client) as conn:
        assert db.get_task(conn, "t1")["status"] == "done"
    assert client.post("/calendar/time/tick", headers=JSON, data={"task_uid": "t1", "done": ""}).json()["done"] is False
    with _conn(client) as conn:
        assert db.get_task(conn, "t1")["status"] == "active"


def test_new_time_starts_on_the_day_given_with_the_hours_and_title_brought_along(client):
    page = client.get("/calendar/time/new", params={"day": TUESDAY, "start": "10:00", "end": "11:30", "kind": "sleep", "title": "Nap"})
    assert page.status_code == 200
    assert f'value="{TUESDAY}"' in page.text and 'value="10:00"' in page.text and 'value="11:30"' in page.text
    assert client.get("/calendar/time/new", params={"day": "never"}).status_code == 404
