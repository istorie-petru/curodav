"""The University module's domain layer: a semester described in university terms, held as ordinary shelves, tags, events, tasks and contacts.

The semester is a shelf (adopted by name when it exists), a discipline is a tag under it, a timetable slot is one repeating event
series (the room is its location, the teacher a contact), an exam is a task plus an event on the task and event link, a reading is a
task, and a teacher is a contact carrying the discipline tag. Only what has no home elsewhere is stored here: the syllabus and its link
to a class, and which series, task or event belongs to the module. Every change that touches many rows has a `plan_*` function that
returns what would happen and a matching `save_*`/`apply_*` function that does it in one transaction.
Feature notes: curodav-notes/documentation/features/university-module.md.
"""

from __future__ import annotations
from . import i18n

import json
import sqlite3
from urllib.parse import quote
import uuid
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from . import app_defaults, clock, db, event_series, study_lists, tags

MODULE_KEY = "academic"
PAGE_TYPE = "academic"
SLOT_KINDS = {"lecture": "Lecture", "seminar": "Seminar", "lab": "Lab", "other": "Class"}
PARITY = ("all", "odd", "even")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_BYDAY = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


class PlanError(ValueError):
    """The input cannot be turned into a plan; the message is plain words for a toast."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _date(value: str | None, field: str, required: bool = False) -> date | None:
    value = (value or "").strip()
    if not value:
        if required:
            raise PlanError(f"{field} is required")
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        raise PlanError(f"{field} is not a date") from None


def _clock(value: str | None, field: str) -> time:
    try:
        return time.fromisoformat((value or "").strip())
    except ValueError:
        raise PlanError(f"{field} is not a time") from None


def _tag_item(conn: sqlite3.Connection, kind: str, uid: str, tag: str, on: bool = True) -> None:
    """Adds or removes a discipline tag on an item, the way the edit forms do: the tag link and the label (shelf) link."""
    current = tags.tags_for_object(conn, kind, uid)
    wanted = [t for t in current if t.lower() != tag.lower()] + ([tag] if on else [])
    tags.record(conn, kind, uid, wanted)


def _labels(conn: sqlite3.Connection, tag: str) -> list[str]:
    return tags.labels_of(conn, [tag], keep_unknown=True)


@contextmanager
def _owner():
    """Kept so the callers read the same; the module's tags are ordinary tags now."""
    yield


# ---------------------------------------------------------------- semester

CURRENT_KEY = "academic_current"
APP_URL = "/university"  # the University app, a top-level page of its own


def discipline_url(name: str) -> str:
    return f"{APP_URL}/disciplines/{quote(name, safe='')}"


