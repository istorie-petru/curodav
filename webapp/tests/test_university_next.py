"""GET /api/v1/university/next, the Academic card on Mini's Today, and the permission phones already paired get for it."""

from __future__ import annotations

import json
from datetime import date

import pytest
from starlette.testclient import TestClient

from src import access_tokens, api_service, api_university, db, main, migrations_tokens
from src.api_models.university import UniversityNext


@pytest.fixture()
def conn(tmp_path, monkeypatch, frozen_today):
    monkeypatch.setenv("CC_MODULES", "academic")
    frozen_today(date(2026, 11, 10))  # a Tuesday
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def _semester(conn):
    api_university.save_semester(conn, name="Autumn 2026", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18")
    api_university.save_discipline(conn, name="Biology")


def test_without_a_semester_everything_is_empty(conn):
    assert api_service.university_next(conn) == {"semester": None, "next_class": None, "next_due": None}


def test_it_names_the_next_class_and_whichever_of_exam_and_homework_comes_first(conn):
    _semester(conn)
    api_university.save_class_slot(conn, discipline="Biology", weekday="Wednesday", start="10:00", end="12:00", kind="seminar", room="A2")
    api_university.save_evaluation_way(conn, discipline="Biology", way={"name": "Exam", "weight": "70", "exams": [
        {"title": "Held already", "day": "2026-11-02"}, {"title": "Written", "day": "2026-11-20", "start": "09:00", "end": "11:00"}]})
    found = api_service.university_next(conn)
    assert (found["semester"], found["next_class"]["start"], found["next_class"]["end"], found["next_class"]["room"], found["next_class"]["kind"]) == (
        "Autumn 2026", "2026-11-11T10:00", "2026-11-11T12:00", "A2", "Seminar")
    assert (found["next_due"]["kind"], found["next_due"]["date"], found["next_due"]["start"]) == ("exam", "2026-11-20", "09:00")
    api_university.save_homework(conn, discipline="Biology", title="Essay", due="2026-11-12")
    found = api_service.university_next(conn)
    assert (found["next_due"]["kind"], found["next_due"]["title"], found["next_due"]["date"]) == ("homework", "Essay", "2026-11-12")
    UniversityNext.model_validate_json(json.dumps(found), strict=True, extra="forbid")


def test_a_phone_paired_before_gets_the_permission_and_no_other_token_does(conn):
    old = "read:calendar write:calendar read:notes write:notes write:library read:files write:files read:contacts write:contacts"
    pair = access_tokens.create_personal_token(conn, "Curodav Mini", old)
    secret = next(s for s in pair if access_tokens.check_token(conn, s, "read:calendar"))
    access_tokens.create_personal_token(conn, "Curodav Mini", "read:notes")
    access_tokens.create_personal_token(conn, "Curodav Sound", "read:media")
    for _ in range(2):  # safe to run again
        migrations_tokens.mini_reads_university(conn)
    assert access_tokens.check_token(conn, secret, "read:university") and access_tokens.check_token(conn, secret, "write:university") is None
    kept = {(r["name"], frozenset(r["scopes"].split())) for r in conn.execute("SELECT name, scopes FROM api_tokens")}
    assert kept == {("Curodav Mini", frozenset([*old.split(), "read:university"])), ("Curodav Mini", frozenset(["read:notes"])),
                    ("Curodav Sound", frozenset(["read:media"]))}


def test_a_newly_paired_mini_reads_it_over_http(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_MODULES", "academic")
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "h.sqlite"))
    monkeypatch.setenv("CC_AUTH_USERNAME", "alice")
    monkeypatch.setenv("CC_AUTH_PASSWORD", "s3cret-pass")
    monkeypatch.delenv("CC_SKIP_AUTH", raising=False)
    with TestClient(main.create_app(), base_url="http://testserver") as client:
        with db.connect(tmp_path / "h.sqlite") as c:
            pair = access_tokens.create_app_token(c, "mini")
            secret = next(s for s in pair if access_tokens.check_token(c, s, "read:calendar"))
        answer = client.get("/api/v1/university/next", headers={"Authorization": "Bearer " + secret})
        assert answer.status_code == 200 and set(answer.json()) == {"semester", "next_class", "next_due"}
        assert client.get("/api/v1/university/next").status_code == 401
