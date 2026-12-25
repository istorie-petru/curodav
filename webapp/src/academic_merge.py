"""Teaching's classes move into Academic (István 2026-12-23, step 3 of the merge: curodav-notes/documentation/work/teaching-university-merge-plan.md).

Run it with `python -m src.academic_merge --dry-run` first (on the server: `sudo curodav-ctl academic merge --dry-run`): the dry run writes
nothing and says what would move. Without --dry-run it moves everything, once; a database that was merged says so and stops. The saves it
reuses commit as they go, so curodav-ctl copies the database aside first and puts it back if the move fails.

What moves, for every school year that has classes:
  school year  → a period (its name, dates and holiday calendar); a period of the same name is used when there is one
  class        → a course you teach in that period, named after the class, in the colour of the class's tag
  lesson hours → the course's weekly timetable (new calendar events; Teaching's own events of those hours are removed)
  units        → the course's units with their hours; each lesson keeps the unit it fell in
  calendar rows→ each lesson's plans, worksheet and note, on the class of the same day and hour
  examinations → ways of evaluating with their date; the plans and worksheet an examination had go to the last lesson on or before it
  readings     → the course's bibliography

What stays as it was: every Teaching record (programmes, competențe, units' contents and competences, old students), so nothing is lost and
the export of the module still holds it. Afterwards Teaching's home and class pages open the Academic pages instead (`merged()`).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import academic_teach as at, db, module_kit as kit
from . import university_evaluation as ue
from . import university_plan as up

MERGED_KEY = "academic_merged_teaching"
WEEKS = {"every week": "all", "odd weeks": "odd", "even weeks": "even"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
FORMS = {"Written test": "Exam", "Thesis": "Exam", "Oral": "Oral", "Project": "Project", "Homework": "Homework",
         "Continuous assessment": "Continuous assessment", "Practical": "Practical", "Other": "Other"}
CATEGORIES = {"Compulsory": "obligatory", "Recommended": "recommended"}


@dataclass
class Report:
    periods: list[str] = field(default_factory=list)
    courses: list[str] = field(default_factory=list)
    renamed: list[str] = field(default_factory=list)
    hours: int = 0
    units: int = 0
    lessons: int = 0
    evaluations: int = 0
    moved_exam_plans: int = 0
    readings: int = 0
    events_removed: int = 0
    left: list[str] = field(default_factory=list)  # what stays in Teaching only

    def summary(self, dry_run: bool) -> str:
        head = "Would move" if dry_run else "Moved"
        lines = [f"{head} {len(self.courses)} class(es) into {len(self.periods)} period(s): {', '.join(self.periods) or 'none'}."]
        for c in self.courses:
            lines.append(f"  {c}")
        lines += [f"  {n}" for n in self.renamed]
        lines.append(f"Lesson hours {self.hours}, units {self.units}, lessons with plans or notes {self.lessons}, examinations {self.evaluations} "
                     f"(plans moved to a lesson: {self.moved_exam_plans}), readings {self.readings}.")
        lines.append(f"Teaching's calendar events {'to remove' if dry_run else 'removed'}: {self.events_removed} (Academic makes its own).")
        lines += [f"Stays in Teaching only: {x}" for x in self.left]
        return "\n".join(lines)


def merged(conn: sqlite3.Connection) -> bool:
    return bool(db.get_app_meta(conn, MERGED_KEY))


def merged_map(conn: sqlite3.Connection) -> dict[str, Any]:
    """Where each class went: {"courses": {class uid: [period uid, course name]}}; empty before the merge."""
    try:
        return json.loads(db.get_app_meta(conn, MERGED_KEY) or "{}")
    except ValueError:
        return {}


def _records(conn, kind: str, **kw) -> list[dict]:
    return kit.list_records(conn, "teaching", kind, **kw)


def _year_of(course: dict, years: list[dict]) -> dict | None:
    by_uid = {y["uid"]: y for y in years}
    if course.get("year") in by_uid:
        return by_uid[course["year"]]
    return min(years, key=lambda y: y.get("start") or "") if years else None  # as Teaching reads a class made before years


def _free_name(conn: sqlite3.Connection, course: dict, year: dict, taken: set[str]) -> str:
    title = course["title"].strip() or "Class"
    for name in (title, f"{title} {course.get('class_name') or ''}".strip(), f"{title} ({year['title']})"):
        if name.casefold() not in taken and not _tag(conn, name):
            return name
    n = 2
    while f"{title} {n}".casefold() in taken or _tag(conn, f"{title} {n}"):
        n += 1
    return f"{title} {n}"


def _tag(conn: sqlite3.Connection, name: str):
    from . import tags

    return tags.get_tag(conn, name)


def _color(conn: sqlite3.Connection, course: dict) -> str:
    t = _tag(conn, course.get("tag") or "") if course.get("tag") else None
    return (t or {}).get("color") or "teal"


def _lesson_key(conn: sqlite3.Connection, session_event: str, slots: dict[str, dict]) -> tuple[str, str] | None:
    """A calendar row's lesson as (date, start): Teaching keys a row by "<lesson hour uid>:<date>", and older rows by a calendar event."""
    if ":" in session_event and session_event.split(":", 1)[0] in slots:
        slot_uid, day = session_event.split(":", 1)
        return day, slots[slot_uid].get("start") or ""
    ev = db.get_event(conn, session_event)
    return ((ev["start_at"] or "")[:10], (ev["start_at"] or "")[11:16]) if ev else None


