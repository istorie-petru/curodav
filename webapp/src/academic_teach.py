"""Courses you teach, in Academic (István 2026-12-23: Teaching joins Academic, the role is set per course).

A course is "study" (University's discipline, the default) or "teach". The role is one row of the course sheet (`role`), so it follows a
rename and goes with the course. A course you teach keeps, for each of its classes, the lesson plans (notes), the worksheet (a Documents
document) and a short note of that lesson, in `university_lessons`; the topic of a class stays the syllabus link University already has.
It keeps nothing about students: attendance, grades and the catalogue are the school's (canon 15).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from typing import Any

from . import clock, i18n
from . import university_plan as up

ROLES = ("study", "teach")
ROLE_KEY = "role"


def role(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> str:
    row = conn.execute("SELECT value FROM university_sheet WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE AND key = ?",
                       (semester_uid, discipline, ROLE_KEY)).fetchone()
    return "teach" if row and row["value"] == "teach" else "study"


def roles(conn: sqlite3.Connection, semester_uid: str) -> dict[str, str]:
    """Every course of the period you teach, by its name folded to lowercase; the others study."""
    return {r["discipline_tag"].casefold(): "teach" for r in conn.execute(
        "SELECT discipline_tag FROM university_sheet WHERE semester_uid = ? AND key = ? AND value = 'teach'", (semester_uid, ROLE_KEY))}


def set_role(conn: sqlite3.Connection, semester_uid: str, discipline: str, value: str) -> None:
    """Study is the default and keeps no row, so a study course looks exactly as it did before roles existed."""
    if value not in ROLES:
        raise up.PlanError("A course is one you study or one you teach")
    if value == "teach":
        conn.execute("INSERT INTO university_sheet (semester_uid, discipline_tag, key, label, value, position) VALUES (?, ?, ?, 'Role', 'teach', -1) "
                     "ON CONFLICT(semester_uid, discipline_tag, key) DO UPDATE SET value = 'teach'", (semester_uid, discipline, ROLE_KEY))
    else:
        conn.execute("DELETE FROM university_sheet WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE AND key = ?", (semester_uid, discipline, ROLE_KEY))
    conn.commit()


# ---------------------------------------------------------------- lessons

def _lesson_rows(conn: sqlite3.Connection, semester_uid: str, discipline: str) -> dict[str, sqlite3.Row]:
    return {r["event_uid"]: r for r in conn.execute("SELECT * FROM university_lessons WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE",
                                                    (semester_uid, discipline))}


def _titles(conn: sqlite3.Connection, uids: list[str]) -> list[dict[str, str]]:
    out = []
    for uid in uids:
        row = conn.execute("SELECT uid, title FROM notebook_documents WHERE uid = ?", (uid,)).fetchone()
        if row:
            out.append({"uid": row["uid"], "title": row["title"] or i18n.gettext("Untitled")})
    return out


def worksheets(conn: sqlite3.Connection) -> list[dict[str, str]]:
    """The documents a lesson can link: worksheets and exams made in Documents, with the address that opens each."""
    from urllib.parse import quote

    from .texign import designer

    return [{"uid": d["uid"], "title": d["title"], "href": "/documents/edit?path=" + quote(d["path"])}
            for d in designer.listing(conn) if d["uid"] and d["kind"]["key"] in ("worksheet", "exam")]


def plan_choices(conn: sqlite3.Connection, discipline: str, linked: list[str]) -> list[dict[str, str]]:
    """The notes a lesson offers to link: the notes carrying the course's tag and the ones already linked, by title. Any note can be a
    lesson plan (canon 15); the course's tag is how one is found."""
    from . import tags

    uids = {r[0] for r in conn.execute("SELECT object_id FROM object_labels WHERE object_type = ? AND label_name = ? COLLATE NOCASE",
                                       (tags._kind("notebook"), discipline))} | set(linked)
    rows = conn.execute("SELECT uid, title FROM notebook_documents WHERE is_template = 0 ORDER BY title COLLATE NOCASE").fetchall()
    return [{"uid": r["uid"], "title": r["title"] or i18n.gettext("Untitled")} for r in rows if r["uid"] in uids]


