"""The study page: the page of the shelf that holds the Academic semester, with the one view Overview.

Overview is a row of widget cards (the next class, the next examination, what is due), the semester timeline (a strip of the whole
semester with every exam and piece of work on its date, and the coming ones listed under it), the weekly timetable drawn with the
calendar's own event blocks (odd weeks in the left half of a day, even weeks in the right half) and cards of short lists. The timetable
comes from the slots, so it is the same for any week; the timeline and the lists read the dated classes, milestones and tasks.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from urllib.parse import quote

from fastapi import Request

from . import clock, db, grid_layout, tags
from . import university_attendance as ua
from . import university_evaluation as ue
from . import university_plan as up
from .deps import templates

_OPEN = ("done", "archived")
VIEWS = (("overview", "Overview"),)


def _minutes(clock_text: str) -> int:
    hh, mm = (clock_text or "0:0").split(":")[:2]
    return int(hh) * 60 + int(mm)


def when(day: str | None, today: date) -> str:
    """A date as short as it can be said: "today", "tomorrow", "in 6 days", then "3 Nov"."""
    if not day:
        return "No date"
    d = date.fromisoformat(day[:10])
    n = (d - today).days
    if n < 0:
        return "overdue"
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    if n <= 14:
        return f"in {n} days"
    return f"{d.day} {d.strftime('%b')}" + ("" if d.year == today.year else f" {d.year}")


def layout_day(blocks: list[dict], start_min: int, total_min: int) -> None:
    """Top and height in pixels, left and width in percent, of each block of one day. Odd-week classes take the left half, even-week
    classes the right half, weekly classes the whole width; blocks of one kind that overlap share their width. An odd and an even class in
    exactly the same timeslot, and nothing else there, share one cell instead, split along its diagonal (`diagonal` is the parity the block draws)."""
    base = {"all": (0.0, 100.0), "odd": (0.0, 50.0), "even": (50.0, 100.0)}
    for group in base:
        members = sorted([b for b in blocks if b["weeks"] == group], key=lambda x: (x["from"], x["to"]))
        lanes: list[int] = []
        for b in members:
            lane = next((i for i, end in enumerate(lanes) if end <= b["from"]), None)
            if lane is None:
                lanes.append(b["to"])
                lane = len(lanes) - 1
            else:
                lanes[lane] = b["to"]
            b["lane"] = lane
        count = max(len(lanes), 1)
        lo, hi = base[group]
        for b in members:
            width = (hi - lo) / count
            b.update(left=round(lo + b["lane"] * width, 3), width=round(width, 3))
    for b in blocks:
        mirror = {"odd": "even", "even": "odd"}.get(b["weeks"])
        touching = [o for o in blocks if o is not b and o["from"] < b["to"] and b["from"] < o["to"]]
        if mirror and len(touching) == 1 and touching[0]["weeks"] == mirror and (touching[0]["from"], touching[0]["to"]) == (b["from"], b["to"]):
            b.update(left=0.0, width=100.0, diagonal=b["weeks"])
    px = grid_layout.PX_PER_HOUR / 60
    for b in blocks:
        b.update(top=round((b["from"] - start_min) * px, 1), height=max(round((b["to"] - b["from"]) * px, 1), 18))


def schedule(conn, semester: dict, group: str, editing: bool = False) -> dict:
    """The weekly timetable: Monday to Friday, plus the weekend when a class falls on it. With `editing`, a block opens its slot and each
    empty hour adds a class at that hour, for the Settings page."""
    looks = {t["name"]: t for t in tags.tags_of_code(conn, semester["shelf_name"])}
    abbr = up.abbreviations(conn, semester["uid"])
    slots = up.list_slots(conn, semester["uid"])
    used = {s["weekday"] for s in slots}
    last_day = 6 if 6 in used else (5 if 5 in used else 4)
    first_h = min([_minutes(s["start"]) // 60 for s in slots] + [8])
    last_h = max([-(-_minutes(s["end"] or s["start"]) // 60) for s in slots] + [18 if editing else 16])
    start_min, total_min = first_h * 60, (last_h - first_h) * 60
    days = []
    for wd in range(last_day + 1):
        blocks = []
        for s in (x for x in slots if x["weekday"] == wd):
            look = looks.get(s["discipline"], {"color": "gray", "icon": ""})
            url = (f"/settings/academic/slot/{s['series_uid']}/edit" if editing
                   else up.discipline_url(s["discipline"]))
            blocks.append({"discipline": s["discipline"], "short": abbr.get(s["discipline"], s["discipline"]), "color": look.get("color") or "gray", "weeks": s["weeks"],
                           "start": s["start"], "end": s["end"], "room": s["room"], "kind_label": up.SLOT_KINDS.get(s["kind"], "Class"),
                           "from": _minutes(s["start"]), "to": max(_minutes(s["end"] or s["start"]), _minutes(s["start"]) + 30), "url": url, "modal": editing})
        layout_day(blocks, start_min, total_min)
        cells = [{"top": round((h - first_h) * grid_layout.PX_PER_HOUR, 1), "url": f"/settings/academic/slot/new?weekday={wd}&start={h:02d}:00",
                  "label": f"Add a class on {up.WEEKDAYS[wd]} at {h:02d}:00"} for h in range(first_h, last_h)] if editing else []
        days.append({"label": up.WEEKDAYS[wd][:3], "blocks": blocks, "cells": cells})
    hours = [{"hour": h, "top": round((h - first_h) * grid_layout.PX_PER_HOUR, 1)} for h in range(first_h, last_h)]
    return {"days": days, "hours": hours, "height": (last_h - first_h) * grid_layout.PX_PER_HOUR, "cell_height": grid_layout.PX_PER_HOUR,
            "has_parity": any(s["weeks"] != "all" for s in slots), "empty": not slots}


def _short(conn, semester: dict):
    abbr = up.abbreviations(conn, semester["uid"])
    return lambda name: abbr.get(name, name)


def _looks(conn, semester: dict) -> dict[str, dict]:
    return {d["name"]: d for d in up.disciplines(conn, semester)}


def summary(conn, semester: dict, today: date) -> dict:
    """The summary line and the progress of the semester: which week it is, its parity, how many weeks are left and the credits."""
    start = date.fromisoformat(semester["start_date"]) if semester.get("start_date") else None
    end_text = semester.get("end_date") or semester.get("class_end_date")
    end = date.fromisoformat(end_text) if end_text else None
    out = {"week": None, "weeks": None, "parity": "", "left": "", "percent": None}
    if start and end and end > start:
        weeks = -(-((end - start).days + 1) // 7)
        out["weeks"] = weeks
        if today < start:
            out["left"] = f"starts {when(start.isoformat(), today)}"
            out["percent"] = 0
        elif today > end:
            out["left"] = "over"
            out["percent"] = 100
        else:
            week = (up._monday(today) - up._monday(start)).days // 7 + 1
            left = max(1, -(-(end - today).days // 7))
            out.update(week=week, parity="odd" if week % 2 else "even", left=f"{left} week{'s' if left != 1 else ''} left",
                       percent=round(100 * (today - start).days / max((end - start).days, 1)))
    out["credits"] = up.credits_planned(conn, semester["uid"])
    out["credits_target"] = semester.get("credits_target")
    return out


def next_classes(conn, semester: dict, now: datetime, limit: int = 3) -> list[dict]:
    """The coming classes of every discipline, not cancelled."""
    rows = conn.execute(
        "SELECT e.uid, s.discipline_tag, s.kind FROM events e JOIN university_slots s ON s.series_uid = e.series_uid "
        "WHERE s.semester_uid = ? AND e.start_at >= ? AND COALESCE(e.status, 'active') != 'archived' ORDER BY e.start_at LIMIT ?",
        (semester["uid"], now.strftime("%Y-%m-%dT%H:%M"), limit)).fetchall()
    out = []
    for r in rows:
        e = db.get_event(conn, r["uid"])
        if e:
            out.append({"event": e, "discipline": r["discipline_tag"], "kind_label": up.SLOT_KINDS.get(r["kind"], "Class")})
    return out


def exams(conn, semester: dict, today: date) -> dict:
    """Every milestone of the semester, the coming ones grouped by week, with the discipline, the weight, whether the entry conditions are
    met and the grade once there is one."""
    looks = _looks(conn, semester)
    short = _short(conn, semester)
    standing = {name: ue.standing(conn, semester["uid"], name, today) for name in looks}
    ways = {(name, w["id"]): w for name, st in standing.items() for w in st["ways"]}
    rows = []
    for m in ue.list_milestones(conn, semester["uid"], today=today):
        way = ways.get((next((n for n in looks if n.lower() == m["discipline"].lower()), m["discipline"]), m["way_id"]), {})
        rows.append({**m, "look": looks.get(m["discipline"]) or {"name": m["discipline"], "color": "gray", "icon": ""}, "short": short(m["discipline"]),
                     "eligible": way.get("eligible"), "grade": way.get("grade"), "url": f"/settings/academic/evaluation/{m['way_id']}/edit?discipline={quote(m['discipline'], safe='')}",
                     "grades_url": f"/settings/academic/grades?discipline={quote(m['discipline'], safe='')}",
                     "item_url": f"/events/{m['event_uid']}" if m["event_uid"] else (f"/tasks/{m['task_uid']}" if m["task_uid"] else "")})
    monday = up._monday(today)
    groups: list[dict] = []
    for r in [r for r in rows if r["date"] and r["days_left"] >= 0]:
        offset = (up._monday(date.fromisoformat(r["date"])) - monday).days // 7
        label = "This week" if offset == 0 else ("Next week" if offset == 1 else f"Week of {(monday + timedelta(weeks=offset)).day} {(monday + timedelta(weeks=offset)).strftime('%b')}")
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "rows": []})
        groups[-1]["rows"].append(r)
    undated = [r for r in rows if not r["date"]]
    past = sorted([r for r in rows if r["date"] and r["days_left"] < 0], key=lambda r: r["date"], reverse=True)
    finals = [{"look": looks[n], "final": st["final"], "so_far": st["so_far"], "passed": st["passed"]} for n, st in standing.items() if st["ways"]]
    return {"groups": groups, "undated": undated, "past": past, "finals": finals, "count": len(rows), "rows": rows}


def work(conn, semester: dict, today: date) -> list[dict]:
    """Homework of every discipline that is still open, dated first and soonest first."""
    looks = _looks(conn, semester)
    out = []
    for name, d in looks.items():
        for h in up.list_homework(conn, semester["uid"], name):
            if h["status"] not in _OPEN:
                out.append({"kind": "Homework", "title": h["title"], "due": h["due"], "status": h["status"], "look": d, "url": f"/settings/academic/homework/{h['task_uid']}/edit"})
    out.sort(key=lambda x: (not x["due"], x["due"] or "", x["title"]))
    for x in out:
        x["overdue"] = bool(x["due"]) and x["due"] < today.isoformat()
    return out


def timeline(exam_rows: list[dict], work_rows: list[dict], today: date) -> list[dict]:
    """Every exam, deadline, homework and reading of the semester in the order of its date, with a marker where today falls and the undated at the end."""
    items = []
    for m in exam_rows:
        extra = [m["look"]["name"]] + ([f"{m['weight']:g}%"] if m.get("weight") is not None else []) + ([m["start"]] if m.get("start") else []) \
            + (["can sit"] if m.get("eligible") is True else (["conditions not met"] if m.get("eligible") is False else []))
        items.append({"day": m["date"] or "", "title": m["title"], "sub": " · ".join(extra), "url": m["item_url"] or m["url"], "color": m["look"].get("color") or "gray", "icon": m["look"].get("icon") or "file-check",
                      "grade": m.get("grade"), "way_url": m["url"], "grades_url": m["grades_url"], "kind": "Examination"})
    for w in work_rows:
        items.append({"day": w["due"] or "", "title": w["title"], "sub": f"{w['look']['name']} · {w['kind'].lower()}", "url": w["url"],
                      "color": w["look"].get("color") or "gray", "icon": w["look"].get("icon") or "book-open", "grade": None, "way_url": "", "grades_url": "", "kind": w["kind"]})
    iso = today.isoformat()
    items.sort(key=lambda i: (not i["day"], i["day"], i["title"]))
    for i in items:
        i["past"] = bool(i["day"]) and i["day"] < iso
        i["when"] = when(i["day"], today) if i["day"] else "No date"
    return items


AHEAD_ROWS = 5  # the list under the strip is the nearest few; the strip holds all of them
AHEAD_DAYS = 14  # what is nearer than this belongs to the cards above (next class, examination, due)
MAX_LANES = 4
LANE_GAP = 4.0  # percent of the strip that two markers need between them to share a lane


def semester_timeline(semester: dict, items: list[dict], today: date) -> dict:
    """The "Ahead" component: what the student must plan for beyond the next two weeks (examinations, evaluations, deadlines), as a strip from
    the horizon to the last item (a marker each, month labels, markers that would touch go up a lane) and a list grouped by month."""
    horizon = today + timedelta(days=AHEAD_DAYS)
    far = [i for i in items if i["day"] and date.fromisoformat(i["day"][:10]) > horizon and i["kind"] != "Reading"]
    soon = [i for i in items if i["day"] and date.fromisoformat(i["day"][:10]) <= horizon and (not i["past"] or i["kind"] == "Homework")][:AHEAD_ROWS]
    out = {"strip": None, "rows": [], "soon": soon, "undated": [i for i in items if not i["day"] and i["kind"] != "Reading"], "count": len(far)}
    if not far:
        return out
    start, end = horizon, date.fromisoformat(far[-1]["day"][:10])
    span = max((end - start).days, 1)

    def pct(d: date) -> float:
        return round(min(max((d - start).days / span, 0.0), 1.0) * 96 + 2, 2)

    markers, lanes = [], [-100.0] * MAX_LANES
    for i in far:
        d = date.fromisoformat(i["day"][:10])
        at = pct(d)
        lane = next((n for n, last in enumerate(lanes) if at - last >= LANE_GAP), MAX_LANES - 1)
        lanes[lane] = at
        weeks = round((d - today).days / 7)
        i["away"] = f"in {weeks} weeks" if weeks < 9 else f"in {round((d - today).days / 30)} months"
        markers.append({**i, "at": at, "lane": lane})
    ticks, d = [], date(start.year, start.month, 1)
    while d <= end:
        if d > start:
            ticks.append({"label": d.strftime("%b"), "at": pct(d)})
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    out["rows"] = far[:AHEAD_ROWS]
    out["strip"] = {"markers": markers, "ticks": ticks, "lanes": max(m["lane"] for m in markers) + 1}
    return out


def overview(conn, semester: dict, group: str, today: date, now: datetime) -> dict:
    looks = _looks(conn, semester)
    exam_rows = exams(conn, semester, today)
    coming = [r for g in exam_rows["groups"] for r in g["rows"]]
    due = work(conn, semester, today)
    attendance = ua.semester_attendance(conn, semester, today)
    standing_rows = []
    for a in attendance:
        for k in a["kinds"]:
            if k["limit"] is not None:
                standing_rows.append({"look": a["discipline"], "label": k["label"], "left": k["left"], "over": k["over"], "at_risk": k["at_risk"]})
    missed = sorted([{**c, "look": a["discipline"]} for a in attendance for c in a["missed"]], key=lambda c: c["date"], reverse=True)[:5]
    over = len([s for s in standing_rows if s["over"]])
    tight = sorted([s for s in standing_rows if s["left"] is not None], key=lambda s: s["left"])
    items = timeline(exam_rows["rows"], due, today)
    return {"summary": summary(conn, semester, today), "timeline": semester_timeline(semester, items, today), "next_classes": next_classes(conn, semester, now), "exams_soon": coming[:5], "tight": tight[:1], "today": today,
            "exams_this_fortnight": len([r for r in coming if r["days_left"] <= 14]), "due": due[:6], "over": over,
            "absences": standing_rows, "missed": missed, "disciplines": list(looks.values()), "schedule": schedule(conn, semester, group),
            "unscheduled": [{"name": d["name"], "color": d.get("color") or "gray", "icon": d.get("icon") or "book-open", "short": up.short_name(conn, semester["uid"], d["name"]),
                             "url": up.discipline_url(d["name"])} for d in looks.values() if not d.get("slots")]}


def _page_add(semester: dict | None, view: str, disciplines: list[dict]) -> dict:
    """The header bar's add button of the study page: what can be added on the view that is open."""
    if not semester:
        return {"href": "/settings/academic/semester", "label": "Set up a semester"}
    items = [{"href": "/settings/academic/slot/new", "icon": "clock", "label": "New weekly class"},
             {"href": "/settings/academic/discipline/new", "icon": "book-open", "label": "New discipline"}]
    items += [{"href": f"/settings/academic/evaluation/new?discipline={quote(d['name'], safe='')}", "icon": "file-check", "label": f"Examination: {d['name']}"}
              for d in disciplines]
    return {"label": "Add", "items": items}


def render(conn, request: Request, semester: dict | None = None):
    """The University app's page: the current semester's overview, exams or timetable."""
    semester = semester or up.current_semester(conn)
    name = semester["shelf_name"] if semester else ""
    today = clock.today()
    base = up.APP_URL
    label = {"name": name, "icon": "graduation-cap", "color": "blue"}
    asked = request.query_params.get("view") or "overview"
    view = asked if asked in dict(VIEWS) else "overview"
    ctx = {"request": request, "active_tab": "university", "label": label, "name": name, "enc": quote(name, safe=""), "semester": semester, "view": view,
           "views": None}
    if semester:
        ctx.update(overview(conn, semester, name, today, clock.local_now()))
    ctx["page_add"] = _page_add(semester, view, ctx.get("disciplines") or [])
    return templates.TemplateResponse("study_page.html", ctx)
