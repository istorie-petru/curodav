"""How a test speaks as one of the web apps: the token its page asks for, sent with every request after it."""

from __future__ import annotations

V1 = "/api/v1/media"


def as_web_app(client, app: str):
    """The same client holding `app`'s own token, as its page does (static/api/curodav-api.js)."""
    got = client.post(f"/web-token/{app}", headers={"Origin": "http://testserver"})
    assert got.status_code == 200, got.text
    client.headers["Authorization"] = "Bearer " + got.json()["token"]
    return client
