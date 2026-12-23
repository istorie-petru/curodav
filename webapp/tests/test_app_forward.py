"""The hub's side of an app beside it: its paths go to the worker with only the app's own cookies and an address the hub sets
(src/apps/forward.py), the hub answers while the app waits for its split or its worker is down, and the worker asks the hub what a
phone's token may do (GET and DELETE /api/v1/token)."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from src import apps, modules
from src.apps.forward import AppForwardMiddleware
from tests.test_api_access import _bearer, _personal_token, app_client  # noqa: F401


def _worker() -> FastAPI:
    """A stand-in worker that answers with what it was sent."""
    worker = FastAPI()

    @worker.api_route("/demo/{rest:path}", methods=["GET", "POST"])
    async def echo(request: Request, rest: str):
        return {"path": request.url.path, "query": request.url.query, "cookie": request.headers.get("cookie", ""),
                "secret": request.headers.get(apps.SECRET_HEADER, ""), "forwarded": request.headers.get("x-forwarded-for", ""),
                "host": request.headers.get("host", ""), "body": (await request.body()).decode()}

    return worker


@pytest.fixture
def hub(monkeypatch):
    waiting = {"note": ""}
    monkeypatch.setitem(apps.APPS, "demo", apps.App("demo", "demo", ("/demo",), "x", waiting=lambda _db: waiting["note"]))
    monkeypatch.setattr(modules, "is_enabled", lambda key: key == "demo")
    front = FastAPI()

    @front.get("/hub")
    def own():
        return {"hub": True}

    worker = {"app": _worker()}
    front.add_middleware(AppForwardMiddleware, transport=lambda _app: httpx.ASGITransport(app=worker["app"]) if worker["app"] else None,
                         db_path=lambda: "x")
    client = TestClient(front, base_url="http://photos.example")
    client.waiting, client.worker = waiting, worker
    return client


def test_the_apps_paths_go_to_its_worker_and_the_rest_stays_with_the_hub(hub):
    assert hub.get("/hub").json() == {"hub": True}
    answer = hub.post("/demo/a/b?x=1", content=b"payload", headers={"Cookie": "curodav_session=hub; cdv_demo=mine; cdv_demo_oauth=n; cdv_media_demo=files; cdv_media_sound=other",
                                                                     apps.SECRET_HEADER: "forged", "X-Forwarded-For": "6.6.6.6"}).json()
    assert answer["path"] == "/demo/a/b" and answer["query"] == "x=1" and answer["body"] == "payload"
    assert answer["cookie"] == "cdv_demo=mine; cdv_demo_oauth=n; cdv_media_demo=files", "the hub's own cookies never reach the app"
    assert answer["secret"] == "", "a client cannot send the hub's secret"
    assert answer["forwarded"] == "testclient" and answer["host"] == "photos.example", "the hub sets the address, not the client"
    assert hub.get("/demoX").status_code == 404, "only the app's paths and what is below them"


def test_while_the_app_waits_or_its_worker_is_down_the_hub_answers(hub):
    hub.waiting["note"] = "Run the split"
    page = hub.get("/demo/x", headers={"Accept": "text/html"})
    assert page.status_code == 503 and "Run the split" in page.text
    hub.waiting["note"] = ""
    hub.worker["app"] = None  # no transport: the real port, where nothing listens
    down = hub.get("/demo/x", headers={"Accept": "application/json"})
    assert down.status_code == 503 and down.json()["error"] == "unavailable"


def test_a_token_tells_what_it_may_do_and_can_end_itself(app_client):
    _uid, secret = _personal_token(app_client, "read:images write:images")
    info = app_client.get("/api/v1/token", headers=_bearer(secret)).json()
    assert info["scopes"] == ["read:images", "write:images"] and info["kind"] == "personal"
    assert app_client.get("/api/v1/token", headers=_bearer("cdv_nonsense")).status_code == 401
    assert app_client.delete("/api/v1/token", headers=_bearer(secret)).json() == {"ok": True}
    assert app_client.get("/api/v1/token", headers=_bearer(secret)).status_code == 401, "an ended token is refused"


def test_the_captures_paths_are_forwarded_before_the_hubs_sign_in(app_client, monkeypatch):
    """On a server whose pictures are still in the hub, Captures' paths answer with the note to run the split, signed in or not."""
    from src import captures as hub_captures

    monkeypatch.setenv("CC_MODULES", "library,captures")
    monkeypatch.setattr(hub_captures, "state", lambda _db: "waiting")
    page = app_client.get("/captures", headers={"Accept": "text/html"})
    assert page.status_code == 503 and "curodav-ctl apps split captures" in page.text
    assert app_client.get("/api/v1/captures").json()["error"] == "unavailable"
