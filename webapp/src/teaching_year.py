"""Teaching's school years, programmes and year plans (István 2026-12-17).

- A school year is a block, as a semester is in Academic: "Anul școlar 2027–2028", its dates and one holiday calendar from
  Settings > Calendar > Holidays, the only place breaks and special weeks (Școala altfel, Săptămâna verde) are kept. Lessons skip it.
- A programme sits above the classes: grade level (History, grade 9) or any grade (a club, an optional). It keeps the units with their
  hours, competențe specifice and conținuturi, and the competențe themselves, once; it is the only thing with a tag (broad: History).
- A new school year makes its classes from programmes (`new_year`); each class copies its programme's units and may change them.
  Students do not come along: pupils change every year and are added at the first roll call.
- The year plan of a class (the planificare calendaristică) lays its units over its lessons by their hours, in order; a lesson may be
  moved to another unit by hand (`session.unit`). Holidays of the year's calendar show as rows between the units.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from . import clock, db, i18n, module_kit as kit, teaching as t

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# ---------------------------------------------------------------- school years

def new_year(conn: sqlite3.Connection, title: str, start: str, end: str, holidays: str = "", classes: list[tuple[str, int]] | None = None) -> dict:
    """A new school year with its classes made from programmes: (programme uid, how many classes) each, named after the programme with a
    letter when there are several (History 9 A, History 9 B). The new year becomes the one shown."""
    title = " ".join((title or "").split())
    if not title:
        raise t.TeachingError("title", "Name the school year, as Anul școlar 2027–2028")
    try:
        if not start or not end or date.fromisoformat(end) <= date.fromisoformat(start):
            raise t.TeachingError("end", "The school year must end after it starts")
    except ValueError:
        raise t.TeachingError("start", "Write the dates as 2027-09-06") from None
    if holidays and holidays not in db.list_holiday_calendar_names(conn):
        raise t.TeachingError("holidays", "No such holiday calendar")
    for c in t._records(conn, "course"):  # classes made before years were blocks stay with the year they ran in
        if not c.get("year"):
            kit.update(conn, c["uid"], {"year": t.year_of(conn, c)["uid"]})
    year = t.create(conn, "year", {"title": title, "start": start, "end": end, "holidays": holidays})
    for prog_uid, count in classes or []:
        prog = kit.get(conn, prog_uid)
        if not prog or prog["kind"] != "programme":
            raise t.TeachingError("programme", "No such programme")
        count = max(0, min(int(count or 0), len(LETTERS)))
        for i in range(count):
            t.new_course(conn, prog["title"] + (f" {LETTERS[i]}" if count > 1 else ""), year=year["uid"], programme=prog_uid)
    t.use_year(conn, year["uid"])
    return year


def next_year(conn: sqlite3.Connection) -> dict:
    """What the New school year window starts with: the year after the one shown (that one itself while it has no class yet)."""
    last = t.school_year(conn)
    y = int((last.get("start") or str(clock.today().year))[:4])
    if any(t.year_of(conn, c)["uid"] == last["uid"] for c in t._records(conn, "course")):
        y += 1
    return {"title": t.year_title(y), "start": f"{y}-09-01", "end": f"{y + 1}-06-15", "holidays": last.get("holidays") or ""}


def save_year(conn: sqlite3.Connection, uid: str, field: str, value) -> dict:
    """One field of a school year; its classes' calendar events follow new dates or a new holiday calendar."""
    year = kit.get(conn, uid)
    if not year or year["kind"] != "year":
        raise t.TeachingError("year", "No such school year")
    if field == "holidays" and value and value not in db.list_holiday_calendar_names(conn):
        raise t.TeachingError("holidays", "No such holiday calendar")
    saved = kit.update(conn, uid, {field: value})
    if field in ("start", "end", "holidays"):
        t.sync_year_events(conn, uid)
    return saved


def holidays_in(conn: sqlite3.Connection, year: dict) -> list[dict]:
    """The holidays of the year's calendar that fall in the year, with real dates ({label, start, end}); a holiday that repeats every
    year takes the year of the school year it falls in."""
    if not year.get("holidays") or not year.get("start") or not year.get("end"):
        return []
    y0, y1 = date.fromisoformat(year["start"]), date.fromisoformat(year["end"])
    out = []
    for h in db.list_holidays(conn, year["holidays"]):
        spans = []
        if h["date_from"].startswith("--") or h["date_to"].startswith("--"):
            for yy in range(y0.year, y1.year + 1):
                try:
                    a = date(yy, int(h["date_from"][-5:-3]), int(h["date_from"][-2:]))
                    b = date(yy if h["date_to"][-5:] >= h["date_from"][-5:] else yy + 1, int(h["date_to"][-5:-3]), int(h["date_to"][-2:]))
                except ValueError:
                    continue
                spans.append((a, b))
        else:
            try:
                spans.append((date.fromisoformat(h["date_from"]), date.fromisoformat(h["date_to"])))
            except ValueError:
                continue
        for a, b in spans:
            if b >= y0 and a <= y1:
                out.append({"label": h["label"] or i18n.gettext("Holiday"), "start": a.isoformat(), "end": b.isoformat()})
    return sorted(out, key=lambda h: h["start"])


