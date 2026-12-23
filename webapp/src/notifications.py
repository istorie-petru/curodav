"""Stored notifications and the process list (curodav-notes/documentation/plan-notifications-2026-12-10.md).

A notification is something to come back to: a reminder, or a problem a background job met. `notify` stores it once (its key
stops doubles) and sends it as Web Push to the subscribed devices. A process is work that runs for a while (a library job, a
backup, a scan); `report` keeps one row per run, which the web app shows like a download manager. Read notifications and
finished processes are cleared after `KEEP_DAYS`.
"""

from __future__ import annotations

import sqlite3
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

from . import clock
from .log import get_logger

log = get_logger(__name__)

KINDS = ("reminder", "problem", "quiet")  # quiet: a page's quiet toast, kept in the bell's list already read
KEEP_DAYS = 30
LIST_LIMIT = 50
TOAST_MINUTES = 10
STOPPED = "Stopped. What was done so far is kept"


class Stopped(Exception):
    """A run the user stopped with the bell's Stop button; the job ends as state `stopped`, not as a failure."""


# The runs in this server process that can be stopped, by ref (István 2026-12-17: some take very long). A job opens
# `stoppable(ref)` around its work and calls `check(ref)` between steps (its progress callback is the natural place);
# a command it waits on goes through `run`, which ends the command at once.
_stops: dict[str, threading.Event] = {}


@contextmanager
def stoppable(ref: str) -> Iterator[threading.Event]:
    event = threading.Event()
    _stops[ref] = event
    try:
        yield event
    finally:
        if _stops.get(ref) is event:
            del _stops[ref]


def check(ref: str) -> None:
    """Raises Stopped once the user asked this run to stop."""
    event = _stops.get(ref)
    if event is not None and event.is_set():
        raise Stopped(ref)


def run(ref: str, cmd: list[str], timeout: float, check_exit: bool = False, **kwargs: Any) -> subprocess.CompletedProcess:
    """subprocess.run with captured output that the bell's Stop can end: the command is killed and Stopped raised."""
    deadline = time.monotonic() + timeout
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs) as proc:
        while True:
            try:
                out, err = proc.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                event = _stops.get(ref)
                if (event is not None and event.is_set()) or time.monotonic() > deadline:
                    proc.kill()
                    proc.communicate()
                    if event is not None and event.is_set():
                        raise Stopped(ref) from None
                    raise subprocess.TimeoutExpired(cmd, timeout) from None
    if check_exit and proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, cmd, out, err)
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def stop(conn: sqlite3.Connection, ident: int) -> bool:
    """Asks a running run to stop; False when it is not running or cannot be stopped. Its row says "Stopping" until the job
    notices, at its next step."""
    row = process(conn, ident)
    event = _stops.get(row["ref"]) if row and row["state"] == "running" else None
    if event is None:
        return False
    event.set()
    conn.execute("UPDATE processes SET note = 'Stopping' WHERE id = ?", (ident,))
    conn.commit()
    return True


def _now() -> str:
    return clock.now().isoformat(timespec="seconds")


def notify(conn: sqlite3.Connection, kind: str, title: str, body: str = "", url: str = "", key: str | None = None,
           push: bool = True, read: bool = False) -> bool:
    """Stores one notification; False when its key was stored before. `push` also sends it to the subscribed devices; `read`
    keeps it in the list already read (a reminder: it was told at its moment, so it never piles up as unread)."""
    now = _now()
    cur = conn.execute(
        "INSERT OR IGNORE INTO notifications (key, kind, title, body, url, created_at, read_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (key, kind, title, body or "", url or "", now, now if read else None),
    )
    conn.commit()
    if not cur.rowcount:
        return False
    if push:
        try:
            from . import db, push as web_push

            if db.list_push_subscriptions(conn):
                web_push.send_to_all(conn, title, body or "", url=url or "/", tag=key)
        except Exception:  # noqa: BLE001  the stored notification is the record; a push that fails is only logged
            log.exception("Could not push %s", title)
    return True


