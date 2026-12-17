"""The Teaching module: courses (one class each, with its syllabus, calendar, readings, examination ways and students), a question bank, worksheet
designs, and lesson plans as notes from a template. It declares its kinds of record on the shared module base (`module_kit`) and holds the rules
that are specific to teaching: what a valid question is, how a design becomes exams, what a course pack contains.

No attendance and no grades: the school's own tools keep those.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations
from . import i18n

import re

import json
import sqlite3
import uuid
from datetime import date, timedelta

from . import clock, db, event_series, module_kit as kit, modules, tags, teaching_pdf as tpdf, teaching_worksheet as tw
from .log import get_logger

logger = get_logger(__name__)

MODULE = "teaching"
SPACE = "Teaching"
PLAN_TYPE = "Lesson plan"
PLAN_TEMPLATE = "Lesson plan"
PLAN_KEYWORDS = "keywords"
QUESTION_TYPES = {k: v for k, v in tw.BLOCK_TYPES.items()}
DEFAULT_VARIANTS = 30

modules.register(modules.Module(MODULE, "Teaching", "/settings/teaching", icon="school",
                                description="Classes with timetable, syllabus and calendar, lesson plans, a question bank and exam sheets"))

F = kit.Field
COURSE = kit.declare(kit.Kind(MODULE, "course", "Course", (F("title", i18n.N_("Name"), required=True), F("class_name", "Class"), F("track", "Track"), F("summary", "Summary", "longtext"),
                                                           F("tag", i18n.N_("Tag")), F("space", i18n.N_("Space"), default=SPACE),
                                                           F("year", "School year", "link"), F("programme", "Programme", "link"))))
# A unit of a programme or of a class (a class copies its programme's units when it is made, then they are its own: István 2026-12-17).
# `hours` place it in the year plan; `competences` are codes of the programme's competențe specifice; `contents` its conținuturi.
UNIT = kit.declare(kit.Kind(MODULE, "unit", "Syllabus unit", (F("title", "Unit", required=True), F("description", "Description", "longtext"),
                                                              F("hours", "Hours", "number"), F("competences", "Competențe specifice", "list"),
                                                              F("contents", "Conținuturi", "longtext")), term_groups=("keywords",), ordered=True))
# A programme (István 2026-12-17): what is taught, above the classes. Grade level (History, grade 9) or any grade (a club, an optional).
# It holds the units and the competențe once and carries the one tag of its notes (only programmes get tags, and broad ones: History).
LEVELS = ("grade", "any")
PROGRAMME = kit.declare(kit.Kind(MODULE, "programme", "Programme", (F("title", i18n.N_("Name"), required=True), F("level", "Level", "choice", LEVELS, default="grade"),
                                                                   F("grade", "Grade"), F("tag", i18n.N_("Tag")), F("description", "Description", "longtext"))))
COMPETENCE = kit.declare(kit.Kind(MODULE, "competence", "Competență specifică", (F("code", "Code", required=True), F("text", "Text", "longtext")), title_field="code", ordered=True))
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WEEKS = ("every week", "odd weeks", "even weeks")
SLOT = kit.declare(kit.Kind(MODULE, "slot", "Lesson hour", (F("weekday", "Day", "choice", WEEKDAYS, default="Monday"), F("start", "Starts"), F("end", "Ends"), F("room", "Room"),
                                                           F("weeks", "Weeks", "choice", WEEKS, default="every week"), F("series_uid", "Calendar series")), title_field="weekday"))
EVALUATION_FORMS = ("Written test", "Thesis", "Oral", "Project", "Homework", "Continuous assessment", "Practical", "Other")
# A way of evaluating, as University has them (type, weight, eliminatory), with the lesson plans that prepare it and one worksheet design:
# the design is one link however many exams it prints.
EVALUATION = kit.declare(kit.Kind(MODULE, "evaluation", "Examination", (F("title", i18n.N_("Name"), required=True), F("form", "Type"), F("weight", "Weight", "number"),
                                                                        F("elimination", "Eliminatory", "bool", default=False), F("date", "Date", "date"), F("start", "Starts"),
                                                                        F("description", "Description", "longtext"), F("exam", "Worksheet", "link"), F("plans", "Lesson plans", "links"))))
READING = kit.declare(kit.Kind(MODULE, "reading", "Reading", (F("title", "Title", required=True), F("author", "Author"), F("locator", i18n.N_("Pages")),
                                                              F("category", "Kind", "choice", ("Compulsory", "Recommended"), default="Compulsory")), ordered=True))
# A school year is a block, as a semester in Academic (István 2026-12-17): "Anul școlar 2027–2028", its dates and the holiday calendar
# (Settings > Calendar > Holidays) its lessons skip. Classes belong to one year; a new year makes its classes from the programmes.
YEAR = kit.declare(kit.Kind(MODULE, "year", "School year", (F("title", i18n.N_("Name"), required=True), F("start", "Starts", "date"), F("end", "Ends", "date"),
                                                            F("holidays", "Holidays"))))
SESSION = kit.declare(kit.Kind(MODULE, "session", "Calendar row", (F("event_uid", "Class", required=True), F("date", "Date", "date"), F("plans", "Lesson plans", "links"),
                                                                    F("exam", "Worksheet", "link"), F("note", "Note", "longtext"), F("unit", "Unit", "link")), title_field="event_uid"))
STUDENT = kit.declare(kit.Kind(MODULE, "student", "Student", (F("name", i18n.N_("Name"), required=True), F("class_name", "Class"), F("school", "School"), F("phone", "Phone"),
                                                              F("email", "Email"), F("notes", "Notes", "longtext")), title_field="name"))
# A question or a text is written in a worksheet (`sheet`, teaching_sheet.py) and is the bank's at the same time. `own` are the keywords
# written on the question itself; its `keywords` term is those plus the worksheet's. `lines` is the answer space of a written answer.
QUESTION = kit.declare(kit.Kind(MODULE, "question", "Question", (F("type", "Type", "choice", tuple(QUESTION_TYPES), required=True, default="short"), F("text", "Question", "longtext"),
                                                                 F("options", "Options", "json"), F("answer", "Answer", "longtext"), F("sheet", "Worksheet", "link"),
                                                                 F("lines", "Answer lines", "number"), F("own", "Own keywords", "list"),
                                                                 F("origin", "Document")),
                               term_groups=("tags", "keywords"), title_field="text", ordered=True))
EXAM = kit.declare(kit.Kind(MODULE, "exam", "Worksheet", (F("title", i18n.N_("Name"), required=True), F("subtitle", "Subtitle"), F("blocks", "Blocks", "json"),
                                                          F("variants", "Exams", "number", default=DEFAULT_VARIANTS), F("overlap", "Overlap", "choice", tuple(tw.OVERLAPS), default="questions"),
                                                          F("shuffle", "Shuffle options", "bool", default=True), F("instructions", "Instructions", "longtext"), F("minutes", "Working time", "number"),
                                                          F("total", "Total points", "number", default=100), F("single", "All in one PDF", "bool", default=False), F("duplex", "Blank pages", "bool", default=True), F("answers", "Answer sheets", "bool", default=True), F("scores", "Scoresheets", "bool", default=True), F("fields", "Name, class and date fields", "bool", default=True), F("show_points", "Show points", "bool", default=True), F("document", "Document")),
                            stages=(kit.Stage("draft", "Draft", "gray"), kit.Stage("ready", "Ready", "blue"), kit.Stage("printed", "Printed", "green"))))
# A worksheet as it is written: a column of blocks (teaching_sheet.py). Headings, instructions, callouts and page breaks live in `blocks`;
# a question or text block points at its bank record.
SHEET = kit.declare(kit.Kind(MODULE, "sheet", "Worksheet", (F("title", i18n.N_("Name"), required=True), F("blocks", "Blocks", "json"), F("document", "Document")),
                             term_groups=("tags", "keywords")))
BLOCK_FIELDS = ("type", "count", "multi", "mode", "weight", "keywords", "split", "per_text", "title", "instruction", "lines", "map")


class TeachingError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def _records(conn, kind: str, **kw) -> list[dict]:
    return kit.list_records(conn, MODULE, kind, **kw)


def create(conn, kind: str, values: dict, **kw) -> dict:
    return kit.create(conn, MODULE, kind, values, **kw)


# ---------------------------------------------------------------- courses
# A course is one class: its own records hold the weekly timetable, the syllabus, the examinations, the bibliography and the students.
# It shares nothing with University but the look of its pages.

def ensure_space(conn: sqlite3.Connection) -> None:
    if not db.get_group(conn, SPACE):
        db.create_group(conn, SPACE, "notebook-pen")


def ensure_tag(conn: sqlite3.Connection, name: str, space: str = SPACE) -> None:
    """A course's tag (History) is made in the Teaching space the first time it is used, so the notes of the course can carry it."""
    name = (name or "").strip()
    ensure_space(conn)
    if name and tags.get_tag(conn, name) is None:
        tags.add_tag(conn, name, space)


