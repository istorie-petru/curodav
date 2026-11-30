"""Settings lists that hold objects: each item's view is its form, and a save from it answers where the item now lives."""

import pytest
from fastapi.testclient import TestClient

from src import modules

FETCH = {"X-Requested-With": "fetch"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    monkeypatch.setattr(modules, "is_enabled", lambda key: True)
    from src.main import create_app

    with TestClient(create_app(), base_url="http://localhost", client=("127.0.0.1", 50000)) as c:
        yield c


def _made(client, url, data, view_marker="data-view-form"):
    resp = client.post(url, data=data, headers=FETCH)
    assert resp.status_code in (200, 201), resp.text
    body = resp.json()
    view = client.get(body["view_url"])
    assert view.status_code == 200 and view_marker in view.text
    return body


def test_holiday_is_made_and_saved_from_its_view(client):
    body = _made(client, "/settings/holidays", {"label": "Winter break", "date_from": "2026-12-22", "date_to": "2026-12-31"})
    again = client.post(body["save_url"], data={"label": "Winter", "date_from": "2026-12-22", "date_to": "2027-01-06"}, headers=FETCH)
    assert again.json()["uid"] == body["uid"]
    assert "Winter" in client.get(body["view_url"]).text


def test_time_block_refuses_an_end_before_its_start(client):
    assert client.post("/settings/time-blocks", data={"kind": "sleep", "start_time": "08:00", "end_time": "07:00"}, headers=FETCH).status_code == 400
    _made(client, "/settings/time-blocks", {"kind": "sleep", "start_time": "00:00", "end_time": "07:00", "days": ["Mon"]})


def test_notebook_field_needs_a_display_tag(client):
    assert client.post("/settings/notebook", data={"label": " ", "type": "text"}, headers=FETCH).status_code == 422
    _made(client, "/settings/notebook", {"label": "Mood", "type": "text"})


def test_entry_type_rename_carries_its_key_into_the_form(client):
    first = _made(client, "/settings/notebook/entry-kinds", {"original": "", "name": "Place", "field_new": ["Country"]})
    renamed = _made(client, "/settings/notebook/entry-kinds", {"original": "Place", "name": "Places", "field_new": ["Country"]})
    assert first["form_values"] == {"original": "Place"} and renamed["form_values"] == {"original": "Places"}
    page = client.get("/settings/notebook?view=entry-types").text
    assert "name=Places" in page and "name=Place\"" not in page


def test_subject_criterion_and_account_type_answer_their_keys(client):
    assert _made(client, "/settings/notebook/entry-subjects", {"original": "", "name": "History"})["form_values"] == {"original": "History"}
    crit = _made(client, "/settings/library/criteria", {"name": "Plot", "weight": "1", "uid": ""})
    assert crit["form_values"] == {"uid": crit["uid"]}
    kind = _made(client, "/settings/accounts/type", {"key": "", "name": "Router"})
    assert kind["form_values"] == {"key": kind["uid"]}


def test_semester_asks_before_its_class_end_removes_classes(client, monkeypatch):
    from src import university_plan as up

    body = _made(client, "/settings/academic/semester", {"name": "Autumn", "uid": "", "start_date": "2026-10-01", "end_date": "2027-01-31",
                                                         "class_end_date": "2027-01-20"})
    monkeypatch.setattr(up, "plan_class_end", lambda conn, uid, end: {"removed": 3, "removed_with_text": 1, "added": 0})
    data = {"name": "Autumn", "uid": body["uid"], "start_date": "2026-10-01", "end_date": "2027-01-31", "class_end_date": "2027-01-10"}
    ask = client.post("/settings/academic/semester", data=data, headers=FETCH)
    assert ask.status_code == 409 and ask.json()["confirm_field"] == "confirm_class_end"
    assert client.post("/settings/academic/semester", data={**data, "confirm_class_end": "1"}, headers=FETCH).status_code == 200
