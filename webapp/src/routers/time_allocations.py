"""Time allocations on the calendar (canon: Calendar): made from a slot, opened, moved, stretched, cleared.

An allocation made by hand has its own address, /calendar/time/<uid>. One day of a rule is addressed by the rule and the day,
/calendar/time/rule/<rule>/<day>, and gets a row of its own only when it is changed (db.rule_day_uid).
"""

from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import clock, db, i18n
from ..deps import get_db, respond, templates, wants_json

router = APIRouter(prefix="/calendar/time")

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(404, "No such day") from None


def _hours_ok(start: str, end: str) -> bool:
    return bool(_TIME.match(start or "") and _TIME.match(end or "") and end > start)


def _refused(x_requested_with: str | None, message: str):
    if wants_json(x_requested_with):
        return JSONResponse({"error": message}, status_code=400)
    raise HTTPException(400, message)


def _rule(conn, rule_uid: str) -> dict:
    rule = db.get_time_block(conn, rule_uid)
    if rule is None:
        raise HTTPException(404, "No such rule")
    return rule


def _writable_uid(conn, uid: str, rule_uid: str, day: str) -> str:
    """The row a change is stored on: the allocation's own, or that rule day's (made now if it was never changed)."""
    if rule_uid:
        _rule(conn, rule_uid)
        return db.rule_day_uid(conn, rule_uid, _day(day))
    if db.get_allocation(conn, uid) is None:
        raise HTTPException(404, "No such allocation")
    return uid


def _task_choices(conn, selected: list[str]) -> list[dict]:
    """Open tasks, soonest due first, plus the ones already picked."""
    tasks = [t for t in db.list_tasks(conn) if t.get("status") not in ("done", "archived")]
    tasks.sort(key=lambda t: (t.get("due_at") or "9999", (t.get("title") or "").lower()))
    items = [{"uid": t["uid"], "name": t["title"]} for t in tasks[:300]]
    have = {i["uid"] for i in items}
    for uid in selected:
        if uid not in have:
            task = db.get_task(conn, uid)
            if task:
                items.append({"uid": uid, "name": task["title"]})
    return items


@router.post("")
def create_time(
    kind: str = Form(...),
    day: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    x_requested_with: str | None = Header(default=None),
    conn=Depends(get_db),
):
    """A slot picked on the calendar, then "Time for" a kind in its menu."""
    day = _day(day)
    if kind not in db.ALLOCATION_KINDS or not _hours_ok(start_time, end_time):
        return _refused(x_requested_with, "Pick a kind, and hours that end after they start")
    uid = db.create_allocation(conn, kind, day, start_time, end_time)
    db.make_room(conn, uid)
    return respond(x_requested_with, f"/calendar/plan?date_={day}", status_code=201, uid=uid, view_url=f"/calendar/time/{uid}")


def _window(request: Request, conn, item: dict, form_action: str, menu_action: str, menu_label: str):
    selected = [t["uid"] for t in item["tasks"]]
    return templates.TemplateResponse("time_allocation_modal.html", {
        "request": request, "a": item, "form_action": form_action, "menu_action": menu_action, "menu_label": menu_label,
        "kind_names": db.ALLOCATION_KIND_NAMES, "carries_tasks": db.CARRIES_TASKS,
        "task_items": _task_choices(conn, selected) if item["kind"] in db.CARRIES_TASKS else [], "task_selected": selected,
    })


@router.get("/new")
def new_time_window(request: Request, day: str = "", start: str = "", end: str = "", kind: str = "work", title: str = ""):
    """New time: the panel's + Time (an hour from the next full hour, on the day given), or New event turned into it by its Type,
    which brings the hours picked and the title typed so far (kept for turning back)."""
    ctx = new_time_context(day)
    hhmm = re.compile(r"^\d{2}:\d{2}$")
    if hhmm.match(start) and hhmm.match(end):
        ctx["ta_new"].update(start=start, end=end)
    ctx["ta_new"].update(types=True, kind=kind if kind in db.ALLOCATION_KIND_NAMES else "work", title=title)
    return templates.TemplateResponse("time_allocation_new_modal.html", {"request": request, **ctx})


def new_time_context(day: str = "") -> dict:
    """What New time's form starts with: the day given (else today), an hour from the next full hour."""
    day = _day(day) if day else clock.today().isoformat()
    hour = min(clock.now().hour + 1, 22)
    return {"ta_new": {"day": day, "start": f"{hour:02d}:00", "end": f"{hour + 1:02d}:00"}, "kind_names": db.ALLOCATION_KIND_NAMES}


@router.get("/rule/{rule_uid}/{day}")
def rule_day_window(rule_uid: str, day: str, request: Request, conn=Depends(get_db)):
    rule = _rule(conn, rule_uid)
    day = _day(day)
    row = db.rule_day_allocation(conn, rule_uid, day)
    tasks = db.allocation_tasks(conn, [row["uid"]]).get(row["uid"], []) if row else []
    item = {
        "from_rule": True, "kind": rule["kind"], "label": rule.get("label") or "", "day": day,
        "start": row["start_time"] if row else rule["start_time"], "end": row["end_time"] if row else rule["end_time"],
        "aim": row["aim"] if row else "", "tasks": tasks, "skipped": bool(row and row["skipped"]),
    }
    base = f"/calendar/time/rule/{rule_uid}/{day}"
    return _window(request, conn, item, base + "/update", base + "/clear", "Free this day")