CURRENT_YEAR_KEY = "teaching_current_year"


def year_title(start_year: int) -> str:
    return f"Anul școlar {start_year}–{start_year + 1}"


def years(conn: sqlite3.Connection) -> list[dict]:
    """Every school year, newest first."""
    return sorted(_records(conn, "year"), key=lambda y: y.get("start") or "", reverse=True)


def school_year(conn: sqlite3.Connection) -> dict:
    """The school year shown (picked in the Teaching header): the one picked last, else the newest; made once when there is none,
    from September to mid June."""
    found = years(conn)
    picked = db.get_app_meta(conn, CURRENT_YEAR_KEY) or ""
    if found:
        return next((y for y in found if y["uid"] == picked), found[0])
    y = clock.today().year if clock.today().month >= 7 else clock.today().year - 1
    return create(conn, "year", {"title": year_title(y), "start": f"{y}-09-01", "end": f"{y + 1}-06-15"})


def use_year(conn: sqlite3.Connection, uid: str) -> None:
    r = kit.get(conn, uid)
    if not r or r["kind"] != "year":
        raise TeachingError("year", "No such school year")
    db.set_app_meta(conn, CURRENT_YEAR_KEY, uid)
    conn.commit()


def year_of(conn: sqlite3.Connection, course: dict) -> dict:
    """The school year a class belongs to; a class made before years were blocks belongs to the oldest year."""
    r = kit.get(conn, course.get("year") or "") if course.get("year") else None
    if r and r["kind"] == "year":
        return r
    found = years(conn)
    return found[-1] if found else school_year(conn)


def holiday_policy(year: dict) -> dict:
    return {"holiday_calendar": year.get("holidays") or None}


def is_holiday(conn: sqlite3.Connection, day: date, year: dict, calendars: dict | None = None) -> bool:
    from . import recurrence_expand

    if not year.get("holidays"):
        return False
    return recurrence_expand.is_excluded_by_policy(day, holiday_policy(year), calendars if calendars is not None else db.list_holidays_by_calendar(conn))


def course_for(conn: sqlite3.Connection, title: str) -> dict | None:
    return next((c for c in _records(conn, "course") if c["title"].casefold() == title.casefold()), None)


def new_course(conn: sqlite3.Connection, title: str = "New class", class_name: str = "", track: str = "", tag: str = "", *, year: str = "", programme: str = "") -> dict:
    """A class in a school year (the one shown when none is given). Made from a programme, it takes the programme's tag and a copy of its
    units, which are then the class's own to change (István 2026-12-17)."""
    prog = kit.get(conn, programme) if programme else None
    if prog and prog["kind"] != "programme":
        raise TeachingError("programme", "No such programme")
    year = year or school_year(conn)["uid"]
    name, n = (title or "New class").strip(), 1
    taken = {c["title"].casefold() for c in _records(conn, "course") if (c.get("year") or "") in (year, "")}
    while name.casefold() in taken:
        n += 1
        name = f"{title.strip()} {n}"
    tag = (prog or {}).get("tag") or tag
    ensure_tag(conn, tag)
    made = create(conn, "course", {"title": name, "class_name": class_name, "track": track, "tag": tag, "year": year, "programme": prog["uid"] if prog else ""})
    if prog:
        for u in _records(conn, "unit", parent=prog["uid"]):
            create(conn, "unit", {k: u.get(k) for k in ("title", "description", "hours", "competences", "contents")}, parent=made["uid"],
                   terms={"keywords": list(u["terms"].get("keywords", []))})
    return made


def slot_dates(start: date, end: date, slot: dict) -> list[date]:
    """The dates of a lesson hour in the school year: its weekday every week, or every other week from the first odd or even week."""
    day = start + timedelta(days=(WEEKDAYS.index(slot["weekday"]) - start.weekday()) % 7)
    if slot["weeks"] != "every week" and bool(day.isocalendar()[1] % 2) != (slot["weeks"] == "odd weeks"):
        day += timedelta(days=7)
    step = timedelta(days=7 if slot["weeks"] == "every week" else 14)
    out = []
    while day <= end:
        out.append(day)
        day += step
    return out


_BYDAY = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def _drop_series(conn: sqlite3.Connection, series_uid: str) -> None:
    members = event_series.members(conn, series_uid) if series_uid else []
    if members:
        event_series.delete_scope(conn, members[0]["uid"], "all")


