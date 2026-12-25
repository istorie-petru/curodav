"""Keeps the helper processes Curodav starts (Syncthing, module services) alive for months without anyone looking.

`Backoff` spaces the restarts of a process that keeps dying: 1, 2, 4... minutes up to an hour, so a broken install never spins
the CPU, and a process that came back resets it. `cap_log` keeps a helper's log file from growing for ever: past its size the
newest half is kept in `<name>.1` and the file starts empty. It works on a file the process still writes to (opened for
appending), since every write then lands at the new end.
"""

from __future__ import annotations

import time
from pathlib import Path

LOG_MAX_BYTES = 20 * 1024 * 1024
FIRST_WAIT = 60.0
LONGEST_WAIT = 3600.0
TELL_AFTER = 3  # failed restarts in a row before the bell says so


class Backoff:
    def __init__(self, first: float = FIRST_WAIT, longest: float = LONGEST_WAIT) -> None:
        self.first, self.longest = first, longest
        self.failures = 0
        self._next = 0.0

    def ready(self, now: float | None = None) -> bool:
        return (time.monotonic() if now is None else now) >= self._next

    def failed(self, now: float | None = None) -> int:
        """Counts a failed start and returns how many in a row."""
        now = time.monotonic() if now is None else now
        self.failures += 1
        self._next = now + min(self.longest, self.first * 2 ** (self.failures - 1))
        return self.failures

    def succeeded(self) -> None:
        self.failures = 0
        self._next = 0.0


def cap_log(path: Path, max_bytes: int = LOG_MAX_BYTES) -> bool:
    """Shortens `path` when it is over `max_bytes`; returns whether it did. Never raises: a log is not worth a failure."""
    try:
        size = path.stat().st_size
        if size <= max_bytes:
            return False
        keep = max_bytes // 2
        with open(path, "rb") as source:
            source.seek(size - keep)
            tail = source.read(keep)
        cut = tail.find(b"\n")
        Path(str(path) + ".1").write_bytes(tail[cut + 1:] if 0 <= cut < len(tail) - 1 else tail)
        with open(path, "r+b") as target:
            target.truncate(0)
        return True
    except OSError:
        return False