@router.get("/{uid}")
def time_window(uid: str, request: Request, conn=Depends(get_db)):
    row = db.get_allocation(conn, uid)
    if row is None:
        raise HTTPException(404, "No such allocation")
    if row["rule_uid"]:
        return rule_day_window(row["rule_uid"], row["day"], request, conn)
    item = {
        "from_rule": False, "kind": row["kind"], "label": "", "day": row["day"], "start": row["start_time"], "end": row["end_time"],
        "aim": row["aim"], "tasks": db.allocation_tasks(conn, [uid]).get(uid, []), "skipped": False,
    }
    return _window(request, conn, item, f"/calendar/time/{uid}/update", f"/calendar/time/{uid}/delete", "Delete")


@router.post("/{uid}/update")
@router.post("/rule/{rule_uid}/{day}/update")
def update_time(
    uid: str = "",
    rule_uid: str = "",
    day: str = "",
    kind: str = Form(""),
    start_time: str = Form(""),
    end_time: str = Form(""),
    aim: str = Form(""),
    task_uids: list[str] = Form([]),
    tasks_present: str = Form(""),
    x_requested_with: str | None = Header(default=None),
    conn=Depends(get_db),
):
    """The window's Done: its hours, its aim and its tasks. One day of a rule keeps the rule's kind."""
    if not _hours_ok(start_time, end_time):
        return _refused(x_requested_with, "The time has to end after it starts")
    target = _writable_uid(conn, uid, rule_uid, day)
    row = db.get_allocation(conn, target)
    fields = {"start_time": start_time, "end_time": end_time, "aim": aim.strip(), "skipped": 0}
    if not row["rule_uid"] and kind in db.ALLOCATION_KINDS:
        fields["kind"] = kind
    db.update_allocation(conn, target, **fields)
    if tasks_present == "1" and fields.get("kind", row["kind"]) in db.CARRIES_TASKS:
        db.set_allocation_tasks(conn, target, task_uids)
    db.make_room(conn, target)
    if row["rule_uid"]:  # a rule's day: the toast says it is this day only and offers the rule (the window says nothing about it)
        return respond(x_requested_with, f"/calendar/plan?date_={row['day']}", uid=target, note=i18n.gettext("Changed for this day only"),
                       note_window={"label": i18n.gettext("Change the rule"), "url": f"/settings/time-blocks/{row['rule_uid']}/edit"})
    return respond(x_requested_with, f"/calendar/plan?date_={row['day']}", uid=target)


@router.post("/{uid}/move")
@router.post("/rule/{rule_uid}/{day}/move")
def move_time(
    uid: str = "",
    rule_uid: str = "",
    day: str = "",
    to_day: str = Form(...),
    start_time: str = Form(...),
    end_time: str = Form(...),
    x_requested_with: str | None = Header(default=None),
    conn=Depends(get_db),
):
    """A drag on the calendar: other hours, or another day. A rule day moved to another day frees its own day and becomes an
    allocation made by hand on the new one, with its aim and tasks."""
    to_day = _day(to_day)
    if not _hours_ok(start_time, end_time):
        return _refused(x_requested_with, "The time has to end after it starts")
    target = _writable_uid(conn, uid, rule_uid, day)
    row = db.get_allocation(conn, target)
    if row["rule_uid"] and to_day != row["day"]:
        moved = db.create_allocation(conn, row["kind"], to_day, start_time, end_time, aim=row["aim"])
        db.set_allocation_tasks(conn, moved, [t["uid"] for t in db.allocation_tasks(conn, [target]).get(target, [])])
        db.update_allocation(conn, target, skipped=1)
        db.make_room(conn, moved)
        return respond(x_requested_with, f"/calendar/plan?date_={to_day}", uid=moved)
    db.update_allocation(conn, target, day=to_day, start_time=start_time, end_time=end_time, skipped=0)
    db.make_room(conn, target)
    return respond(x_requested_with, f"/calendar/plan?date_={to_day}", uid=target)


@router.post("/rule/{rule_uid}/{day}/clear")
def clear_rule_day(rule_uid: str, day: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    """Frees one day of a rule; the rule stays for every other day."""
    target = _writable_uid(conn, "", rule_uid, day)
    db.update_allocation(conn, target, skipped=1)
    return respond(x_requested_with, f"/calendar/plan?date_={_day(day)}")


@router.post("/{uid}/delete")
def delete_time(uid: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    row = db.get_allocation(conn, uid)
    if row is None:
        raise HTTPException(404, "No such allocation")
    if row["rule_uid"]:
        db.update_allocation(conn, uid, skipped=1)
    else:
        db.delete_allocation(conn, uid)
    return respond(x_requested_with, f"/calendar/plan?date_={row['day']}")


@router.post("/tick")
def tick_task(task_uid: str = Form(...), done: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    """A task ticked inside an allocation: done, or open again. Nothing else counts it."""
    task = db.get_task(conn, task_uid)
    if task is None:
        raise HTTPException(404, "No such task")
    now = clock.now().isoformat()
    if done == "1":
        task.update(status="done", progress=1.0, updated_at=now)
        db.upsert_task(conn, task)
        if task.get("recurrence"):
            db.upsert_task_completion(conn, task_uid, clock.today().isoformat(), now)
    elif task.get("status") == "done":
        task.update(status="active", progress=0.0, updated_at=now)
        db.upsert_task(conn, task)
    return respond(x_requested_with, "/calendar/week", done=done == "1")