def run(conn: sqlite3.Connection, *, dry_run: bool) -> Report:
    if merged(conn):
        raise up.PlanError("Teaching was already moved into Academic")
    rep = Report()
    years = _records(conn, "year")
    classes = _records(conn, "course")
    if not classes:
        return rep
    shown = up.current_semester(conn)  # picked, or else the newest: a new period must not take its place
    current = shown["uid"] if shown else ""
    mapping: dict[str, Any] = {"courses": {}, "periods": {}}
    from .routers.labels import COLORS

    try:
        for year in sorted(years, key=lambda y: y.get("start") or ""):
            mine = [c for c in classes if (_year_of(c, years) or {}).get("uid") == year["uid"]]
            if not mine:
                continue
            existing = conn.execute("SELECT uid FROM university_semesters WHERE name = ? COLLATE NOCASE OR shelf_name = ? COLLATE NOCASE",
                                    (year["title"], year["title"])).fetchone()
            rep.periods.append(year["title"] + (" (already a period)" if existing else ""))
            if dry_run:
                sem = None
            elif existing:
                sem = up.get_semester(conn, existing["uid"])
            else:
                sem = up.get_semester(conn, up.save_semester(conn, uid=None, name=year["title"], shelf_name=year["title"], start_date=year.get("start") or "",
                                                             end_date=year.get("end") or "", class_end_date=year.get("end") or "",
                                                             holiday_calendar=year.get("holidays") or ""))
            if sem:
                mapping["periods"][year["uid"]] = sem["uid"]
            taken = {d["name"].casefold() for d in up.disciplines(conn, sem)} if sem else set()
            for course in mine:
                name = _free_name(conn, course, year, taken)
                taken.add(name.casefold())
                rep.courses.append(f"{course['title']} → {name} in {year['title']}")
                if name != course["title"]:
                    rep.renamed.append(f"{course['title']} is called {name}, since that name was taken")
                _move_course(conn, rep, course, year, sem, name, COLORS, dry_run)
                if sem:
                    mapping["courses"][course["uid"]] = [sem["uid"], name]
        if dry_run:
            conn.rollback()
            return rep
        db.set_app_meta(conn, MERGED_KEY, json.dumps(mapping))
        if current and up.get_semester(conn, current):
            up.select_semester(conn, current)  # the period shown stays the one picked before
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return rep


