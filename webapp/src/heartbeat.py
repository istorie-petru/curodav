"""Heartbeats of the background jobs, so a job that stopped is seen instead of failing quietly for months.

Each loop (backups, reminders, the files tree, Syncthing, feeds, the nightly care) calls `beat(name, every)` on every pass. A job
whose last beat is older than three of its intervals (and ten minutes) counts as stopped. `/health?deep=1` lists the stopped ones
and answers 503 while there are any, which is what the server's watchdog looks at: a restart brings every loop back.
Times come from the monotonic clock, so a change of the wall clock (or the time zone) never makes a job look stopped.
"""

from __future__ import annotations

import threading
import time

GRACE_SECONDS = 600  # a job is stopped only after three missed passes AND this long: a slow backup is not a dead one

_lock = threading.Lock()
_beats: dict[str, tuple[float, float]] = {}  # name -> (last beat, expected seconds between beats)


def beat(name: str, every: float) -> None:
    with _lock:
        _beats[name] = (time.monotonic(), float(every))


def forget(name: str) -> None:
    """A job that ended on purpose (its feature was switched off, the app is stopping)."""
    with _lock:
        _beats.pop(name, None)


def stopped(now: float | None = None) -> list[str]:
    now = time.monotonic() if now is None else now
    with _lock:
        return sorted(name for name, (at, every) in _beats.items() if now - at > max(3 * every, GRACE_SECONDS))


def status(now: float | None = None) -> dict[str, dict[str, float | bool]]:
    now = time.monotonic() if now is None else now
    late = set(stopped(now))
    with _lock:
        return {name: {"seconds_ago": round(now - at, 1), "every": every, "stopped": name in late} for name, (at, every) in sorted(_beats.items())}


def reset() -> None:
    """Tests only."""
    with _lock:
        _beats.clear()
