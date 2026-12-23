"""The contract of /api/v1: every route is typed, the committed document and the clients written from it are up to date, and only
someone signed in can read any of it."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from starlette.testclient import TestClient

from src import api_contract, api_reference, main
from src.api_models import bodies

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.core


def _generator():
    spec = importlib.util.spec_from_file_location("build_api_clients", ROOT / "scripts" / "build_api_clients.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def document():
    return api_contract.document()


def _routes(routes):
    for route in routes:
        if isinstance(route, APIRoute):
            yield route
        elif inner := getattr(route, "original_router", None) or getattr(route, "router", None):
            yield from _routes(inner.routes)


def test_every_route_of_the_api_promises_an_answer(document):
    untyped = []
    for path, ways in document["paths"].items():
        for method, spec in ways.items():
            good = next(r for s, r in sorted(spec["responses"].items()) if s.startswith("2"))
            if any("json" in kind and not c.get("schema") for kind, c in good.get("content", {}).items()):
                untyped.append(f"{method.upper()} {path}")
    assert not untyped, f"a route under /api/v1 needs response_model= (or **binary(...) or **nothing(), src/api_contract.py): {untyped}"


def _sent(document):
    for path, ways in document["paths"].items():
        for method, spec in ways.items():
            for kind, content in spec.get("requestBody", {}).get("content", {}).items():
                yield f"{method.upper()} {path}", kind, content["schema"]


def test_every_call_that_sends_json_names_what_it_takes(document):
    untyped = [call for call, kind, schema in _sent(document) if kind == "application/json" and "$ref" not in schema]
    assert not untyped, f"a JSON body under /api/v1 is `body: takes(...Body)` (src/api_contract.py): {untyped}"
    text = json.dumps(document)
    assert api_contract.SHAPE not in text
    # A model that is sent is never also an answer: phones read answers leniently and send bodies exactly.
    answers = {m for ways in document["paths"].values() for spec in ways.values() for m in re.findall(r"schemas/(\w+)", json.dumps(spec["responses"]))}
    assert not {m for m in answers if m.endswith("Body")}


def test_every_route_has_a_short_name_of_its_own(document):
    names = [spec["operationId"] for ways in document["paths"].values() for spec in ways.values()]
    assert len(names) == len(set(names)) and not [n for n in names if not re.fullmatch(r"[a-z][A-Za-z0-9]*", n)]


def test_two_models_never_share_a_name(document):
    # FastAPI then writes the module into both names, and so would every client.
    assert not [name for name in document["components"]["schemas"] if "__" in name]


def test_the_contract_holds_every_api_route_the_server_has(document, tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    app = main.create_app()
    served = {route.path for route in _routes(app.routes) if route.path.startswith("/api/v1/")}
    assert served and not {re.sub(r":\w+}", "}", p) for p in served} - set(document["paths"])


def test_the_committed_document_and_clients_are_up_to_date():
    # The phones' client is checked only where the Android repository is beside this one.
    behind = _generator().stale()
    assert not behind, f"run scripts/build_api_clients.py: {behind}"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    monkeypatch.setenv("CC_AUTH_USERNAME", "alice")
    monkeypatch.setenv("CC_AUTH_PASSWORD", "s3cret-pass")
    monkeypatch.delenv("CC_SKIP_AUTH", raising=False)
    with TestClient(main.create_app(), base_url="http://testserver", follow_redirects=False) as c:
        yield c


def test_nobody_reads_the_contract_without_signing_in(client):
    for path in ("/docs", "/redoc", "/openapi.json", "/settings/connections/api", "/settings/connections/api/tasks", "/settings/connections/openapi.json"):
        answer = client.get(path)
        assert answer.status_code in (302, 303, 307, 401, 404) and "listTasks" not in answer.text, path
    assert client.get("/api/v1/openapi.json").status_code == 401


def test_the_reference_shows_every_area_and_what_a_call_answers(client):
    client.post("/login", data={"username": "alice", "password": "s3cret-pass", "next": "/"}, headers={"Origin": "http://testserver"})
    index = client.get("/settings/connections/api").text
    for key in api_reference.areas():
        assert f"/settings/connections/api/{key}" in index
        assert client.get(f"/settings/connections/api/{key}").status_code == 200, key
    tasks = client.get("/settings/connections/api/tasks").text
    assert 'id="listTasks"' in tasks and "title: text" in tasks
    assert client.get("/settings/connections/api/nothing").status_code == 303
    assert json.loads(client.get("/settings/connections/openapi.json").text)["paths"]["/api/v1/tasks"]
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


# ---------------------------------------------------------------- what a call sends

@pytest.fixture
def odd(monkeypatch):
    """A small server with one call that takes a note, and a handler that trusts its body."""
    from fastapi import FastAPI

    monkeypatch.delenv(api_contract.STRICT, raising=False)
    router = api_contract.router()

    @router.post("/odd", response_model=api_contract.Ok, operation_id="odd")
    def odd(body: api_contract.takes(bodies.NoteSourcesBody)):
        if body.get("fail"):
            raise RuntimeError("the server's own fault")
        return {"ok": len([s.upper() for s in body["sources"]]) >= 0}

    app = FastAPI()
    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def test_a_body_that_cannot_be_used_is_refused_with_a_reason_and_logged(odd, caplog):
    for sent, about in (({}, "sources"), ({"sources": [1]}, "sources.0"), ([], "body")):
        got = odd.post("/api/v1/odd", json=sent)
        assert got.status_code == 422 and got.json()["detail"]["error"] == "invalid" and about in got.json()["detail"]["message"], sent
    assert odd.post("/api/v1/odd", content=b"{", headers={"Content-Type": "application/json"}).json()["detail"]["error"] == "invalid"
    assert any(r.levelname == "WARNING" and "KeyError on a body" in r.getMessage() for r in caplog.records)


def test_a_body_with_more_in_it_is_taken_and_a_fault_of_the_server_stays_one(odd):
    assert odd.post("/api/v1/odd", json={"sources": ["a"], "newer": 1}).json() == {"ok": True}
    assert odd.post("/api/v1/odd", json={"sources": ["a"], "fail": True}).status_code == 500


def test_in_the_tests_a_body_its_model_does_not_describe_is_an_error(odd, monkeypatch):
    monkeypatch.setenv(api_contract.STRICT, "1")
    assert odd.post("/api/v1/odd", json={"sources": ["a"]}).status_code == 200
    assert odd.post("/api/v1/odd", json={"sources": ["a"], "newer": 1}).status_code == 500


def _kotlin():
    spec = importlib.util.spec_from_file_location("build_api_kotlin", ROOT / "scripts" / "build_api_kotlin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_phones_client_has_no_model_named_like_a_kotlin_type_of_its_own(document):
    """Kotlin has its own Nothing, Unit and Any: a model of the same name hid them in the generated client."""
    assert not {"Nothing", "Unit", "Any"} & set(document["components"]["schemas"])
    assert "EmptyAnswer" in document["components"]["schemas"]


def test_a_field_older_callers_fill_with_text_is_a_number_for_the_phones_and_still_takes_text(document):
    kt = _kotlin()
    schemas = document["components"]["schemas"]
    rating = schemas["MediaMarkBody"]["properties"]["rating"]
    year = schemas["MusicRulesBody"]["properties"]["year_from"]
    assert kt.kind(rating, sends=True) == "Double?" and kt.kind(year, sends=True) == "Long?"
    assert kt.kind(schemas["LinkBody"]["properties"]["keywords"], sends=True) == "List<String>?"
    assert kt.kind(schemas["SongTagsBody"]["properties"]["date"], sends=True) == "String?"  # a date stays text
    from src.api_models import bodies_media

    assert bodies_media.MusicRulesBody(year_from="1990").year_from == "1990"  # what older phones send is still taken
    assert bodies_media.MusicRulesBody(year_from=1990).year_from == 1990


def test_a_note_block_answers_with_its_id_where_it_has_one(document):
    from src.api_models import notes

    assert "id" in document["components"]["schemas"]["NoteBlock"]["properties"]
    assert notes.NoteBlock(type="paragraph", data={}, id="p1").id == "p1" and notes.NoteBlock(type="paragraph", data={}).id == ""