def sync_slot_events(conn: sqlite3.Connection, slot: dict, course: dict | None = None, year: dict | None = None) -> str:
    """A lesson hour as a series of calendar events, one per lesson of the school year, titled with the class and tagged with its tag.
    The series is made again whenever the hour, the class or the school year changes; returns the series uid ("" when no lesson falls
    in the year)."""
    course = course or kit.get(conn, slot["parent"])
    year = year or (year_of(conn, course) if course else school_year(conn))
    _drop_series(conn, slot.get("series_uid") or "")
    dates = slot_dates(date.fromisoformat(year["start"]), date.fromisoformat(year["end"]), slot) if year["start"] and year["end"] and slot.get("start") and slot.get("end") else []
    series = ""
    if dates and course:
        now = clock.now().isoformat(timespec="seconds")
        tag = (course.get("tag") or "").strip()
        row = {"uid": str(uuid.uuid4()), "title": course["title"], "description": "", "start_at": f"{dates[0].isoformat()}T{slot['start']}",
               "end_at": f"{dates[0].isoformat()}T{slot['end']}", "all_day": 0, "location": slot.get("room") or "", "status": "active",
               "tags": tags.labels_of(conn, [tag], keep_unknown=True) if tag else [], "created_at": now, "updated_at": now,
               "holiday_calendar": year.get("holidays") or None}
        db.upsert_event(conn, row)
        if tag:
            tags.record(conn, "event", row["uid"], [tag])
        interval = 1 if slot["weeks"] == "every week" else 2
        event_series.create_series(conn, row, f"FREQ=WEEKLY;INTERVAL={interval};BYDAY={_BYDAY[dates[0].weekday()]};UNTIL={dates[-1].isoformat()}",
                                   today=dates[0])
        first = db.get_event(conn, row["uid"])
        series = (first or {}).get("series_uid") or ""
    kit.update(conn, slot["uid"], {"series_uid": series})
    conn.commit()
    return series


def sync_course_events(conn: sqlite3.Connection, course_uid: str = "") -> None:
    """Every lesson hour of a class (or of every class) made again as calendar events."""
    for course in [kit.get(conn, course_uid)] if course_uid else _records(conn, "course"):
        if course:
            year = year_of(conn, course)
            for slot in _records(conn, "slot", parent=course["uid"]):
                sync_slot_events(conn, slot, course, year)


def sync_year_events(conn: sqlite3.Connection, year_uid: str) -> None:
    """The classes of a school year made again as calendar events, after its dates or its holiday calendar changed."""
    for course in _records(conn, "course"):
        if year_of(conn, course)["uid"] == year_uid:
            sync_course_events(conn, course["uid"])


def ensure_slot_events(conn: sqlite3.Connection) -> None:
    """Lesson hours made before their events existed get them; nothing to do once each hour has its series."""
    for slot in _records(conn, "slot"):
        if not slot.get("series_uid"):
            sync_slot_events(conn, slot)


def delete_record(conn: sqlite3.Connection, uid: str) -> None:
    """Removes a record with what it holds; the calendar events of its lesson hours go too."""
    r = kit.get(conn, uid)
    if r and r["kind"] == "year":
        if len(years(conn)) < 2:
            raise TeachingError("year", "Teaching needs one school year")
        if any(c.get("year") == uid for c in _records(conn, "course")):
            raise TeachingError("year", "This school year has classes: remove them first")
        if db.get_app_meta(conn, CURRENT_YEAR_KEY) == uid:
            db.set_app_meta(conn, CURRENT_YEAR_KEY, "")
    if r and r["kind"] == "programme":  # its classes keep their own copy of the units
        for c in _records(conn, "course"):
            if c.get("programme") == uid:
                kit.update(conn, c["uid"], {"programme": ""})
    if r and r["kind"] in ("slot", "course"):
        for slot in [r] if r["kind"] == "slot" else _records(conn, "slot", parent=uid):
            _drop_series(conn, slot.get("series_uid") or "")
    if r and r["kind"] in ("sheet", "question"):
        from . import teaching_sheet

        teaching_sheet.forget(conn, r)
    kit.delete(conn, uid)


def lessons(conn: sqlite3.Connection, course: dict) -> list[dict]:
    """Every lesson of the class in its school year, from its timetable: a row per date, numbered in order. Days in the year's holiday
    calendar have no lessons."""
    year = year_of(conn, course)
    if not year["start"] or not year["end"]:
        return []
    start, end = date.fromisoformat(year["start"]), date.fromisoformat(year["end"])
    calendars = db.list_holidays_by_calendar(conn) if year.get("holidays") else {}
    out = []
    for slot in _records(conn, "slot", parent=course["uid"]):
        for day in slot_dates(start, end, slot):
            if calendars and is_holiday(conn, day, year, calendars):
                continue
            out.append({"uid": f"{slot['uid']}:{day.isoformat()}", "kind": "class", "date": day.isoformat(), "start": slot["start"], "end": slot["end"], "room": slot["room"]})
    out.sort(key=lambda r: (r["date"], r["start"]))
    for i, r in enumerate(out, 1):
        r["number"], r["label"] = i, f"Lesson {i}"
    return out


def courses(conn: sqlite3.Connection, year_uid: str | None = None) -> list[dict]:
    """Every class of a school year (the one shown by default; "" for every year) with what a card shows: its class name, lessons
    planned, the next lesson, the next examination and where it is in its year plan."""
    from . import teaching_year

    today = clock.today().isoformat()
    year_uid = school_year(conn)["uid"] if year_uid is None else year_uid
    out = [c for c in _records(conn, "course") if not year_uid or year_of(conn, c)["uid"] == year_uid]
    for c in out:
        c["students"] = len(_records(conn, "student", parent=c["uid"]))
        c["url"] = f"/teaching/courses/{c['uid']}"
        rows = lessons(conn, c)
        sessions = {s["event_uid"]: s for s in _records(conn, "session", parent=c["uid"])}
        c["lessons"] = len(rows)
        c["planned"] = sum(1 for k in rows if sessions.get(k["uid"]) and sessions[k["uid"]]["plans"])
        c["next_lesson"] = next((k for k in rows if k["date"] >= today), None)
        exams = [e for e in _records(conn, "evaluation", parent=c["uid"]) if e["date"] and e["date"] >= today]
        c["next_exam"] = min(exams, key=lambda e: e["date"]) if exams else None
        c["where"] = teaching_year.where(conn, c, rows)
    return out