def list_semesters(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM university_semesters ORDER BY created_at DESC, uid")]


def current_semester(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The semester the module is showing: the one picked in the header menu, or the newest."""
    picked = get_semester(conn, db.get_app_meta(conn, CURRENT_KEY))
    if picked:
        return picked
    rows = list_semesters(conn)
    return rows[0] if rows else None


def select_semester(conn: sqlite3.Connection, uid: str) -> None:
    if not get_semester(conn, uid):
        raise PlanError("No such semester")
    db.set_app_meta(conn, CURRENT_KEY, uid)


def get_semester(conn: sqlite3.Connection, uid: str | None) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM university_semesters WHERE uid = ?", (uid,)).fetchone() if uid else None
    return dict(row) if row else None


def plan_semester(conn: sqlite3.Connection, shelf_name: str) -> dict[str, Any]:
    """What saving would do with the semester's code: which tags already carry it and so become its disciplines."""
    found = tags.tags_of_code(conn, shelf_name) if shelf_name.strip() else []
    return {"shelf": shelf_name.strip(), "adopts": bool(found), "tags": [t["name"] for t in found]}


def semester_group(conn: sqlite3.Connection, semester: dict[str, Any]) -> str:
    """The space the semester sits in: where its tags are, or the one chosen when it was saved."""
    row = conn.execute("SELECT label_group FROM label_config WHERE code = ? COLLATE NOCASE AND code != '' LIMIT 1", (semester["shelf_name"],)).fetchone()
    if row and (row["label_group"] or "").strip():
        return row["label_group"].strip()
    return (db.get_app_meta(conn, f"academic_space:{semester['uid']}") or "").strip()


def _space_name(conn: sqlite3.Connection, space: str) -> str:
    """The space as it is written in the app, or "" for none. One that does not exist is an error."""
    found = db.get_group(conn, space.strip()) if space.strip() else None
    if space.strip() and not found:
        raise PlanError(f"There is no space called {space.strip()}")
    return found["name"] if found else ""


def place_shelf(conn: sqlite3.Connection, semester: dict[str, Any], space: str | None = None, *, first: bool = False) -> str:
    """Puts the semester in a space ("" takes it out of any space): its tags move there too. The module never makes a space,
    it must already exist. Safe to repeat."""
    if space is not None:
        space = _space_name(conn, space)
        db.set_app_meta(conn, f"academic_space:{semester['uid']}", space)
        conn.execute("UPDATE label_config SET label_group = ? WHERE code = ? COLLATE NOCASE AND code != ''", (space, semester["shelf_name"]))
        conn.commit()
    return semester_group(conn, semester)


def semester_for_group(conn: sqlite3.Connection, group: str) -> dict[str, Any] | None:
    """The current semester when its shelf sits in `group`, else the newest semester whose shelf does (for old addresses)."""
    picked = current_semester(conn)
    if picked and semester_group(conn, picked).lower() == (group or "").strip().lower():
        return picked
    row = conn.execute(
        "SELECT s.* FROM university_semesters s WHERE s.shelf_name IN (SELECT code FROM label_config WHERE label_group = ? COLLATE NOCASE) "
        "ORDER BY s.created_at DESC LIMIT 1", (group,)).fetchone()
    return dict(row) if row else None


def semester_for_shelf(conn: sqlite3.Connection, shelf: str) -> dict[str, Any] | None:  # `shelf` is the semester's code
    row = conn.execute("SELECT * FROM university_semesters WHERE shelf_name = ? COLLATE NOCASE", ((shelf or "").strip(),)).fetchone()
    return dict(row) if row else None


def save_semester(conn: sqlite3.Connection, *, uid: str | None, name: str, shelf_name: str, start_date: str, end_date: str,
                  class_end_date: str, holiday_calendar: str = "", space: str | None = None, credits_target: str = "") -> str:
    name, picked = name.strip(), shelf_name.strip()
    shelf_name = picked or name
    if not name:
        raise PlanError("The semester needs a name")
    start, end, class_end = _date(start_date, "Start date"), _date(end_date, "End date"), _date(class_end_date, "Class end date")
    if start and end and end < start:
        raise PlanError("The end date is before the start date")
    if start and class_end and class_end < start:
        raise PlanError("The class end date is before the start date")
    try:
        target = float(credits_target) if str(credits_target).strip() else None
    except ValueError:
        raise PlanError("Credits to reach is not a number") from None
    if target is not None and target < 0:
        raise PlanError("Credits to reach cannot be negative")
    if space is not None:
        space = _space_name(conn, space)  # before anything is written: a refused save changes nothing
    existing = get_semester(conn, uid)
    switching = bool(existing and picked and picked.lower() != existing["shelf_name"].lower())
    if existing and not switching:
        shelf_name = existing["shelf_name"]
    if (switching or not existing) and conn.execute("SELECT 1 FROM university_semesters WHERE shelf_name = ? COLLATE NOCASE", (shelf_name,)).fetchone():
        raise PlanError(f"{shelf_name} already holds a semester")
    if switching:
        conn.execute("UPDATE label_config SET code = ? WHERE code = ? COLLATE NOCASE", (shelf_name, existing["shelf_name"]))
    uid = existing["uid"] if existing else str(uuid.uuid4())
    conn.execute(
        "INSERT INTO university_semesters (uid, shelf_name, name, start_date, end_date, class_end_date, holiday_calendar, credits_target, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(uid) DO UPDATE SET shelf_name=excluded.shelf_name, name=excluded.name, start_date=excluded.start_date, "
        "end_date=excluded.end_date, class_end_date=excluded.class_end_date, holiday_calendar=excluded.holiday_calendar, credits_target=excluded.credits_target",
        (uid, shelf_name, name, start.isoformat() if start else None, end.isoformat() if end else None,
         class_end.isoformat() if class_end else None, holiday_calendar.strip() or None, target, existing["created_at"] if existing else _now()),
    )
    conn.commit()
    place_shelf(conn, get_semester(conn, uid), space if (space is not None or not existing) else None, first=not existing)
    if not existing:
        select_semester(conn, uid)
    if existing and (existing.get("class_end_date") or "") != (class_end.isoformat() if class_end else ""):
        if class_end:
            set_class_end(conn, uid, class_end)
    return uid


# What a semester holds besides its tags. While any of these has a row of it, the semester stays (István 2026-12-21).
_SEMESTER_TABLES = ("university_slots", "university_milestones", "university_grades", "university_attendance", "university_sheet",
                    "university_topics", "university_readings", "university_lessons")
_HELD = " UNION ALL ".join(["SELECT 1 FROM label_config WHERE code = s.shelf_name COLLATE NOCASE AND code != ''",
                            *(f"SELECT 1 FROM {t} WHERE semester_uid = s.uid" for t in _SEMESTER_TABLES)])


def semester_is_empty(conn: sqlite3.Connection, uid: str) -> bool:
    """No discipline (an archived one counts), class, exam, grade or anything else of it."""
    return conn.execute(f"SELECT 1 FROM university_semesters s WHERE s.uid = ? AND NOT EXISTS ({_HELD})", (uid,)).fetchone() is not None


def delete_semester(conn: sqlite3.Connection, uid: str) -> None:
    """Deletes an empty semester only. The check is part of the DELETE, so nothing can be added in between."""
    if not get_semester(conn, uid):
        raise PlanError("No such semester")
    gone = conn.execute(f"DELETE FROM university_semesters AS s WHERE s.uid = ? AND NOT EXISTS ({_HELD})", (uid,)).rowcount
    if not gone:
        conn.rollback()
        raise PlanError("This period still has disciplines, classes or exams. Only an empty period can be deleted.")
    conn.execute("DELETE FROM app_meta WHERE key = ? OR (key = ? AND value = ?)", (f"academic_space:{uid}", CURRENT_KEY, uid))
    conn.commit()


# ---------------------------------------------------------------- defaults

FALLBACKS = {"class_reminder": "", "exam_reminder": "1440", "class_length": "110", "passing_grade": "5"}
REMINDER_MINUTES = (0, 5, 10, 15, 30, 60, 1440, 10080)  # app_defaults.reminder_choices says them
LENGTH_CHOICES = (("50", "50 minutes"), ("80", "80 minutes"), ("90", "90 minutes"), ("100", "100 minutes"), ("110", "110 minutes"),
                  ("120", "2 hours"), ("150", "150 minutes"), ("180", "3 hours"))
GRADE_CHOICES = ("4", "5", "6", "50", "60")


def defaults(conn: sqlite3.Connection) -> dict[str, str]:
    """The module's settings, kept with the app's other defaults: the reminder of a class and of an exam (minutes before, empty for none),
    the usual length of a class in minutes, and the grade that passes."""
    def read() -> dict[str, str]:  # one query, and once a request: each discipline's standing asks for the passing grade
        keys = {app_defaults.KEYS[name]: name for name in FALLBACKS}
        stored = {r["key"]: r["value"] for r in conn.execute(
            "SELECT key, value FROM app_meta WHERE key IN (SELECT value FROM json_each(?))", (json.dumps(list(keys)),))}
        return {name: stored.get(key, FALLBACKS[name]) for key, name in keys.items()}

    return db.core.memo(conn, ("university defaults",), read)


def _minutes_or_none(value: str, field: str) -> str:
    value = (value or "").strip()
    if value and (not value.isdigit() or int(value) > 7 * 24 * 60):
        raise PlanError(f"{field} must be a number of minutes up to a week")
    return value


def save_defaults(conn: sqlite3.Connection, semester: dict[str, Any] | None, *, class_reminder: str, exam_reminder: str, class_length: str,
                  passing_grade: str, today: date | None = None) -> int:
    """Saves the defaults; a changed reminder is applied to the classes (or exam events) from today on. Returns how many events changed."""
    class_reminder, exam_reminder = _minutes_or_none(class_reminder, "The class reminder"), _minutes_or_none(exam_reminder, "The exam reminder")
    length = (class_length or "").strip()
    if not length.isdigit() or not 15 <= int(length) <= 600:
        raise PlanError("The length of a class is a number of minutes between 15 and 600")
    try:
        grade = float((passing_grade or "").replace(",", "."))
    except ValueError:
        raise PlanError("The passing grade must be a number") from None
    before = defaults(conn)
    for name, value in (("class_reminder", class_reminder), ("exam_reminder", exam_reminder), ("class_length", length), ("passing_grade", f"{grade:g}")):
        app_defaults.put(conn, name, value)
    changed = 0
    if semester and before["class_reminder"] != class_reminder:
        changed += _apply_reminders(conn, _future_events(conn, semester["uid"], "class", today), app_defaults.class_reminders(conn))
    if semester and before["exam_reminder"] != exam_reminder:
        changed += _apply_reminders(conn, _future_events(conn, semester["uid"], "exam", today), exam_reminders(conn))
    return changed


def exam_reminders(conn: sqlite3.Connection) -> list[int]:
    value = defaults(conn)["exam_reminder"]
    return [int(value)] if value else []


def _future_events(conn: sqlite3.Connection, semester_uid: str, kind: str, today: date | None) -> list[dict[str, Any]]:
    iso = (today or clock.today()).isoformat()
    if kind == "class":
        rows = conn.execute("SELECT e.uid FROM events e JOIN university_slots s ON s.series_uid = e.series_uid WHERE s.semester_uid = ? AND e.start_at >= ?", (semester_uid, iso))
    else:
        rows = conn.execute("SELECT e.uid FROM events e JOIN university_milestones m ON m.event_uid = e.uid WHERE m.semester_uid = ? AND e.start_at >= ?", (semester_uid, iso))
    return [e for e in (db.get_event(conn, r["uid"]) for r in rows.fetchall()) if e]


def _apply_reminders(conn: sqlite3.Connection, events: list[dict[str, Any]], reminders: list[int]) -> int:
    changed = 0
    for e in events:
        if list(e.get("reminders") or []) != reminders:
            db.upsert_event(conn, {**e, "reminders": reminders, "updated_at": _now()})
            changed += 1
    conn.commit()
    return changed


# ---------------------------------------------------------------- disciplines

def _teacher_uids(conn: sqlite3.Connection, tag: str) -> list[str]:
    rows = conn.execute("SELECT object_id FROM object_labels WHERE object_type = 'contact' AND label_name = ? COLLATE NOCASE", (tag,)).fetchall()
    return [r["object_id"] for r in rows]


def teachers(conn: sqlite3.Connection, tag: str) -> list[dict[str, str]]:
    """The contacts filed under a discipline's tag, by uid and name: every discipline's in one query a request, not a full contact
    (nine queries) for each teacher."""
    def read() -> dict[str, list[dict[str, str]]]:
        out: dict[str, list[dict[str, str]]] = {}
        for r in conn.execute("SELECT ol.label_name, ol.object_id, c.full_name FROM object_labels ol LEFT JOIN contacts c ON c.uid = ol.object_id "
                              "WHERE ol.object_type = 'contact' ORDER BY ol.rowid"):
            out.setdefault(r["label_name"].lower(), []).append({"uid": r["object_id"], "name": r["full_name"] or ""})
        return out

    return db.core.memo(conn, ("teachers by tag",), read).get(tag.lower(), [])


def disciplines(conn: sqlite3.Connection, semester: dict[str, Any]) -> list[dict[str, Any]]:
    counted = _semester_counts(conn, semester["uid"])
    none = dict.fromkeys(_COUNTED, 0)
    return [{**t, "teachers": teachers(conn, t["name"]), **counted.get(t["name"].lower(), none)}
            for t in db.core.memo(conn, ("tags of code", semester["shelf_name"].lower()), lambda: tags.tags_of_code(conn, semester["shelf_name"]))]


_COUNTED = {key: f"SELECT lower(discipline_tag), COUNT(*) FROM university_{key} WHERE semester_uid = ? GROUP BY lower(discipline_tag)"
            for key in ("slots", "milestones", "readings", "topics")}


def _semester_counts(conn: sqlite3.Connection, semester_uid: str) -> dict[str, dict[str, int]]:
    """Every discipline's counts at once, four statements a semester instead of four a discipline (the search page and the
    overview list every discipline), and once a request."""
    def read() -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for key, sql in _COUNTED.items():
            for row in conn.execute(sql, (semester_uid,)):
                out.setdefault(row[0], dict.fromkeys(_COUNTED, 0))[key] = row[1]
        return out

    return db.core.memo(conn, ("semester counts", semester_uid), read)


_FOLD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")  # what COLLATE NOCASE folds: ASCII letters only
# A semester's rows of one table, read once a request for all its disciplines; each discipline's are picked out in the same order.
_SEMESTER_ROWS = {
    "sheet": "SELECT * FROM university_sheet WHERE semester_uid = ? ORDER BY position",
    "slots": "SELECT * FROM university_slots WHERE semester_uid = ?",
    "grades": "SELECT item_id, grade, discipline_tag FROM university_grades WHERE semester_uid = ?",
}


def semester_rows(conn: sqlite3.Connection, which: str, semester_uid: str, discipline: str) -> list[dict[str, Any]]:
    every = db.core.memo(conn, ("semester rows", which, semester_uid), lambda: [dict(r) for r in conn.execute(_SEMESTER_ROWS[which], (semester_uid,))])
    folded = (discipline or "").translate(_FOLD)
    return [dict(r) for r in every if (r["discipline_tag"] or "").translate(_FOLD) == folded]  # copies: a caller may change its own


def count_items(conn: sqlite3.Connection, semester_uid: str, tag: str) -> dict[str, int]:
    return _semester_counts(conn, semester_uid).get(tag.lower(), dict.fromkeys(_COUNTED, 0))


def _split_names(text: str) -> list[str]:
    seen: dict[str, str] = {}
    for part in (text or "").replace(",", "\n").splitlines():
        part = part.strip()
        if part:
            seen.setdefault(part.lower(), part)
    return list(seen.values())


def save_discipline(conn: sqlite3.Connection, semester: dict[str, Any], *, old: str, name: str, color: str, icon: str,
                    teacher_names: str | None, colors) -> str:
    """Creates a discipline (a tag on the semester's shelf) or restyles and renames one; teachers are contacts that carry its tag."""
    name = name.strip()
    if not name:
        raise PlanError("A discipline needs a name")
    code = semester["shelf_name"]
    taken = tags.get_tag(conn, name)
    if taken and taken["name"].lower() != (old or "").lower():
        raise PlanError(f"{name} is already a tag")
    if old and old.lower() != name.lower():
        db.rename_label(conn, old, name)
    db.upsert_label_config(conn, {"name": name, "color": color or "gray", "icon": icon or "", "code": code,
                                  **({} if old else {"label_group": semester_group(conn, semester) or "", "created_at": _now()})})
    if old and old.lower() != name.lower():
        for table in ("university_topics",):
            conn.execute(f"UPDATE {table} SET discipline_tag = ? WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE", (name, semester["uid"], old))
        for table in ("university_slots", "university_milestones", "university_readings", "university_sheet", "university_lessons"):
            conn.execute(f"UPDATE {table} SET discipline_tag = ? WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE", (name, semester["uid"], old))
        conn.commit()
        _retitle_classes(conn, semester["uid"], name)
    if teacher_names is not None:
        wanted = db.resolve_contact_entries(conn, _split_names(teacher_names))
        for uid in _teacher_uids(conn, name):
            if uid not in wanted:
                _tag_item(conn, "contact", uid, name, False)
        for uid in wanted:
            _tag_item(conn, "contact", uid, name)
    return name


_SMALL_WORDS = {"a", "an", "and", "of", "the", "in", "to", "for", "si", "și", "de", "din", "la", "în", "cu", "pe", "al", "ale"}


def auto_abbreviation(name: str) -> str:
    """The short name a discipline starts with: the first word of its title ("Istoria Arheologiei" is "Istoria"). It is generated once and then editable."""
    words = name.replace("-", " ").split()
    return words[0] if words else name.strip()


def quick_discipline(conn: sqlite3.Connection, semester: dict[str, Any], name: str, colors) -> str:
    """A discipline made from its name alone (typed in the timetable): a colour no other discipline of the semester uses yet, and an abbreviation."""
    name = name.strip()
    known = next((d["name"] for d in disciplines(conn, semester) if d["name"].lower() == name.lower()), None)
    if known:
        return known
    taken = {(d.get("color") or "") for d in disciplines(conn, semester)}
    color = next((c for c in colors if c not in taken and c not in ("gray", "slate", "sand", "brown")), "blue")
    saved = save_discipline(conn, semester, old="", name=name, color=color, icon="book-open", teacher_names=None, colors=colors)
    save_sheet(conn, semester["uid"], saved, {"abbreviation": auto_abbreviation(saved)})
    return saved


def tag_teachers(conn: sqlite3.Connection, discipline: str, entries: list[str]) -> list[str]:
    """Contact uids for a list of picked uids and typed names (a typed name becomes a contact), each carrying the discipline's tag."""
    uids = db.resolve_contact_entries(conn, [e for e in entries if e])
    for uid in uids:
        _tag_item(conn, "contact", uid, discipline)
    return uids


def semester_teachers(conn: sqlite3.Connection, semester: dict[str, Any]) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for d in disciplines(conn, semester):
        for t in d["teachers"]:
            seen.setdefault(t["uid"], t)
    return sorted(seen.values(), key=lambda t: t["name"].lower())


def removal_blockers(conn: sqlite3.Connection, semester: dict[str, Any], tag: str) -> str | None:
    counts = count_items(conn, semester["uid"], tag)
    parts = [f"{counts[k]} {label}" for k, label in (("slots", "timetable slots"), ("milestones", "milestones"), ("readings", "readings")) if counts[k]]
    if parts:
        return f"{tag} still has {', '.join(parts)}. Remove them first."
    return None


def remove_discipline(conn: sqlite3.Connection, semester: dict[str, Any], tag: str) -> None:
    problem = removal_blockers(conn, semester, tag)
    if problem:
        raise PlanError(problem)
    for uid in _teacher_uids(conn, tag):
        _tag_item(conn, "contact", uid, tag, False)
    conn.execute("DELETE FROM university_topics WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE", (semester["uid"], tag))
    conn.commit()
    db.delete_label_config(conn, tag)


# ---------------------------------------------------------------- timetable

def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def first_class_date(start: date, weekday: int, weeks: str) -> date:
    """The first day on or after `start` that falls on `weekday` in a week of the wanted parity; week 1 is the week of `start`."""
    d = start
    for _ in range(21):
        index = (_monday(d) - _monday(start)).days // 7
        if d.weekday() == weekday and (weeks == "all" or (index % 2 == 0) == (weeks == "odd")):
            return d
        d += timedelta(days=1)
    raise PlanError("No class day was found")


def slot_rule(weekday: int, weeks: str, until: date) -> str:
    return f"FREQ=WEEKLY;INTERVAL={1 if weeks == 'all' else 2};BYDAY={_BYDAY[weekday]};UNTIL={until.isoformat()}"


def _class_title(discipline: str, kind: str) -> str:
    return f"{discipline} {SLOT_KINDS.get(kind, 'Class')}".strip()


def _validate_slot(slot: dict[str, Any]) -> dict[str, Any]:
    try:
        weekday = int(slot.get("weekday"))
    except (TypeError, ValueError):
        raise PlanError("Pick a weekday") from None
    if not 0 <= weekday <= 6:
        raise PlanError("Pick a weekday")
    start, end = _clock(slot.get("start"), "Start time"), _clock(slot.get("end"), "End time")
    if end <= start:
        raise PlanError("The class ends before it starts")
    weeks = slot.get("weeks") or "all"
    if weeks not in PARITY:
        raise PlanError("Weeks must be every, odd or even")
    kind = slot.get("kind") or "lecture"
    return {"weekday": weekday, "start": start.strftime("%H:%M"), "end": end.strftime("%H:%M"), "weeks": weeks,
            "kind": kind if kind in SLOT_KINDS else "other", "room": (slot.get("room") or "").strip(),
            "teachers": [t for t in (slot.get("teachers") or []) if t]}


def _class_end(semester: dict[str, Any]) -> date:
    end = _date(semester.get("class_end_date") or semester.get("end_date"), "Class end date")
    if not end:
        raise PlanError("Set the class end date of the semester first")
    return end


def _planned_dates(conn: sqlite3.Connection, semester: dict[str, Any], slot: dict[str, Any]) -> list[date]:
    start = _date(semester.get("start_date"), "Semester start date", True)
    until = _class_end(semester)
    first = first_class_date(start, slot["weekday"], slot["weeks"])
    step = 7 if slot["weeks"] == "all" else 14
    calendars = db.list_holidays_by_calendar(conn)
    policy = {"holiday_calendar": semester.get("holiday_calendar"), "exclude_saturday": 0, "exclude_sunday": 0}
    from . import recurrence_expand
    dates, d = [], first
    while d <= until:
        if not recurrence_expand.is_excluded_by_policy(d, policy, calendars):
            dates.append(d)
        d += timedelta(days=step)
    return dates


def _follow_split(conn: sqlite3.Connection, old_series: str, new_series: str) -> None:
    """The later half of a class series that was split (a class deleted, or an edit from some day on) is a slot of the same kind."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'university_slots'").fetchone():
        return
    row = conn.execute("SELECT * FROM university_slots WHERE series_uid = ?", (old_series,)).fetchone()
    if row:
        conn.execute("INSERT OR IGNORE INTO university_slots (series_uid, semester_uid, discipline_tag, kind, weeks, continues) VALUES (?, ?, ?, ?, ?, ?)",
                     (new_series, row["semester_uid"], row["discipline_tag"], row["kind"], row["weeks"], old_series))
        conn.commit()


event_series.SPLIT_HOOKS.append(_follow_split)
event_series.SPLIT_ON_DELETE.append(lambda conn, series_uid: bool(
    conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'university_slots'").fetchone()
    and conn.execute("SELECT 1 FROM university_slots WHERE series_uid = ?", (series_uid,)).fetchone()))


def series_members(conn: sqlite3.Connection, series_uid: str) -> list[dict[str, Any]]:
    return event_series.members(conn, series_uid)


def _moved_classes(conn: sqlite3.Connection) -> set[str]:
    return db.core.memo(conn, ("moved classes",), lambda: {r["event_uid"] for r in conn.execute(
        "SELECT event_uid FROM university_attendance WHERE moved_start != ''")})


def list_slots(conn: sqlite3.Connection, semester_uid: str, discipline: str | None = None, history: bool = False) -> list[dict[str, Any]]:
    """The timetable, read from the event series themselves. The past half of a slot edited from some day on is left out unless `history`."""
    key = ("slots", semester_uid, (discipline or "").lower(), history)  # the overview asks for each discipline's timetable twice
    _read_semester_series(conn, semester_uid)
    return db.core.memo(conn, key, lambda: _list_slots(conn, semester_uid, discipline, history))


def _read_semester_series(conn: sqlite3.Connection, semester_uid: str) -> None:
    """Every series of the semester and its classes in two queries, put where series_members and event_series.get_series look,
    instead of two queries for each slot of each discipline."""
    def read() -> bool:
        uids = [r["series_uid"] for r in conn.execute("SELECT DISTINCT series_uid FROM university_slots WHERE semester_uid = ?", (semester_uid,))]
        every = db.events_of_many_series(conn, uids)
        for uid, events in every.items():
            db.core.memo_seed(conn, ("series members", uid), events)
        db.read_object_contacts(conn, "event", [e["uid"] for events in every.values() for e in events])  # each slot's teachers
        for row in conn.execute("SELECT * FROM event_series WHERE uid IN (SELECT value FROM json_each(?))", (json.dumps(uids),)):
            db.core.memo_seed(conn, ("series", row["uid"]), dict(row))
        return True

    db.core.memo(conn, ("semester series read", semester_uid), read)


def _list_slots(conn: sqlite3.Connection, semester_uid: str, discipline: str | None, history: bool) -> list[dict[str, Any]]:
    if discipline:
        rows = semester_rows(conn, "slots", semester_uid, discipline)
    else:
        rows = [dict(r) for r in conn.execute("SELECT * FROM university_slots WHERE semester_uid = ?", (semester_uid,))]
    out = []
    moved = _moved_classes(conn)
    for row in rows:
        members = series_members(conn, row["series_uid"])
        series = event_series.get_series(conn, row["series_uid"])
        if not members or not series:
            continue
        first = members[0]
        regular = next((m for m in members if m["uid"] not in moved), first)  # a class made up on another day is not what the slot says
        parts = event_series.parts_of(series["rule"])
        out.append({"series_uid": row["series_uid"], "continues": row["continues"] if "continues" in row.keys() else None, "discipline": row["discipline_tag"], "kind": row["kind"], "weeks": row["weeks"],
                    "weekday": _BYDAY.index(parts.get("BYDAY", "MO").split(",")[0]), "start": regular["start_at"][11:16], "end": (regular.get("end_at") or "")[11:16],
                    "room": regular.get("location") or "", "count": len(members), "first": first["start_at"][:10], "last": members[-1]["start_at"][:10],
                    "teachers": [c["uid"] for c in db.list_object_contacts(conn, "event", regular["uid"])]})
    if not history:
        out = [s for s in out if s["weeks"] != "once" and not _superseded(s, out)]
    out.sort(key=lambda s: (s["weekday"], s["start"]))
    return out


def add_class(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, kind: str, day: str, start: str, end: str, room: str = "") -> str:
    """One class on a date of its own (a make-up class, or an extra one). It is a slot of one occurrence, kept out of the weekly timetable.
    Returns the uid of the new class."""
    when = _date(day, "Date")
    if not when:
        raise PlanError("A class needs a date")
    slot = _validate_slot({"weekday": when.weekday(), "start": start, "end": end, "weeks": "all", "kind": kind, "room": room})
    now = _now()
    row = {"uid": str(uuid.uuid4()), "title": _class_title(discipline, slot["kind"]), "description": "", "start_at": f"{when.isoformat()}T{slot['start']}",
           "end_at": f"{when.isoformat()}T{slot['end']}", "all_day": 0, "location": slot["room"], "status": "active", "tags": _labels(conn, discipline),
           "reminders": app_defaults.class_reminders(conn), "holiday_calendar": None, "created_at": now, "updated_at": now}
    db.upsert_event(conn, row)
    _tag_item(conn, "event", row["uid"], discipline)
    event_series.create_series(conn, row, slot_rule(slot["weekday"], "all", when))
    series = (db.get_event(conn, row["uid"]) or {}).get("series_uid")
    if not series:
        raise PlanError("The class could not be created")
    conn.execute("INSERT INTO university_slots (series_uid, semester_uid, discipline_tag, kind, weeks) VALUES (?, ?, ?, ?, 'once')",
                 (series, semester["uid"], discipline, slot["kind"]))
    conn.commit()
    return row["uid"]


def _superseded(slot: dict[str, Any], slots: list[dict[str, Any]]) -> bool:
    """The past half of a slot that was edited from some day on: a later series of the same discipline starts right after it ends, or says it continues it."""
    if any(o["continues"] == slot["series_uid"] for o in slots):
        return True
    last = date.fromisoformat(slot["last"])
    return any(o is not slot and o["discipline"].lower() == slot["discipline"].lower()
               and timedelta(0) < date.fromisoformat(o["first"]) - last <= timedelta(days=21) for o in slots)


def current_series(conn: sqlite3.Connection, semester_uid: str, series_uid: str) -> str:
    """A window opened before an edit still holds the series the edit cut short; the slot it stands for is the series that continues it."""
    seen = set()
    while series_uid and series_uid not in seen:
        seen.add(series_uid)
        nxt = conn.execute("SELECT series_uid FROM university_slots WHERE semester_uid = ? AND continues = ?", (semester_uid, series_uid)).fetchone()
        if not nxt or not series_members(conn, nxt["series_uid"]):  # a later half whose classes are all gone leaves the earlier one as the slot
            break
        series_uid = nxt["series_uid"]
    return series_uid


def _slot_by_series(conn: sqlite3.Connection, semester_uid: str, series_uid: str) -> dict[str, Any] | None:
    return next((s for s in list_slots(conn, semester_uid) if s["series_uid"] == series_uid), None)


def _chain(conn: sqlite3.Connection, semester_uid: str, series_uid: str) -> list[str]:
    """The series of one slot from the semester's start: the halves earlier edits cut it into (oldest first), then `series_uid` itself."""
    out = [series_uid]
    while True:
        row = conn.execute("SELECT continues FROM university_slots WHERE series_uid = ? AND semester_uid = ?", (out[0], semester_uid)).fetchone()
        if not row or not row["continues"] or row["continues"] in out:
            return out
        out.insert(0, row["continues"])


def plan_slot(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, slot: dict[str, Any], series_uid: str | None = None,
              today: date | None = None) -> dict[str, Any]:
    """What saving a slot creates and what a rebuild would lose: classes with typed descriptions or attendance on days the new timetable has no
    class. A slot is always saved from the semester's start, so `today` only stays for older callers."""
    slot = _validate_slot(slot)
    dates = _planned_dates(conn, semester, slot)
    lost: list[str] = []
    rebuilds = True
    if series_uid:
        members = [m for uid in _chain(conn, semester["uid"], series_uid) for m in series_members(conn, uid)]
        old = _slot_by_series(conn, semester["uid"], series_uid)
        if old and old["weekday"] == slot["weekday"] and old["weeks"] == slot["weeks"]:
            rebuilds = False
        else:
            keep = {d.isoformat() for d in dates}
            marked = {r["event_uid"] for r in conn.execute("SELECT event_uid FROM university_attendance")}
            lost = [m["start_at"][:10] for m in members if m["start_at"][:10] not in keep and ((m.get("description") or "").strip() or m["uid"] in marked)]
    return {"classes": len(dates), "first": dates[0].isoformat() if dates else "", "last": dates[-1].isoformat() if dates else "",
            "rebuilds": rebuilds, "lost": lost, "past": 0, "slot": slot}


def save_slot(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, slot: dict[str, Any], series_uid: str | None = None,
              today: date | None = None) -> str:
    """Creates a slot's series, or edits the existing one from today on (the whole series when no class is past yet). Attendance marks and made-up
    classes of a rebuilt series are put back on the new events."""
    from . import university_attendance

    new_series = _save_slot(conn, semester, discipline, slot, series_uid, today)
    university_attendance.reattach(conn, semester["uid"], discipline)
    return new_series


def _save_slot(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, slot: dict[str, Any], series_uid: str | None = None,
               today: date | None = None) -> str:
    """Creates a slot's classes from the semester's start, or changes every class of the existing slot, the past ones too. The same weekday and
    weeks change the classes where they are (marks and notes stay); another weekday or weeks rebuild them, and `reattach` puts the marks back."""
    plan = plan_slot(conn, semester, discipline, slot, series_uid)
    slot = plan["slot"]
    if not plan["classes"]:
        raise PlanError("That timetable produces no classes between the semester start and the class end date. Check the weeks and the semester dates")
    title = _class_title(discipline, slot["kind"])
    chain = _chain(conn, semester["uid"], series_uid) if series_uid else []
    old_members = [m for uid in chain for m in series_members(conn, uid)]
    if series_uid and not old_members:
        raise PlanError("That timetable slot was changed or removed elsewhere. Close this window and open it again")
    if series_uid and not plan["rebuilds"]:
        moved = {r["event_uid"] for r in conn.execute("SELECT event_uid FROM university_attendance WHERE moved_start != ''")}
        for m in old_members:
            day = m["start_at"][:10]
            at = {} if m["uid"] in moved else {"start_at": f"{day}T{slot['start']}", "end_at": f"{day}T{slot['end']}"}  # a made-up class keeps its new time
            db.upsert_event(conn, {**m, "title": title, "location": slot["room"], **at, "updated_at": _now()})
            db.set_object_contacts(conn, "event", m["uid"], slot["teachers"])
        for uid in chain:
            conn.execute("UPDATE university_slots SET kind = ? WHERE series_uid = ?", (slot["kind"], uid))
        conn.commit()
        return series_uid
    kept = {m["start_at"][:10]: m.get("description") or "" for m in old_members}
    for uid in chain:
        members = series_members(conn, uid)
        if members:
            event_series.delete_scope(conn, members[0]["uid"], "all")
        conn.execute("DELETE FROM university_slots WHERE series_uid = ?", (uid,))
    dates = _planned_dates(conn, semester, slot)
    first = dates[0]
    until = _class_end(semester)
    now = _now()
    row = {"uid": str(uuid.uuid4()), "title": title, "description": "", "start_at": f"{first.isoformat()}T{slot['start']}",
           "end_at": f"{first.isoformat()}T{slot['end']}", "all_day": 0, "location": slot["room"], "status": "active", "tags": _labels(conn, discipline),
           "reminders": app_defaults.class_reminders(conn), "holiday_calendar": semester.get("holiday_calendar"), "created_at": now, "updated_at": now}
    db.upsert_event(conn, row)
    _tag_item(conn, "event", row["uid"], discipline)
    event_series.create_series(conn, row, slot_rule(slot["weekday"], slot["weeks"], until), contacts=slot["teachers"])
    new_series = (db.get_event(conn, row["uid"]) or {}).get("series_uid")
    if not new_series:
        raise PlanError("The classes could not be created")
    conn.execute("INSERT INTO university_slots (series_uid, semester_uid, discipline_tag, kind, weeks) VALUES (?, ?, ?, ?, ?)",
                 (new_series, semester["uid"], discipline, slot["kind"], slot["weeks"]))
    conn.commit()
    for m in series_members(conn, new_series):
        text = kept.get(m["start_at"][:10])
        if text:
            db.upsert_event(conn, {**m, "description": text})
    return new_series


def delete_slot(conn: sqlite3.Connection, semester_uid: str, series_uid: str) -> int:
    members = series_members(conn, series_uid)
    if not members:
        conn.execute("DELETE FROM university_slots WHERE series_uid = ?", (series_uid,))
        conn.commit()
        return 0
    removed = event_series.delete_scope(conn, members[0]["uid"], "all")
    conn.execute("DELETE FROM university_slots WHERE series_uid = ?", (series_uid,))
    conn.commit()
    return removed


def _retitle_classes(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> None:
    for row in conn.execute("SELECT series_uid, kind FROM university_slots WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE", (semester_uid, discipline)).fetchall():
        for m in series_members(conn, row["series_uid"]):
            db.upsert_event(conn, {**m, "title": _class_title(discipline, row["kind"]), "updated_at": _now()})


def plan_class_end(conn: sqlite3.Connection, semester_uid: str, new_end: date) -> dict[str, int]:
    """What moving the class end date does to every class series: classes removed (and how many carry typed text) and classes added."""
    removed = texts = added = 0
    for slot in list_slots(conn, semester_uid):
        for m in series_members(conn, slot["series_uid"]):
            if m["start_at"][:10] > new_end.isoformat():
                removed += 1
                texts += 1 if (m.get("description") or "").strip() else 0
        if date.fromisoformat(slot["last"]) < new_end:
            semester = get_semester(conn, semester_uid) or {}
            candidate = dict(semester, class_end_date=new_end.isoformat())
            have = {m["start_at"][:10] for m in series_members(conn, slot["series_uid"])}
            added += len([d for d in _planned_dates(conn, candidate, _validate_slot(slot)) if d.isoformat() not in have and d.isoformat() > slot["last"]])
    return {"removed": removed, "removed_with_text": texts, "added": added}


def set_class_end(conn: sqlite3.Connection, semester_uid: str, new_end: date) -> dict[str, int]:
    """Shortens or extends every class series of the semester to `new_end`; exams, tasks and one-off events are never touched."""
    summary = plan_class_end(conn, semester_uid, new_end)
    semester = get_semester(conn, semester_uid)
    for slot in list_slots(conn, semester_uid):
        series = event_series.get_series(conn, slot["series_uid"])
        members = series_members(conn, slot["series_uid"])
        for m in members:
            if m["start_at"][:10] > new_end.isoformat():
                db.delete_event(conn, m["uid"])
        parts = event_series.parts_of(series["rule"])
        parts["UNTIL"] = new_end.isoformat()
        series["rule"] = event_series.join_parts(parts)
        remaining = series_members(conn, slot["series_uid"])
        if remaining and date.fromisoformat(slot["last"]) < new_end:
            template = dict(remaining[-1], description="")
            limit = datetime.combine(new_end, time.max).replace(microsecond=0)
            event_series._generate(conn, series, template, None, event_series._minute(remaining[-1]["start_at"]), limit)
            series["extended_until"] = max(series.get("extended_until") or "", new_end.isoformat())
        event_series._save_series(conn, series)
    conn.execute("UPDATE university_semesters SET class_end_date = ? WHERE uid = ?", (new_end.isoformat(), semester_uid))
    conn.commit()
    del semester
    return summary


# ---------------------------------------------------------------- syllabus

def topic_text(number: int, title: str) -> str:
    return f"{number}. {title}"


TOPIC_KINDS = {"lecture": "Lectures", "seminar": "Seminars", "lab": "Labs", "competence": "Competences"}


def list_topics(conn: sqlite3.Connection, semester_uid: str, discipline: str, kind: str | None = None) -> list[dict[str, Any]]:
    """The planned contents of a discipline (all class kinds, or one) or, with kind "competence", its competences."""
    where, args = ("AND kind = ?", [kind]) if kind else ("AND kind != 'competence'", [])
    rows = conn.execute(f"SELECT * FROM university_topics WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE {where} ORDER BY kind, number, title",
                        (semester_uid, discipline, *args)).fetchall()
    out = []
    for r in rows:
        events = [x["event_uid"] for x in conn.execute(
            "SELECT c.event_uid FROM university_topic_classes c JOIN events e ON e.uid = c.event_uid WHERE c.topic_uid = ?", (r["uid"],))]
        out.append({**dict(r), "events": events})
    return out


def syllabus_text(conn: sqlite3.Connection, semester_uid: str, discipline: str, kind: str = "lecture") -> str:
    return "\n".join(f"{t['number']}. {t['title']}{' ' + '*' * t['importance'] if t['importance'] else ''}" for t in list_topics(conn, semester_uid, discipline, kind))


def save_syllabus(conn: sqlite3.Connection, semester_uid: str, discipline: str, text: str, kind: str = "lecture") -> int:
    """Replaces the topics of one kind with a pasted list (used by imports); see `save_topic_rows` for the page's own rows."""
    return save_topic_rows(conn, semester_uid, discipline, [(t.number, t.title, t.importance) for t in study_lists.parse_themes(text)], kind)


def save_topic_rows(conn: sqlite3.Connection, semester_uid: str, discipline: str, rows: list[tuple[Any, str, Any]], kind: str = "lecture") -> int:
    """Replaces the topics of one kind with rows of (number, title, importance); a blank number continues the count, a blank title drops the row,
    and a topic that keeps its number and title keeps its uid and its classes."""
    themes, last = [], 0
    for number, title, importance in rows:
        title = (title or "").strip()
        if not title:
            continue
        try:
            n = int(str(number).strip())
        except ValueError:
            n = last + 1
        try:
            stars = max(0, min(int(str(importance).strip() or 0), 3))
        except ValueError:
            stars = 0
        last = n
        themes.append(study_lists.Theme(n, title, stars))
    existing = list_topics(conn, semester_uid, discipline, kind)
    old = {(t["number"], t["title"]): t["uid"] for t in existing}
    by_number = {t["number"]: t["uid"] for t in existing}
    keep: set[str] = set()
    for t in themes:
        uid = old.get((t.number, t.title))
        if not uid and by_number.get(t.number) not in keep:
            uid = by_number.get(t.number)  # the same number with a new title is the same topic, renamed
        uid = uid or str(uuid.uuid4())
        keep.add(uid)
        conn.execute("INSERT INTO university_topics (uid, semester_uid, discipline_tag, number, title, kind, importance) VALUES (?, ?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(uid) DO UPDATE SET importance = excluded.importance, title = excluded.title, number = excluded.number",
                     (uid, semester_uid, discipline, t.number, t.title, kind, t.importance))
    for uid in set(t["uid"] for t in existing) - keep:
        conn.execute("DELETE FROM university_topics WHERE uid = ?", (uid,))
        conn.execute("DELETE FROM university_topic_classes WHERE topic_uid = ?", (uid,))
    conn.commit()
    return len(themes)


def _links_table(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    """Every class's topics and competences, read in one query per connection (a page asked for them class by class, hundreds of times)."""
    token = conn.total_changes
    held = getattr(conn, "_class_links", None)
    if held is not None and held[0] == token:
        return held[1]
    table: dict[str, list[dict[str, Any]]] = {}
    for r in conn.execute("SELECT c.event_uid AS _event, t.* FROM university_topic_classes c JOIN university_topics t ON t.uid = c.topic_uid ORDER BY t.number"):
        row = dict(r)
        table.setdefault(row.pop("_event"), []).append(row)
    try:
        conn._class_links = (token, table)
    except AttributeError:
        pass
    return table


def class_links(conn: sqlite3.Connection, event_uid: str) -> dict[str, list[dict[str, Any]]]:
    """The planned contents and competences applied to one class."""
    rows = _links_table(conn).get(event_uid, [])
    return {"topics": [dict(r) for r in rows if r["kind"] != "competence"], "competences": [dict(r) for r in rows if r["kind"] == "competence"]}


def composed_text(conn: sqlite3.Connection, event_uid: str) -> str:
    """What the module writes into a class description: the topic, then the competences."""
    links = class_links(conn, event_uid)
    lines = [topic_text(t["number"], t["title"]) for t in links["topics"]]
    if links["competences"]:
        lines.append("Competences: " + "; ".join(f"{c['number']}. {c['title']}" for c in links["competences"]))
    return "\n".join(lines)


def _write_description(conn: sqlite3.Connection, event_uid: str, text: str) -> None:
    event = db.get_event(conn, event_uid)
    db.upsert_event(conn, {**event, "description": text, "updated_at": _now()})


def assign_topic(conn: sqlite3.Connection, topic_uid: str, event_uid: str, *, force: bool = False) -> str:
    """Places a topic on a class. The class description is left to the user; the window of the class shows the topic. Returns "written"."""
    topic = conn.execute("SELECT * FROM university_topics WHERE uid = ?", (topic_uid,)).fetchone()
    event = db.get_event(conn, event_uid)
    if not topic or not event:
        raise PlanError("The topic or the class no longer exists")
    conn.execute("DELETE FROM university_topic_classes WHERE event_uid = ? AND topic_uid IN (SELECT uid FROM university_topics WHERE kind != 'competence')", (event_uid,))
    conn.execute("INSERT OR IGNORE INTO university_topic_classes (topic_uid, event_uid) VALUES (?, ?)", (topic_uid, event_uid))
    conn.commit()
    return "written"


def unassign_topic(conn: sqlite3.Connection, event_uid: str) -> None:
    conn.execute("DELETE FROM university_topic_classes WHERE event_uid = ?", (event_uid,))
    conn.commit()


def class_events(conn: sqlite3.Connection, semester_uid: str, discipline: str, kind: str | None = None) -> list[dict[str, Any]]:
    rows = []
    for slot in list_slots(conn, semester_uid, discipline, history=True):
        if kind and slot["kind"] != kind:
            continue
        rows += series_members(conn, slot["series_uid"])
    return sorted(rows, key=lambda e: (e["start_at"], e["uid"]))


def plan_assign_in_order(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> dict[str, Any]:
    """Pairs the unplaced topics of each class kind, in order, with the classes of that kind that have no text; classes with typed text are named, not touched."""
    pairs, blocked, left_over = [], [], 0
    for kind in ("lecture", "seminar", "lab"):
        topics = [t for t in list_topics(conn, semester_uid, discipline, kind) if not t["events"]]
        placed = {r["event_uid"] for r in conn.execute("SELECT event_uid FROM university_topic_classes")}
        free = [c for c in class_events(conn, semester_uid, discipline, kind) if c["uid"] not in placed]
        pairs += [(t["uid"], c["uid"], t["number"], t["title"], c["start_at"][:10]) for t, c in zip(topics, free)]
        left_over += max(0, len(topics) - len(free))
    return {"pairs": pairs, "blocked": blocked, "left_over": left_over}


def apply_assign_in_order(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> int:
    plan = plan_assign_in_order(conn, semester_uid, discipline)
    for topic_uid, event_uid, *_ in plan["pairs"]:
        assign_topic(conn, topic_uid, event_uid)
    return len(plan["pairs"])


# ---------------------------------------------------------------- readings

READING_CATEGORIES = {"obligatory": "Obligatory", "recommended": "Recommended", "auxiliary": "Auxiliary"}


def save_reading(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, *, task_uid: str | None, title: str = "", author: str = "",
                 due: str = "", status: str = "", citation_id: str = "", locator: str = "", category: str = "", notes: str = "") -> str:
    """A reference of the bibliography points at an entry of the library, with the page or chapter, a category and notes. It makes no task.
    With no `citation_id`, a title (and author) makes a new library entry on the spot. The returned id is kept in the `task_uid` column, which
    only older references still use for a task (`due` and `status` are read for those and ignored for new ones)."""
    citation = db.get_citation(conn, citation_id) if citation_id else None
    if citation_id and not citation:
        raise PlanError("That book is not in the library")
    title = title.strip()
    if not citation:
        if not title:
            raise PlanError("A reference needs a book")
        citation_id = _new_library_entry(conn, title, author)
    locator = (locator or "").strip()
    category = category if category in READING_CATEGORIES else "recommended"
    existing = conn.execute("SELECT 1 FROM university_readings WHERE task_uid = ?", (task_uid,)).fetchone() if task_uid else None
    task_uid = task_uid if existing else str(uuid.uuid4())
    old = db.get_task(conn, task_uid) if existing else None
    if old:
        db.upsert_task(conn, {**old, "title": f"{(citation or {}).get('title') or title}, {locator}" if locator else ((citation or {}).get("title") or title),
                              "description": (notes or "").strip(), "updated_at": _now()})
    conn.execute("INSERT INTO university_readings (task_uid, semester_uid, discipline_tag, author, citation_id, locator, category, notes) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT(task_uid) DO UPDATE SET discipline_tag = excluded.discipline_tag, author = excluded.author, citation_id = excluded.citation_id, "
                 "locator = excluded.locator, category = excluded.category, notes = excluded.notes",
                 (task_uid, semester["uid"], discipline, "", citation_id, locator, category, (notes or "").strip()))
    conn.commit()
    return task_uid


def _new_library_entry(conn: sqlite3.Connection, title: str, author: str) -> str:
    """The library entry for a reference typed by hand: the book the library already has under that title, else a new one with the author."""
    from . import api_library

    row = {"type": "book", "title": title, "authors": api_library._authors([a.strip() for a in (author or "").split(";") if a.strip()])}
    twin = db.find_duplicate(conn, row, "")
    if twin:
        return twin["uid"]
    return api_library.save_entry(conn, entry={"type": "book", "title": title, "authors": [a.strip() for a in (author or "").split(";") if a.strip()]})["uid"]


def list_readings(conn: sqlite3.Connection, semester_uid: str, discipline: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM university_readings WHERE semester_uid = ?"
    args: list[Any] = [semester_uid]
    if discipline:
        sql += " AND discipline_tag = ? COLLATE NOCASE"
        args.append(discipline)
    out = []
    rows = conn.execute(sql, args).fetchall()
    tasks_of = {t["uid"]: t for t in db.get_tasks(conn, [r["task_uid"] for r in rows if r["task_uid"]])}  # in two statements
    for r in rows:
        task = tasks_of.get(r["task_uid"])
        citation = db.get_citation(conn, r["citation_id"]) if r["citation_id"] else None
        if not task and not citation:
            continue
        title = citation["title"] if citation else task["title"]
        author = db.format_citation_authors(citation["authors"]) if citation else (r["author"] or "")
        out.append({"task_uid": r["task_uid"], "discipline": r["discipline_tag"], "title": title, "author": author, "locator": r["locator"] or "",
                    "category": r["category"] or "recommended", "category_label": READING_CATEGORIES.get(r["category"] or "recommended", "Recommended"),
                    "notes": r["notes"] or "", "due": (task.get("due_at") or "")[:10] if task else "", "status": task["status"] if task else "", "citation_id": r["citation_id"] or ""})
    out.sort(key=lambda x: (list(READING_CATEGORIES).index(x["category"]) if x["category"] in READING_CATEGORIES else 9, x["title"]))
    return out


def delete_reading(conn: sqlite3.Connection, task_uid: str) -> None:
    db.delete_task(conn, task_uid)
    conn.execute("DELETE FROM university_readings WHERE task_uid = ?", (task_uid,))
    conn.commit()


# ---------------------------------------------------------------- notebook

def lecture_notes(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> list[dict[str, str]]:
    """The notes filed under the discipline's tag, which hold its lecture notes."""
    rows = conn.execute(
        "SELECT n.uid, n.title FROM notebook_documents n JOIN object_labels o ON o.object_id = n.uid AND o.object_type = 'notebook' "
        "WHERE o.label_name = ? COLLATE NOCASE ORDER BY n.title", (discipline,)).fetchall() if _has_notes(conn) else []
    return [{"uid": r["uid"], "title": r["title"]} for r in rows]


def _has_notes(conn: sqlite3.Connection) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'notebook_documents'").fetchone())


# ---------------------------------------------------------------- JSON export and import (format: study_format.py)

def export_discipline(conn: sqlite3.Connection, semester: dict[str, Any], name: str) -> dict[str, Any]:
    d = next((x for x in disciplines(conn, semester) if x["name"].lower() == name.lower()), None)
    if not d:
        raise PlanError("No such discipline")
    return {"name": d["name"], "color": d.get("color") or "", "icon": d.get("icon") or "", "teachers": [t["name"] for t in d["teachers"]],
            "timetable": [{"weekday": s["weekday"], "start": s["start"], "end": s["end"], "room": s["room"], "kind": s["kind"], "weeks": s["weeks"]}
                          for s in list_slots(conn, semester["uid"], d["name"])],
            "themes": [{"number": t["number"], "title": t["title"], "importance": t["importance"]} for t in list_topics(conn, semester["uid"], d["name"])],
            "exams": [{"title": e["title"], "date": e["day"] or e["due"], "time": e["start"], "weight": e["weight"]} for e in _evaluation().list_milestones(conn, semester["uid"], d["name"])],
            "readings": [{"title": r["title"], "author": r["author"]} for r in list_readings(conn, semester["uid"], d["name"])]}


def export_semester(conn: sqlite3.Connection, semester: dict[str, Any]) -> dict[str, Any]:
    return {"name": semester["name"], "start_date": semester.get("start_date") or "", "end_date": semester.get("end_date") or "",
            "class_end_date": semester.get("class_end_date") or "",
            "disciplines": [export_discipline(conn, semester, d["name"]) for d in disciplines(conn, semester)]}


def _evaluation():
    from . import university_evaluation
    return university_evaluation


def _disciplines_of(kind: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    return [data] if kind == "discipline" else data["disciplines"]


def plan_import(conn: sqlite3.Connection, semester: dict[str, Any], kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """What importing a file would create in the current semester: one line per discipline, and what already exists."""
    lines, warnings = [], []
    have = {d["name"].lower() for d in disciplines(conn, semester)}
    for d in _disciplines_of(kind, data):
        lines.append(f"{d['name']}: {len(d['timetable'])} timetable slots, {len(d['themes'])} topics, {len(d['exams'])} exams, {len(d['readings'])} readings.")
        if d["name"].lower() in have:
            warnings.append(f"{d['name']} already exists; its timetable, exams and readings would be added to it.")
        if d["timetable"]:
            try:
                for slot in d["timetable"]:
                    _planned_dates(conn, semester, _validate_slot(slot))
            except PlanError as exc:
                warnings.append(f"{d['name']}: {exc}.")
    return {"lines": lines, "warnings": warnings, "blocked": any("class end date" in w or "Semester start" in w for w in warnings)}


def apply_import(conn: sqlite3.Connection, semester: dict[str, Any], kind: str, data: dict[str, Any], *, colors) -> int:
    """Creates the disciplines of an imported file in the current semester; returns how many disciplines were handled."""
    plan = plan_import(conn, semester, kind, data)
    if plan["blocked"]:
        raise PlanError("Set the semester start and class end dates first")
    for d in _disciplines_of(kind, data):
        known = next((x for x in disciplines(conn, semester) if x["name"].lower() == d["name"].lower()), None)
        if known:
            teacher_names = ", ".join(sorted({t["name"] for t in known["teachers"]} | set(d["teachers"])))
            save_discipline(conn, semester, old=known["name"], name=known["name"], color=known["color"], icon=known["icon"], teacher_names=teacher_names, colors=colors)
        else:
            save_discipline(conn, semester, old="", name=d["name"], color=d["color"] or "gray", icon=d["icon"], teacher_names=", ".join(d["teachers"]), colors=colors)
        name = known["name"] if known else d["name"]
        for slot in d["timetable"]:
            save_slot(conn, semester, name, slot)
        if d["themes"]:
            save_syllabus(conn, semester["uid"], name, "\n".join(f"{t['number']}. {t['title']}{' ' + '*' * t['importance'] if t['importance'] else ''}" for t in d["themes"]))
        for e in d["exams"]:
            if e["date"]:
                _evaluation().save_way(conn, semester["uid"], name, {"id": "", "name": e["title"], "weight": "" if e["weight"] is None else f"{e['weight']:g}", "subs": [],
                                                       "milestones": [{"title": e["title"], "day": e["date"], "start": e["time"] or "09:00"}]})
        for r in d["readings"]:
            save_reading(conn, semester, name, task_uid=None, title=r["title"], author=r["author"], due="", status="active")
    return len(_disciplines_of(kind, data))




# ---------------------------------------------------------------- lecture notes

LECTURE_TEMPLATE = "Lecture"
LECTURE_FIELDS = ("discipline", "date", "topic", "lecture number")


def ensure_lecture_template(conn: sqlite3.Connection) -> str:
    """The notebook template a class note starts from; made once, then left to the user to restyle."""
    row = conn.execute("SELECT uid FROM notebook_documents WHERE is_template = 1 AND title = ? COLLATE NOCASE", (LECTURE_TEMPLATE,)).fetchone()
    if row:
        return row["uid"]
    uid, now = str(uuid.uuid4()), _now()
    db.upsert_notebook_document(conn, {"uid": uid, "title": LECTURE_TEMPLATE, "blocks": [], "document_type": "full", "note_type": "",
                                       "is_template": 1, "created_at": now, "updated_at": now, "properties": [{"key": k, "value": ""} for k in LECTURE_FIELDS]})
    return uid


def class_note(conn: sqlite3.Connection, event_uid: str) -> str | None:
    row = conn.execute("SELECT notebook_uid FROM notebook_properties WHERE key = 'class' AND value = ? LIMIT 1", (event_uid,)).fetchone()
    return row["notebook_uid"] if row else None


def class_notes_by_event(conn: sqlite3.Connection, event_uids: list[str]) -> dict[str, str]:
    if not event_uids:
        return {}
    every = db.core.memo(conn, ("class notes",), lambda: {  # every class note once a request, not once per discipline
        r["value"]: r["notebook_uid"] for r in conn.execute("SELECT value, notebook_uid FROM notebook_properties WHERE key = 'class' ORDER BY rowid")})
    return {uid: every[uid] for uid in event_uids if uid in every}


def open_class_note(conn: sqlite3.Connection, event_uid: str) -> str:
    """The note of one class: the existing one, or a new one from the Lecture template, filed under the discipline's tag."""
    existing = class_note(conn, event_uid)
    if existing:
        return existing
    event = db.get_event(conn, event_uid)
    slot = conn.execute("SELECT * FROM university_slots WHERE series_uid = ?", (event.get("series_uid") if event else None,)).fetchone()
    if not event or not slot:
        raise PlanError("That event is not a class of the semester")
    tag = slot["discipline_tag"]
    classes = class_events(conn, slot["semester_uid"], tag, "lecture")
    number = next((i + 1 for i, c in enumerate(classes) if c["uid"] == event_uid), len(classes) + 1)
    day = event["start_at"][:10]
    topic = composed_text(conn, event_uid).split("\nCompetences:")[0].strip() or (event.get("description") or "").strip()
    template = db.get_notebook_document(conn, ensure_lecture_template(conn))
    uid, now = str(uuid.uuid4()), _now()
    values = {"discipline": tag, "date": day, "topic": topic, "lecture number": str(number)}
    db.upsert_notebook_document(conn, {
        "uid": uid, "title": f"{tag} lecture {number}, {day}", "blocks": (db.get_notebook_document_content(conn, template["uid"]) or {}).get("blocks", []), "document_type": "full",
        "note_type": template.get("note_type") or "", "created_at": now, "updated_at": now, "tags": _labels(conn, tag),
        "properties": [{"key": p["key"], "value": values.get(p["key"], p["value"])} for p in template["properties"]] + [{"key": "class", "value": event_uid}]})
    tags.record(conn, "notebook", uid, [tag])
    return uid


def is_class(conn: sqlite3.Connection, event: dict[str, Any] | None) -> bool:
    """An event that is a class of a slot of the semester."""
    return bool(event and event.get("series_uid") and conn.execute("SELECT 1 FROM university_slots WHERE series_uid = ?", (event["series_uid"],)).fetchone())


def is_locked(conn: sqlite3.Connection, kind: str, uid: str) -> bool:
    """A class or an exam (its event or its task) keeps its title and description: only the module edits them."""
    if not uid or not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'university_slots'").fetchone():
        return False
    if kind == "event":
        event = db.get_event(conn, uid)
        if event and event.get("series_uid") and conn.execute("SELECT 1 FROM university_slots WHERE series_uid = ?", (event["series_uid"],)).fetchone():
            return True
        return bool(conn.execute("SELECT 1 FROM university_milestones WHERE event_uid = ?", (uid,)).fetchone())
    return bool(conn.execute("SELECT 1 FROM university_milestones WHERE task_uid = ?", (uid,)).fetchone())


def set_exam_location(conn: sqlite3.Connection, event_uid: str, location: str) -> None:
    """An exam event edited in its normal form: the course sheet keeps the new place instead of writing the old one back."""
    conn.execute("UPDATE university_milestones SET location = ? WHERE event_uid = ?", (location, event_uid))
    conn.commit()


def _slot_chain(conn: sqlite3.Connection, series_uid: str) -> set[str]:
    """The series of one slot: the one given and every half it was split into or continues."""
    chain, todo = set(), [series_uid]
    while todo:
        current = todo.pop()
        if current in chain:
            continue
        chain.add(current)
        for r in conn.execute("SELECT series_uid, continues FROM university_slots WHERE series_uid = ? OR continues = ?", (current, current)).fetchall():
            todo += [r["series_uid"], r["continues"] or ""]
    chain.discard("")
    return chain


def rename_everywhere(conn: sqlite3.Connection, kind: str, uid: str, title: str) -> None:
    """A class or an exam edited elsewhere (the calendar, the task page) can take a new title: it is applied to every class of the
    slot, or to the exam's event and task together, so the module and the item never disagree."""
    title = (title or "").strip()
    if not title or not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'university_slots'").fetchone():
        return
    column = "event_uid" if kind == "event" else "task_uid"
    ms = conn.execute(f"SELECT * FROM university_milestones WHERE {column} = ?", (uid,)).fetchone()
    if ms:
        conn.execute("UPDATE university_milestones SET title = ? WHERE uid = ?", (title, ms["uid"]))
        for event_uid in (ms["event_uid"],):
            event = db.get_event(conn, event_uid) if event_uid else None
            if event and event["title"] != title:
                db.upsert_event(conn, {**event, "title": title, "updated_at": _now()})
        task = db.get_task(conn, ms["task_uid"]) if ms["task_uid"] else None
        if task and task["title"] != title:
            db.upsert_task(conn, {**task, "title": title, "updated_at": _now()})
        conn.commit()
        return
    event = db.get_event(conn, uid) if kind == "event" else None
    if event and event.get("series_uid"):
        for series in _slot_chain(conn, event["series_uid"]):
            for m in series_members(conn, series):
                if m["title"] != title:
                    db.upsert_event(conn, {**m, "title": title, "updated_at": _now()})
        conn.commit()


# ---------------------------------------------------------------- homework and class contents (the discipline page)

def list_homework(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> list[dict[str, Any]]:
    """Tasks carrying the discipline tag that are neither an exam nor a reading."""
    def read() -> tuple[set[str], dict[str, list[str]], dict[str, dict[str, Any]]]:  # every discipline's homework at once, once a request
        tags = {r[0].translate(_FOLD) for r in conn.execute(
            "SELECT discipline_tag FROM university_slots UNION SELECT discipline_tag FROM university_sheet "
            "UNION SELECT discipline_tag FROM university_milestones UNION SELECT discipline_tag FROM university_readings")}
        by_tag: dict[str, list[str]] = {}
        for r in conn.execute(
                "SELECT t.uid, o.label_name FROM tasks t JOIN object_labels o ON o.object_id = t.uid AND o.object_type = 'task' "
                "WHERE t.uid NOT IN (SELECT task_uid FROM university_milestones WHERE task_uid IS NOT NULL) AND t.uid NOT IN (SELECT task_uid FROM university_readings) "
                "AND o.label_name COLLATE NOCASE IN (SELECT discipline_tag FROM university_slots UNION SELECT discipline_tag FROM university_sheet "
                "UNION SELECT discipline_tag FROM university_milestones UNION SELECT discipline_tag FROM university_readings)"):
            by_tag.setdefault(r["label_name"].translate(_FOLD), []).append(r["uid"])
        uids = list(dict.fromkeys(u for us in by_tag.values() for u in us))
        return tags, by_tag, {t["uid"]: t for t in db.get_tasks(conn, uids)}

    tags, by_tag, tasks = db.core.memo(conn, ("homework",), read)
    folded = discipline.translate(_FOLD)
    if folded in tags:
        found = [tasks[u] for u in by_tag.get(folded, []) if u in tasks]
    else:  # a discipline with nothing of its own yet
        rows = conn.execute(
            "SELECT t.uid FROM tasks t JOIN object_labels o ON o.object_id = t.uid AND o.object_type = 'task' WHERE o.label_name = ? COLLATE NOCASE "
            "AND t.uid NOT IN (SELECT task_uid FROM university_milestones WHERE task_uid IS NOT NULL) AND t.uid NOT IN (SELECT task_uid FROM university_readings)", (discipline,)).fetchall()
        found = db.get_tasks(conn, [r["uid"] for r in rows])
    out = []
    for task in found:
        if task:
            out.append({"task_uid": task["uid"], "title": task["title"], "due": (task.get("due_at") or "")[:10], "status": task["status"],
                        "description": task.get("description") or ""})
    out.sort(key=lambda h: (h["status"] in ("done", "archived"), h["due"] or "9999", h["title"]))
    return out


def list_other_items(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> list[dict[str, Any]]:
    """Tasks and events that carry the discipline tag and are tracked nowhere else: not a class, a repeating event, a habit,
    a milestone, a reading, nor anything linked to an event or task (an exam or homework date is shown under evaluation)."""
    linked = {r[0] for r in conn.execute("SELECT task_uid FROM event_task_relations UNION SELECT event_uid FROM event_task_relations")}
    habits = {r[0] for r in conn.execute("SELECT uid FROM tasks WHERE is_habit = 1")}
    out = [{"kind": "task", "uid": h["task_uid"], "title": h["title"], "when": h["due"], "status": h["status"]}
           for h in list_homework(conn, semester_uid, discipline) if h["task_uid"] not in linked and h["task_uid"] not in habits]
    rows = conn.execute(
        "SELECT e.uid FROM events e JOIN object_labels o ON o.object_id = e.uid AND o.object_type = 'event' WHERE o.label_name = ? COLLATE NOCASE "
        "AND e.uid NOT IN (SELECT event_uid FROM university_milestones WHERE event_uid IS NOT NULL) "
        "AND COALESCE(e.series_uid, '') = ''", (discipline,)).fetchall()
    for r in rows:
        event = db.get_event(conn, r["uid"])
        if event and event["uid"] not in linked:
            out.append({"kind": "event", "uid": event["uid"], "title": event["title"], "when": event["start_at"][:10], "status": event.get("status") or ""})
    out.sort(key=lambda i: (i["status"] in ("done", "archived"), i["when"] or "9999", i["title"]))
    return out


def is_other_event(conn: sqlite3.Connection, semester_uid: str, discipline: str, uid: str) -> bool:
    return any(i["kind"] == "event" and i["uid"] == uid for i in list_other_items(conn, semester_uid, discipline))


def save_homework(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, *, task_uid: str | None, title: str, due: str, status: str) -> str:
    title = title.strip()
    if not title:
        raise PlanError("Homework needs a title")
    d = _date(due, "Due date")
    old = db.get_task(conn, task_uid) if task_uid else None
    if old and not is_homework(conn, task_uid):
        raise PlanError("That task is not homework")
    uid = task_uid if old else str(uuid.uuid4())
    now = _now()
    db.upsert_task(conn, {**(old or {}), "uid": uid, "title": title, "description": (old or {}).get("description") or "", "due_at": d.isoformat() if d else None,
                          "status": status if status in ("active", "in_progress", "waiting", "done", "archived") else ((old or {}).get("status") or "active"),
                          "tags": _labels(conn, discipline), "created_at": (old or {}).get("created_at") or now, "updated_at": now})
    _tag_item(conn, "task", uid, discipline)
    return uid


def is_homework(conn: sqlite3.Connection, task_uid: str) -> bool:
    return not conn.execute("SELECT 1 FROM university_milestones WHERE task_uid = ? UNION SELECT 1 FROM university_readings WHERE task_uid = ?", (task_uid, task_uid)).fetchone()


def list_classes(conn: sqlite3.Connection, semester_uid: str, discipline: str, today: date | None = None) -> list[dict[str, Any]]:
    """Every class of the discipline with the topic or text it carries and its note, for the Contents view."""
    today = (today or clock.today()).isoformat()
    key = ("classes", semester_uid, discipline.lower(), today)  # the overview reads each discipline's classes for its attendance and its standing
    return db.core.memo(conn, key, lambda: _list_classes(conn, semester_uid, discipline, today))


def _topic_links(conn: sqlite3.Connection, semester_uid: str) -> list[dict[str, Any]]:
    return db.core.memo(conn, ("topic classes", semester_uid), lambda: [dict(r) for r in conn.execute(
        "SELECT c.event_uid, c.topic_uid, t.kind FROM university_topic_classes c JOIN university_topics t ON t.uid = c.topic_uid "
        "WHERE t.semester_uid = ?", (semester_uid,))])


def _list_classes(conn: sqlite3.Connection, semester_uid: str, discipline: str, today: str) -> list[dict[str, Any]]:
    kinds = {s["series_uid"]: s["kind"] for s in list_slots(conn, semester_uid, discipline, history=True)}
    events = class_events(conn, semester_uid, discipline)
    topic_of: dict[str, str] = {}
    competences_of: dict[str, list[str]] = {}
    for r in _topic_links(conn, semester_uid):
        if r["kind"] == "competence":
            competences_of.setdefault(r["event_uid"], []).append(r["topic_uid"])
        else:
            topic_of[r["event_uid"]] = r["topic_uid"]
    notes = class_notes_by_event(conn, [e["uid"] for e in events])
    counts: dict[str, int] = {}
    out = []
    for e in events:
        kind = kinds.get(e.get("series_uid"), "other")
        counts[kind] = counts.get(kind, 0) + 1
        out.append({"uid": e["uid"], "date": e["start_at"][:10], "start": e["start_at"][11:16], "end": (e.get("end_at") or "")[11:16], "kind": kind,
                    "kind_label": SLOT_KINDS.get(kind, "Class"), "number": counts[kind], "room": e.get("location") or "", "content": (composed_text(conn, e["uid"]) or (e.get("description") or "")).strip(),
                    "free_text": class_free_text(conn, e["uid"], e.get("description") or ""), "topic_uid": topic_of.get(e["uid"]), "competence_uids": competences_of.get(e["uid"], []), "note_uid": notes.get(e["uid"]), "past": e["start_at"][:10] < today})
    return out


def save_class_content(conn: sqlite3.Connection, event_uid: str, topic_uid: str, text: str, competence_uids: list[str] | tuple = ()) -> None:
    """What a class covered: a planned topic, some competences and free text, applied on that date. Only the module writes a class description."""
    event = db.get_event(conn, event_uid)
    if not event or not conn.execute("SELECT 1 FROM university_slots WHERE series_uid = ?", (event.get("series_uid"),)).fetchone():
        raise PlanError("That event is not a class of the semester")
    conn.execute("DELETE FROM university_topic_classes WHERE event_uid = ?", (event_uid,))
    for uid in [topic_uid, *competence_uids]:
        if uid and conn.execute("SELECT 1 FROM university_topics WHERE uid = ?", (uid,)).fetchone():
            conn.execute("INSERT OR IGNORE INTO university_topic_classes (topic_uid, event_uid) VALUES (?, ?)", (uid, event_uid))
    conn.commit()
    _write_description(conn, event_uid, (text or "").strip())


def _class_event(conn: sqlite3.Connection, event_uid: str) -> dict[str, Any]:
    event = db.get_event(conn, event_uid)
    if not event or not conn.execute("SELECT 1 FROM university_slots WHERE series_uid = ?", (event.get("series_uid"),)).fetchone():
        raise PlanError("That event is not a class of the semester")
    return event


def save_class_schedule(conn: sqlite3.Connection, event_uid: str, day: str, start: str, end: str, room: str) -> None:
    """Moves one class to another day or hour, or gives it another room, without touching the rest of its slot."""
    event = _class_event(conn, event_uid)
    when = _date(day, "Date")
    if not when:
        raise PlanError("A class needs a date")
    first, last = _clock(start, "Start time"), _clock(end, "End time")
    if last <= first:
        raise PlanError("The class ends before it starts")
    db.upsert_event(conn, {**event, "start_at": f"{when.isoformat()}T{first.strftime('%H:%M')}", "end_at": f"{when.isoformat()}T{last.strftime('%H:%M')}",
                           "location": (room or "").strip(), "updated_at": _now()})
    conn.commit()


def delete_class(conn: sqlite3.Connection, event_uid: str) -> None:
    """Removes one class of a slot, with its place in the planned contents. The other classes of the slot stay."""
    _class_event(conn, event_uid)
    conn.execute("DELETE FROM university_topic_classes WHERE event_uid = ?", (event_uid,))
    event_series.delete_scope(conn, event_uid, "this")
    conn.commit()


def class_free_text(conn: sqlite3.Connection, event_uid: str, description: str) -> str:
    """The part of a class description that is not the module's composed text."""
    composed = composed_text(conn, event_uid)
    description = (description or "").strip()
    if composed and description.startswith(composed):
        return description[len(composed):].strip()
    return description


# ---------------------------------------------------------------- the course sheet (fișa disciplinei)

SHEET_SECTIONS = (
    ("identification", "Identification", (
        ("abbreviation", "Abbreviation", "text", ()), ("code", "Code", "text", ()), ("credits", "Credits", "number", ()),
        ("year", "Year of study", "select", ("1", "2", "3", "4", "5", "6")),
        ("type", "Type", "select", ("Compulsory", "Optional", "Facultative")), ("language", "Language of teaching", "text", ()))),
    ("teaching", i18n.N_("Teaching"), (
        ("absences_lecture", "Lecture absences allowed", "number", ()),
        ("absences_seminar", "Seminar absences allowed", "number", ()), ("absences_lab", "Lab absences allowed", "number", ()),
        ("absences_pct_lecture", "Lecture absences allowed, percent", "number", ()), ("absences_pct_seminar", "Seminar absences allowed, percent", "number", ()),
        ("absences_pct_lab", "Lab absences allowed, percent", "number", ()), ("passing", "Passing grade", "number", ()))),
    ("content", "Other notes", (
        ("summary", "Summary", "long", ()),)),
)
SHEET_FIELDS = tuple((key, label) for _, _, fields in SHEET_SECTIONS for key, label, _, _ in fields)
SHEET_SECTION_KEYS = tuple(k for k, _, _ in SHEET_SECTIONS)


def _sheet_rows(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> dict[str, dict[str, Any]]:
    def read() -> dict[str, dict[str, Any]]:
        return {r["key"]: r for r in semester_rows(conn, "sheet", semester_uid, discipline)}

    return db.core.memo(conn, ("sheet", semester_uid, discipline.lower()), read)  # the overview reads each sheet several times


def _contact_list(conn: sqlite3.Connection, raw: str) -> list[dict[str, str]]:
    import json
    try:
        uids = json.loads(raw or "[]")
    except ValueError:
        uids = []
    if not uids:
        return []
    names = db.core.memo(conn, ("contact names",), lambda: {r[0]: r[1] for r in conn.execute("SELECT uid, full_name FROM contacts")})
    return [{"uid": u, "name": names[u] or ""} for u in uids if u in names]  # only the names: no phones, mails or tags read


def encode_custom(section: str, first: str, second: str = "") -> str:
    """The stored value of a field the user added to a section: one value (the hours of a teaching activity, or the text of a field)."""
    return first.strip()


def _custom_entry(section: str, row: dict[str, Any]) -> dict[str, Any]:
    return {"label": row["label"], "value": row["value"]}


def get_sheet(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> dict[str, Any]:
    """The course sheet in sections. Each section lists its fixed fields (always, empty or not) and the fields the user added to it.
    `values` is the flat key to value map, and the teachers come by kind of class."""
    rows = _sheet_rows(conn, semester_uid, discipline)
    sections = []
    for key, label, fields in SHEET_SECTIONS:
        sections.append({"key": key, "label": label,
                         "fields": [{"key": k, "label": fl, "type": t, "options": list(o), "value": (rows.get(k) or {}).get("value", "")} for k, fl, t, o in fields],
                         "custom": [_custom_entry(key, r) for r in rows.values() if r["key"].startswith(f"custom:{key}:")]})
    return {"sections": sections, "values": {k: (rows.get(k) or {}).get("value", "") for k, _ in SHEET_FIELDS},
            "lecture_teachers": _contact_list(conn, (rows.get("teachers_lecture") or {}).get("value", "")),
            "seminar_teachers": _contact_list(conn, (rows.get("teachers_seminar") or {}).get("value", ""))}



def sheet_filled(sheet: dict[str, Any]) -> bool:
    return any(v for v in sheet["values"].values()) or any(sec["custom"] for sec in sheet["sections"]) or bool(sheet["lecture_teachers"] or sheet["seminar_teachers"])


def _put_sheet(conn: sqlite3.Connection, semester_uid: str, discipline: str, key: str, label: str, value: str, position: float) -> None:
    conn.execute("INSERT INTO university_sheet (semester_uid, discipline_tag, key, label, value, position) VALUES (?, ?, ?, ?, ?, ?) "
                 "ON CONFLICT(semester_uid, discipline_tag, key) DO UPDATE SET label = excluded.label, value = excluded.value, position = excluded.position",
                 (semester_uid, discipline, key, label, value.strip(), position))


def save_sheet(conn: sqlite3.Connection, semester_uid: str, discipline: str, values: dict[str, str],
               custom: list[tuple[str, str, str]] | list[tuple[str, str]] | None = None, only_section: str | None = None) -> None:
    """Saves the fixed fields that were sent. `custom` is the complete list of the user's own fields as (section, label, stored value), or
    (label, value) for the identification section; it replaces the earlier ones (those of `only_section` when given), and a row with no
    label is dropped. None leaves them as they are."""
    for i, (key, label) in enumerate(SHEET_FIELDS):
        if key in values:
            if key in ("credits", "passing") or key.startswith(("hours_", "absences_")):
                try:
                    float(str(values[key]).replace(",", ".") or 0)
                except ValueError:
                    conn.rollback()
                    raise PlanError(f"{label} must be a number") from None
            _put_sheet(conn, semester_uid, discipline, key, label, values[key] or "", i)
    if custom is not None:
        scope = f"custom:{only_section}:%" if only_section else "custom:%"
        conn.execute("DELETE FROM university_sheet WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE AND key LIKE ?", (semester_uid, discipline, scope))
        counts: dict[str, int] = {}
        for row in custom:
            section, label, value = (row if len(row) == 3 else ("identification", *row))
            section = section if section in SHEET_SECTION_KEYS else "identification"
            if only_section and section != only_section:
                continue
            if (label or "").strip():
                counts[section] = counts.get(section, 0) + 1
                _put_sheet(conn, semester_uid, discipline, f"custom:{section}:{counts[section]}", label.strip(), value or "", 100 + SHEET_SECTION_KEYS.index(section) * 10 + counts[section])
    conn.commit()


def set_teachers(conn: sqlite3.Connection, semester_uid: str, discipline: str, lecture: list[str], seminar: list[str]) -> None:
    """The people who teach the lectures and the people who teach seminars and labs; all of them carry the discipline's tag."""
    import json
    lec = db.resolve_contact_entries(conn, [x for x in lecture if x])
    sem = db.resolve_contact_entries(conn, [x for x in seminar if x])
    _put_sheet(conn, semester_uid, discipline, "teachers_lecture", "Lecture teachers", json.dumps(lec), 50)
    _put_sheet(conn, semester_uid, discipline, "teachers_seminar", "Seminar teachers", json.dumps(sem), 51)
    conn.commit()
    everyone = list(dict.fromkeys(lec + sem))
    for uid in _teacher_uids(conn, discipline):
        if uid not in everyone:
            _tag_item(conn, "contact", uid, discipline, False)
    for uid in everyone:
        _tag_item(conn, "contact", uid, discipline)


def sync_teachers(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> None:
    """The teachers of a discipline are the ones named on its timetable: the lecture teachers and the seminar and lab teachers of the slots, each
    carrying the discipline's tag. There is no other place to enter them."""
    lecture: list[str] = []
    other: list[str] = []
    for slot in list_slots(conn, semester_uid, discipline):
        (lecture if slot["kind"] == "lecture" else other).extend(slot["teachers"])
    set_teachers(conn, semester_uid, discipline, list(dict.fromkeys(lecture)), list(dict.fromkeys(other)))


def credits_planned(conn: sqlite3.Connection, semester_uid: str) -> float:
    """The credits of the semester's disciplines, added up from their course sheets."""
    total = 0.0
    for row in conn.execute("SELECT value FROM university_sheet WHERE semester_uid = ? AND key = 'credits'", (semester_uid,)):
        try:
            total += float(str(row["value"]).replace(",", "."))
        except ValueError:
            pass
    return total


def abbreviations(conn: sqlite3.Connection, semester_uid: str) -> dict[str, str]:
    """The short name of each discipline: the one set on its sheet, else the first word of its title. The app shows this name everywhere."""
    out = {r["discipline_tag"]: r["value"] for r in conn.execute(
        "SELECT discipline_tag, value FROM university_sheet WHERE semester_uid = ? AND key = 'abbreviation' AND value != ''", (semester_uid,))}
    for r in conn.execute("SELECT discipline_tag FROM university_slots WHERE semester_uid = ? UNION SELECT discipline_tag FROM university_sheet WHERE semester_uid = ? "
                          "UNION SELECT discipline_tag FROM university_milestones WHERE semester_uid = ?", (semester_uid,) * 3):
        out.setdefault(r["discipline_tag"], auto_abbreviation(r["discipline_tag"]))
    return out


def short_name(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> str:
    return abbreviations(conn, semester_uid).get(discipline) or auto_abbreviation(discipline)


# The class kinds a course has (lectures, seminars, labs) come from the timetable: a kind with a slot, past or present, is on.
def course_kinds(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> list[str]:
    used = {s["kind"] for s in list_slots(conn, semester_uid, discipline, history=True)}
    return [k for k in ("lecture", "seminar", "lab") if k in used]


def set_course_kinds(conn: sqlite3.Connection, semester_uid: str, discipline: str, kinds: list[str]) -> None:
    import json
    wanted = [k for k in ("lecture", "seminar", "lab") if k in kinds]
    _put_sheet(conn, semester_uid, discipline, "kinds", "Taught as", json.dumps(wanted), 60)
    conn.commit()


def export_file(conn: sqlite3.Connection, semester: dict[str, Any], what: str) -> tuple[str, str]:
    """The versioned JSON file of the whole semester (what is "semester") or of one discipline ("discipline:<name>"), as (file name, text)."""
    from . import study_format
    try:
        if what.startswith("discipline:"):
            name = what.split(":", 1)[1]
            return f"{name.replace(' ', '-').lower()}.curodav-university.json", study_format.dump("discipline", export_discipline(conn, semester, name))
        return f"{semester['name'].replace(' ', '-').lower()}.curodav-university.json", study_format.dump("semester", export_semester(conn, semester))
    except study_format.FormatError as exc:
        raise PlanError(str(exc)) from exc


def import_file(conn: sqlite3.Connection, text: str, colors) -> str:
    """Adds the disciplines of a versioned University file to the current semester; returns the note to show."""
    from . import study_format
    semester = current_semester(conn)
    if not semester:
        raise PlanError("Set up a period in the Academic settings before importing an Academic file")
    try:
        kind, data = study_format.load(text)
    except study_format.FormatError as exc:
        raise PlanError(str(exc)) from exc
    plan = plan_import(conn, semester, kind, data)
    count = apply_import(conn, semester, kind, data, colors=colors)
    existing = len([w for w in plan["warnings"] if "already exists" in w])
    return f"Imported {count} discipline{'s' if count != 1 else ''} into {semester['name']}" + (f"; {existing} already existed and were added to" if existing else "") + "."
