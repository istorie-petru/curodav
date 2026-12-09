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

from .. import module_kit as kit, modules, teaching as t, teaching_sheet as ts, teaching_text as tt, teaching_worksheet as tw
from ..deps import get_db, templates, wants_json

router = APIRouter(prefix="/teaching", tags=["teaching"])
settings_router = APIRouter(tags=["teaching"])
templates.env.filters["teach_first_line"] = tt.first_line  # a text is listed by its first line, without marks
templates.env.filters["teach_md"] = tt.blocks  # a worksheet block's Markdown, drawn by _teaching_rows.html md_doc

VIEWS = (("courses", "Classes"), ("plans", "Lesson plans"), ("exams", "Worksheets"), ("questions", "Questions"))
TYPE_CHOICES = [(k, v) for k, v in t.QUESTION_TYPES.items()]
MODE_CHOICES = [(k, v) for k, v in tw.MODES.items()]
OVERLAP_CHOICES = [(k, v) for k, v in tw.OVERLAPS.items()]


def _type_choices() -> list[tuple[str, str]]:
    """The kinds of block a worksheet can add: the question types, and a blank map while Atlas is on."""
    return TYPE_CHOICES + ([(tw.MAP, tw.SHEET_TYPES[tw.MAP])] if modules.is_enabled("atlas") else [])


def _map_choices(conn) -> list[tuple[str, str]]:
    """The Atlas maps a blank map can use: those whose blank map is made (Atlas, a map's menu)."""
    from ..atlas import maps

    return [(m["name"], m["title"]) for m in maps.listing(conn) if m["quiz"]]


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


def parse_split(text: str) -> list[dict]:
    """One row per line: a keyword and its percent, such as `easy 25`."""
    out = []
    for line in str(text or "").splitlines():
        line = line.strip().replace("%", "")
        if not line:
            continue
        word, _, num = line.rpartition(" ")
        try:
            out.append({"keyword": word.strip(": ").strip(), "percent": float(num)})
        except ValueError:
            raise t.TeachingError("split", "Write each row as a keyword and a percent, such as easy 25") from None
    return out


def split_text(split: list[dict]) -> str:
    return "\n".join(f"{s['keyword']} {s['percent']:g}" for s in split or [])


# ---------------------------------------------------------------- pages

def _page_add(view: str) -> dict:
    items = {"courses": [("/teaching/courses/new", "graduation-cap", "New class")], "plans": [("plan", "file-text", "New lesson plan")],
             "questions": [("sheet", "file-pen-line", "New worksheet")], "exams": [("sheet", "file-pen-line", "New worksheet"), ("exam", "file-check", "New automatic worksheet")]}[view]
    if view == "plans" and not modules.is_enabled("notebook"):
        return {}
    return {"label": "Add", "items": [{"href": k, "modal": True, "icon": i, "label": label} if k.startswith("/") else
                                      {"form_action": f"/teaching/new/{k}", "icon": i, "label": label} for k, i, label in items]}


def _filter(name: str, label: str, values, selected: str, everything: str) -> dict:
    """One header filter: a single-choice dropdown whose first choice clears it."""
    return {"name": name, "label": label, "selected": selected, "items": [{"value": "", "name": everything}] + [{"value": v, "name": n} for v, n in values]}


@router.get("")
def teaching_home(request: Request, view: str = "courses", q: str = "", tag: str = "", keyword: str = "", qtype: str = "", stage: str = "", conn=Depends(get_db)):
    view = view if view in dict(VIEWS) else "courses"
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
        ts.ensure_loose(conn)
        ctx["sheet_titles"] = {x["uid"]: x["title"] for x in kit.list_records(conn, "teaching", "sheet")}
        ctx["questions"] = t.bank_overview(conn, q=q, qtype=qtype, keywords=[keyword] if keyword else None, tag_names=[tag] if tag else None)
        ctx["incomplete"] = {r["uid"] for r in ctx["questions"] if not t.complete(r)}
        words = [w for w, _ in kit.term_counts(conn, "teaching", "question", "keywords")]
        tags_all = [w for w, _ in kit.term_counts(conn, "teaching", "question", "tags")]
        ctx["filters"] = [_filter("qtype", "Type", TYPE_CHOICES, qtype, "All types"), _filter("keyword", "Keyword", [(w, w) for w in words], keyword, "All keywords"),
                          _filter("tag", i18n.N_("Tag"), [(x, x) for x in tags_all], tag, "All tags")]
    else:
        stages = {s.key: s for s in t.EXAM.stages}
        ctx["sheets"] = ts.sheets(conn, q=q)
        ctx["exams"] = [e for e in kit.list_records(conn, "teaching", "exam") if not stage or e["stage"] == stage]
        ctx["stages"] = stages
        ctx["filters"] = [_filter("stage", "Stage", [(k, s.label) for k, s in stages.items()], stage, "All stages")]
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
    """A bank question is edited where it is written: its worksheet, at its block."""
    _record(conn, uid, "question")
    sheet, block = ts.where_is(conn, uid)
    return RedirectResponse(f"/teaching/sheets/{sheet}" + (f"?block={block}" if block else ""), status_code=303)