def overview(conn: sqlite3.Connection) -> dict:
    """The three cards at the top of the Teaching home: the next lesson and the next examination over all classes, and the size of the bank."""
    cards = courses(conn)
    plan_titles = note_titles(conn, _linked_notes(conn))
    lessons_next = [(c["next_lesson"]["date"], c["next_lesson"]["start"], c, c["next_lesson"]) for c in cards if c["next_lesson"]]
    exams_next = [(c["next_exam"]["date"], c["next_exam"]["start"], c, c["next_exam"]) for c in cards if c["next_exam"]]
    nxt = min(lessons_next, key=lambda x: x[:2]) if lessons_next else None
    ex = min(exams_next, key=lambda x: x[:2]) if exams_next else None
    plans = []
    if nxt:
        s = next((x for x in _records(conn, "session", parent=nxt[2]["uid"]) if x["event_uid"] == nxt[3]["uid"]), None)
        plans = [plan_titles.get(u, "Removed note") for u in (s["plans"] if s else [])]
    return {"courses": cards, "next_lesson": {"course": nxt[2]["title"], "row": nxt[3], "plans": plans} if nxt else None,
            "next_exam": {"course": ex[2]["title"], "row": ex[3], "worksheet": bool(ex[3]["exam"])} if ex else None,
            "plans": len(plan_titles), "classes": len(cards)}


def month_rows(conn: sqlite3.Connection, course: dict, month: str) -> list[dict]:
    """The lessons and examinations of one month (YYYY-MM) with the lesson plans linked to each."""
    sessions = {s["event_uid"]: s for s in _records(conn, "session", parent=course["uid"])}
    plan_titles = note_titles(conn, (p for s in sessions.values() for p in s.get("plans") or []))
    rows = [r for r in lessons(conn, course) if r["date"].startswith(month)]
    for e in _records(conn, "evaluation", parent=course["uid"]):
        if (e["date"] or "").startswith(month):
            rows.append({"uid": e["uid"], "kind": "exam", "date": e["date"], "start": e["start"], "label": e["title"], "room": ""})
    rows.sort(key=lambda r: (r["date"], r["start"], r["kind"]))
    for r in rows:
        s = sessions.get(r["uid"])
        r["session"] = s
        r["plan_items"] = [{"uid": u, "title": plan_titles.get(u, "Removed note")} for u in (s["plans"] if s else [])]
    return rows


def session_for(conn: sqlite3.Connection, course_uid: str, event_uid: str) -> dict:
    found = next((s for s in _records(conn, "session", parent=course_uid) if s["event_uid"] == event_uid), None)
    return found or create(conn, "session", {"event_uid": event_uid}, parent=course_uid)


def link_plan(conn: sqlite3.Connection, course_uid: str, event_uid: str, plan_uid: str) -> dict:
    if not conn.execute("SELECT 1 FROM notebook_documents WHERE uid = ? AND is_template = 0", (plan_uid,)).fetchone():
        raise TeachingError("plan", "No such note")
    s = session_for(conn, course_uid, event_uid)
    return kit.update(conn, s["uid"], {"plans": s["plans"] if plan_uid in s["plans"] else [*s["plans"], plan_uid]})


def new_plan_for_row(conn: sqlite3.Connection, course_uid: str, event_uid: str, label: str) -> str:
    """A new lesson plan written for one calendar row: named after the class and the lesson, carrying the class's tag, and linked to the row."""
    course = kit.get(conn, course_uid)
    if not course or course["kind"] != "course":
        raise TeachingError("course", "No such course")
    uid = new_plan(conn, f"{course['title']}, {label or 'lesson'}", tag_names=[course["tag"]] if course.get("tag") else [])
    link_plan(conn, course_uid, event_uid, uid)
    return uid


def unlink_plan(conn: sqlite3.Connection, course_uid: str, event_uid: str, plan_uid: str) -> dict:
    s = session_for(conn, course_uid, event_uid)
    return kit.update(conn, s["uid"], {"plans": [p for p in s["plans"] if p != plan_uid]})


def set_row_field(conn: sqlite3.Connection, course_uid: str, event_uid: str, field: str, value) -> dict:
    """A calendar row's own note or worksheet; the row is made the first time something is written on it."""
    if field == "unit" and value:
        u = kit.get(conn, str(value))
        if not u or u["kind"] != "unit" or u["parent"] != course_uid:
            raise TeachingError("unit", "No such unit in this class")
    if field not in ("note", "exam", "unit"):
        raise TeachingError(field, "That field cannot be changed here")
    return kit.update(conn, session_for(conn, course_uid, event_uid)["uid"], {field: value})


def course_view(conn: sqlite3.Connection, uid: str, month: str = "") -> dict | None:
    course = kit.get(conn, uid)
    if not course or course["kind"] != "course":
        return None
    year = year_of(conn, course)
    if not month:
        month = clock.today().isoformat()[:7]
        if year["start"] and year["end"]:
            month = max(year["start"][:7], min(month, year["end"][:7]))
    y, m = int(month[:4]), int(month[5:7])
    prev_m, next_m = (f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"), (f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}")
    from . import teaching_docs  # worksheets and exams are documents (2026-12-12)

    from . import teaching_year

    sheets = teaching_docs.documents(conn)
    units, placed = teaching_year.placed(conn, course)
    prog = kit.get(conn, course["programme"]) if course.get("programme") else None
    return {"course": course, "year": year, "programme": prog if prog and prog["kind"] == "programme" else None, "unit_of": {r["uid"]: r["unit"] for r in placed}, "moved": {r["uid"] for r in placed if r["unit_moved"]}, "slots": _records(conn, "slot", parent=uid), "units": units, "evaluations": _records(conn, "evaluation", parent=uid),
            "readings": _records(conn, "reading", parent=uid), "rows": month_rows(conn, course, month), "month": month, "month_label": i18n.strftime(date(y, m, 1), "%B %Y"),
            "worksheet_options": [("", "No worksheet"), *[(w["uid"], w["title"]) for w in sheets]], "prev_month": prev_m, "next_month": next_m,
            "students": _records(conn, "student", parent=uid), "worksheets": sheets, "plans": list_plans(conn), "activity": kit.activity(conn, uid, 8)}


