"""The page of one discipline, under the page of the space that holds the semester: its course sheet and nothing else. The page shows; small windows
(the identification, a timetable slot, the absences, a way of evaluating, the grades, a reference) edit."""

from __future__ import annotations
from . import i18n

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import clock, db, modules
from . import university_attendance as ua
from . import university_evaluation as ue
from . import university_plan as up
from . import academic_teach as at
from .deps import get_db, templates
from .university import _enabled

router = APIRouter(prefix="/university/disciplines", tags=["university"], dependencies=[Depends(_enabled)])

OLD_VIEWS = ("overview", "sheet", "bibliography", "exams", "contents", "attendance", "classes")


def build(conn, semester: dict, discipline: dict, today, month: str = "") -> dict:
    """The course sheet of one discipline: who it is, how it is taught, how it is examined (attendance first), its bibliography and other notes."""
    uid, name = semester["uid"], discipline["name"]
    sheet = up.get_sheet(conn, uid, name)
    teachers = {t["uid"]: t["name"] for t in discipline["teachers"]}
    slots = up.list_slots(conn, uid, name)
    for s in slots:
        s["weekday_name"] = up.WEEKDAYS[s["weekday"]]
        s["kind_label"] = up.SLOT_KINDS.get(s["kind"], "Class")
        s["teacher_names"] = ", ".join(teachers[u] for u in s["teachers"] if u in teachers)
    kinds = up.course_kinds(conn, uid, name)
    att = ua.discipline_attendance(conn, uid, name, today)
    settings = ua.settings(conn, uid, name)
    attendance = []
    for kind in kinds:
        k = next((x for x in att["kinds"] if x["kind"] == kind), None)
        attendance.append({"kind": kind, "label": up.SLOT_KINDS[kind], "missed": k["missed"] if k else 0, "limit": k["limit"] if k else None,
                           "left": k["left"] if k else None, "over": bool(k and k["over"]), "percent": settings[kind]["percent"], "number": settings[kind]["number"]})
    # the Attendance view of a course you study (István 2026-12-24): every class held, newest first, and those of the last week nobody marked
    att["classes_held"] = [c for c in reversed(att["classes"]) if c["past"]]
    att["unchecked"] = {c["uid"] for c in ua.unchecked(att, today)}
    standing = ue.standing(conn, uid, name, today)
    for w in standing["ways"]:
        w["tone"] = ue.EVALUATION_TONES.get(w["form"], "orange")
        w["linked_notes"] = [{"uid": n["uid"], "title": n["title"]} for n in (db.get_notebook_document(conn, u) for u in w["note_uids"]) if n]
    role = at.role(conn, uid, name)
    return {"role": role, "lessons": at.lessons(conn, semester, name, month) if role == "teach" else None,
            "units": at.units(conn, semester, name) if role == "teach" else None,
            "examined": at.examined_plans(conn, semester, name, standing["ways"]) if role == "teach" else {},
            "book_notes": semester_book_notes(conn, name), "texign_on": modules.is_enabled("texign"), "sheet": sheet, "short": up.short_name(conn, uid, name), "kinds": [{"key": k, "label": up.TOPIC_KINDS[k]} for k in kinds],
            "slots": slots, "attendance": attendance, "att": att, "statuses": ua.STATUSES, "standing": standing, "readings": up.list_readings(conn, uid, name),
            "notes_text": sheet["values"].get("summary", ""), "passing": ue.passing_grade(conn, uid, name)}


def semester_book_notes(conn, name: str) -> int:
    """How many notes carry the discipline's tag: what a semester book of it is made of."""
    from .db import notebook as db_notebook

    return sum(1 for r in db_notebook.notebook_rows(conn) if name.casefold() in {t.casefold() for t in r["tags"]})


legacy_router = APIRouter(tags=["academic"])


