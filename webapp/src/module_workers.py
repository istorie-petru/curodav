"""Starts the workers that enabled modules declare, stops them with the app, and runs a module's own work with a timeout and an output limit.

A worker is a separate process owned by Curodav (a heavy tool such as a map renderer or a music scanner). It is started when its module is on and
terminated when the app stops or the module is turned off. `run_limited` is the shared helper each module uses for its own work, so a bad job
cannot hang the app or fill the disk. What a worker logs goes into Curodav's own log (log.relay).
"""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import IO

from . import modules
from .log import PIPE, get_logger, relay

logger = get_logger(__name__)

_running: dict[str, subprocess.Popen] = {}


def start(key: str) -> bool:
    worker = modules.WORKERS.get(key)
    if worker is None or not modules.is_enabled(key) or is_running(key):
        return False
    try:
        env = {**os.environ, PIPE: "1", **dict(worker.env), **(worker.prepare() if worker.prepare else {})}
        _running[key] = subprocess.Popen(list(worker.command), cwd=worker.cwd or None, env=env,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except OSError:
        logger.exception("Worker of module %s did not start", key)
        return False
    threading.Thread(target=_listen, args=(key, _running[key].stderr), daemon=True, name=f"log-{key}").start()
    return True


def _listen(key: str, stderr: IO[bytes]) -> None:
    """Puts what a worker writes to its log in Curodav's own, until the worker ends."""
    with stderr:
        for line in stderr:
            relay(key, line.decode("utf-8", "replace"))


def stop(key: str) -> None:
    process = _running.pop(key, None)
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def is_running(key: str) -> bool:
    process = _running.get(key)
    return process is not None and process.poll() is None


def start_enabled() -> None:
    for key in modules.WORKERS:
        start(key)


def stop_all() -> None:
    for key in list(_running):
        stop(key)


def sync(key: str) -> None:
    """Brings a module's worker in line with its switch, called after the module is turned on or off."""
    (start if modules.is_enabled(key) else stop)(key)


def run_limited(command: list[str], cwd: str | Path | None = None, timeout: float = 300, max_output: int = 1_000_000,
                log_path: str | Path | None = None, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Runs a command to the end. Returns (exit code, output); the output is cut at `max_output` bytes and a command past `timeout` seconds is killed (code -1).
    `env` is added to the app's own environment."""
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              env={**os.environ, **env} if env else None)
        code, raw = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired as exc:
        code, raw = -1, (exc.stdout or b"") + (exc.stderr or b"") + b"\ntimed out"
    text = raw[:max_output].decode("utf-8", "replace")
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text(text, encoding="utf-8")
    return code, text


# ---------------------------------------------------------------- services beside Curodav

# Separate programs, such as Pineart or Jellyfin, that run in the same machine or container and that Curodav starts, stops and watches.
# They are defined only in a file on the server (CC_SERVICES_FILE, default services.toml next to the database), never from the web page,
# so a browser session can start or stop a known service but never run a new command. Each entry:
#
#   [pineart]
#   title = "Pineart"
#   command = ["/srv/pineart/run.sh"]
#   cwd = "/srv/pineart"
#   url = "https://art.example.org"        where people open it (its own domain)
#   health = "http://127.0.0.1:8100/api/health"
#   autostart = true

import time
import tomllib
import urllib.request


def services_file(db_path: str | Path) -> Path:
    return Path(os.environ.get("CC_SERVICES_FILE") or Path(db_path).parent / "services.toml")


def load_services(db_path: str | Path) -> dict[str, dict]:
    path = services_file(db_path)
    if not path.is_file():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        logger.exception("Could not read %s", path)
        return {}
    out = {}
    for key, spec in data.items():
        command = spec.get("command") if isinstance(spec, dict) else None
        if isinstance(command, list) and command and all(isinstance(c, str) for c in command):
            out[key] = {"key": key, "title": str(spec.get("title") or key), "command": command, "cwd": str(spec.get("cwd") or ""),
                        "url": str(spec.get("url") or ""), "health": str(spec.get("health") or ""), "autostart": bool(spec.get("autostart"))}
    return out


_services: dict[str, subprocess.Popen] = {}
_started: dict[str, float] = {}


def _log_path(db_path: str | Path, key: str) -> Path:
    folder = Path(db_path).parent / "services"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{key}.log"


def start_service(db_path: str | Path, key: str) -> bool:
    spec = load_services(db_path).get(key)
    if spec is None or service_running(key):
        return False
    log = open(_log_path(db_path, key), "ab")
    try:
        _services[key] = subprocess.Popen(spec["command"], cwd=spec["cwd"] or None, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                          start_new_session=True)
    except OSError:
        logger.exception("Service %s did not start", key)
        return False
    finally:
        log.close()
    _started[key] = time.time()
    return True


def stop_service(key: str) -> None:
    process = _services.pop(key, None)
    _started.pop(key, None)
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def service_running(key: str) -> bool:
    process = _services.get(key)
    return process is not None and process.poll() is None


def _healthy(url: str) -> bool | None:
    if not url:
        return None
    try:
        with urllib.request.urlopen(url, timeout=2) as resp:  # noqa: S310 (a loopback address the server's own file names)
            return 200 <= resp.status < 400
    except Exception:
        return False


def services_status(db_path: str | Path) -> list[dict]:
    """Each defined service with whether Curodav runs it, whether its health address answers, its uptime and the end of its log."""
    out = []
    for key, spec in load_services(db_path).items():
        running = service_running(key)
        log = _log_path(db_path, key)
        tail = ""
        if log.is_file():
            tail = log.read_bytes()[-2000:].decode("utf-8", "replace")
        exited = _services.get(key).poll() if key in _services else None
        out.append({**spec, "running": running, "healthy": _healthy(spec["health"]) if running else None, "exit_code": exited,
                    "uptime": int(time.time() - _started[key]) if running and key in _started else 0, "log": tail})
    return out


def start_autostart_services(db_path: str | Path) -> None:
    for key, spec in load_services(db_path).items():
        if spec["autostart"]:
            start_service(db_path, key)


def stop_all_services() -> None:
    for key in list(_services):
        stop_service(key)


# ---------------------------------------------------------------- keeping them alive

_backoffs: dict[str, "supervise.Backoff"] = {}


def _revive(name: str, start_again, tell) -> None:
    from . import supervise

    backoff = _backoffs.setdefault(name, supervise.Backoff())
    if not backoff.ready():
        return
    logger.warning("%s stopped by itself; starting it again", name)
    if start_again():
        backoff.succeeded()
        return
    if backoff.failed() == supervise.TELL_AFTER:
        tell()


def supervise_all(db_path: str | Path) -> None:
    """Called every minute: a worker or service that died by itself (not stopped on purpose, which forgets it) is started again,
    waiting longer after each failed try, and the bell says so after three; their log files are kept short."""
    from . import supervise

    def tell(title: str) -> None:
        from . import db, notifications

        with db.connect(db_path, reuse_schema=True) as conn:
            notifications.problem(conn, f"{title} stopped and does not start again", "See Settings, Logs", key=f"service-down:{title}")

    for key, process in list(_running.items()):
        if process.poll() is None:
            _backoffs.pop(f"worker:{key}", None)
            continue
        if not modules.is_enabled(key):
            _running.pop(key, None)
            continue
        _revive(f"worker:{key}", lambda key=key: start(key), lambda key=key: tell(f"The {key} worker"))
    specs = load_services(db_path)
    for key, process in list(_services.items()):
        supervise.cap_log(_log_path(db_path, key))
        if process.poll() is None:
            _backoffs.pop(f"service:{key}", None)
            continue
        if key not in specs:
            _services.pop(key, None)
            continue
        _revive(f"service:{key}", lambda key=key: start_service(db_path, key), lambda key=key: tell(specs[key]["title"]))