def problem(conn: sqlite3.Connection, title: str, body: str = "", url: str = "/settings/logs", key: str | None = None) -> bool:
    """A background job met something the user should see. Safe to call from a failing job: it never raises."""
    try:
        return notify(conn, "problem", title, body, url, key)
    except Exception:  # noqa: BLE001
        log.exception("Could not store the problem %s", title)
        return False


def quiet(conn: sqlite3.Connection, title: str, body: str = "", url: str = "") -> None:
    """A quiet toast (static/ui/kit/feedback.js) sits in the bell's list instead of the corner: stored read, so the count stays, and
    never pushed. The same words again within a minute only move the last one up to now."""
    title, body = (title or "").strip()[:200], (body or "").strip()[:500]
    if not title:
        return
    url = url if url.startswith("/") and not url.startswith("//") else ""
    now = _now()
    last = conn.execute("SELECT id, kind, title, body, created_at FROM notifications ORDER BY id DESC LIMIT 1").fetchone()
    recent = (clock.now() - timedelta(minutes=1)).isoformat(timespec="seconds")
    if last and last["kind"] == "quiet" and last["title"] == title and last["body"] == body and last["created_at"] >= recent:
        conn.execute("UPDATE notifications SET created_at = ?, read_at = ? WHERE id = ?", (now, now, last["id"]))
    else:
        conn.execute("INSERT INTO notifications (kind, title, body, url, created_at, read_at) VALUES ('quiet', ?, ?, ?, ?, ?)",
                     (title, body, url, now, now))
    conn.commit()


def latest(conn: sqlite3.Connection, limit: int = LIST_LIMIT) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,))]


def mark_read(conn: sqlite3.Connection, ident: int | None = None) -> None:
    """One notification read, or all of them."""
    if ident is None:
        conn.execute("UPDATE notifications SET read_at = ? WHERE read_at IS NULL", (_now(),))
    else:
        conn.execute("UPDATE notifications SET read_at = COALESCE(read_at, ?) WHERE id = ?", (_now(), ident))
    conn.commit()


def open_url(conn: sqlite3.Connection, ident: int) -> str:
    """Marks one read and gives the page it points to ("/" when it has none or is gone)."""
    mark_read(conn, ident)
    row = conn.execute("SELECT url FROM notifications WHERE id = ?", (ident,)).fetchone()
    return (row[0] if row else "") or "/"


