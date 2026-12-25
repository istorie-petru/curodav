"""Crashes the phone apps send: each lands in the server log (Settings > Logs, view Errors) like a web error would.

A phone app keeps the stack trace of a crash in a file and sends it the next time it reaches the server, so a report can
arrive minutes or days after the crash; `at` says when it happened.
"""

from __future__ import annotations

import re
from typing import Any

from .log import get_logger

# A report is a short text: the app, its version, the phone, then the exception and its stack.
MAX_REPORTS = 20
MAX_TRACE = 16_000
_SHORT = 200
_APP = re.compile(r"^[a-z][a-z0-9-]{0,23}$")


def _text(value: Any, limit: int) -> str:
    return str(value or "").replace("\r", "")[:limit]


def record(reports: Any) -> int:
    """Writes each report to the log as an error of component `phone.<app>` (`desktop.<part>` for the desktop). Returns how many
    were written."""
    if not isinstance(reports, list):
        raise ValueError("reports must be a list")
    written = 0
    for r in reports[:MAX_REPORTS]:
        if not isinstance(r, dict):
            raise ValueError("each report must be an object")
        app = _text(r.get("app"), 24).lower()
        if not _APP.match(app):
            raise ValueError("app must be a short lowercase name")
        trace = _text(r.get("trace"), MAX_TRACE).strip()
        if not trace:
            raise ValueError("trace is needed")
        head = " · ".join(x for x in (_text(r.get("version"), _SHORT), _text(r.get("device"), _SHORT), _text(r.get("at"), 40)) if x)
        # the desktop sends desktop-service, desktop-window, desktop-sound: logged as desktop.<part>, the phones as phone.<app>
        component = "desktop." + app.removeprefix("desktop-") if app.startswith("desktop-") else f"phone.{app}"
        get_logger(component).error("Crashed (%s)\n%s", head or "no details", trace)
        written += 1
    return written
