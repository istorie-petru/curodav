"""The Captures worker: `python -m src.apps.captures.server`, started by the hub (module_workers) with its data folder, port and secret.

It migrates captures.sqlite, then serves the web pages, the phone's /api/v1/captures routes, Settings and the hub's internal calls.
A quiet loop looks at every account's folder for pictures added by Syncthing or by hand every SCAN_MINUTES, drops unfinished uploads
older than a week, and keeps a daily copy of the database in backups/ (the newest KEEP_BACKUPS). It also starts or stops the AI
worker (ai/runner.py) to match the installed models and the admin's switch.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from pathlib import Path

from fastapi import FastAPI

from ... import clock
from ...log import get_logger
from ..kit import accounts, store as kit_store, worker
from ..kit.hub import Hub
from . import api, immich, index, internal, links, schema, settings_web, upload, videos, web
from .ai import client as ai_client
from .store import owner_of

logger = get_logger(__name__)
TITLE = "Curodav Captures"
SCAN_MINUTES = 15
KEEP_BACKUPS = 14
HERE = Path(__file__).resolve().parent


def prepare(db_path: Path) -> None:
    conn = kit_store.connect(db_path)
    try:
        kit_store.migrate(conn, schema.SERIES)
    finally:
        conn.close()


def create_app(data: Path, hub: Hub, secret: str) -> FastAPI:
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    app = worker.build("captures", TITLE, data, HERE / "templates", hub, secret)
    prepare(app.state.db_path)
    for module in (internal, settings_web, api, web):  # settings before web: web has /captures/{uid} pages
        app.include_router(module.router)
    return app


def backup(db_path: Path, folder: Path, day: str) -> Path | None:
    """One copy a day, with SQLite's backup API; the oldest past KEEP_BACKUPS go."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"captures-{day}.sqlite"
    if target.exists():
        return None
    source, copy = sqlite3.connect(db_path), sqlite3.connect(target)
    try:
        source.backup(copy)
    finally:
        copy.close()
        source.close()
    for old in sorted(folder.glob("captures-*.sqlite"))[:-KEEP_BACKUPS]:
        old.unlink(missing_ok=True)
    return target


def care(data: Path, db_path: Path, hub: Hub | None = None) -> None:
    """One round of the quiet loop: each account's folder looked at, stale uploads gone, the admin's links sent to the hub, a backup."""
    conn = kit_store.connect(db_path)
    try:
        for account in accounts.listing(conn):
            if account["disabled"] or not account["set_up"]:
                continue
            try:
                index.scan(conn, owner_of(data, account))
            except Exception:
                logger.exception("Looking at %s's folder failed", account["username"])
        upload.discard_stale(conn, data)
        if hub is not None:
            try:
                links.sync(conn, hub)
            except Exception:
                logger.exception("Sending Captures' links to the hub failed")
    finally:
        conn.close()
    ai_client.ensure(data, db_path)
    backup(db_path, data / "backups", clock.now().date().isoformat())


def _loop(data: Path, db_path: Path, hub: Hub) -> None:
    time.sleep(30)
    while True:
        try:
            care(data, db_path, hub)
        except Exception:
            logger.exception("The Captures care round failed")
        time.sleep(SCAN_MINUTES * 60)


def main() -> None:
    data, port, secret, hub_url = worker.environment()
    app = create_app(data, Hub(hub_url, app_token=os.environ.get("CURODAV_APP_TOKEN", "")), secret)
    ai_client.ensure(data, app.state.db_path)
    threading.Thread(target=_loop, args=(data, app.state.db_path, app.state.hub), daemon=True).start()
    threading.Thread(target=videos.loop, args=(data, app.state.db_path), daemon=True, name="captures-videos").start()
    threading.Thread(target=immich.loop, args=(data, app.state.db_path), daemon=True, name="captures-immich").start()
    worker.serve(app, port)


if __name__ == "__main__":
    main()
