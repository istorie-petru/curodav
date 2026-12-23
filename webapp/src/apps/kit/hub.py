"""An app worker's only way to the hub: its /api/v1 and its OAuth endpoints, at CURODAV_HUB_URL.

`token` asks the hub what a phone's bearer token may do (GET /api/v1/token), remembered for CACHE_SECONDS so a page of pictures
costs one question. "Sign in with Curodav" is a normal OAuth client of the hub (`register`, `exchange`): the hub's consent page sits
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
    def __init__(self, base: str, transport: httpx.BaseTransport | None = None):
        self.base = base.rstrip("/")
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

    def revoke(self, access: str) -> None:
        self._request("DELETE", "/api/v1/token", headers={"Authorization": f"Bearer {access}"})