def school_weeks(conn: sqlite3.Connection, year: dict) -> dict[str, int]:
    """The teaching week (S1, S2…) of each Monday of the year: weeks wholly in holidays have no number."""
    if not year.get("start") or not year.get("end"):
        return {}
    start, end = date.fromisoformat(year["start"]), date.fromisoformat(year["end"])
    calendars = db.list_holidays_by_calendar(conn) if year.get("holidays") else {}
    monday, n, out = start - timedelta(days=start.weekday()), 0, {}
    while monday <= end:
        days = [monday + timedelta(days=i) for i in range(5)]
        if any(start <= d <= end and not (calendars and t.is_holiday(conn, d, year, calendars)) for d in days):
            n += 1
            out[monday.isoformat()] = n
        monday += timedelta(days=7)
    return out


def _week_of(weeks: dict[str, int], iso: str) -> int:
    d = date.fromisoformat(iso)
    return weeks.get((d - timedelta(days=d.weekday())).isoformat(), 0)


# ---------------------------------------------------------------- the year plan of a class

def placed(conn: sqlite3.Connection, course: dict, rows: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """The class's units and its lessons, each lesson with the unit it falls in: by the units' hours in order (lesson 7 is in unit 2
    when unit 1 has 6 hours), unless the lesson was moved to a unit by hand."""
    units = t._records(conn, "unit", parent=course["uid"])
    rows = rows if rows is not None else t.lessons(conn, course)
    sessions = {s["event_uid"]: s for s in t._records(conn, "session", parent=course["uid"])}
    by_uid = {u["uid"]: u for u in units}
    bounds, total = [], 0
    for u in units:
        total += int(u.get("hours") or 0)
        bounds.append((total, u))
    for i, r in enumerate(rows):
        own = (sessions.get(r["uid"]) or {}).get("unit") or ""
        auto = next((u for b, u in bounds if i < b), None)
        r["unit"] = by_uid[own]["uid"] if own in by_uid else (auto["uid"] if auto else "")
        r["unit_moved"] = own in by_uid
    return units, rows


def year_plan(conn: sqlite3.Connection, course: dict) -> dict:
    """The planificare calendaristică of a class: a row per unit (competențe, conținuturi, hours, weeks, how far it is) with the
    holidays between them, and the year's totals."""
    year = t.year_of(conn, course)
    units, rows = placed(conn, course)
    weeks = school_weeks(conn, year)
    today = clock.today().isoformat()
    out = []
    for n, u in enumerate(units, 1):
        mine = [r for r in rows if r["unit"] == u["uid"]]
        done = len([r for r in mine if r["date"] < today])
        ws = sorted({_week_of(weeks, r["date"]) for r in mine} - {0})
        status = "planned" if not mine or not done else ("done" if done == len(mine) else "now")
        out.append({"kind": "unit", "n": n, "unit": u, "hours": int(u.get("hours") or 0), "lessons": len(mine), "done": done,
                    "weeks": (f"S{ws[0]}" + (f"–S{ws[-1]}" if ws[-1] != ws[0] else "")) if ws else "", "first": mine[0]["date"] if mine else "9999",
                    "status": status})
    for h in holidays_in(conn, year):
        out.append({"kind": "holiday", "label": h["label"], "start": h["start"], "end": h["end"], "first": h["start"]})
    out.sort(key=lambda r: (r["first"], 0 if r["kind"] == "holiday" else 1))
    return {"year": year, "rows": out, "months": _by_month(units, rows, holidays_in(conn, year), today), "hours": len(rows), "planned": sum(int(u.get("hours") or 0) for u in units),
            "unplaced": len([r for r in rows if not r["unit"]]), "competences": competences_of(conn, course)}


def _by_month(units: list[dict], rows: list[dict], holidays: list[dict], today: str) -> list[dict]:
    """The year plan by calendar month (István 2026-12-17: months, not week numbers): each month lists the units taught in it, with
    their first and last lesson that month and the hours that month (a unit going on from the month before is marked `continued`),
    and the holidays that start in it."""
    order = {u["uid"]: n for n, u in enumerate(units, 1)}
    months: dict[str, list[dict]] = {}
    first: dict[str, str] = {}
    for r in rows:
        if r["unit"]:
            first.setdefault(r["unit"], r["date"])
    for r in rows:
        if not r["unit"]:
            continue
        key = r["date"][:7]
        bucket = months.setdefault(key, [])
        row = next((x for x in bucket if x.get("uid") == r["unit"]), None)
        if row is None:
            u = next(u for u in units if u["uid"] == r["unit"])
            row = {"kind": "unit", "uid": u["uid"], "n": order[u["uid"]], "unit": u, "from": r["date"], "to": r["date"], "hours": 0, "done": 0,
                   "continued": first[u["uid"]][:7] < key}
            bucket.append(row)
        row["to"] = r["date"]
        row["hours"] += 1
        row["done"] += 1 if r["date"] < today else 0
    for bucket in months.values():
        for row in bucket:
            row["status"] = "done" if row["done"] == row["hours"] else ("now" if row["done"] else "planned")
    for h in holidays:
        months.setdefault(h["start"][:7], []).append({"kind": "holiday", "label": h["label"], "from": h["start"], "to": h["end"]})
    for bucket in months.values():
        for x in bucket:
            x["dates"] = _span(x["from"], x["to"])
    out = []
    for key in sorted(months):
        items = sorted(months[key], key=lambda x: (x["from"], 0 if x["kind"] == "holiday" else 1))
        out.append({"key": key, "label": i18n.strftime(date(int(key[:4]), int(key[5:]), 1), "%B %Y").capitalize(), "rows": items,
                    "hours": sum(x["hours"] for x in items if x["kind"] == "unit")})
    return out


def _span(a: str, b: str) -> str:
    """"7 Sep – 28 Sep", "20 Dec – 7 Jan": the month plan's dates, never with a year (the month heading has it)."""
    da, db_ = date.fromisoformat(a), date.fromisoformat(b)
    one = lambda d: f"{d.day} {i18n.strftime(d, '%b')}"  # noqa: E731
    return one(da) if a == b else f"{one(da)} – {one(db_)}"


def where(conn: sqlite3.Connection, course: dict, rows: list[dict] | None = None) -> dict | None:
    """Where a class is in its year plan: the unit of its last lesson so far (or its first), the lesson's place in that unit, and its
    pace: behind or ahead when a lesson was moved by hand to an earlier or a later unit than its hours give it."""
    units, rows = placed(conn, course, [dict(r) for r in rows] if rows is not None else None)
    if not units or not rows:
        return None
    today = clock.today().isoformat()
    past = [r for r in rows if r["date"] < today]
    last = past[-1] if past else rows[0]
    unit = next((u for u in units if u["uid"] == last["unit"]), None)
    if unit is None:
        return {"unit": None, "label": i18n.gettext("Past the planned units"), "pace": "", "share": 100}
    index = [u["uid"] for u in units].index(unit["uid"])
    total, auto = 0, None
    pos = rows.index(last)
    for i, u in enumerate(units):
        total += int(u.get("hours") or 0)
        if pos < total:
            auto = i
            break
    pace = "on" if auto is None or auto == index else ("behind" if index < auto else "ahead")
    mine = [r for r in rows if r["unit"] == unit["uid"]]
    k = mine.index(last) + 1 if last in mine else 0
    return {"unit": unit, "n": index + 1, "lesson": k if past else 0, "of": len(mine), "pace": pace,
            "share": round(100 * len(past) / len(rows)) if rows else 0}


def competences_of(conn: sqlite3.Connection, course: dict) -> list[dict]:
    """The competențe specifice of the class's programme, in order."""
    return t._records(conn, "competence", parent=course["programme"]) if course.get("programme") else []


# ---------------------------------------------------------------- programmes

def programmes(conn: sqlite3.Connection) -> list[dict]:
    """Every programme, grade level ones first by grade, with its classes in the year shown."""
    shown = t.school_year(conn)["uid"]
    classes = [c for c in t._records(conn, "course") if t.year_of(conn, c)["uid"] == shown]
    out = t._records(conn, "programme")
    for p in out:
        p["units"] = t._records(conn, "unit", parent=p["uid"])
        p["hours"] = sum(int(u.get("hours") or 0) for u in p["units"])
        p["classes"] = [c for c in classes if c.get("programme") == p["uid"]]
        p["url"] = f"/teaching/programmes/{p['uid']}"
    return sorted(out, key=lambda p: (p["level"] != "grade", p.get("grade") or "", p["title"].casefold()))


def new_programme(conn: sqlite3.Connection, title: str = "", level: str = "grade") -> dict:
    title = " ".join((title or "").split()) or i18n.gettext("New programme")
    return t.create(conn, "programme", {"title": title, "level": level if level in t.LEVELS else "grade"})


def programme_view(conn: sqlite3.Connection, uid: str) -> dict | None:
    p = kit.get(conn, uid)
    if not p or p["kind"] != "programme":
        return None
    classes = [c for c in t._records(conn, "course") if c.get("programme") == uid]
    return {"programme": p, "units": t._records(conn, "unit", parent=uid), "competences": t._records(conn, "competence", parent=uid),
            "classes": [{**c, "year_title": t.year_of(conn, c)["title"], "url": f"/teaching/courses/{c['uid']}"} for c in classes],
            "others": [x for x in programmes(conn) if x["uid"] != uid]}


def tags_in_use(conn: sqlite3.Connection) -> dict:
    """What Teaching's settings show of its tags: the space and each programme's tag."""
    return {"space": t.SPACE, "programmes": [{"uid": p["uid"], "title": p["title"], "tag": p.get("tag") or ""} for p in t._records(conn, "programme")]}