def _move_course(conn, rep: Report, course: dict, year: dict, sem: dict | None, name: str, colors, dry_run: bool) -> None:
    slots = {s["uid"]: s for s in _records(conn, "slot", parent=course["uid"])}
    units = _records(conn, "unit", parent=course["uid"])
    sessions = _records(conn, "session", parent=course["uid"])
    evaluations = _records(conn, "evaluation", parent=course["uid"])
    readings = _records(conn, "reading", parent=course["uid"])
    rep.hours += len(slots)
    rep.units += len(units)
    rep.evaluations += len(evaluations)
    rep.readings += len(readings)
    if any(u.get("contents") or u.get("competences") or u.get("description") for u in units):
        rep.left.append(f"the contents and competences of the units of {course['title']}")
    for s in slots.values():
        if s.get("series_uid"):
            from . import event_series

            rep.events_removed += len(event_series.members(conn, s["series_uid"]))
    lessons_with = [s for s in sessions if s.get("plans") or s.get("exam") or s.get("note")]
    rep.lessons += len(lessons_with)
    rep.moved_exam_plans += sum(1 for e in evaluations if e.get("plans") or e.get("exam"))
    if dry_run or not sem:
        return
    from . import teaching as t, teaching_year as ty

    up.save_discipline(conn, sem, old="", name=name, color=_color(conn, course), icon="school", teacher_names=None, colors=colors)
    at.set_role(conn, sem["uid"], name, "teach")
    summary = "\n".join(x for x in (course.get("summary") or "", ", ".join(v for v in (course.get("class_name"), course.get("track")) if v)) if x)
    if summary:
        up.save_sheet(conn, sem["uid"], name, {"summary": summary})
    # the timetable: Academic's own series, then Teaching's events of those hours go
    for s in slots.values():
        if s.get("start") and s.get("end"):
            up.save_slot(conn, sem, name, {"weekday": WEEKDAYS.index(s["weekday"]) if s["weekday"] in WEEKDAYS else 0, "start": s["start"], "end": s["end"],
                                           "weeks": WEEKS.get(s.get("weeks") or "", "all"), "kind": "lecture", "room": s.get("room") or ""})
    by_time = {(e["start_at"][:10], e["start_at"][11:16]): e["uid"] for e in up.class_events(conn, sem["uid"], name)}
    by_day: dict[str, str] = {}
    for (day, _), uid in sorted(by_time.items()):
        by_day.setdefault(day, uid)
    # units with their hours, and the unit each lesson fell in
    unit_uid = {u["uid"]: at.save_unit(conn, sem, name, title=u["title"], number=str(i), hours=str(u.get("hours") or "")) for i, u in enumerate(units, 1)}
    _, rows = ty.placed(conn, course)
    for r in rows:
        ev = by_time.get((r["date"], r["start"]))
        if ev and r.get("unit") in unit_uid:
            conn.execute("INSERT OR IGNORE INTO university_topic_classes (topic_uid, event_uid) VALUES (?, ?)", (unit_uid[r["unit"]], ev))
    # each lesson's plans, worksheet and note
    for s in lessons_with:
        key = _lesson_key(conn, s["event_uid"], slots)
        ev = (by_time.get(key) or by_day.get(key[0])) if key else None
        if not ev:
            rep.left.append(f"a calendar row of {course['title']} ({key[0] if key else 'no date'}) whose lesson is not in the new timetable")
            continue
        at.save_lesson(conn, sem, name, ev, plans=list(s.get("plans") or []), worksheet=s.get("exam") or "", note=s.get("note") or "")
    # examinations: a way of evaluating each, dated; their plans and worksheet go to the last lesson on or before them
    for e in evaluations:
        ue.save_way(conn, sem["uid"], name, {"name": e["title"], "form": FORMS.get(e.get("form") or "", ""), "weight": "" if e.get("weight") is None else f"{e['weight']:g}",
                                              "elimination": bool(e.get("elimination")), "notes": e.get("description") or "",
                                              "milestones": [{"title": e["title"], "day": e["date"], "start": e.get("start") or ""}] if e.get("date") else []})
        if (e.get("plans") or e.get("exam")) and e.get("date"):
            before = [uid for (day, _), uid in sorted(by_time.items()) if day <= e["date"]]
            if not before:
                rep.left.append(f"the lesson plans of {e['title']} ({course['title']}): no lesson before it")
                continue
            kept = at.lesson(conn, sem, name, before[-1])
            sheet = kept["worksheet"] or (e.get("exam") or "")
            if kept["worksheet"] and e.get("exam") and e["exam"] != kept["worksheet"]:
                rep.left.append(f"the worksheet of {e['title']} ({course['title']}): its lesson has one already")
            at.save_lesson(conn, sem, name, before[-1], plans=[*kept["plans"], *(e.get("plans") or [])], worksheet=sheet)
    for r in readings:
        up.save_reading(conn, sem, name, task_uid=None, title=r["title"], author=r.get("author") or "", locator=r.get("locator") or "",
                        category=CATEGORIES.get(r.get("category") or "", "recommended"))
    for s in slots.values():
        if s.get("series_uid"):
            t._drop_series(conn, s["series_uid"])
            kit.update(conn, s["uid"], {"series_uid": ""})
    conn.commit()


def main(argv: list[str] | None = None) -> int:
    from .config import load_settings

    parser = argparse.ArgumentParser(prog="python -m src.academic_merge", description="Move Teaching's classes into Academic as courses you teach.")
    parser.add_argument("--db", type=Path, default=None, help="the Curodav database; defaults to the app's own")
    parser.add_argument("--dry-run", action="store_true", help="say what would move, write nothing")
    args = parser.parse_args(argv)
    db_path = args.db or load_settings().db_path
    if not db_path.exists():
        sys.stderr.write(f"No Curodav database at {db_path}\n")
        return 2
    with db.connect(db_path) as conn:
        try:
            rep = run(conn, dry_run=args.dry_run)
        except up.PlanError as exc:
            sys.stdout.write(f"{exc}\n")
            return 0
    sys.stdout.write(rep.summary(args.dry_run) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
