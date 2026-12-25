"""How the outside services Curodav looks things up in (Open Library, MusicBrainz, TMDB, lrclib...) have been answering.

A server left alone for a year sees services change: a key is revoked, an address moves, a service closes. Each lookup tells
`record` whether the service answered; the nightly care rings the bell once for a service that has failed for DOWN_DAYS with no
answer since, so a lookup that quietly finds nothing is not taken for "there is nothing". Kept in outside.json beside the database
(written when a service changes from answering to failing or back, and at most every few minutes otherwise), not in the database.
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import clock

DOWN_DAYS = 7
SAVE_EVERY_SECONDS = 600
FILE_NAME = "outside.json"

_lock = threading.Lock()
_state: dict[str, dict[str, Any]] | None = None
_saved_at = 0.0
_folder: Path | None = None  # set by the app's start (bind); until then nothing is written, so a test never writes beside real data


def bind(folder: Path) -> None:
    global _folder, _state
    with _lock:
        _folder, _state = Path(folder), None


def _path() -> Path | None:
    return _folder / FILE_NAME if _folder is not None else None


def _load() -> dict[str, dict[str, Any]]:
    global _state
    if _state is None:
        try:
            path = _path()
            if path is None:
                raise OSError("not bound")
            data = json.loads(path.read_text(encoding="utf-8"))
            _state = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            _state = {}
    return _state


def _save(force: bool) -> None:
    global _saved_at
    if not force and time.monotonic() - _saved_at < SAVE_EVERY_SECONDS:
        return
    _saved_at = time.monotonic()
    path = _path()
    if path is None:
        return
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(_state, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def counts_as_down(status: int | None) -> bool:
    """No answer, the service's own trouble, or a refusal (a key revoked, an address gone). A 404 for one item, or being asked to
    slow down, says the service works."""
    return status is None or status >= 500 or status in (401, 403, 410)


def record(url: str, ok: bool, detail: str = "") -> None:
    host = urlsplit(url).hostname or url
    now = clock.now().isoformat(timespec="seconds")
    with _lock:
        state = _load()
        entry = state.setdefault(host, {})
        changed = ok != bool(entry.get("ok", True))
        entry["ok"] = ok
        if ok:
            entry["ok_at"] = now
            entry.pop("down_since", None)
            entry.pop("told", None)
        else:
            entry["fail_at"] = now
            entry["detail"] = detail[:300]
            entry.setdefault("down_since", now)
        _save(changed)


def down(now: datetime | None = None) -> list[dict[str, Any]]:
    """Services failing for DOWN_DAYS or more, with no answer since."""
    now = now or clock.now()
    out = []
    with _lock:
        for host, entry in sorted(_load().items()):
            since = entry.get("down_since")
            if entry.get("ok", True) or not since:
                continue
            try:
                start = datetime.fromisoformat(since)
            except ValueError:
                continue
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            if now - start >= timedelta(days=DOWN_DAYS):
                out.append({"host": host, "since": since, "last_ok": entry.get("ok_at", ""), "detail": entry.get("detail", ""), "told": bool(entry.get("told"))})
    return out


def tell(conn) -> int:
    """Rings the bell once for each service that has been down DOWN_DAYS (again after it came back and failed anew)."""
    from . import notifications

    told = 0
    for item in down():
        if item["told"]:
            continue
        last = f"; it last answered {item['last_ok'][:10]}" if item["last_ok"] else ""
        notifications.problem(conn, f"{item['host']} has not answered for {DOWN_DAYS} days",
                              f"Lookups that use it find nothing until it answers again{last}. {item['detail']}", key=f"outside:{item['host']}")
        with _lock:
            _load()[item["host"]]["told"] = True
        told += 1
    if told:
        with _lock:
            _save(True)
    return told


def reset() -> None:
    """Tests only."""
    global _state, _saved_at, _folder
    with _lock:
        _state, _saved_at, _folder = {}, 0.0, None