PARTS = ("course", "slot", "unit", "evaluation", "reading", "student", "programme", "competence")
TOP = ("course", "programme")  # the parts that stand alone; the others live under a class or a programme
UNDER = {"unit": ("course", "programme"), "competence": ("programme",)}
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def _save_part(conn: sqlite3.Connection, course_uid: str, kind: str, uid: str, values: dict, keywords: list[str] | None = None) -> dict:
    """Saves one part from its window: a class or a programme, or what lives under one (a lesson hour, a unit, an examination, a book,
    a student; a programme's units and competențe). A part without a uid is made under its parent. Raises TeachingError naming the field."""
    if kind not in PARTS:
        raise TeachingError("kind", "That cannot be saved here")
    declared = kit.kind_of(MODULE, kind)
    clean = {k: (v.strip() if isinstance(v, str) else v) for k, v in values.items() if declared.field(k) is not None}
    for f in declared.fields:
        if f.required and f.key in clean and not clean[f.key]:
            raise TeachingError(f.key, f"{f.label} cannot be empty")
    for key in ("start", "end"):
        if kind in ("slot", "evaluation") and clean.get(key) and not TIME.fullmatch(clean[key]):
            raise TeachingError(key, "Write the time as 08:30")
    if kind == "evaluation" and clean.get("weight") not in (None, ""):
        try:
            weight = float(clean["weight"])
        except (TypeError, ValueError):
            raise TeachingError("weight", "Write the weight as a number, as 30") from None
        if not 0 <= weight <= 100:
            raise TeachingError("weight", "The weight is a percent, from 0 to 100")
    if kind == "evaluation" and clean.get("elimination") in (True, "1", "on"):
        clean["weight"] = ""
    if kind == "slot" and clean.get("start") and clean.get("end") and clean["end"] <= clean["start"]:
        raise TeachingError("end", "The lesson must end after it starts")
    if kind in ("course", "programme") and "tag" in clean:
        ensure_tag(conn, clean["tag"])
    if kind == "course" and clean.get("programme"):
        prog = kit.get(conn, clean["programme"])
        if not prog or prog["kind"] != "programme":
            raise TeachingError("programme", "No such programme")
        if prog.get("tag"):  # a class made from a programme carries its tag
            clean["tag"] = prog["tag"]
    if kind == "unit" and clean.get("hours") not in (None, ""):
        try:
            hours = float(clean["hours"])
        except (TypeError, ValueError):
            raise TeachingError("hours", "Write the hours as a number, as 6") from None
        if not 0 <= hours <= 500:
            raise TeachingError("hours", "Write the hours as a number, as 6")
    terms = {"keywords": keywords} if keywords is not None and kind == "unit" else None
    if uid:
        record = kit.get(conn, uid)
        if not record or record["kind"] != kind or (kind not in TOP and record["parent"] != course_uid):
            raise TeachingError("uid", "No such record")
        return kit.update(conn, uid, clean, terms=terms)
    if kind == "course":
        made = new_course(conn, clean.get("title", ""), clean.get("class_name", ""), clean.get("track", ""), clean.get("tag", ""),
                          year=clean.get("year", ""), programme=clean.get("programme", ""))
        return kit.update(conn, made["uid"], {k: v for k, v in clean.items() if k == "summary"}) if clean.get("summary") else made
    if kind == "programme":
        return create(conn, "programme", clean)
    course = kit.get(conn, course_uid)
    if not course or course["kind"] not in UNDER.get(kind, ("course",)):
        raise TeachingError("course", "No such class or programme")
    if kind == "student":
        clean.setdefault("class_name", course["class_name"])
    return create(conn, kind, clean, parent=course_uid, terms=terms)


def save_part(conn: sqlite3.Connection, course_uid: str, kind: str, uid: str, values: dict, keywords: list[str] | None = None) -> dict:
    """Saves a part of a class (see `_save_part`); a lesson hour, or a class whose name or tag changed, brings its calendar events along."""
    before = kit.get(conn, uid) if uid else None
    saved = _save_part(conn, course_uid, kind, uid, values, keywords)
    if kind == "slot":
        sync_slot_events(conn, saved)
        saved = kit.get(conn, saved["uid"])
    elif kind == "course" and before and (before.get("title"), before.get("tag")) != (saved.get("title"), saved.get("tag")):
        sync_course_events(conn, saved["uid"])
    elif kind == "programme" and before and before.get("tag") != saved.get("tag"):  # its classes carry the programme's tag
        for c in _records(conn, "course"):
            if c.get("programme") == saved["uid"]:
                kit.update(conn, c["uid"], {"tag": saved.get("tag") or ""})
                sync_course_events(conn, c["uid"])
    return saved


def add_student(conn: sqlite3.Connection, course_uid: str, name: str) -> dict:
    course = kit.get(conn, course_uid)
    if not course or course["kind"] != "course":
        raise TeachingError("course", "No such course")
    return create(conn, "student", {"name": name, "class_name": course["class_name"], "school": ""}, parent=course_uid)


def add_students(conn: sqlite3.Connection, course_uid: str, text: str) -> tuple[int, int]:
    """Many students at once, one name per line; blank lines and names the class already has (or that repeat) are skipped.
    Returns how many were added and how many skipped."""
    known = {s["name"].strip().casefold() for s in _records(conn, "student", parent=course_uid)}
    added = skipped = 0
    for line in str(text or "").splitlines():
        name = " ".join(line.split())
        if not name:
            continue
        if name.casefold() in known:
            skipped += 1
            continue
        add_student(conn, course_uid, name)
        known.add(name.casefold())
        added += 1
    return added, skipped


# ---------------------------------------------------------------- questions

def check_question(values: dict) -> None:
    """The rules of a good question: what each type must have. Raises TeachingError naming the field."""
    kind = values.get("type")
    if kind == "choice":
        opts = [o for o in values.get("options") or [] if str(o.get("text", "")).strip()]
        if len(opts) < 2:
            raise TeachingError("options", "A multiple choice question needs at least two options")
        if not any(o.get("correct") for o in opts):
            raise TeachingError("options", "Mark at least one option as correct")
    if kind == "truefalse" and str(values.get("answer", "")).strip().lower() not in ("true", "false"):
        raise TeachingError("answer", "Say whether the statement is true or false")


def _clean_options(options) -> list[dict]:
    """Options with text; a matching pair keeps its other half (`match`)."""
    return [{"text": str(o.get("text", "")).strip(), "correct": bool(o.get("correct")), **({"match": str(o["match"]).strip()} if o.get("match") is not None else {})}
            for o in options or [] if str(o.get("text", "")).strip() or str(o.get("match") or "").strip()]


def save_question(conn: sqlite3.Connection, values: dict, *, uid: str = "", terms: dict | None = None) -> dict:
    values = dict(values)
    if "options" in values:
        values["options"] = _clean_options(values["options"])
    existing = kit.get(conn, uid) if uid else None
    merged = {**({k: existing[k] for k in ("type", "options", "answer")} if existing else {}), **values}
    check_question(merged)
    if existing:
        return kit.update(conn, uid, values, terms=terms)
    return kit.create(conn, MODULE, "question", values, terms=terms)


