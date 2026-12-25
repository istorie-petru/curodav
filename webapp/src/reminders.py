"""Reminder scheduling for Web Push.

The one reminder primitive the spec allows, plus the one extra mechanism
it names:

- **Events** remind at each of their own `reminders` offsets (minutes
  before start, 0 at the start, imported VALARMs). An event with none is
  not announced (István 2026-12-22: an empty list means no reminder, on
  the web, the phones and here; migration 189 gave every older event that
  relied on the old implicit "at its start" a real 0). Timed events only;
  all-day events are covered by nothing here (they have no moment to fire at).
- **Tasks** and **habits** remind on the day they're due: one morning
  digest each (generic when more than one -- "You have 3 tasks due
  today", never a list), at the digest time.
- A habit with its own **reminder time**
  reminds on its own at that time instead -- only if it's still due (not
  yet done, not paused) when the moment comes -- and is left out of the
  morning digest so it never pings twice. Avoid habits never remind.
- **Sleep / leisure time** blocks remind when they start (the extra
  mechanism). A block starting at 00:00 is the continuation of the
  previous night's block (blocks can't cross midnight), so it doesn't
  fire.

`due_notifications(conn, now)` is pure given the database -- the
background thread (`start_scheduler`) calls it every minute, sends
whatever isn't in `push_sent` yet, and records it, so a restart never
double-sends. A moment that passed while the server was down still fires
within `GRACE` (then it's skipped rather than arriving hours late); a
digest fires any time from the digest time until `DIGEST_UNTIL`.

Times are the server's local wall clock -- the same clock event
`start_at` values are written in.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .log import get_logger
from . import app_defaults, db, habit_view, perf, push, recurrence_expand, terminology

log = get_logger(__name__)

GRACE = timedelta(minutes=15)
DIGEST_TIME_KEY = "push_digest_time"
DEFAULT_DIGEST_TIME = "08:00"
DIGEST_UNTIL = time(21, 0)
TICK_SECONDS = 60
# Web Push P3: which reminder types are on (Settings > General). Stored as
# a comma list; missing = all on.
TYPES_KEY = "push_types"
TYPES: tuple[str, ...] = ("events", "tasks", "habits", "blocks")
TYPE_LABELS = {
    "events": "Events, at their reminders",
    "tasks": "Tasks due today (morning)",
    "habits": "Habits due today (morning, or at their own time)",
    "blocks": "Sleep & leisure time starting",
}


def enabled_types(conn) -> set[str]:
    raw = db.get_app_meta(conn, TYPES_KEY)
    if raw is None:
        return set(TYPES)
    return {t for t in raw.split(",") if t in TYPES}


def digest_time_str(conn) -> str:
    return _digest_time(conn).strftime("%H:%M")


# The phone apps make their own reminders. While one has checked in recently, the types it handles are not sent as
# Web Push to browsers on phones, so a phone does not get each reminder twice; desktop browsers still get them.
PHONE_KEY = "push_phone_checkins"
PHONE_OFF_KEY = "push_phone_handover_off"
PHONE_FRESH = timedelta(hours=36)
_PHONE_UA = re.compile(r"Android|iPhone|iPad|iPod|Mobile", re.I)
_KEY_TYPE = {"event": "events", "tasks": "tasks", "habits": "habits", "habit": "habits", "block": "blocks"}


def is_phone(user_agent: str | None) -> bool:
    return bool(_PHONE_UA.search(user_agent or ""))


def phone_checkin(conn, app: str, types: list[str], now: datetime | None = None) -> dict:
    """Records that a phone app handles these reminder types from now on; answers with what the app should follow."""
    seen = _checkins(conn)
    seen[app[:40]] = {"at": (now or datetime.now()).isoformat(timespec="seconds"), "types": sorted({t for t in types if t in TYPES})}
    db.set_app_meta(conn, PHONE_KEY, json.dumps(seen))
    conn.commit()
    return phone_settings(conn)


def _checkins(conn) -> dict:
    try:
        value = json.loads(db.get_app_meta(conn, PHONE_KEY) or "{}")
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def last_phone_checkin(conn) -> str:
    """When a phone app last checked in (ISO, local), or "" if none ever did."""
    stamps = [entry.get("at", "") for entry in _checkins(conn).values() if isinstance(entry, dict)]
    return max((s for s in stamps if isinstance(s, str)), default="")


def phone_types(conn, now: datetime | None = None) -> set[str]:
    """The reminder types phone apps have handled within PHONE_FRESH; none while the handover is switched off."""
    if db.get_app_meta(conn, PHONE_OFF_KEY) == "1":
        return set()
    since = (now or datetime.now()) - PHONE_FRESH
    out: set[str] = set()
    for entry in _checkins(conn).values():
        try:
            if datetime.fromisoformat(entry.get("at", "")) >= since:
                out |= set(entry.get("types") or [])
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def phone_settings(conn) -> dict:
    """What a phone app needs to remind the way the web is set: which types are on, the digest time, quiet hours."""
    return {"types": sorted(enabled_types(conn)), "digest_time": digest_time_str(conn),
            "quiet_start": app_defaults.get(conn, "quiet_start") or "", "quiet_end": app_defaults.get(conn, "quiet_end") or "",
            "handover": db.get_app_meta(conn, PHONE_OFF_KEY) != "1"}


@dataclass(frozen=True)
class Notification:
    key: str
    title: str
    body: str
    url: str
    tag: str


def _local_naive(value: str | None) -> datetime | None:
    if not value or len(value) < 16:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def _digest_time(conn) -> time:
    raw = db.get_app_meta(conn, DIGEST_TIME_KEY) or DEFAULT_DIGEST_TIME
    try:
        h, m = (int(x) for x in raw.split(":", 1))
        return time(h, m)
    except (ValueError, TypeError):
        return time(8, 0)


def _in_window(moment: datetime, now: datetime) -> bool:
    return moment <= now < moment + GRACE


def _fmt_clock(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _event_notifications(conn, now: datetime) -> list[Notification]:
    out = []
    today = now.date()
    # Tomorrow too: a reminder offset can reach back over midnight (an
    # event at 00:10 with a 30-minute reminder fires at 23:40 today).
    for day in (today, today + timedelta(days=1)):
        iso = day.isoformat()
        events = db.list_events(conn, start=iso, end=iso + "T23:59:59")
        events = recurrence_expand.expand_events(
            events, day, day, db.list_holidays_by_calendar(conn), db.list_event_occurrence_overrides_by_master(conn)
        )
        for e in events:
            # A cancelled (VEVENT STATUS:CANCELLED) event is stored as
            # status "archived" -- see ical_rows._VEVENT_TO_STATUS.
            if e.get("all_day") or e.get("status") == "archived":
                continue
            start = _local_naive(e.get("start_at"))
            if start is None or start.date() != day:
                continue
            offsets = [int(m) for m in (e.get("reminders") or []) if isinstance(m, (int, float)) and 0 <= m <= 7 * 24 * 60]
            for minutes in offsets:
                moment = start - timedelta(minutes=minutes)
                if not _in_window(moment, now):
                    continue
                if minutes == 0:
                    body = terminology.say(conn, f"Starting now ({_fmt_clock(start)}).", f"It starts now ({_fmt_clock(start)}). Off you go.")
                elif minutes < 60:
                    body = terminology.say(conn, f"Starts in {minutes} min, at {_fmt_clock(start)}.", f"{minutes} min until it starts, at {_fmt_clock(start)}. Shoes on.")
                else:
                    body = terminology.say(conn, f"Coming up at {_fmt_clock(start)}.", f"Heads up: {_fmt_clock(start)} is coming.")
                out.append(
                    Notification(
                        key=f"event:{e['uid']}:{start.isoformat()}:{minutes}",
                        title=e.get("title") or "Event",
                        body=body,
                        url=f"/calendar/day/{day.isoformat()}",
                        tag=f"event-{e['uid']}",
                    )
                )
    return out


def _digest_notifications(conn, now: datetime) -> list[Notification]:
    at = datetime.combine(now.date(), _digest_time(conn))
    if not (at <= now and now.time() < DIGEST_UNTIL):
        return []
    today_iso = now.date().isoformat()
    out = []
    tasks = [
        t for t in db.list_tasks(conn)
        if t.get("status") not in ("done", "archived") and (t.get("due_at") or "")[:10] == today_iso
    ]
    if tasks:
        body = (terminology.say(conn, f"“{tasks[0]['title']}” is due today.", f"“{tasks[0]['title']}” is waiting for you today.") if len(tasks) == 1
                else terminology.say(conn, f"You have {len(tasks)} tasks due today. One at a time.", f"{len(tasks)} tasks want your attention today. Pick a fight."))
        out.append(Notification(f"tasks:{today_iso}", "Today's tasks", body, "/tasks", "tasks-today"))
    habits = [
        h for h in habit_view.habit_items(conn, now.date())
        if h["due_today"] and not h["is_avoid"] and not h.get("reminder_time")
    ]
    if habits:
        if len(habits) == 1:
            body = terminology.say(conn, f"Time for “{habits[0]['title']}” today.", f"“{habits[0]['title']}” is calling. Answer it.")
        else:
            body = terminology.say(conn, f"{len(habits)} habits lined up for today. You've got this.", f"{len(habits)} habits are queueing up. Don't keep them waiting.")
        out.append(Notification(f"habits:{today_iso}", "Habits", body, "/habits", "habits-today"))
    return out


def _habit_time_notifications(conn, now: datetime) -> list[Notification]:
    """Habits with their own reminder time: one notification at that time,
    today, if the habit is still due then. `due_today` is already False for
    a done day and for a paused habit, so both stay quiet."""
    out = []
    today_iso = now.date().isoformat()
    for h in habit_view.habit_items(conn, now.date()):
        at = h.get("reminder_time")
        if not at or h["is_avoid"] or not h["due_today"]:
            continue
        try:
            hh, mm = (int(x) for x in at.split(":", 1))
            moment = datetime.combine(now.date(), time(hh, mm))
        except (ValueError, TypeError):
            continue
        if not _in_window(moment, now):
            continue
        if h["is_quantity"] and h.get("today_value"):
            body = terminology.say(conn, f"{h['today_value']:g} of {h['target']:g} so far. Keep going.", f"{h['today_value']:g} of {h['target']:g}. Almost a hero.")
        else:
            body = terminology.say(conn, "Still to do today.", "Still on the list. It will not do itself.")
        out.append(
            Notification(
                key=f"habit:{h['uid']}:{today_iso}",
                title=h["title"],
                body=body,
                url="/habits",
                tag=f"habit-{h['uid']}",
            )
        )
    return out


def _time_block_notifications(conn, now: datetime) -> list[Notification]:
    weekday = now.strftime("%A")
    out = []
    for b in db.list_time_blocks(conn):
        if weekday not in db.time_block_days(b) or b.get("start_time") in (None, "", "00:00"):
            continue
        try:
            h, m = (int(x) for x in b["start_time"].split(":", 1))
        except ValueError:
            continue
        moment = datetime.combine(now.date(), time(h, m))
        if not _in_window(moment, now):
            continue
        if b["kind"] == "sleep":
            title, body = terminology.say(conn, "Wind-down time", "Bedtime"), terminology.say(conn, "Sleep time starts now. Rest well.", "The screens can wait. Sleep is starting.")
        else:
            title, body = terminology.say(conn, "Leisure time", "Free time"), terminology.say(conn, "Your leisure time starts now. Enjoy it.", "Your leisure time starts now. Guilt-free, officially.")
        label = (b.get("label") or "").strip()
        out.append(
            Notification(
                key=f"block:{b['uid']}:{now.date().isoformat()}",
                title=label or title,
                body=body,
                url="/calendar/week",
                tag=f"block-{b['uid']}",
            )
        )
    return out


def due_notifications(conn, now: datetime | None = None) -> list[Notification]:
    """Everything that should fire at `now` (local naive) and hasn't been
    sent yet."""
    now = now or datetime.now()
    if app_defaults.in_quiet_hours(conn, now):
        return []
    on = enabled_types(conn)
    candidates: list[Notification] = []
    if "events" in on:
        candidates += _event_notifications(conn, now)
    if on & {"tasks", "habits"}:
        candidates += [n for n in _digest_notifications(conn, now) if n.key.split(":", 1)[0] in on]
    if "habits" in on:
        candidates += _habit_time_notifications(conn, now)
    if "blocks" in on:
        candidates += _time_block_notifications(conn, now)
    return [n for n in candidates if not db.push_was_sent(conn, n.key)]


def run_once(conn, now: datetime | None = None, sender=None) -> int:
    """One scheduler tick: send what's due, record it. Returns how many
    notifications went out. Nothing is computed while no device is
    subscribed (and nothing is recorded, so turning notifications on
    mid-grace-window still catches the current moment)."""
    from . import notifications

    due_now = due_notifications(conn, now)
    for n in due_now:  # the bell lists every reminder, whether or not a device takes push
        notifications.notify(conn, "reminder", n.title, n.body, n.url, key="reminder:" + n.key, push=False, read=True)
    if not db.list_push_subscriptions(conn):
        return 0
    sent = 0
    on_phones = phone_types(conn, now)
    for n in due_now:
        kwargs = {"sender": sender} if sender else {}
        if _KEY_TYPE.get(n.key.split(":", 1)[0]) in on_phones:
            kwargs["skip"] = lambda sub: is_phone(sub.get("user_agent"))
        result = push.send_to_all(conn, n.title, n.body, url=n.url, tag=n.tag, **kwargs)
        # Skipped for a phone that reminds by itself counts as delivered.
        if result["sent"] or result.get("skipped") and not result["failed"] or not db.list_push_subscriptions(conn):
            db.record_push_sent(conn, n.key, (now or datetime.now()).isoformat())
            sent += 1
        # else: every device failed (network?) -- leave it unrecorded and
        # retry next tick while the moment is still in its window.
    db.prune_push_sent(conn, ((now or datetime.now()) - timedelta(days=3)).isoformat())
    return sent


def _loop(db_path, stop_event: threading.Event) -> None:
    from . import heartbeat

    while not stop_event.is_set():
        heartbeat.beat("reminders", TICK_SECONDS)
        try:
            with db.connect(db_path, reuse_schema=True) as conn:  # the schema was set up at start: a full check every minute held write locks for nothing
                with perf.timed("background", "reminder check"):
                    run_once(conn)
                    from . import change_feed, notifications

                    notifications.prune(conn)
                    change_feed.prune(conn)  # the apps' changes feed keeps KEEP_DAYS
                    conn.commit()
        except Exception:
            log.exception("Reminder tick failed; will retry next minute")
        stop_event.wait(TICK_SECONDS)


def start_scheduler(db_path) -> tuple[threading.Thread, threading.Event]:
    """Background thread, same pattern as sync.start_background_sync: its
    own SQLite connection per tick, stopped via the returned event."""
    stop_event = threading.Event()
    thread = threading.Thread(target=_loop, args=(db_path, stop_event), daemon=True, name="push-reminders")
    thread.start()
    return thread, stop_event