@legacy_router.get("/groups/{space}/disciplines/{name}")
@legacy_router.get("/labels/{group}/disciplines/{name}")
def legacy_discipline_page(name: str, space: str = "", group: str = ""):
    """Discipline pages used to sit under the space or the semester's shelf; they are in the University app now."""
    return RedirectResponse(up.discipline_url(name), status_code=307)


@router.get("/{name}")
def discipline_page(name: str, request: Request, month: str = "", period: str = "", view: str = "", conn=Depends(get_db)):
    """`period` opens a course of another period than the one picked (a course of another running period on the Academic page, or an old
    Teaching class link) and picks that period, so the windows the page opens edit that course (they work on the picked period). The Academic
    page still shows every running period, so the pick changes only its title."""
    semester = (up.get_semester(conn, period) if period else None) or up.current_semester(conn)
    if semester and period and semester["uid"] != (up.current_semester(conn) or {}).get("uid"):
        up.select_semester(conn, semester["uid"])
    if not semester:
        raise HTTPException(404, "No such semester")
    found = next((d for d in up.disciplines(conn, semester) if d["name"].lower() == name.lower()), None)
    if not found:
        raise HTTPException(404, "No such discipline")
    from . import university
    from .routers import dashboard as dashboard_router

    ctx = build(conn, semester, found, clock.today(), month)
    # A course you teach has three views (István 2026-12-23): the course sheet, its lessons by month, and its year plan; one you study is the sheet.
    ctx["view"], ctx["views"], ctx["keep"] = "course", None, ("&period=" + quote(period) if period else "")
    # One you study has two (István 2026-12-24): the sheet and its attendance, every class held with how it went.
    base = up.discipline_url(found["name"])
    shown = ((("course", i18n.N_("Course")), ("lessons", i18n.N_("Lessons")), ("plan", i18n.N_("Year plan"))) if ctx["role"] == "teach"
             else (("course", i18n.N_("Course")), ("attendance", i18n.N_("Attendance"))) if ctx["slots"] else ())
    if shown:
        ctx["view"] = view if view in dict(shown) else "course"
        ctx["views"] = [{"url": f"{base}?view={k}{ctx['keep']}", "label": label, "active": k == ctx["view"]} for k, label in shown]
    ctx.update(dashboard_router._page_banner_context(conn, university.banner_scope(found["name"])))
    ctx.update(request=request, active_tab="university", semester=semester, d=found, group=semester["shelf_name"], enc=quote(found["name"], safe=""),
               crumbs=[{"url": up.APP_URL, "name": i18n.N_("Academic")}], WEEKDAYS=up.WEEKDAYS)
    return templates.TemplateResponse("university_discipline_page.html", ctx)


@router.post("/{name}/book")
def build_semester_book(name: str, conn=Depends(get_db)):
    """Binds the discipline's notes (every note with its tag, by title) into one typeset PDF through Texign, kept in Files under Documents/Exports."""
    from .api_write import EditError
    from .texign import service as texign

    semester = up.current_semester(conn)
    found = next((d for d in up.disciplines(conn, semester) if d["name"].lower() == name.lower()), None) if semester else None
    if not found:
        raise HTTPException(404, "No such discipline")
    back = f"{up.discipline_url(found['name'])}"
    if not modules.is_enabled("texign"):
        return RedirectResponse(f"{back}?error={quote('Turn on the Texign module in Settings, Modules to build a semester book')}", status_code=303)
    if not semester_book_notes(conn, found["name"]):
        return RedirectResponse(f"{back}?error={quote('No note carries this discipline yet')}", status_code=303)
    try:
        texign.build(conn, {"sources": [{"tag": found["name"]}], "doc_class": "book", "title": f"{found['name']}, {semester['shelf_name']}"}, source="semester book")
    except EditError as exc:
        return RedirectResponse(f"{back}?error={quote(str(exc))}", status_code=303)
    return RedirectResponse(f"{back}?note={quote('The semester book is being built; it appears in Files, Documents, Exports')}", status_code=303)