def detach_text_questions(conn: sqlite3.Connection) -> int:
    """Texts and questions are separate since 2026-12-06: a question still filed under a text becomes a question of its own, with
    the text's keywords and tags so the two are still found together. Runs before the bank is read; does nothing once done."""
    moved = 0
    for q in _records(conn, "question"):
        if not q["parent"]:
            continue
        text = kit.get(conn, q["parent"])
        terms = {k: list(v) for k, v in ((text or {}).get("terms") or {}).items()}
        kit.update(conn, q["uid"], {}, terms=terms, parent="")
        moved += 1
    return moved


def parse_option_lines(text: str) -> list[dict]:
    """One option per line; a line starting with * is a right answer."""
    out = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if line:
            out.append({"text": line.lstrip("*").strip(), "correct": line.startswith("*")})
    return [o for o in out if o["text"]]


def option_lines(options: list[dict]) -> str:
    return "\n".join(("* " if o.get("correct") else "") + o["text"] for o in options or [])


def duplicate(conn: sqlite3.Connection, uid: str) -> dict:
    """A copy of a question or text, or of a worksheet design, named as a copy."""
    r = kit.get(conn, uid)
    if not r or r["kind"] not in ("question", "exam"):
        raise TeachingError("uid", "Only questions and worksheets can be duplicated")
    declared = kit.kind_of(MODULE, r["kind"])
    values = {f.key: r.get(f.key) for f in declared.fields}
    if r["kind"] == "exam":
        values["title"] = f"{r['title']} (copy)"
        values["blocks"] = [{**b, "id": uuid.uuid4().hex[:8]} for b in r.get("blocks") or []]
        return create(conn, "exam", values)
    return create(conn, "question", values, terms={k: v for k, v in (r.get("terms") or {}).items()})


def complete(q: dict) -> bool:
    """Whether a question written in a worksheet is finished enough to be drawn into an automatic worksheet."""
    if not str(q.get("text") or "").strip():
        return False
    if q["type"] == "choice":
        opts = [o for o in q.get("options") or [] if str(o.get("text", "")).strip()]
        return len(opts) >= 2 and any(o.get("correct") for o in opts)
    if q["type"] == "truefalse":
        return str(q.get("answer") or "").strip().lower() in ("true", "false")
    if q["type"] == "cloze":
        return bool(re.search(r"\[[^\[\]\n]+\](?!\()", q.get("text") or ""))
    if q["type"] == "matching":
        return len([o for o in q.get("options") or [] if str(o.get("text", "")).strip() and str(o.get("match") or "").strip()]) >= 2
    if q["type"] == "ordering":
        return len([o for o in q.get("options") or [] if str(o.get("text", "")).strip()]) >= 2
    return True


def question_bank(conn: sqlite3.Connection) -> list[dict]:
    """Every finished question and text, as the generator reads them."""
    detach_text_questions(conn)
    return [{**q, "options": _clean_options(q.get("options"))} for q in _records(conn, "question") if complete(q)]


def bank_overview(conn: sqlite3.Connection, *, q: str = "", qtype: str = "", keywords: list[str] | None = None, tag_names: list[str] | None = None) -> list[dict]:
    terms = {}
    if keywords:
        terms["keywords"] = keywords
    if tag_names:
        terms["tags"] = tag_names
    detach_text_questions(conn)
    return [r for r in _records(conn, "question", q=q, terms=terms) if not qtype or r["type"] == qtype]


# ---------------------------------------------------------------- worksheet designs

def new_block(btype: str = "choice") -> dict:
    count = 1 if btype == "text" else 5 if btype == tw.MAP else 10
    return {"id": uuid.uuid4().hex[:8], "type": btype, "count": count, "multi": False, "mode": "partial", "weight": None, "keywords": [], "split": [], "per_text": 0, "title": "", "instruction": "", "lines": None, "map": ""}


def clean_block(block: dict) -> dict:
    if block.get("type") not in tw.SHEET_TYPES:
        raise TeachingError("type", "Unknown question type")
    chosen_map = str(block.get("map") or "").strip()
    if block["type"] == tw.MAP and chosen_map and not re.match(r"^[a-z0-9][a-z0-9-]{0,59}(/[a-z0-9][a-z0-9-]{0,59})?$", chosen_map):
        raise TeachingError("map", "Unknown map")
    split = [{"keyword": str(s.get("keyword", "")).strip(), "percent": float(s.get("percent") or 0)} for s in block.get("split") or [] if str(s.get("keyword", "")).strip()]
    if any(s["percent"] < 0 for s in split):
        raise TeachingError("split", "A share cannot be below zero")
    mode = block.get("mode") or "partial"
    if mode not in tw.MODES:
        raise TeachingError("mode", "Unknown scoring")
    try:
        count = int(block.get("count") or 0)
        per_text = int(block.get("per_text") or 0)
        weight = float(block["weight"]) if block.get("weight") not in (None, "") else None
        lines = int(block["lines"]) if block.get("lines") not in (None, "") else None
    except (TypeError, ValueError):
        raise TeachingError("count", "Numbers only") from None
    if count < 0 or per_text < 0 or (weight is not None and weight < 0) or (lines is not None and not 0 <= lines <= 30):
        raise TeachingError("count", "A number cannot be below zero")
    return {"id": block.get("id") or uuid.uuid4().hex[:8], "type": block["type"], "count": count, "multi": bool(block.get("multi")), "mode": mode, "weight": weight,
            "keywords": kit.clean_terms(block.get("keywords")), "split": split, "per_text": per_text,
            "title": str(block.get("title") or "").strip(), "instruction": str(block.get("instruction") or "").strip(), "lines": lines,
            "map": chosen_map if block["type"] == tw.MAP else ""}


def save_blocks(conn: sqlite3.Connection, exam_uid: str, blocks: list[dict]) -> dict:
    return kit.update(conn, exam_uid, {"blocks": [clean_block(b) for b in blocks]})


def change_block(conn: sqlite3.Connection, exam_uid: str, block_id: str, changes: dict) -> dict:
    exam = kit.get(conn, exam_uid)
    if not exam or exam["kind"] != "exam":
        raise TeachingError("exam", "No such worksheet")
    blocks = list(exam["blocks"] or [])
    i = next((k for k, b in enumerate(blocks) if b["id"] == block_id), -1)
    if i < 0:
        raise TeachingError("block", "No such block")
    blocks[i] = {**blocks[i], **changes}
    return save_blocks(conn, exam_uid, blocks)


def add_block(conn: sqlite3.Connection, exam_uid: str, btype: str = "choice") -> dict:
    exam = kit.get(conn, exam_uid)
    if not exam:
        raise TeachingError("exam", "No such worksheet")
    return save_blocks(conn, exam_uid, [*(exam["blocks"] or []), new_block(btype)])