@router.post("/duplicate/{uid}")
def duplicate(uid: str, conn=Depends(get_db)):
    r = _record(conn, uid, "question", "exam")
    t.duplicate(conn, uid)
    return _note("/teaching?view=" + ("exams" if r["kind"] == "exam" else "questions"), "Duplicated")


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
def designer(uid: str, request: Request, block: str = "", panel: str = "", conn=Depends(get_db)):
    exam = _record(conn, uid, "exam")
    blocks = exam["blocks"] or []
    selected = next((b for b in blocks if b["id"] == block), blocks[0] if blocks and panel != "sheet" else None)
    bank = t.question_bank(conn)
    sheet_maps = t.sheet_maps(conn, blocks)
    summaries = {b["id"]: t.block_summary(b, bank, sheet_maps) for b in blocks}
    variants = int(exam["variants"] or 1)
    fit = None
    if selected and selected["type"] != tw.MAP:
        s = summaries[selected["id"]]
        need = sum(r["need"] for r in s["rows"])
        fit = {"matching": s["eligible"], "need": need, "variants": variants, "missing": max(0, need * variants - s["eligible"]) if exam["overlap"] == "none" else 0, "overlap": exam["overlap"]}
    return templates.TemplateResponse("teaching_designer.html", {
        "request": request, "exam": exam, "blocks": blocks, "selected": selected, "panel": "sheet" if selected is None else "block", "summaries": summaries, "type_labels": tw.SHEET_TYPES, "type_choices": _type_choices(),
        "map_choices": _map_choices(conn) if selected and selected["type"] == tw.MAP else [],
        "mode_choices": MODE_CHOICES, "split_text": split_text(selected["split"]) if selected else "", "stage_options": [(s.key, s.label) for s in t.EXAM.stages], "fit": fit,
        "selected_number": blocks.index(selected) + 1 if selected else 0, "activity": kit.activity(conn, uid, 8)})


@router.get("/exams/{uid}/export")
def export_window(uid: str, request: Request, conn=Depends(get_db)):
    exam = _record(conn, uid, "exam")
    return templates.TemplateResponse("teaching_export.html", {"request": request, "exam": exam, "overlap_choices": OVERLAP_CHOICES,
                                                               "shortages": t.preview_shortages(conn, uid, int(exam["variants"] or 1), exam["overlap"])})


@router.get("/exams/{uid}/shortage")
def shortage(uid: str, variants: int = 1, overlap: str = "questions", conn=Depends(get_db)):
    _record(conn, uid, "exam")
    return {"shortages": t.preview_shortages(conn, uid, max(1, variants), overlap if overlap in tw.OVERLAPS else "questions")}


@router.get("/exams/{uid}/export.zip")
def export_zip(uid: str, variants: int | None = None, overlap: str | None = None, single: int | None = None, duplex: int | None = None, answers: int | None = None,
               scores: int | None = None, conn=Depends(get_db)):
    """The exams as PDFs in a zip; what the address does not say comes from the worksheet's own export settings."""
    exam = _record(conn, uid, "exam")
    variants = int(exam["variants"] or 1) if variants is None else variants
    overlap = exam["overlap"] or "questions" if overlap is None else overlap
    pick = lambda given, key: bool(exam[key]) if given is None else bool(given)  # noqa: E731
    if overlap not in tw.OVERLAPS:
        raise HTTPException(422, "Unknown overlap")
    try:
        data, name, _ = t.export_exam(conn, uid, variants=max(1, min(variants, 500)), overlap=overlap, single=pick(single, "single"), duplex=pick(duplex, "duplex"),
                                      answers=pick(answers, "answers"), scores=pick(scores, "scores"))
    except t.TeachingError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{quote(name)}"'})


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
    if what == "sheet":
        return RedirectResponse(f"/teaching/sheets/{ts.new_sheet(conn)['uid']}", status_code=303)
    if what == "exam":
        return RedirectResponse(f"/teaching?view=exams&open={t.create(conn, 'exam', {'title': 'New worksheet'})['uid']}", status_code=303)
    raise HTTPException(404, "Not found")


