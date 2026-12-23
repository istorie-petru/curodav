"""What the Captures tests share: a worker app on a throwaway data folder, a stand-in for the hub that knows a few phone tokens,
accounts signed in through the real sign-in pages, and pictures and videos made on the spot.

The worker is the real one (src/apps/captures/server.py); only the hub is played by FakeHub, so no test needs Curodav running.
"""

from __future__ import annotations

import hashlib
import io
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from src.apps.captures import server
from src.apps.captures.store import Owner, owner_of
from src.apps.kit import accounts, sessions, store as kit_store

API = "/api/v1/captures"
BASE = "http://testserver"
ORIGIN = {"Origin": BASE}
SECRET = "test-secret"
PASSWORD = "a long test password"
ADMIN_TOKEN = "cdv_admin_token"  # the hub's owner's phone: read and write
READ_TOKEN = "cdv_read_token"  # read only


class FakeHub:
    """Answers the worker's questions the way the hub would: GET /api/v1/token for a phone's token, and the OAuth steps."""

    def __init__(self) -> None:
        self.tokens: dict[str, dict[str, Any]] = {ADMIN_TOKEN: {"scopes": ["read:images", "write:images"]}, READ_TOKEN: {"scopes": ["read:images"]}}
        self.revoked: list[str] = []
        self.down = False

    def token(self, bearer: str, client_ip: str = "") -> dict[str, Any] | None:
        from src.apps.kit.hub import HubDown

        if self.down:
            raise HubDown("down")
        return self.tokens.get(bearer)

    def register(self, redirect_uri: str, name: str) -> str:
        return "client-1"

    def exchange(self, client_id: str, redirect_uri: str, code: str, verifier: str) -> str | None:
        return "hub-access" if code == "good" else None

    def profile(self, access: str) -> dict[str, Any] | None:
        return {"name": "István"} if access == "hub-access" else None

    def revoke(self, access: str) -> None:
        self.revoked.append(access)


class Captures:
    """One worker on `data`, with its own hub stand-in; `client()` is a browser, `account()` makes and signs in a person."""

    def __init__(self, data: Path) -> None:
        sessions.reset_limits()
        self.data = data
        self.hub = FakeHub()
        self.app = server.create_app(data, self.hub, SECRET)
        self.db_path = self.app.state.db_path

    def conn(self):
        return kit_store.connect(self.db_path)

    def client(self) -> TestClient:
        return TestClient(self.app, base_url=BASE, headers=ORIGIN)

    def admin(self) -> dict[str, Any]:
        conn = self.conn()
        try:
            return accounts.admin(conn, "István")
        finally:
            conn.close()

    def make(self, username: str, name: str = "", limit: int = 0) -> dict[str, Any]:
        """A person who has finished setup (their password is PASSWORD)."""
        conn = self.conn()
        try:
            made, code = accounts.create(conn, username, name or username.capitalize(), limit)
            accounts.finish_setup(conn, code, PASSWORD)
            return accounts.get(conn, made["id"])
        finally:
            conn.close()

    def signed_in(self, account: dict[str, Any]) -> TestClient:
        """A browser signed in as `account`, holding its page's own token like the page does: the admin through a session made directly (its sign-in goes through the hub), anyone else
        through the sign-in page."""
        browser = self.client()
        if account["admin"]:
            conn = self.conn()
            try:
                raw = sessions.start(conn, account["id"])
            finally:
                conn.close()
            browser.cookies.set(sessions.cookie("captures"), raw, path="/captures")
            return self.with_token(browser)
        answer = browser.post("/captures/signin", data={"username": account["username"], "password": PASSWORD}, follow_redirects=False)
        assert answer.status_code == 303, answer.text
        return self.with_token(browser)

    @staticmethod
    def with_token(browser: TestClient) -> TestClient:
        browser.headers["Authorization"] = "Bearer " + browser.post("/captures/web-token").json()["token"]
        return browser

    def owner(self, account: dict[str, Any]) -> Owner:
        return owner_of(self.data, account)


@pytest.fixture
def cap(tmp_path) -> Captures:
    return Captures(tmp_path / "apps" / "captures")


def bearer(token: str = ADMIN_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def jpeg_bytes(colour: str = "red", taken: str = "2026:05:04 10:20:30", gps: bool = True, size: tuple[int, int] = (120, 80),
               camera: tuple[str, str] = ("Google", "Pixel 8")) -> bytes:
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = camera
    exif[0x8769] = {0x9003: taken}
    if gps:
        exif[0x8825] = {1: "N", 2: (44.0, 26.0, 36.0), 3: "E", 4: (26.0, 6.0, 9.0)}  # Bucharest
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG", exif=exif)
    return out.getvalue()


def jpeg(path: Path, colour: str = "red", taken: str = "2026:05:04 10:20:30", gps: bool = True, camera: tuple[str, str] = ("Google", "Pixel 8")) -> Path:
    path.write_bytes(jpeg_bytes(colour, taken, gps, (80, 60), camera))
    return path


def video(path: Path, created: str = "2026-05-04T08:00:00.000000Z", seconds: int = 1) -> Path:
    done = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=64x48:rate=5", "-metadata", f"creation_time={created}",
                           "-pix_fmt", "yuv420p", str(path)], capture_output=True, check=False)
    if done.returncode != 0:
        pytest.skip("ffmpeg cannot make a test video here")
    return path


def upload(browser: TestClient, data: bytes, name: str = "a.jpg", prefix: str = API, headers: dict[str, str] | None = None) -> dict[str, Any]:
    """Sends a file the way the page and the phone do: start, one chunk, finish."""
    made = browser.post(f"{prefix}/uploads", json={"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}, headers=headers).json()
    if "duplicate" in made:
        return made
    browser.put(f"{prefix}/uploads/{made['id']}", params={"offset": made["received"]}, content=data[made["received"]:], headers=headers)
    return browser.post(f"{prefix}/uploads/{made['id']}/finish", json={}, headers=headers).json()