def move_block(conn: sqlite3.Connection, exam_uid: str, block_id: str, step: int) -> dict:
    exam = kit.get(conn, exam_uid)
    blocks = list(exam["blocks"] or [])
    i = next((k for k, b in enumerate(blocks) if b["id"] == block_id), -1)
    j = i + step
    if i < 0 or not 0 <= j < len(blocks):
        return exam
    blocks[i], blocks[j] = blocks[j], blocks[i]
    return save_blocks(conn, exam_uid, blocks)


def remove_block(conn: sqlite3.Connection, exam_uid: str, block_id: str) -> dict:
    exam = kit.get(conn, exam_uid)
    return save_blocks(conn, exam_uid, [b for b in exam["blocks"] or [] if b["id"] != block_id])


def block_summary(block: dict, bank: list[dict], maps: dict[str, dict] | None = None) -> dict:
    """What a block says about itself: its title, its rows with whole counts and how many questions the bank has for each (for a blank map,
    how many places its map has)."""
    if block.get("type") == tw.MAP:
        need, have = max(0, int(block.get("count") or 0)), len(tw.map_places(block, maps))
        return {"rows": [{"keyword": "", "need": need, "percent": 100.0, "available": have, "short": max(0, need - have)}], "eligible": have}
    base = tw.eligible(block, bank)
    rows = []
    for row in tw.rows_of(block):
        key = " ".join(row["keyword"].split()).casefold()
        have = len([q for q in base if not key or key in tw._terms(q)])
        rows.append({**row, "available": have, "short": max(0, row["need"] - have)})
    return {"rows": rows, "eligible": len(base)}


def generate(conn: sqlite3.Connection, exam_uid: str, variants: int | None = None, overlap: str | None = None, seed: str = "") -> tw.Result:
    exam = kit.get(conn, exam_uid)
    if not exam or exam["kind"] != "exam":
        raise TeachingError("exam", "No such worksheet")
    if not exam["blocks"]:
        raise TeachingError("blocks", "Add a block to the worksheet first")
    return tw.generate(exam["blocks"], question_bank(conn), int(variants or exam["variants"] or 1), overlap or exam["overlap"], seed or exam_uid, bool(exam["shuffle"]), float(exam["total"] or 100),
                       maps=sheet_maps(conn, exam["blocks"]))


def sheet_maps(conn: sqlite3.Connection, blocks: list[dict]) -> dict[str, dict]:
    """The places of the Atlas maps the design's blank maps use (their blank map made in Atlas), by map name."""
    from .atlas import maps

    out = {}
    for b in blocks or []:
        if b.get("type") == tw.MAP and b.get("map") and b["map"] not in out:
            info = maps.quiz_places(conn, b["map"])
            if info:
                out[b["map"]] = info
    return out


def sheet_pictures(conn: sqlite3.Connection, blocks: list[dict]) -> dict[str, tuple[bytes, int, int]]:
    """The blank maps as JPEG pictures for the printed sheets, by map name."""
    import io

    from PIL import Image

    from .atlas import maps

    out = {}
    for b in blocks or []:
        name = b.get("map") or ""
        path = maps.file_for(conn, name, "quiz") if b.get("type") == tw.MAP and name and name not in out else None
        if path is None:
            continue
        with Image.open(path) as image:
            image.thumbnail((2000, 2000))
            buf = io.BytesIO()
            image.convert("RGB").save(buf, "JPEG", quality=85)
            out[name] = (buf.getvalue(), image.width, image.height)
    return out


def preview_shortages(conn: sqlite3.Connection, exam_uid: str, variants: int, overlap: str) -> list[dict]:
    exam = kit.get(conn, exam_uid)
    out = []
    for s in tw.shortages(exam["blocks"] or [], question_bank(conn), variants, overlap, sheet_maps(conn, exam["blocks"] or [])):
        out.append({"block": s.block + 1, "keyword": s.keyword, "needed": s.needed, "available": s.available, "missing": s.missing})
    return out


def export_exam(conn: sqlite3.Connection, exam_uid: str, *, variants: int, overlap: str, single: bool, duplex: bool, answers: bool, scores: bool) -> tuple[bytes, str, list[dict]]:
    """The zip of an export, its file name, and the shortage report (the export goes ahead with overlap)."""
    import io
    import zipfile

    exam = kit.get(conn, exam_uid)
    result = generate(conn, exam_uid, variants, overlap)
    with i18n.using(i18n.output_language(conn, "exports")):  # printed words follow Settings > General > Language > Exports
        files = tpdf.build_files(result, exam["title"], exam["subtitle"], single=single, duplex=duplex, answers=answers, scores=scores, identical=overlap == "identical",
                                 options={"instructions": exam["instructions"], "minutes": exam["minutes"], "fields": bool(exam["fields"]),
                                          "show_points": bool(exam["show_points"]), "maps": sheet_pictures(conn, exam["blocks"])})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    kit.set_stage(conn, exam_uid, "printed")
    return buf.getvalue(), f"{tpdf._name(exam['title'])}.zip", preview_shortages(conn, exam_uid, variants, overlap)


# ---------------------------------------------------------------- lesson plans (notes)

PLAN_MARKDOWN = """## Goals
What the pupils should know or be able to do after the lesson.

## Notes
The story of the lesson in a few lines, with the dates, names and places to keep in mind.

## Activity
How the lesson runs: opening, main part, closing.

## Exercises
The tasks, sources and questions used in class.

## Risks
What to watch: timing, hard sources, exercises that did not work last time.

## Sources
Books, documents and links used.
"""


PLANS_MOVED_KEY = "teaching_plans_to_notes"


def ensure_plan_template(conn: sqlite3.Connection) -> str:
    """The notebook template a lesson plan starts from: made once, then the user's to restyle. It is a plain note template."""
    row = conn.execute("SELECT uid FROM notebook_documents WHERE is_template = 1 AND title = ? COLLATE NOCASE", (PLAN_TEMPLATE,)).fetchone()
    if row:
        return row["uid"]
    from . import api_write

    uid, now = str(uuid.uuid4()), clock.now().isoformat()
    db.upsert_notebook_document(conn, {"uid": uid, "title": PLAN_TEMPLATE, "content_json": json.dumps({"blocks": api_write._blocks_from(PLAN_MARKDOWN)}), "document_type": "full",
                                       "note_type": "", "is_template": 1, "created_at": now, "updated_at": now})
    return uid