def clear_read(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM notifications WHERE read_at IS NOT NULL")
    conn.commit()


def clear_all(conn: sqlite3.Connection) -> None:
    """The bell's bin empties the list, unread ones too (István 2026-12-16: clearing left the unread problems behind, so the
    list seemed impossible to empty). Keys stay unique only while their row lives, so a cleared problem may come back if its
    job meets it again."""
    conn.execute("DELETE FROM notifications")
    conn.commit()


def report(conn: sqlite3.Connection, ref: str, title: str, state: str = "running", done: int = 0, total: int = 0, note: str = "",
           message: str = "", url: str = "", kind: str = "job") -> None:
    """How far a run has come. The first report of a run starts its row; `state` done or failed ends it. `ref` names the job
    (one run of it at a time), not the run."""
    try:
        row = conn.execute("SELECT id FROM processes WHERE ref = ? AND state = 'running' ORDER BY id DESC LIMIT 1", (ref,)).fetchone()
        finished = _now() if state != "running" else None
        if row:
            conn.execute(
                "UPDATE processes SET title = ?, state = ?, done = ?, total = ?, note = ?, message = ?, url = COALESCE(NULLIF(?, ''), url), "
                "finished_at = ? WHERE id = ?",
                (title, state, done, total, note, message, url, finished, row[0]),
            )
        else:
            conn.execute(
                "INSERT INTO processes (ref, kind, title, state, done, total, note, message, url, started_at, finished_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ref, kind, title, state, done, total, note, message, url, _now(), finished),
            )
        conn.commit()
    except sqlite3.Error:
        log.exception("Could not record the process %s", ref)


def forget(conn: sqlite3.Connection, ref: str) -> None:
    """Ends a run without a trace: its running row goes, so nothing toasts and the bell keeps no line for it."""
    try:
        conn.execute("DELETE FROM processes WHERE ref = ? AND state = 'running'", (ref,))
        conn.commit()
    except sqlite3.Error:
        log.exception("Could not drop the process %s", ref)


def processes(conn: sqlite3.Connection, limit: int = LIST_LIMIT) -> list[dict[str, Any]]:
    """Running ones first, then the latest finished; `stoppable` when the bell may offer Stop."""
    return [_with_stop(dict(r)) for r in conn.execute(
        "SELECT * FROM processes ORDER BY state = 'running' DESC, id DESC LIMIT ?", (limit,))]


def _with_stop(row: dict[str, Any]) -> dict[str, Any]:
    event = _stops.get(row["ref"])
    row["stoppable"] = row["state"] == "running" and event is not None and not event.is_set()
    return row


def process(conn: sqlite3.Connection, ident: int) -> dict[str, Any] | None:
    """One run, for the corner toast that follows it (static/notifications.js)."""
    row = conn.execute("SELECT * FROM processes WHERE id = ?", (ident,)).fetchone()
    return _with_stop(dict(row)) if row else None


def clear_process(conn: sqlite3.Connection, ident: int) -> None:
    """One finished run off the list (a click on it in the bell); a running one stays."""
    conn.execute("DELETE FROM processes WHERE id = ? AND state != 'running'", (ident,))
    conn.commit()


def clear_finished(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM processes WHERE state != 'running'")
    conn.commit()


def summary(conn: sqlite3.Connection) -> dict[str, Any]:
    """What the bell shows: unread notifications, running processes, and the newest unread for a toast."""
    unread = conn.execute("SELECT COUNT(*) FROM notifications WHERE read_at IS NULL").fetchone()[0]
    running = conn.execute("SELECT COUNT(*) FROM processes WHERE state = 'running'").fetchone()[0]
    # The toast is for what just happened (TOAST_MINUTES): a reminder at its moment, a problem as it is met. Older ones only wait
    # in the list, so a new browser or a page opened later never replays them.
    fresh = (clock.now() - timedelta(minutes=TOAST_MINUTES)).isoformat(timespec="seconds")
    newest = conn.execute("SELECT id, kind, title, body, url FROM notifications WHERE kind != 'quiet' AND created_at >= ? "
                          "AND (read_at IS NULL OR kind = 'reminder') ORDER BY id DESC LIMIT 1", (fresh,)).fetchone()
    ended = conn.execute("SELECT id, title, state, message, finished_at FROM processes WHERE state != 'running' "
                         "ORDER BY finished_at DESC, id DESC LIMIT 1").fetchone()
    if ended:  # a mark that grows with every run that ends, whichever started first
        ended = {**dict(ended), "mark": f"{ended['finished_at']}#{ended['id']:09d}"}
    return {"unread": unread, "running": running, "newest": dict(newest) if newest else None, "ended": ended}


def prune(conn: sqlite3.Connection) -> None:
    """Read notifications and finished processes older than KEEP_DAYS go; a process left running by a restart is ended."""
    cutoff = (clock.now() - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    # Reminders stored unread before 5.6.4 piled up in every bell (István 2026-12-16, 13 unread): they count as read.
    conn.execute("UPDATE notifications SET read_at = created_at WHERE kind = 'reminder' AND read_at IS NULL")
    conn.execute("DELETE FROM notifications WHERE read_at IS NOT NULL AND read_at < ?", (cutoff,))
    conn.execute("DELETE FROM processes WHERE state != 'running' AND finished_at < ?", (cutoff,))
    conn.commit()


def end_interrupted(conn: sqlite3.Connection) -> None:
    """At start-up nothing is running yet: a row still marked running was cut off by a restart."""
    try:
        conn.execute("UPDATE processes SET state = 'failed', message = 'Stopped when the server restarted', finished_at = ? "
                     "WHERE state = 'running'", (_now(),))
        conn.commit()
    except sqlite3.Error:
        log.exception("Could not end the interrupted processes")
