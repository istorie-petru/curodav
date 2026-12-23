"""Settings pages for labels, groups, projects and holidays: one shared table
builder, one page per view. Frontmatter fields and transaction tags render
the same rows inside Notebook and Finance settings. `/settings/taxonomy/rows`
reloads the rows after a change."""

from __future__ import annotations
from .. import i18n

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import db, tags
from ..deps import get_db, templates

router = APIRouter(prefix="/settings/taxonomy", tags=["taxonomy"])

VIEWS = {
    "labels": {"name": i18n.N_("Tags"), "noun": "tag", "url": "/settings/labels", "new_url": "/settings/labels/new", "cols": [i18n.N_("Tag"), i18n.N_("Space"), i18n.N_("Usage")]},
    "groups": {"name": i18n.N_("Spaces"), "noun": "space", "url": "/settings/groups", "new_url": "/groups/new", "cols": [i18n.N_("Space"), i18n.N_("Tags"), i18n.N_("Usage")]},
    "frontmatter": {"name": i18n.N_("Frontmatter"), "noun": "field", "url": "/settings/notebook", "new_url": "/settings/notebook/new", "cols": [i18n.N_("Field"), i18n.N_("Type"), i18n.N_("Default")]},
    "time_blocks": {"name": i18n.N_("Time allocations"), "noun": "rule", "url": "/settings/calendar?view=time-blocks", "new_url": "/settings/time-blocks/new",
                    "cols": [i18n.N_("Rule"), i18n.N_("Hours"), i18n.N_("Days")]},
    "holidays": {"name": i18n.N_("Holidays"), "noun": "holiday", "url": "/settings/calendar?view=holidays", "new_url": "/settings/holidays/new", "cols": [i18n.N_("Holiday"), i18n.N_("Calendar"), i18n.N_("Date range")]},
}


_PAGE_ICONS = {"labels": "tag", "groups": "folder", "holidays": "calendar", "time_blocks": "calendar", "frontmatter": "file-text"}


def _view_key(view: str) -> str:
    view = view.replace("-", "_")
    return view if view in VIEWS else "labels"


def rows_context(conn, request: Request, view: str) -> dict:
    from . import label_pages, labels

    view = _view_key(view)
    if view == "labels":
        ctx = labels._labels_context(conn, request, view)
    elif view == "groups":
        ctx = label_pages._groups_context(conn, request)
    elif view == "frontmatter":
        ctx = {"request": request, "fields": [{**f, "templates": db.list_templates_using_field(conn, f["key"])}
                                              for f in db.list_notebook_field_config(conn)]}
    elif view == "time_blocks":
        from .settings import _time_block_days_label

        blocks = db.list_time_blocks(conn, "sleep") + db.list_time_blocks(conn, "leisure") + db.list_time_blocks(conn, "work")
        for block in blocks:
            block["days_label"] = _time_block_days_label(block.get("days") or "")
        ctx = {"request": request, "time_blocks": blocks}
    else:
        ctx = {"request": request, "holidays": db.list_holidays(conn)}
    ctx.update({"view": view, "spec": VIEWS[view], "noun": VIEWS[view]["noun"], "new_url": VIEWS[view]["new_url"]})
    return ctx


def page_response(conn, request: Request, view: str):
    view = _view_key(view)
    ctx = rows_context(conn, request, view)
    ctx.update({
        "active_tab": "labels",
        "crumbs": [{"url": "/settings/calendar", "name": i18n.N_("Calendar")}] if view in ("holidays", "time_blocks") else [{"url": "/settings", "name": "Settings"}],
        "title": VIEWS[view]["name"],
        "page_icon": _PAGE_ICONS[view],
    })
    return templates.TemplateResponse("taxonomy.html", ctx)


@router.get("/rows")
def taxonomy_rows(request: Request, view: str = "labels", conn=Depends(get_db)):
    if view not in VIEWS:
        return JSONResponse({"error": f"unknown view: {view}"}, status_code=400)
    html = templates.get_template("_taxonomy_rows.html").render(rows_context(conn, request, view))
    spec = VIEWS[view]
    return JSONResponse({"view": view, "headers": spec["cols"], "rows": html, "url": spec["url"]})


settings_router = APIRouter(prefix="/settings/tags", tags=["tags-settings"])


@settings_router.get("")
def manage_tags():
    return RedirectResponse(url="/settings/labels", status_code=301)


@settings_router.get("/merge-modal")
def merge_tag_modal(request: Request, name: str, conn=Depends(get_db)):
    tag = tags.get_tag(conn, name)
    if not tag:
        raise HTTPException(404, f"There is no tag named {name}")
    others = sorted((t["name"] for t in tags.list_tags(conn) if t["name"] != tag["name"] and not tags.merge_error(conn, tag["name"], t["name"])), key=str.lower)
    return templates.TemplateResponse("tag_merge_modal.html", {"request": request, "tag": tag, "tag_names": others})


@settings_router.post("/merge")
def merge_tag(name: str = Form(...), dest: str = Form(""), conn=Depends(get_db)):
    error = tags.merge_error(conn, name, dest.strip())
    if error:
        raise HTTPException(400, error)
    db.merge_labels(conn, name, dest.strip())
    return RedirectResponse(url="/settings/labels", status_code=303)


calendar_router = APIRouter(prefix="/settings/calendar", tags=["calendar-settings"])


@calendar_router.get("")
def manage_calendar(request: Request, view: str = "", conn=Depends(get_db)):
    """The Calendar settings page; `?view=holidays` and `?view=time-blocks` open the two lists."""
    if view.replace("-", "_") in ("holidays", "time_blocks"):
        return page_response(conn, request, view)
    from . import defaults
    from .. import deps
    from .settings import _four_week_position_from_value

    position = _four_week_position_from_value(db.get_app_meta(conn, deps.FOUR_WEEK_POSITION_KEY) or "1")
    return templates.TemplateResponse("settings_calendar.html", {
        "request": request, "active_tab": "settings_calendar", "crumbs": [{"url": "/settings", "name": "Settings"}], "title": i18n.N_("Calendar"),
        "default_rows_list": defaults.rows_for(conn, "calendar"),
        "four_week_items": [{"uid": str(i), "name": n} for i, n in enumerate(("First", "Second", "Third", "Fourth"), 1)],
        "four_week_position": str(position),
        "hide_sleep_items": [{"uid": "", "name": "Off"}, {"uid": "1", "name": "On"}],
        "hide_sleep": "1" if db.get_app_meta(conn, deps.HIDE_SLEEP_HOURS_KEY) == "1" else ""})