# ---------------------------------------------------------------- the parts of a class, each in its own window (University's course sheet flow)

PART_TITLES = {"course": ("title", "New class"), "slot": ("weekday", "New lesson hour"), "unit": ("title", "New unit"), "evaluation": ("title", "New examination"),
               "reading": ("title", "New book"), "student": ("name", "New student")}
PART_REQUIRED = {"course": "title", "slot": "start end", "unit": "title", "evaluation": "title", "reading": "title", "student": "name"}


def _part_window(request: Request, conn, course_uid: str, kind: str, record: dict | None):
    course = kit.get(conn, course_uid) if course_uid else None
    exams = kit.list_records(conn, "teaching", "exam")
    key, fresh = PART_TITLES[kind]
    title = (record.get(key) or fresh) if record else fresh
    if record and kind == "slot":
        title = f"{record['weekday']}, {record['start']} to {record['end']}" if record.get("start") else record["weekday"]
    return templates.TemplateResponse("teaching_part_modal.html", {
        "request": request, "kind": kind, "r": record, "course": course, "title": title, "required": PART_REQUIRED[kind],
        "save_url": f"/teaching/courses/{course_uid or 'new'}/parts/{kind}",
        "weekdays": [{"uid": d, "name": d} for d in t.WEEKDAYS], "weeks": [{"uid": w, "name": w.capitalize()} for w in t.WEEKS],
        "categories": [{"uid": c, "name": c} for c in ("Compulsory", "Recommended")],
        "worksheets": [{"uid": "", "name": "No worksheet"}] + [{"uid": e["uid"], "name": f"{e['title']} ({e['variants'] or 1} exam{'' if (e['variants'] or 1) == 1 else 's'})"} for e in exams],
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
    if worksheet:
        _record(conn, worksheet, "exam")
    t.set_row_field(conn, uid, event, "exam", worksheet)
    return RedirectResponse(_course_url(course, month), status_code=303)


@router.post("/courses/{uid}/rows/{event}/plans/{plan}/remove")
def unlink_plan(uid: str, event: str, plan: str, month: str = Form(""), conn=Depends(get_db)):
    course = _record(conn, uid, "course")
    t.unlink_plan(conn, uid, event, plan)
    return RedirectResponse(_course_url(course, month), status_code=303)


@router.post("/records/{uid}/delete")
def delete_record(uid: str, conn=Depends(get_db)):
    r = _record(conn, uid)
    back = {"course": "/teaching", "exam": "/teaching?view=exams", "sheet": "/teaching?view=exams", "question": "/teaching?view=questions"}.get(
        r["kind"], f"/teaching/courses/{r['parent']}?view=students" if r["kind"] == "student" else f"/teaching/courses/{r['parent']}" if r["parent"] else "/teaching")
    t.delete_record(conn, uid)
    return _note(back, f"{r['title'][:40] or r['kind'].title()} removed")


@router.post("/exams/{uid}/blocks")
def add_block(uid: str, btype: str = Form("choice"), conn=Depends(get_db)):
    _record(conn, uid, "exam")
    try:
        exam = t.add_block(conn, uid, btype)
    except t.TeachingError as exc:
        raise HTTPException(422, str(exc)) from exc
    return RedirectResponse(f"/teaching/exams/{uid}?block={exam['blocks'][-1]['id']}", status_code=303)


@router.post("/exams/{uid}/blocks/{block}/move")
def move_block(uid: str, block: str, step: int = 1, conn=Depends(get_db)):
    _record(conn, uid, "exam")
    t.move_block(conn, uid, block, -1 if step < 0 else 1)
    return RedirectResponse(f"/teaching/exams/{uid}?block={block}", status_code=303)


@router.post("/exams/{uid}/blocks/{block}/remove")
def remove_block(uid: str, block: str, conn=Depends(get_db)):
    _record(conn, uid, "exam")
    t.remove_block(conn, uid, block)
    return RedirectResponse(f"/teaching/exams/{uid}", status_code=303)


@router.post("/exams/{uid}/stage")
def exam_stage(uid: str, stage: str = Form(...), conn=Depends(get_db)):
    _record(conn, uid, "exam")
    try:
        kit.set_stage(conn, uid, stage)
    except kit.KitError as exc:
        raise HTTPException(422, str(exc)) from exc
    return RedirectResponse(f"/teaching/exams/{uid}", status_code=303)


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


@router.post("/api/exams/{uid}/blocks/{block}")
def set_block_field(uid: str, block: str, body: dict, conn=Depends(get_db)):
    _record(conn, uid, "exam")
    field, value = str(body.get("field", "")), body.get("value")
    if field not in t.BLOCK_FIELDS:
        return _fail(field, "That field cannot be changed here")
    try:
        if field == "keywords":
            value = _lines(value)
        elif field == "split":
            value = parse_split(value)
        elif field == "multi":
            value = value in (True, "1", "yes", "true")
        t.change_block(conn, uid, block, {field: value})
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


# ---------------------------------------------------------------- worksheets written as blocks (teaching_sheet.py)

def _sheet_ctx(request: Request, conn, uid: str, active: str = "") -> dict:
    data = ts.view(conn, uid)
    return {"request": request, "active_tab": "teaching", "sv": data, "sheet": data["sheet"], "blocks": data["blocks"], "active": active,
            "colors": ts.COLORS, "icons": ts.ICONS, "qkinds": [(k, t.QUESTION_TYPES[k]) for k in ts.QUESTION_KINDS], "crumbs": [{"url": "/teaching?view=exams", "name": "Worksheets"}]}


def _blocks_html(request: Request, conn, uid: str, active: str = "") -> str:
    return templates.get_template("_teaching_sheet_blocks.html").render(_sheet_ctx(request, conn, uid, active))


@router.get("/sheets/{uid}")
def sheet_page(uid: str, request: Request, block: str = "", conn=Depends(get_db)):
    _record(conn, uid, "sheet")
    return templates.TemplateResponse("teaching_sheet.html", _sheet_ctx(request, conn, uid, block))


@router.post("/sheets/{uid}/set")
def sheet_set(uid: str, body: dict, conn=Depends(get_db)):
    _record(conn, uid, "sheet")
    try:
        ts.set_sheet(conn, uid, str(body.get("field", "")), body.get("value"))
    except (t.TeachingError, kit.KitError) as exc:
        return _fail(exc.field, str(exc))
    return {"ok": True}


@router.post("/sheets/{uid}/blocks")
def sheet_add(uid: str, body: dict, request: Request, conn=Depends(get_db)):
    """A new block after another (or at the end); answers with the blocks drawn again and the new block's id."""
    _record(conn, uid, "sheet")
    try:
        new = ts.add_block(conn, uid, str(body.get("kind", "")), str(body.get("after") or ""), str(body.get("type") or "short"))
    except (t.TeachingError, kit.KitError) as exc:
        return _fail(exc.field, str(exc))
    return {"ok": True, "id": new, "html": _blocks_html(request, conn, uid, new)}


@router.post("/sheets/{uid}/blocks/{block}")
def sheet_change(uid: str, block: str, body: dict, request: Request, conn=Depends(get_db)):
    """One change to one block. Answers with the block's card drawn again (`card`) and how it reads (`view`), and the question numbers."""
    _record(conn, uid, "sheet")
    try:
        ts.change(conn, uid, block, str(body.get("field", "")), body.get("value"))
    except (t.TeachingError, kit.KitError, ValueError, TypeError) as exc:
        return _fail(getattr(exc, "field", "value"), str(exc))
    ctx = _sheet_ctx(request, conn, uid, block)
    b = next(x for x in ctx["blocks"] if x["id"] == block)
    macros = templates.get_template("_teaching_sheet_blocks.html").make_module(ctx)
    return {"ok": True, "card": str(macros.card(b, True)), "view": str(macros.reading(b))}


@router.post("/sheets/{uid}/blocks/{block}/{action}")
def sheet_action(uid: str, block: str, action: str, request: Request, step: int = 1, conn=Depends(get_db)):
    _record(conn, uid, "sheet")
    try:
        if action == "move":
            ts.move(conn, uid, block, step)
            active = block
        elif action == "duplicate":
            active = ts.duplicate(conn, uid, block)
        elif action == "delete":
            ts.remove(conn, uid, block)
            active = ""
        else:
            raise HTTPException(404, "Not found")
    except (t.TeachingError, kit.KitError) as exc:
        return _fail(exc.field, str(exc))
    return {"ok": True, "id": active, "html": _blocks_html(request, conn, uid, active)}


@router.get("/sheets/{uid}/worksheet.pdf")
def sheet_pdf(uid: str, answers: int = 0, conn=Depends(get_db)):
    _record(conn, uid, "sheet")
    data, name = ts.pdf(conn, uid, answers=bool(answers))
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{quote(name)}"'})
