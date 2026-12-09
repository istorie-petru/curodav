"""Teaching is read over /api/v1/teaching and the AI connector with read:teaching, and not at all while the module is off."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from src import api_auth, main, mcp_server, module_kit as kit, teaching as t
from tests.test_api_access import _bearer, _conn, _personal_token


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_AUTH_USERNAME", "alice")
    monkeypatch.setenv("CC_AUTH_PASSWORD", "s3cret-pass")
    monkeypatch.setenv("CC_MODULES", "notebook,library,teaching")
    monkeypatch.delenv("CC_SKIP_AUTH", raising=False)
    api_auth.reset_rate_limits()
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as c:
        yield c
    api_auth.reset_rate_limits()


def _class(client):
    with _conn(client) as conn:
        c = t.new_course(conn, "History91A", "9th A", "", "History")
        kit.update(conn, t.school_year(conn)["uid"], {"start": "2026-09-01", "end": "2026-09-30"})
        t.create(conn, "slot", {"weekday": "Monday", "start": "10:00", "end": "11:00"}, parent=c["uid"])
        t.create(conn, "unit", {"title": "Ancient civilisations"}, parent=c["uid"], terms={"keywords": ["rome"]})
        t.add_student(conn, c["uid"], "Andrei Popa")
        plan = t.new_plan(conn, "Cold War overview", tag_names=["History"], keywords=["communism"])
        first = t.lessons(conn, c)[0]["uid"]
        t.link_plan(conn, c["uid"], first, plan)
        t.save_question(conn, {"type": "short", "text": "Who built the Colosseum?", "answer": "Vespasian"}, terms={"keywords": ["rome"]})
        return c["uid"], plan


def test_teaching_needs_its_own_scope(client):
    _class(client)
    assert client.get("/api/v1/teaching", headers=_bearer(_personal_token(client, "read:notes")[1])).status_code == 403
    assert client.get("/api/v1/teaching", headers=_bearer(_personal_token(client, "read:teaching")[1])).status_code == 200


def test_a_class_reads_with_its_lessons_plans_students_and_the_bank(client):
    uid, plan = _class(client)
    h = _bearer(_personal_token(client, "read:teaching")[1])
    over = client.get("/api/v1/teaching", headers=h).json()
    assert [c["title"] for c in over["classes"]] == ["History91A"] and over["plans"] == 1 and over["questions"] == 1
    one = client.get(f"/api/v1/teaching/courses/{uid}?month=2026-09", headers=h).json()
    assert one["course"]["title"] == "History91A" and [u["title"] for u in one["units"]] == ["Ancient civilisations"]
    assert [s["name"] for s in one["students"]] == ["Andrei Popa"] and len([r for r in one["lessons"] if r["kind"] == "class"]) == 4
    assert one["lessons"][0]["plan_items"] == [{"uid": plan, "title": "Cold War overview"}]
    assert client.get(f"/api/v1/teaching/courses/{uid}?month=sept", headers=h).status_code == 422
    assert client.get("/api/v1/teaching/courses/nope", headers=h).status_code == 404
    plans = client.get("/api/v1/teaching/plans?keyword=communism", headers=h).json()["items"]
    assert [(p["title"], p["linked"]) for p in plans] == [("Cold War overview", 1)]
    bank = client.get("/api/v1/teaching/questions?keyword=rome", headers=h).json()["items"]
    assert [q["answer"] for q in bank] == ["Vespasian"]
    assert client.get("/api/v1/teaching/questions?type=nonsense", headers=h).status_code == 422


def test_the_ai_connector_reads_teaching_with_the_scope(client):
    uid, _ = _class(client)
    token = {"uid": "t1", "scopes": "read:teaching"}
    with _conn(client) as conn:
        names = {x["name"] for x in mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, token)["result"]["tools"]}
        assert {"teaching_overview", "get_course", "list_lesson_plans", "list_questions"} <= names
        got = mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_course", "arguments": {"uid": uid}}}, token)
        assert got["result"]["structuredContent"]["course"]["uid"] == uid


def test_teaching_is_gone_while_the_module_is_off(client, monkeypatch):
    _class(client)
    h = _bearer(_personal_token(client, "read:teaching")[1])
    from src import modules
    monkeypatch.setattr(modules, "is_enabled", lambda key: key != "teaching")
    assert client.get("/api/v1/teaching", headers=h).status_code == 404
    with _conn(client) as conn:
        names = {x["name"] for x in mcp_server.handle(conn, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"uid": "t1", "scopes": "read:teaching"})["result"]["tools"]}
        assert "teaching_overview" not in names
