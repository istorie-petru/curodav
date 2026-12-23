"""The app's one logging helper.

Every module gets its logger from `get_logger`. Lines go to the console (the
service journal under systemd) and to an in-memory ring that the live log view
in Settings reads, so both show the same stream in four views:
all, important (info only), warnings and errors.

An app's worker (src/apps) is a process of its own. Started with PIPE set, it writes its lines as JSON to stderr, and the hub
(module_workers) passes each one to `relay`, so they are in the hub's log too.
"""

from __future__ import annotations

import itertools
import json
import logging
import os
import re
import sys
import threading
from collections import deque

ROOT_NAME = "curodav"
# Each view shows exactly its own category ("all" shows everything).
LEVELS = {"all": None, "important": {"info"}, "warnings": {"warning"}, "errors": {"error", "critical"},
          "notable": {"info", "warning", "error", "critical"}}
RING_SIZE = 2000
PIPE = "CURODAV_LOG_PIPE"

_SECRET = re.compile(r"(?i)\b(password|passwd|token|secret|recovery|session|cookie|authorization)(\s*[=:]\s*)\S+")
_ring: deque[dict] = deque(maxlen=RING_SIZE)
_ids = itertools.count(1)
_lock = threading.Lock()
_ready = False


def scrub(text: str) -> str:
    """Hide the value after any secret-looking name, so a careless log line cannot leak one."""
    return _SECRET.sub(lambda m: f"{m.group(1)}{m.group(2)}[hidden]", text)


class _RingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
            if record.exc_info:
                message += "\n" + logging.Formatter().formatException(record.exc_info)
            entry = {
                "time": record.created,
                "level": record.levelname.lower(),
                "component": record.name.removeprefix(ROOT_NAME + "."),
                "message": scrub(message),
            }
            with _lock:
                entry["id"] = next(_ids)
                _ring.append(entry)
        except Exception:  # a logging failure must never break a request
            self.handleError(record)


class _PipeHandler(logging.StreamHandler):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.exc_info:
            message += "\n" + logging.Formatter().formatException(record.exc_info)
        return json.dumps({"level": record.levelno, "component": record.name.removeprefix(ROOT_NAME + "."), "message": message})


def relay(worker: str, line: str) -> None:
    """One line of a worker's stderr: a log line of its own keeps its level and component, anything else only shows in the full log."""
    try:
        entry = json.loads(line)
        level, component, message = int(entry["level"]), str(entry["component"]), str(entry["message"])
    except (ValueError, KeyError, TypeError):
        if line.strip():
            get_logger(f"worker.{worker}").debug("%s", line.rstrip())
        return
    get_logger(component).log(level, "%s", message)


def _console_handler() -> logging.Handler:
    if os.environ.get(PIPE):
        handler = _PipeHandler(sys.stderr)
        handler.setLevel(logging.INFO)
        return handler
    try:
        from systemd.journal import JournalHandler  # type: ignore[import-not-found]

        return JournalHandler(SYSLOG_IDENTIFIER=ROOT_NAME)
    except ImportError:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        handler.setLevel(logging.INFO)
        return handler


def setup() -> None:
    """Attach the console and ring handlers once."""
    global _ready
    if _ready:
        return
    root = logging.getLogger(ROOT_NAME)
    root.setLevel(logging.DEBUG)
    root.propagate = False
    root.addHandler(_console_handler())
    root.addHandler(_RingHandler())
    _ready = True


def get_logger(name: str) -> logging.Logger:
    """The logger for a module: `log = get_logger(__name__)`."""
    setup()
    return logging.getLogger(f"{ROOT_NAME}.{name.removeprefix('src.')}")


def as_text(heading: str = "") -> str:
    """Every line the app keeps in memory (debug included), oldest first, each with its full text and traceback: what Settings, Logs
    copies with Copy all, to paste whole into a bug report or a chat."""
    import time

    with _lock:
        snapshot = list(_ring)
    out = [heading] if heading else []
    for e in snapshot:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e["time"]))
        out.append(f"{stamp}  {e['level'].upper()}  {e['component']}\n{e['message']}".rstrip())
    return "\n\n".join(out) + "\n"


def entries(level: str = "important", after: int = 0, limit: int = 500) -> list[dict]:
    """Ring entries in the named category, newer than `after`, oldest first."""
    wanted = LEVELS.get(level, LEVELS["important"])
    with _lock:
        snapshot = list(_ring)
    return [e for e in snapshot if e["id"] > after and (wanted is None or e["level"] in wanted)][-limit:]
