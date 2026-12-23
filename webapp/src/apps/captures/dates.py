"""Taken-date fixes for Captures: give a selection a new date (keeping each item's own time unless a time is given), move it by a
number of minutes (a camera clock that was wrong), or put back the exact dates it had before (Undo).

Only the rows change; the files and what they say about themselves are left as they are, and a later scan of the Photos folder keeps
the fixed date because it never reads a known file again.
Only the asking account's items are changed.
canon: 10. Captures (photos)
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .store import Owner

MAX_SHIFT = 100 * 366 * 24 * 60  # a hundred years, in minutes
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")


def _day(text: str) -> str:
    try:
        if _DAY.match(text):
            datetime.strptime(text, "%Y-%m-%d")
            return text
    except ValueError:
        pass
    raise ValueError("Choose a date")


def _time(text: str) -> str:
    match = _TIME.match(text.strip())
    if not match:
        raise ValueError("Write the time as hours and minutes, like 14:30")
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def change(conn: sqlite3.Connection, who: Owner, uids: object, day: str = "", time: str = "", shift_minutes: object = 0,
           exact: dict[str, str] | None = None) -> dict[str, Any]:
    """Changes when the items were taken: `day` (and `time`, else each keeps its own), or `shift_minutes` later (negative: earlier),
    or `exact` dates per item. Answers `{changed, before}`, `before` being the dates to send back as `exact` to undo it."""
    if exact is not None:
        if not isinstance(exact, dict) or len(exact) > 5000 or not all(isinstance(v, str) and _AT.match(v) for v in exact.values()):
            raise ValueError("Send the dates to put back")
        targets = {uid: (lambda old, at=at: at) for uid, at in exact.items() if isinstance(uid, str)}
    else:
        if not isinstance(uids, list) or not uids or len(uids) > 5000:
            raise ValueError("Choose up to 5000 items")
        chosen = list(dict.fromkeys(u for u in uids if isinstance(u, str) and u))
        if day:
            day, clock = _day(day), _time(time) if time else ""
            pick = lambda old: f"{day}T{clock}:00" if clock else day + old[10:]  # noqa: E731
        else:
            try:
                minutes = int(shift_minutes)
            except (TypeError, ValueError):
                raise ValueError("Say how far to move the dates") from None
            if not minutes or abs(minutes) > MAX_SHIFT:
                raise ValueError("Move the dates by up to a hundred years")
            pick = lambda old: (datetime.fromisoformat(old) + timedelta(minutes=minutes)).isoformat(timespec="seconds")  # noqa: E731
        targets = {uid: pick for uid in chosen}
    before: dict[str, str] = {}
    for uid, pick in targets.items():
        row = conn.execute("SELECT taken_at FROM captures_items WHERE uid = ? AND owner = ? AND deleted_at = ''", (uid, who.id)).fetchone()
        if row is None:
            continue
        new = pick(row["taken_at"][:19])
        if new == row["taken_at"]:
            continue
        conn.execute("UPDATE captures_items SET taken_at = ?, taken_day = ? WHERE uid = ? AND owner = ?", (new, new[:10], uid, who.id))
        before[uid] = row["taken_at"]
    conn.commit()
    return {"changed": len(before), "before": before}
