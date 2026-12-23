"""What the web and phone apps could not do with the API, as they tell it: a request that never arrived, an answer that could not be
read, a sign-in that did not renew. What the server answered itself is already in the log (api_log.py).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import re
from typing import Any

from .log import get_logger

MOST = 20
KINDS = {"network": "no answer", "timeout": "no answer in time", "unreadable": "an answer that could not be read", "token": "no token to use",
         "server": "a server error", "other": "a failure"}
_NAME = re.compile(r"[^a-z0-9-]+")


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def record(app: str, problems: Any) -> int:
    """Writes each problem as a warning of component `client.<app>`; returns how many."""
    if not isinstance(problems, list) or not all(isinstance(p, dict) for p in problems):
        raise ValueError("problems must be a list of objects")
    log = get_logger("client." + (_NAME.sub("-", app.lower()).strip("-")[:24] or "app"))
    for p in problems[:MOST]:
        times = p.get("times") if isinstance(p.get("times"), int) and p.get("times") > 1 else 1
        what = KINDS.get(str(p.get("kind") or ""), KINDS["other"])
        log.warning("%s %s: %s%s%s", _text(p.get("method"), 8) or "GET", _text(p.get("path"), 200).split("?")[0], what,
                    f" ({_text(p.get('reason'), 200)})" if p.get("reason") else "", f", {times} times" if times > 1 else "")
    return len(problems[:MOST])
