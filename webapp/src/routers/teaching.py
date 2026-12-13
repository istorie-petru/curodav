"""Teaching pages and actions: courses, lesson plans, the question bank, worksheet designs and their export.

A page shows; a row edits in place through `POST /teaching/api/{uid}` (one field at a time); a button that adds, moves or removes something is a form that
redirects back. The rules of teaching are in `src/teaching.py`, the shared record store in `src/module_kit.py`.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations
from .. import i18n

import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from .. import module_kit as kit, modules, teaching as t, teaching_docs as td, teaching_text as tt
from ..texign import designer as documents
from ..deps import get_db, templates, wants_json

router = APIRouter(prefix="/teaching", tags=["teaching"])
settings_router = APIRouter(tags=["teaching"])
templates.env.filters["teach_first_line"] = tt.first_line  # a text is listed by its first line, without marks
templates.env.filters["teach_md"] = tt.blocks  # a worksheet block's Markdown, drawn by _teaching_rows.html md_doc

# Worksheets and exams are made in Notebook > Documents since 2026-12-12 (teaching_docs.py); Teaching keeps its classes, plans and the bank.
VIEWS = (("courses", "Classes"), ("plans", "Lesson plans"), ("questions", "Questions"))
TYPE_CHOICES = [(k, v) for k, v in t.QUESTION_TYPES.items()]


def _fail(field: str, message: str, status: int = 422) -> JSONResponse:
    return JSONResponse({"error": message, "field": field}, status_code=status)


def _record(conn, uid: str, *kinds: str) -> dict:
    r = kit.get(conn, uid)
    if not r or (kinds and r["kind"] not in kinds):
        raise HTTPException(404, "Not found")
    return r


def _course_url(course: dict, month: str = "") -> str:
    return f"/teaching/courses/{course['uid']}?view=calendar" + (f"&month={quote(month)}" if month else "")


def _note(url: str, message: str = "") -> RedirectResponse:
    return RedirectResponse(url + (("&" if "?" in url else "?") + "note=" + quote(message)) if message else url, status_code=303)


def _lines(value) -> list[str]:
    return [p.strip() for p in str(value or "").replace("\n", ",").split(",") if p.strip()]


# ---------------------------------------------------------------- pages

def _page_add(view: str) -> dict:
    items = {"courses": [("/teaching/courses/new", "graduation-cap", "New class")], "plans": [("plan", "file-text", "New lesson plan")],
             "questions": [("sheet", "file-pen-line", "New worksheet"), ("exam", "shuffle", "New exam from the bank")]}[view]
    if view == "plans" and not modules.is_enabled("notebook"):
        return {}
    return {"label": "Add", "items": [{"href": k, "modal": True, "icon": i, "label": label} if k.startswith("/") else
                                      {"form_action": f"/teaching/new/{k}", "icon": i, "label": label} for k, i, label in items]}


def _filter(name: str, label: str, values, selected: str, everything: str) -> dict:
    """One header filter: a single-choice dropdown whose first choice clears it."""
    return {"name": name, "label": label, "selected": selected, "items": [{"value": "", "name": everything}] + [{"value": v, "name": n} for v, n in values]}


@router.get("")
def teaching_home(request: Request, view: str = "courses", q: str = "", tag: str = "", keyword: str = "", qtype: str = "", stage: str = "", conn=Depends(get_db)):
    if view == "exams":  # the old Worksheets tab: worksheets and exams are documents now
        return RedirectResponse("/documents/all", status_code=303)
    view = view if view in dict(VIEWS) else "courses"
    td.migrate(conn)
    t.ensure_slot_events(conn)
    ctx = {"request": request, "active_tab": "teaching", "view": view, "views": [{"url": f"/teaching?view={k}", "label": label, "active": k == view} for k, label in VIEWS],
           "page_add": _page_add(view), "q": q, "tag": tag, "keyword": keyword, "qtype": qtype, "stage": stage, "type_choices": TYPE_CHOICES, "filters": []}
    if view == "courses":
        ctx["ov"] = t.overview(conn)
        ctx["courses"] = ctx["ov"]["courses"]
    elif view == "plans":
        every = t.list_plans(conn)
        ctx["plans"] = t.list_plans(conn, q=q, tag=tag, keyword=keyword)
        ctx["usage"] = t.plan_usage(conn)
        tags_all = sorted({x for p in every for x in p["tags"]}, key=str.casefold)
        words = sorted({w for p in every for w in p["keywords"]}, key=str.casefold)
        ctx["filters"] = [_filter("keyword", "Keyword", [(w, w) for w in words], keyword, "All keywords"), _filter("tag", i18n.N_("Tag"), [(x, x) for x in tags_all], tag, "All tags")]
    elif view == "questions":
        docs = {d["uid"]: d for d in documents.listing(conn) if d["uid"]}
        titles = {u: d["title"] for u, d in docs.items()}
        ctx["questions"] = td.present(conn, t.bank_overview(conn, q=q, qtype=qtype, keywords=[keyword] if keyword else None, tag_names=[tag] if tag else None), docs)
        ctx["incomplete"] = {r["uid"] for r in ctx["questions"] if not t.complete(r)}
        ctx["doc_titles"] = {r["uid"]: titles.get(str(r.get("origin") or "").split(":")[0], "") for r in ctx["questions"]}
        words = [w for w, _ in kit.term_counts(conn, "teaching", "question", "keywords")]
        tags_all = [w for w, _ in kit.term_counts(conn, "teaching", "question", "tags")]
        ctx["filters"] = [_filter("qtype", "Type", TYPE_CHOICES, qtype, "All types"), _filter("keyword", "Keyword", [(w, w) for w in words], keyword, "All keywords"),
                          _filter("tag", i18n.N_("Tag"), [(x, x) for x in tags_all], tag, "All tags")]
    return templates.TemplateResponse("teaching_home.html", ctx)


COURSE_VIEWS = (("course", "Course"), ("calendar", "Calendar"), ("students", "Students"))


@router.get("/courses/new")
def course_new(request: Request, conn=Depends(get_db)):
    return _part_window(request, conn, "", "course", None)


@router.get("/courses/{uid}")
def course_page(uid: str, request: Request, view: str = "course", month: str = "", conn=Depends(get_db)):
    _record(conn, uid, "course")
    t.ensure_slot_events(conn)
    view = view if view in dict(COURSE_VIEWS) else "course"
    data = t.course_view(conn, uid, month if len(month) == 7 else "")
    tabs = [{"url": f"/teaching/courses/{uid}?view={k}", "label": label, "active": k == view} for k, label in COURSE_VIEWS]
    return templates.TemplateResponse("teaching_course.html", {"request": request, "active_tab": "teaching", "tv": data, "tc": data["course"], "view": view, "views": tabs,
                                                               "weekday_options": [(d, d) for d in t.WEEKDAYS], "weeks_options": [(w, w.capitalize()) for w in t.WEEKS],
                                                               "crumbs": [{"url": "/teaching", "name": i18n.N_("Teaching")}],
                                                               "page_add": {"label": "Add", "items": [{"href": f"/teaching/courses/{uid}/parts/{k}/new", "modal": True, "icon": i, "label": label} for k, i, label in (
                                                                   ("slot", "clock", "Lesson to the timetable"), ("unit", "list", "Syllabus unit"), ("evaluation", "file-check", "Examination"),
                                                                   ("reading", "book", "Book"), ("student", "user", "Student"))] + [
                                                                   {"href": f"/teaching/courses/{uid}/students/import", "modal": True, "icon": "users", "label": "Several students"}]}})


@router.get("/settings")
def teaching_settings_old():
    return RedirectResponse("/settings/teaching", status_code=307)


@settings_router.get("/settings/teaching")
def teaching_settings(request: Request, conn=Depends(get_db)):
    """Teaching's own settings, in Settings next to the other modules' pages (modules.settings_items)."""
    return templates.TemplateResponse("teaching_settings.html", {"request": request, "active_tab": "settings", "year": t.school_year(conn)})


@router.get("/courses/{uid}/students")
def students_page(uid: str):
    return RedirectResponse(f"/teaching/courses/{uid}?view=students", status_code=303)


@router.get("/students/{uid}")
def student_page(uid: str, request: Request, conn=Depends(get_db)):
    s = _record(conn, uid, "student")
    return _part_window(request, conn, s["parent"], "student", s)


@router.get("/questions/{uid}")
def question_page(uid: str, conn=Depends(get_db)):
    """A bank question is edited where it is written: its document, at the question."""
    _record(conn, uid, "question")
    td.migrate(conn)
    where = td.where(conn, uid)
    if not where:
        raise HTTPException(404, "This question is not written in any document")
    return RedirectResponse(where, status_code=303)


@router.post("/plans/{uid}/duplicate")
def plan_duplicate(uid: str, conn=Depends(get_db)):
    try:
        t.duplicate_plan(conn, uid)
    except t.TeachingError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _note("/teaching?view=plans", "Duplicated")


@router.post("/plans/{uid}/delete")
def plan_delete(uid: str, conn=Depends(get_db)):
    try:
        t.delete_plan(conn, uid)
    except t.TeachingError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _note("/teaching?view=plans", "Lesson plan removed")


@router.get("/exams/{uid}")
@router.get("/exams/{uid}/export")
@router.get("/sheets/{uid}")
def old_worksheet(uid: str, conn=Depends(get_db)):
    """A worksheet or automatic worksheet from before 2026-12-12 lives in Documents now: its old address leads there."""
    _record(conn, uid, "exam", "sheet")
    td.migrate(conn)
    where = td.document_of(conn, uid)
    if not where:
        raise HTTPException(404, "This worksheet has not moved into Documents yet")
    return RedirectResponse(where, status_code=303)


@router.get("/courses/{uid}/pack.pdf")
def pack(uid: str, conn=Depends(get_db)):
    _record(conn, uid, "course")
    data, name = t.course_pack(conn, uid)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{quote(name)}"'})


# ---------------------------------------------------------------- making things

@router.post("/new/{what}")
def new_thing(what: str, conn=Depends(get_db)):
    """New makes a draft with a plain starting name and opens it, so every field edits in place."""
    if what == "course":
        return RedirectResponse(f"/teaching/courses/{t.new_course(conn)['uid']}", status_code=303)
    if what == "plan":
        return RedirectResponse(f"/notebook/{t.new_plan(conn, 'New lesson plan', tag_names=[])}", status_code=303)
    if what in ("sheet", "exam"):  # worksheets and exams are documents (teaching_docs.py)
        path = documents.create(conn, i18n.gettext("New worksheet") if what == "sheet" else i18n.gettext("New exam"), "worksheet" if what == "sheet" else "exam")
        return RedirectResponse("/documents/edit?path=" + quote(path), status_code=303)
    raise HTTPException(404, "Not found")


# ---------------------------------------------------------------- the parts of a class, each in its own window (University's course sheet flow)

PART_TITLES = {"course": ("title", "New class"), "slot": ("weekday", "New lesson hour"), "unit": ("title", "New unit"), "evaluation": ("title", "New examination"),
               "reading": ("title", "New book"), "student": ("name", "New student")}
PART_REQUIRED = {"course": "title", "slot": "start end", "unit": "title", "evaluation": "title", "reading": "title", "student": "name"}


def _part_window(request: Request, conn, course_uid: str, kind: str, record: dict | None):
    course = kit.get(conn, course_uid) if course_uid else None
    exams = td.documents(conn)
    key, fresh = PART_TITLES[kind]
    title = (record.get(key) or fresh) if record else fresh
    if record and kind == "slot":
        title = f"{record['weekday']}, {record['start']} to {record['end']}" if record.get("start") else record["weekday"]
    return templates.TemplateResponse("teaching_part_modal.html", {
        "request": request, "kind": kind, "r": record, "course": course, "title": title, "required": PART_REQUIRED[kind],
        "save_url": f"/teaching/courses/{course_uid or 'new'}/parts/{kind}",
        "weekdays": [{"uid": d, "name": d} for d in t.WEEKDAYS], "weeks": [{"uid": w, "name": w.capitalize()} for w in t.WEEKS],
        "categories": [{"uid": c, "name": c} for c in ("Compulsory", "Recommended")],
        "worksheets": [{"uid": "", "name": "No worksheet"}] + [{"uid": e["uid"], "name": f"{e['title']} ({e['label']})"} for e in exams],
        "forms": [{"uid": "", "name": "Not set"}] + [{"uid": f, "name": f} for f in t.EVALUATION_FORMS] +
                 ([{"uid": record["form"], "name": record["form"]}] if record and kind == "evaluation" and record.get("form") and record["form"] not in t.EVALUATION_FORMS else []),
        "plans": [{"uid": p["uid"], "name": p["title"]} for p in t.list_plans(conn)] if kind == "evaluation" and modules.is_enabled("notebook") else []})


@router.get("/courses/{uid}/edit")
def course_edit(uid: str, request: Request, conn=Depends(get_db)):
    return _part_window(request, conn, uid, "course", _record(conn, uid, "course"))


@router.get("/courses/{uid}/parts/{kind}/new")
def part_new(uid: str, kind: str, request: Request, conn=Depends(get_db)):
    _record(conn, uid, "course")
    if kind not in t.PARTS or kind == "course":
        raise HTTPException(404, "Not found")
    return _part_window(request, conn, uid, kind, None)


@router.get("/parts/{uid}")
def part_edit(uid: str, request: Request, conn=Depends(get_db)):
    r = _record(conn, uid, *[k for k in t.PARTS if k != "course"])
    return _part_window(request, conn, r["parent"], r["kind"], r)


@router.post("/courses/{course}/parts/{kind}")
async def part_save(course: str, kind: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    values = {k: str(v) for k, v in form.items() if k not in ("uid", "keywords", "plans")}
    if kind == "evaluation":
        values["plans"] = [str(v) for v in form.getlist("plans") if str(v)]
        values["elimination"] = "1" if form.get("elimination") else ""
    keywords = _lines(form.get("keywords")) if "keywords" in form else None
    uid = str(form.get("uid") or "")
    try:
        saved = t.save_part(conn, "" if course == "new" else course, kind, uid, values, keywords)
    except (t.TeachingError, kit.KitError) as exc:
        return _fail(exc.field, str(exc), 400)
    course_uid = saved["uid"] if kind == "course" else course
    view_url = f"/teaching/courses/{course_uid}/edit" if kind == "course" else f"/teaching/parts/{saved['uid']}"
    back = f"/teaching/courses/{course_uid}" + ("?view=students" if kind == "student" else "")
    if wants_json(x_requested_with):
        return JSONResponse({"ok": True, "uid": saved["uid"], "save_url": f"/teaching/courses/{course_uid}/parts/{kind}", "view_url": view_url,
                             "form_values": {"uid": saved["uid"]}}, status_code=200 if uid else 201)
    return RedirectResponse(back, status_code=303)


@router.get("/courses/{uid}/students/import")
def students_import_window(uid: str, request: Request, conn=Depends(get_db)):
    return templates.TemplateResponse("teaching_students_import.html", {"request": request, "course": _record(conn, uid, "course")})


@router.post("/courses/{uid}/students/import")
def students_import(uid: str, names: str = Form(""), conn=Depends(get_db)):
    _record(conn, uid, "course")
    added, skipped = t.add_students(conn, uid, names)
    note = f"{added} student{'' if added == 1 else 's'} added" + (f", {skipped} already in the class" if skipped else "")
    return _note(f"/teaching/courses/{uid}?view=students", note)


@router.post("/courses/{uid}/rows/{event}/plans")
def link_plan(uid: str, event: str, plan: str = Form(...), month: str = Form(""), conn=Depends(get_db)):
    course = _record(conn, uid, "course")
    try:
        t.link_plan(conn, uid, event, plan)
    except t.TeachingError as exc:
        raise HTTPException(404, str(exc)) from exc
    return RedirectResponse(_course_url(course, month), status_code=303)


@router.post("/courses/{uid}/rows/{event}/plans/new")
def new_row_plan(uid: str, event: str, label: str = Form(""), conn=Depends(get_db)):
    _record(conn, uid, "course")
    try:
        plan = t.new_plan_for_row(conn, uid, event, label)
    except t.TeachingError as exc:
        raise HTTPException(404, str(exc)) from exc
    return RedirectResponse(f"/notebook/{plan}", status_code=303)


@router.post("/courses/{uid}/rows/{event}/worksheet")
def row_worksheet(uid: str, event: str, worksheet: str = Form(""), month: str = Form(""), conn=Depends(get_db)):
    course = _record(conn, uid, "course")
    if worksheet and worksheet not in {d["uid"] for d in td.documents(conn)}:
        raise HTTPException(404, "No such worksheet")
    t.set_row_field(conn, uid, event, "exam", worksheet)
    return RedirectResponse(_course_url(course, month), status_code=303)


@router.post("/courses/{uid}/rows/{event}/worksheet/new")
def row_new_worksheet(uid: str, event: str, month: str = Form(""), conn=Depends(get_db)):
    """A new worksheet for one lesson: a document named after the class and the day, linked to the row, opened in Documents."""
    course = _record(conn, uid, "course")
    day = next((r["date"] for r in t.lessons(conn, course) if r["uid"] == event), "")
    path = documents.create(conn, f"{course['title']}, {day}" if day else course["title"], "worksheet")
    t.set_row_field(conn, uid, event, "exam", documents.load(conn, path)["uid"])
    return RedirectResponse("/documents/edit?path=" + quote(path), status_code=303)


@router.post("/courses/{uid}/rows/{event}/plans/{plan}/remove")
def unlink_plan(uid: str, event: str, plan: str, month: str = Form(""), conn=Depends(get_db)):
    course = _record(conn, uid, "course")
    t.unlink_plan(conn, uid, event, plan)
    return RedirectResponse(_course_url(course, month), status_code=303)


@router.post("/records/{uid}/delete")
def delete_record(uid: str, conn=Depends(get_db)):
    r = _record(conn, uid)
    back = {"course": "/teaching", "question": "/teaching?view=questions"}.get(
        r["kind"], f"/teaching/courses/{r['parent']}?view=students" if r["kind"] == "student" else f"/teaching/courses/{r['parent']}" if r["parent"] else "/teaching")
    t.delete_record(conn, uid)
    return _note(back, f"{r['title'][:40] or r['kind'].title()} removed")


# ---------------------------------------------------------------- one field at a time

def _bad_year(conn, year: dict, field: str, value) -> bool:
    start, end = (value, year["end"]) if field == "start" else (year["start"], value)
    return bool(start and end and str(end) < str(start))


@router.post("/api/{uid}")
def set_field(uid: str, body: dict, conn=Depends(get_db)):
    """Saves one field of a record; the value is what the row's editor holds as text."""
    r = _record(conn, uid)
    kind = kit.kind_of("teaching", r["kind"])
    field, value = str(body.get("field", "")), body.get("value")
    try:
        if field == "stage" and kind.stages:
            kit.set_stage(conn, uid, str(value))
        elif field in kind.term_groups:
            kit.update(conn, uid, {}, terms={field: _lines(value)})
        elif field == "options" and r["kind"] == "question":
            t.save_question(conn, {"options": t.parse_option_lines(value)}, uid=uid)
        elif r["kind"] == "question":
            t.save_question(conn, {field: value}, uid=uid)
        elif field == "tag" and r["kind"] == "course":
            t.ensure_tag(conn, str(value or ""))
            kit.update(conn, uid, {"tag": value})
        elif field in ("start", "end") and r["kind"] in ("slot", "evaluation") and str(value or "").strip() and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(value).strip()):
            return _fail(field, "Write the time as 08:30")
        elif r["kind"] == "year" and field in ("start", "end") and _bad_year(conn, r, field, value):
            return _fail(field, "The school year must end after it starts")
        elif kind.field(field) is None:
            return _fail(field, "That field cannot be changed here")
        else:
            kit.update(conn, uid, {field: value})
        if r["kind"] == "year" and field in ("start", "end"):
            t.sync_course_events(conn)  # the lessons follow the school year into the calendar
        elif r["kind"] == "course" and field in ("title", "tag"):
            t.sync_course_events(conn, uid)
        elif r["kind"] == "slot" and field in ("weekday", "start", "end", "room", "weeks"):
            t.sync_slot_events(conn, kit.get(conn, uid))
    except (kit.KitError, t.TeachingError) as exc:
        return _fail(exc.field, str(exc))
    return {"ok": True}


@router.post("/api/rows/{uid}/{event}")
def set_row_field(uid: str, event: str, body: dict, conn=Depends(get_db)):
    """The note or worksheet of one calendar row of a class."""
    _record(conn, uid, "course")
    try:
        t.set_row_field(conn, uid, event, str(body.get("field", "")), body.get("value"))
    except (kit.KitError, t.TeachingError) as exc:
        return _fail(exc.field, str(exc))
    return {"ok": True}


@router.post("/api/plans/{uid}/keywords")
def set_plan_keywords(uid: str, body: dict, conn=Depends(get_db)):
    try:
        t.set_plan_keywords(conn, uid, _lines(body.get("value")))
    except t.TeachingError as exc:
        return _fail(exc.field, str(exc))
    return {"ok": True}
