"""The promise: nothing of the user's is reached without signing in. Every address of the app is asked for with no session and no
token; the few that may answer are written down here with their reason, so a new open one fails until someone adds it on purpose."""

from __future__ import annotations

import re

import pytest
from starlette.routing import Mount, WebSocketRoute

from src import auth, module_apps, modules  # noqa: F401  (module_apps declares the modules)
from tests.route_walk import every_route

PUBLIC = {
    ("GET", "/health"): "says only that the app runs, and its version",
    ("GET", "/login"): "the sign-in page",
    ("POST", "/login"): "the password",
    ("GET", "/login/code"): "the second step; without the password it sends back to /login",
    ("POST", "/login/code"): "the second step; without the password it sends back to /login",
    ("GET", "/.well-known/oauth-protected-resource"): "OAuth discovery (RFC 9728): addresses only",
    ("GET", "/.well-known/oauth-protected-resource/mcp"): "OAuth discovery (RFC 9728): addresses only",
    ("GET", "/.well-known/oauth-authorization-server"): "OAuth discovery (RFC 8414): addresses only",
    ("POST", "/oauth/register"): "an app introduces itself (RFC 7591); it gets nothing until the user approves it",
    ("POST", "/oauth/token"): "a code or refresh token is exchanged; without one it is an error",
}


@pytest.fixture
def every_module(monkeypatch):
    """Every module on, so no route hides behind one that is off."""
    monkeypatch.setenv("CC_MODULES", ",".join(modules.MODULES))


def _address(path: str) -> str:
    return re.sub(r"\{\w+(:\w+)?\}", "1", path)


def _refused(path: str, answer) -> bool:
    if answer.status_code in (302, 303):
        return answer.headers.get("location", "").startswith("/login")
    return answer.status_code in (401, 403)


def test_every_address_asks_for_a_session_or_a_token(every_module, app):
    walked = every_route(app.app)
    assert len(walked) > 900, "the walk reaches the routes inside included routers"
    opened = []
    for method, path in walked:
        if (method, path) in PUBLIC:
            continue
        answer = app.request(method, _address(path))
        if not _refused(path, answer):
            opened.append((method, path, answer.status_code))
    assert not opened, f"{opened} open without signing in; close it, or add it to PUBLIC with its reason"


def test_every_api_address_asks_for_a_token_even_from_a_signed_in_browser(every_module, app):
    from tests.trust.conftest import sign_in

    sign_in(app)
    walked = [(m, p) for m, p in every_route(app.app) if p.startswith(auth.API_PREFIX)]
    assert len(walked) > 200
    opened = [(m, p, code) for m, p in walked if (code := app.request(m, _address(p)).status_code) != 401]
    assert opened == []


def test_a_token_that_is_not_real_opens_nothing(every_module, app):
    from src import api_auth

    opened = []
    for method, path in every_route(app.app):
        if path.startswith(auth.API_PREFIX):
            api_auth.reset_rate_limits()
            answer = app.request(method, _address(path), headers={"Authorization": "Bearer cdv_made_up"})
            if answer.status_code != 401:
                opened.append((method, path, answer.status_code))
    assert opened == []


def test_no_public_address_is_listed_that_is_gone(every_module, app):
    assert set(PUBLIC) - set(every_route(app.app)) == set()


def test_nothing_is_shared_with_someone_without_an_account(app):
    """Nothing under Curodav is ever shared by a link that works without an account (István 2026-12-20)."""
    assert [p for _, p in every_route(app.app) if p.startswith("/public/")] == []


def test_the_only_folder_served_whole_is_static(app):
    """A mounted app or a websocket is outside the walk above, so a new one has to be looked at here."""
    odd = [r.path for r in app.app.routes if isinstance(r, (Mount, WebSocketRoute))]
    assert odd == ["/static"]