def lessons(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, month: str = "") -> dict[str, Any]:
    """The classes of one month (YYYY-MM, the current one by default) with their topic, lesson plans, worksheet and note, and the months
    before and after for the arrows."""
    today = clock.today()
    try:
        y, m = (int(month[:4]), int(month[5:7])) if len(month) == 7 else (today.year, today.month)
        date(y, m, 1)
    except ValueError:
        y, m = today.year, today.month
    key = f"{y:04d}-{m:02d}"
    kept = _lesson_rows(conn, semester["uid"], discipline)
    docs = {d["uid"]: d for d in worksheets(conn)}
    rows = []
    for e in up.class_events(conn, semester["uid"], discipline):
        if not (e.get("start_at") or "").startswith(key):
            continue
        k = kept.get(e["uid"])
        plans = json.loads(k["plans"]) if k and k["plans"] else []
        topics = up.class_links(conn, e["uid"])["topics"]
        rows.append({"uid": e["uid"], "day": e["start_at"][:10], "start": e["start_at"][11:16],
                     "topic": topics[0]["title"] if topics else "", "plans": _titles(conn, plans),
                     "worksheet": docs.get(k["worksheet"]) if k and k["worksheet"] else None, "note": k["note"] if k else ""})
    prev_m = f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"
    next_m = f"{y + 1:04d}-01" if m == 12 else f"{y:04d}-{m + 1:02d}"
    return {"rows": rows, "month": key, "label": i18n.strftime(date(y, m, 1), "%B %Y"), "prev": prev_m, "next": next_m}


def lesson(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, event_uid: str) -> dict[str, Any]:
    """One class of the course with what its lesson keeps; raises PlanError when the class is not one of the course's."""
    event = next((e for e in up.class_events(conn, semester["uid"], discipline) if e["uid"] == event_uid), None)
    if not event:
        raise up.PlanError("That class is not one of this course's")
    k = _lesson_rows(conn, semester["uid"], discipline).get(event_uid)
    plans = json.loads(k["plans"]) if k and k["plans"] else []
    topics = up.class_links(conn, event_uid)["topics"]
    return {"event": event, "day": event["start_at"][:10], "start": event["start_at"][11:16], "topic": topics[0]["title"] if topics else "",
            "unit": topics[0]["uid"] if topics else "", "plans": plans, "worksheet": k["worksheet"] if k else "", "note": k["note"] if k else ""}


def save_lesson(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, event_uid: str, *, plans: list[str] | None = None,
                worksheet: str | None = None, note: str | None = None) -> dict[str, Any]:
    """Saves what was sent of one lesson (None leaves a part as it is); a lesson left with nothing keeps no row."""
    current = lesson(conn, semester, discipline, event_uid)
    new_plans = list(dict.fromkeys(p for p in (current["plans"] if plans is None else plans) if p))
    new_sheet = current["worksheet"] if worksheet is None else worksheet.strip()
    new_note = current["note"] if note is None else note.strip()
    if not new_plans and not new_sheet and not new_note:
        conn.execute("DELETE FROM university_lessons WHERE event_uid = ?", (event_uid,))
    else:
        conn.execute("INSERT INTO university_lessons (event_uid, semester_uid, discipline_tag, plans, worksheet, note) VALUES (?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(event_uid) DO UPDATE SET plans = excluded.plans, worksheet = excluded.worksheet, note = excluded.note",
                     (event_uid, semester["uid"], discipline, json.dumps(new_plans), new_sheet, new_note))
    conn.commit()
    return lesson(conn, semester, discipline, event_uid)


# ---------------------------------------------------------------- units: the syllabus of a course you teach, with hours

def units(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str) -> dict[str, Any]:
    """The syllabus topics of the course in order, each with its hours and how many of its lessons are planned and already taught, and
    the totals the year plan line shows: hours planned against the classes the timetable gives the period."""
    now = clock.local_now().strftime("%Y-%m-%dT%H:%M")
    starts = {e["uid"]: e["start_at"] for e in up.class_events(conn, semester["uid"], discipline)}
    rows = []
    for t in up.list_topics(conn, semester["uid"], discipline):
        mine = [u for u in t["events"] if u in starts]
        rows.append({**t, "planned": len(mine), "taught": sum(1 for u in mine if starts[u] < now)})
    hours = sum(t["hours"] or 0 for t in rows)
    return {"rows": rows, "hours": hours, "classes": len(starts), "planned": sum(t["planned"] for t in rows)}


def get_unit(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM university_topics WHERE uid = ? AND semester_uid = ? AND discipline_tag = ? COLLATE NOCASE AND kind != 'competence'",
                       (uid, semester["uid"], discipline)).fetchone()
    return dict(row) if row else None


def save_unit(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, *, uid: str = "", title: str, number: str = "",
              hours: str = "") -> str:
    """Adds or changes one unit; a blank number puts it after the last one. Its lessons stay linked through a change of title."""
    import uuid

    title = (title or "").strip()
    if not title:
        raise up.PlanError("A unit needs a title")
    try:
        h = float(str(hours).replace(",", ".")) if str(hours).strip() else None
    except ValueError:
        raise up.PlanError("Hours are a number") from None
    if h is not None and not 0 <= h <= 1000:
        raise up.PlanError("Hours are a number") from None
    try:
        n = int(str(number).strip())
    except ValueError:
        last = conn.execute("SELECT MAX(number) FROM university_topics WHERE semester_uid = ? AND discipline_tag = ? COLLATE NOCASE AND kind != 'competence'",
                            (semester["uid"], discipline)).fetchone()[0]
        n = (last or 0) + 1
    if uid:
        if not get_unit(conn, semester, discipline, uid):
            raise up.PlanError("No such unit")
        conn.execute("UPDATE university_topics SET title = ?, number = ?, hours = ? WHERE uid = ?", (title, n, h, uid))
    else:
        uid = str(uuid.uuid4())
        conn.execute("INSERT INTO university_topics (uid, semester_uid, discipline_tag, number, title, kind, importance, hours) VALUES (?, ?, ?, ?, ?, 'lecture', 0, ?)",
                     (uid, semester["uid"], discipline, n, title, h))
    conn.commit()
    return uid


