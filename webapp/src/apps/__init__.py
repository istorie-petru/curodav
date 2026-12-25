"""Apps that run beside the hub as worker processes of their own (canon: 23. Spheres and the ecosystem).

An app has a name, the paths the hub forwards to it (Captures: /captures and /api/v1/captures), a data folder of its own
(`<data>/apps/<name>/`), a port on 127.0.0.1 and a secret the hub sends on its own calls (search, counts). The worker is started
by `module_workers` while the app's module is on, and reaches the hub only through /api/v1 at CURODAV_HUB_URL, with a token of
its own (CURODAV_APP_TOKEN): made new by every hub process, kept only in memory on both sides, holding the app's own area and good
only for the hub contract (its links, the changes feed, spaces and tags; `app_token_reaches`).
The worker's own code lives in `src/apps/<name>/`; the sign-in, sessions and store it shares with the other apps in `src/apps/kit/`.
"""

from __future__ import annotations

import hmac
import os
import secrets
import socket
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import config, modules
from ..log import get_logger

logger = get_logger(__name__)
WEBAPP = Path(__file__).resolve().parents[2]
SECRET_HEADER = "x-curodav-hub"  # the hub's own calls to a worker carry the app's secret in this header
TOKEN_PREFIX = "cdva_"  # a worker's own token for the hub's /api/v1, never stored


@dataclass(frozen=True)
class App:
    name: str  # also its folder under apps/ and its cookie, cdv_<name>
    module: str  # the module switch it follows
    paths: tuple[str, ...]  # path prefixes the hub forwards, each with what is below it
    entry: str  # the Python module the worker runs
    waiting: Callable[[Path], str] = field(default=lambda db_path: "")  # a message while the app cannot serve yet (data still in the hub)


APPS: dict[str, App] = {}
_ports: dict[str, int] = {}
_secrets: dict[str, str] = {}
_tokens: dict[str, str] = {}


def register(app: App) -> App:
    APPS[app.name] = app
    modules.register_worker(modules.Worker(app.module, (sys.executable, "-m", app.entry), cwd=str(WEBAPP), prepare=lambda: worker_env(app.name)))
    return app


def data_dir(db_path: Path | str, name: str) -> Path:
    return Path(db_path).parent / "apps" / name


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def port(name: str) -> int:
    """CURODAV_<NAME>_PORT when set, else a free port picked once for this hub process."""
    if name not in _ports:
        named = os.environ.get(f"CURODAV_{name.upper()}_PORT", "").strip()
        _ports[name] = int(named) if named.isdigit() else _free_port()
    return _ports[name]


def secret(name: str) -> str:
    """A new secret for every hub process: the worker it starts learns it from its environment."""
    return _secrets.setdefault(name, secrets.token_urlsafe(32))


def app_token(name: str) -> str:
    """The worker's token for the hub's /api/v1, new for every hub process: the worker learns it from its environment."""
    return _tokens.setdefault(name, f"{TOKEN_PREFIX}{name}_{secrets.token_urlsafe(32)}")


def token_of(secret: str) -> dict[str, Any] | None:
    """The token a worker's secret stands for, as api_auth uses it: the app's own area to read and write, nothing else."""
    from .. import hub_links

    name = secret.removeprefix(TOKEN_PREFIX).partition("_")[0]
    held = _tokens.get(name)
    if not held or not hmac.compare_digest(held, secret) or name not in hub_links.APPS:
        return None
    area = hub_links.APPS[name]
    return {"uid": f"app:{name}", "kind": "app", "client_id": name, "name": name.capitalize(), "scopes": f"read:{area} write:{area}"}


# What a worker's token may reach: the hub contract, and only its own links.
_CONTRACT = ("/api/v1/changes", "/api/v1/spaces", "/api/v1/tags")


def app_token_reaches(token: dict[str, Any], path: str) -> bool:
    name = token.get("client_id")
    own = f"/api/v1/app-links/{name}"
    return path in _CONTRACT or path == own or path.startswith(own + "/") or path == f"/api/v1/app-notifications/{name}"


def hub_url() -> str:
    """Where a worker reaches the hub's /api/v1 and /oauth: CURODAV_HUB_URL, else this machine on CURODAV_PORT (8000)."""
    named = os.environ.get("CURODAV_HUB_URL", "").strip().rstrip("/")
    return named or f"http://127.0.0.1:{os.environ.get('CURODAV_PORT', '').strip() or 8000}"


def worker_env(name: str) -> dict[str, str]:
    settings = config.load_settings()
    return {"CURODAV_APP_DATA": str(data_dir(settings.db_path, name)), "CURODAV_APP_PORT": str(port(name)),
            "CURODAV_APP_SECRET": secret(name), "CURODAV_APP_TOKEN": app_token(name), "CURODAV_HUB_URL": hub_url()}


def app_for(path: str) -> App | None:
    for app in APPS.values():
        if any(path == p or path.startswith(p + "/") for p in app.paths):
            return app
    return None


def call(name: str, method: str, path: str, timeout: float = 5.0, **kwargs):
    """The hub's own request to a worker (search, counts, a scan), signed with the app's secret. None when it does not answer."""
    import httpx

    try:
        answer = httpx.request(method, f"http://127.0.0.1:{port(name)}{path}", headers={SECRET_HEADER: secret(name)}, timeout=timeout, **kwargs)
    except httpx.HTTPError:
        return None
    return answer if answer.status_code < 400 else None
