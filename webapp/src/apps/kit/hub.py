"""An app worker's only way to the hub: its /api/v1 and its OAuth endpoints, at CURODAV_HUB_URL.

`token` asks the hub what a phone's bearer token may do (GET /api/v1/token), remembered for CACHE_SECONDS so a page of pictures
costs one question. `keep_links` sends the app's links with the worker's own token (CURODAV_APP_TOKEN, src/apps/__init__.py).
"Sign in with Curodav" is a normal OAuth client of the hub (`register`, `exchange`): the hub's consent page sits
behind its own login, so only the hub's owner can approve, and the token is ended again at once (`revoke`).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import hashlib
import threading
import time
from typing import Any

import httpx

CACHE_SECONDS = 60


class HubDown(RuntimeError):
    """The hub did not answer."""


class Hub:
    def __init__(self, base: str, transport: httpx.BaseTransport | None = None, app_token: str = ""):
        self.base = base.rstrip("/")
        self.app_token = app_token  # the worker's own token for the hub contract (CURODAV_APP_TOKEN); "" when the hub gave none
        self.transport = transport
        self._known: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._lock = threading.Lock()

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            with httpx.Client(base_url=self.base, transport=self.transport, timeout=10) as client:
                return client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise HubDown(str(exc)) from None

    def token(self, bearer: str, client_ip: str = "") -> dict[str, Any] | None:
        """`{scopes: [...], ...}` for a token the hub accepts, else None."""
        key = hashlib.sha256(bearer.encode()).hexdigest()
        now = time.monotonic()
        with self._lock:
            hit = self._known.get(key)
            if hit and now - hit[0] < CACHE_SECONDS:
                return hit[1]
        headers = {"Authorization": f"Bearer {bearer}"}
        if client_ip:
            headers["X-Forwarded-For"] = client_ip
        answer = self._request("GET", "/api/v1/token", headers=headers)
        if answer.status_code == 429:
            raise HubDown("the hub refuses this address for a while")
        found = answer.json() if answer.status_code == 200 else None
        with self._lock:
            if len(self._known) > 1000:
                self._known.clear()
            self._known[key] = (now, found)
        return found

    def register(self, redirect_uri: str, name: str) -> str:
        answer = self._request("POST", "/oauth/register", json={"client_name": name, "redirect_uris": [redirect_uri], "token_endpoint_auth_method": "none"})
        if answer.status_code != 201:
            raise HubDown(answer.json().get("error_description", "The hub refused the registration"))
        return answer.json()["client_id"]

    def exchange(self, client_id: str, redirect_uri: str, code: str, verifier: str) -> str | None:
        answer = self._request("POST", "/oauth/token", data={"grant_type": "authorization_code", "client_id": client_id, "redirect_uri": redirect_uri,
                                                             "code": code, "code_verifier": verifier})
        return answer.json().get("access_token") if answer.status_code == 200 else None

    def profile(self, access: str) -> dict[str, Any]:
        answer = self._request("GET", "/api/v1/profile", headers={"Authorization": f"Bearer {access}"})
        return answer.json() if answer.status_code == 200 else {}

    def picture(self, access: str, kind: str) -> tuple[bytes, str] | None:
        """The profile's `avatar` or `banner` and its media type, or None when there is none (kit/look.py keeps a copy)."""
        answer = self._request("GET", f"/api/v1/profile/{kind}", headers={"Authorization": f"Bearer {access}"})
        if answer.status_code != 200:
            return None
        return answer.content, answer.headers.get("content-type", "").split(";")[0].strip()

    def apps(self, access: str) -> list[dict[str, Any]]:
        """The hub's "All apps" groups (GET /api/v1/apps), [] when the hub has none to give (kit/look.py keeps a copy)."""
        answer = self._request("GET", "/api/v1/apps", headers={"Authorization": f"Bearer {access}"})
        groups = answer.json().get("groups") if answer.status_code == 200 else None
        return groups if isinstance(groups, list) else []

    def revoke(self, access: str) -> None:
        self._request("DELETE", "/api/v1/token", headers={"Authorization": f"Bearer {access}"})

    # ------------------------------------------------------------ the hub contract, with the worker's own token

    def keep_links(self, app: str, items: list[dict[str, Any]], gone: list[dict[str, str]]) -> dict[str, Any]:
        """Sends one batch of the app's links (POST /api/v1/app-links/<app>/batch): `{kept, gone, refused}`. HubDown when the hub
        does not answer or refuses the batch as a whole, so the caller tries again on its next round."""
        if not self.app_token:
            raise HubDown("the hub gave this worker no token")
        answer = self._request("POST", f"/api/v1/app-links/{app}/batch", json={"items": items, "gone": gone},
                               headers={"Authorization": f"Bearer {self.app_token}"})
        if answer.status_code != 200:
            raise HubDown(f"the hub refused the links: {answer.status_code}")
        return answer.json()

    def notify(self, app: str, key: str, kind: str, title: str, body: str = "", url: str = "") -> bool:
        """A bell notification in the hub (POST /api/v1/app-notifications/<app>): True when it was new. HubDown when it was not
        stored, so the caller may tell it again later (the key keeps it to one)."""
        if not self.app_token:
            raise HubDown("the hub gave this worker no token")
        answer = self._request("POST", f"/api/v1/app-notifications/{app}", json={"key": key, "kind": kind, "title": title, "body": body, "url": url},
                               headers={"Authorization": f"Bearer {self.app_token}"})
        if answer.status_code != 200:
            raise HubDown(f"the hub refused the notification: {answer.status_code}")
        return bool(answer.json().get("told"))