def delete_unit(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, uid: str) -> None:
    """Removes a unit and its links to classes; the classes and what their lessons keep stay."""
    if get_unit(conn, semester, discipline, uid):
        conn.execute("DELETE FROM university_topic_classes WHERE topic_uid = ?", (uid,))
        conn.execute("DELETE FROM university_topics WHERE uid = ?", (uid,))
        conn.commit()


def set_lesson_unit(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, event_uid: str, unit_uid: str) -> None:
    """A lesson belongs to one unit of its course (or none); the class's competences are left alone."""
    lesson(conn, semester, discipline, event_uid)  # raises for a class that is not the course's
    if unit_uid and not get_unit(conn, semester, discipline, unit_uid):
        raise up.PlanError("No such unit")
    conn.execute("DELETE FROM university_topic_classes WHERE event_uid = ? AND topic_uid IN (SELECT uid FROM university_topics WHERE kind != 'competence')",
                 (event_uid,))
    if unit_uid:
        conn.execute("INSERT OR IGNORE INTO university_topic_classes (topic_uid, event_uid) VALUES (?, ?)", (unit_uid, event_uid))
    conn.commit()


# ---------------------------------------------------------------- examinations: the plans of the lessons they examine

def examined_plans(conn: sqlite3.Connection, semester: dict[str, Any], discipline: str, ways: list[dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """For each dated examination (milestone) of the course, the lesson plans of the lessons since the examination before it (or since
    the start), by milestone uid. Examinations keep no plans of their own (István 2026-12-23, answer B)."""
    dated = sorted(((m["date"], m["uid"]) for w in ways for m in w["milestones"] if m.get("date")))
    if not dated:
        return {}
    kept = _lesson_rows(conn, semester["uid"], discipline)
    starts = sorted((e["start_at"][:10], e["uid"]) for e in up.class_events(conn, semester["uid"], discipline) if e["uid"] in kept)
    out, previous = {}, ""
    for day, uid in dated:
        plans: list[str] = []
        for start, event in starts:
            if previous < start <= day:
                plans += json.loads(kept[event]["plans"] or "[]")
        out[uid] = _titles(conn, list(dict.fromkeys(plans)))
        previous = day
    return out


# ---------------------------------------------------------------- the Academic page: both worlds in one overview

def lesson_items(conn: sqlite3.Connection, semester: dict[str, Any], days: int = 7) -> list[dict[str, Any]]:
    """The lessons the Academic page's Soon card lists beside exams and work (István 2026-12-23: one dashboard for both worlds): the next
    lesson of each course you teach, with its plan, and every lesson of the coming `days` that has no plan yet. Each is a timeline item
    (study_page.timeline's shape) of kind "Lesson"."""
    from datetime import timedelta
    from urllib.parse import quote

    teach = roles(conn, semester["uid"])
    if not teach:
        return []
    now = clock.local_now()
    stamp, until = now.strftime("%Y-%m-%dT%H:%M"), (now + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")
    far = (now + timedelta(days=14)).strftime("%Y-%m-%dT%H:%M")
    out = []
    for d in up.disciplines(conn, semester):
        if d["name"].casefold() not in teach:
            continue
        kept = _lesson_rows(conn, semester["uid"], d["name"])
        coming = [e for e in up.class_events(conn, semester["uid"], d["name"]) if (e.get("start_at") or "") >= stamp]
        for n, e in enumerate(coming):
            if n == 0 and e["start_at"] >= far:
                break  # in the holidays the next lesson is weeks away: Soon is for the coming two weeks
            plans = json.loads(kept[e["uid"]]["plans"] or "[]") if e["uid"] in kept else []
            if n > 0 and (plans or e["start_at"] >= until):
                if e["start_at"] >= until:
                    break
                continue
            titles = _titles(conn, plans)
            out.append({"day": e["start_at"][:10], "start": e["start_at"][11:16], "kind": "Lesson", "planned": bool(titles),
                        "title": d["name"], "course": d["name"],
                        "sub": (", ".join(t["title"] for t in titles) if titles else i18n.gettext("No plan yet")) + f" · {e['start_at'][11:16]}", "color": d.get("color") or "gray", "icon": "file-text" if titles else "school",
                        "url": f"/settings/academic/lesson/{e['uid']}/edit?discipline={quote(d['name'], safe='')}",
                        "grade": None, "way_url": "", "grades_url": ""})
    return out