def new_plan(conn: sqlite3.Connection, title: str, *, tag_names: list[str] | None = None) -> str:
    """A lesson plan is a plain note among the others (István 2026-12-17): from the Lesson plan template, with the class's tag,
    found like any note (search, filters). Its file starts where any new note starts. Returns the note's uid."""
    title = (title or "").strip()
    if not title:
        raise TeachingError("title", "A lesson plan needs a title")
    template = db.get_notebook_document(conn, ensure_plan_template(conn))
    uid, now = str(uuid.uuid4()), clock.now().isoformat()
    for t in tag_names or []:
        ensure_tag(conn, t)
    db.upsert_notebook_document(conn, {"uid": uid, "title": title, "content_json": template["content_json"], "document_type": "full", "note_type": "",
                                       "created_at": now, "updated_at": now, "tags": tags.labels_of(conn, tag_names or [])})
    if tag_names:
        tags.record(conn, "notebook", uid, tag_names)
        tags.sync_space(conn, "notebook", uid)
        conn.commit()
    return uid


def _linked_notes(conn: sqlite3.Connection) -> set[str]:
    return {p for r in _records(conn, "session") + _records(conn, "evaluation") for p in r.get("plans") or []}


def list_plans(conn: sqlite3.Connection, *, q: str = "", tag: str = "") -> list[dict]:
    """The notes a lesson or an examination offers to link: the notes with a class's tag and the notes already linked. Lesson plans
    are no type of their own any more (István 2026-12-17): any note is one."""
    uids = _linked_notes(conn)
    course_tags = [c["tag"] for c in _records(conn, "course") if c.get("tag")]
    for name in course_tags:
        uids |= {r[0] for r in conn.execute("SELECT object_id FROM object_labels WHERE object_type = ? AND label_name = ? COLLATE NOCASE", (tags._kind("notebook"), name))}
    rows = conn.execute("SELECT uid, title, updated_at FROM notebook_documents WHERE is_template = 0 ORDER BY title COLLATE NOCASE").fetchall()
    out = [{"uid": r["uid"], "title": r["title"], "updated_at": r["updated_at"], "tags": tags.tags_for_object(conn, "notebook", r["uid"])} for r in rows if r["uid"] in uids]
    needle, tag_n = q.casefold().strip(), tag.casefold().strip()
    return [p for p in out if (not needle or needle in p["title"].casefold()) and (not tag_n or tag_n in {t.casefold() for t in p["tags"]})]


def note_titles(conn: sqlite3.Connection, uids) -> dict[str, str]:
    out = {}
    for uid in dict.fromkeys(uids):
        row = conn.execute("SELECT title FROM notebook_documents WHERE uid = ?", (uid,)).fetchone()
        if row:
            out[uid] = row["title"]
    return out


def plan_usage(conn: sqlite3.Connection) -> dict[str, int]:
    """How many calendar rows and examinations link each note."""
    used: dict[str, int] = {}
    for r in _records(conn, "session") + _records(conn, "evaluation"):
        for p in r.get("plans") or []:
            used[p] = used.get(p, 0) + 1
    return used


def plans_to_notes(conn: sqlite3.Connection) -> int:
    """Once: the lesson plans of before 2026-12-17 (notes of type "Lesson plan" with a keywords field) become plain notes. Their keywords
    become tags (made in the space of their tags, else Teaching); their files stay where they are, and the lessons and examinations
    that linked them still do (the note keeps its id). Returns how many changed."""
    if db.get_app_meta(conn, PLANS_MOVED_KEY):
        return 0
    rows = conn.execute("SELECT uid, is_template FROM notebook_documents WHERE note_type = ?", (PLAN_TYPE,)).fetchall()
    moved = 0
    for r in rows:
        uid = r["uid"]
        props = conn.execute("SELECT key, value FROM notebook_properties WHERE notebook_uid = ?", (uid,)).fetchall()
        words = kit.clean_terms(",".join(p["value"] or "" for p in props if p["key"].lower() == PLAN_KEYWORDS).split(","))
        conn.execute("DELETE FROM notebook_properties WHERE notebook_uid = ? AND lower(key) = ?", (uid, PLAN_KEYWORDS))
        conn.execute("UPDATE notebook_documents SET note_type = '', updated_at = ? WHERE uid = ?", (clock.now().isoformat(), uid))
        if r["is_template"]:
            continue
        have = tags.tags_for_object(conn, "notebook", uid)
        space = tags.check_space(conn, have) if have else None
        space = space or SPACE
        added = []
        for w in words:
            found = tags.get_tag(conn, w)
            if found is None:
                ensure_tag(conn, w, space)
                added.append(w)
            elif {x.lower() for x in tags.spaces_of(conn, [w])} <= {space.lower()}:
                added.append(w)
            else:  # a tag of that name lives in another space: a note's tags keep to one space, so this keyword is left out
                logger.info("Lesson plan %s: keyword %r is a tag of another space and was left out", uid, w)
        if added:
            tags.set_object_tags(conn, "notebook", uid, list(dict.fromkeys(have + added)))
            tags.sync_space(conn, "notebook", uid)
        conn.commit()
        moved += 1
    db.set_app_meta(conn, PLANS_MOVED_KEY, clock.now().isoformat())
    conn.commit()
    if moved:
        logger.info("%s lesson plans became plain notes", moved)
    return moved


# ---------------------------------------------------------------- course pack

def course_pack(conn: sqlite3.Connection, uid: str) -> tuple[bytes, str]:
    """The course pack as a PDF: syllabus with keywords, timetable, bibliography, examination and the calendar. Students are left out on purpose."""
    view = course_view(conn, uid)
    if not view:
        raise TeachingError("course", "No such course")
    course = view["course"]
    view["slots"] = [{"day": s["weekday"], "start": s["start"], "end": s["end"], "weeks": "all" if s["weeks"] == "every week" else s["weeks"], "room": s["room"]} for s in view["slots"]]
    view["readings"] = [{**r, "category_label": r["category"]} for r in view["readings"]]
    view["ways"] = [{"name": e["title"], "form": e["form"], "weight": e.get("weight"), "elimination": e.get("elimination"),
                     "milestones": [{"title": e["description"] or e["title"], "date": e["date"]}] if e["date"] else []} for e in view["evaluations"]]
    months = sorted({r["date"][:7] for r in lessons(conn, course)} | {e["date"][:7] for e in view["evaluations"] if e["date"]})
    view["classes"] = [r for m in months for r in month_rows(conn, course, m)]
    with i18n.using(i18n.output_language(conn, "exports")):
        data = tpdf.course_pack(view).save()
    return data, tpdf._name(course["title"]) + " - course pack.pdf"


def _export_extra(conn, put) -> None:
    for c in _records(conn, "course"):
        data, name = course_pack(conn, c["uid"])
        put(name, data)


kit.export_extra(MODULE, _export_extra)
