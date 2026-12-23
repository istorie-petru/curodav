"""Home (always the Secretariat), its page banner, and the quick-add and quick-next windows.

Part of the package whose __init__ re-exports every name.
"""

from __future__ import annotations
from ... import i18n

import calendar as py_calendar
import uuid
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from ... import app_defaults, clock, db, derived_state, habit_view, recurrence_expand
from ...deps import EDIT_MODE_KEY, get_db, templates

from .widgets import _filtered_tasks, _scope_child_names


router = APIRouter(tags=["dashboard"])


# One-time default for the optional "Your name" Settings field: absent =
# no name, greeting reads "Good evening" alone rather than "Good evening,
# None". App-meta-backed (see routers/settings.py's own field for this).
DISPLAY_NAME_KEY = "dashboard_display_name"


NO_LABEL_SENTINEL = "__no_label__"


TASK_GRACE_MINUTES = 9






WIDGET_WIDTHS: dict[str, dict] = {
    "quarter": {"label": "1/4 width", "span": 3},
    "third": {"label": "1/3 width", "span": 4},
    "half": {"label": "1/2 width", "span": 6},
    "two_thirds": {"label": "2/3 width", "span": 8},
    "three_quarters": {"label": "3/4 width", "span": 9},
    "full": {"label": "Full width", "span": 12},
}



def _page_banner_context(conn, scope: str) -> dict:
    """Every piece of context _page_banner.html needs to render one page's
        banner -- Home ("" scope) and every Space/Project page
        (routers/labels.py::label_detail, routers/spaces.py::space_detail)
        all call this the same way.

        `has_own_banner` (not `banner`) is what the "Add banner"/"Change
        banner" edit-mode button's label reads: it's about whether THIS page
        has its own override, not whether a banner happens to be showing at
        all (the default rendering through doesn't mean this page has "added"
        one). `banner_image_scope` is which banner is actually being
        rendered (this page's own scope, or the sentinel default scope) --
        kept separate from `banner_scope` (this page's own identity, always
        used by the edit button/upload/remove forms regardless of which image
        is currently showing) so _page_banner.html's `/banners/image` URL
        points at the right stored image rather than looking up this page's
        own (unset) scope with the default banner's version hash.
    """
    own_banner = db.get_page_banner(conn, scope)
    if own_banner:
        return {
            "banner": own_banner,
            "has_own_banner": True,
            "banner_scope": scope,
            "banner_image_scope": scope,
        }
    shared = db.header_banner(conn)  # the profile's banner, behind every header bar
    return {
        "banner": shared,
        "has_own_banner": False,
        "banner_scope": scope,
        "banner_image_scope": db.PROFILE_BANNER_SCOPE,
    }


@router.get("/")
def dashboard_view(request: Request, conn=Depends(get_db)):
    """Home: always the Secretariat, with its Agenda and Board views."""
    from .. import label_pages, secretariat_page, welcome

    if "text/html" in request.headers.get("accept", "") and welcome.first_visit(conn):
        return RedirectResponse("/welcome", status_code=303)
    mine = db.header_banner(conn)  # Home shows the profile's banner, as every page does, over an older own one
    banner_ctx = {**_page_banner_context(conn, ""), **({"banner": mine, "banner_image_scope": mine["scope"]} if mine else {})}
    view = label_pages.requested_view(request)
    if view and view != "agenda":
        tasks = [t for t in _filtered_tasks(conn, {"label_name": None}, open_only=False) if t["status"] != "archived"]
        label = {"name": i18n.N_("Home"), "icon": "home", "color": "blue", "tasks_widget": 1}
        return label_pages.scope_board_page(conn, request, _scope_child_names(conn, None), None, label, tasks, "/", banner_ctx, None)
    return secretariat_page.render(
        conn, request, scope_key=None, title=i18n.N_("Home"), icon_name="home", icon_color=None,
        banner_ctx=banner_ctx, page_url="/", header_edit_url=None, view="agenda" if view else "overview",
    )


@router.get("/today")
def today_redirect():
    """important_urgent has since been
        removed outright along with the rest of the Importance/Urgency feature
        -- see src/derived_state.py's module docstring.
    """
    return RedirectResponse(url="/", status_code=302)


def _quick_next_rows(conn, q: str) -> list[dict]:
    from ... import quick_next
    from ..dashboard import widgets

    q = q.strip()
    if q:
        from ... import modules

        return quick_next.from_search(db.search_entities(conn, q=q, types=["task", "event", "contact"], limit=20)) + quick_next.module_rows(modules.search(conn, q))
    today = clock.today()
    config = {"label_name": None}
    tasks = widgets._filtered_tasks(conn, config)
    events = widgets._filtered_events_expanded(conn, config, today, today + timedelta(days=quick_next.CURATED_DAYS))
    return quick_next.curated(today, tasks, events)


@router.get("/quick/next")
def quick_next_rows(request: Request, q: str = "", conn=Depends(get_db)):
    return templates.TemplateResponse("_quick_next_rows.html", {"request": request, "next_rows": _quick_next_rows(conn, q), "q": q.strip()})


@router.get("/quick/add")
def quick_add_form(
    request: Request, default_tab: str = "task", label: str = "", conn=Depends(get_db)
):
    """The header's +. A task or an event takes the rows of its own New window with what comes next beside them; a contact takes
    the same rows without the draft; a tag is the New tag window itself."""
    from ..calendar import _event_edit_context
    from ..contacts import _contact_edit_context, _organisation_items
    from ..labels import new_label_modal
    from ..tasks import _task_context, _task_edit_context
    from ..time_allocations import new_time_context

    if default_tab == "label":
        return new_label_modal(request, conn=conn)
    label = (label or "").strip()
    context = {"active_tab": "dashboard", "default_tab": default_tab if default_tab in ("task", "event", "time", "contact") else "task",
               "prefill_tags": [label] if label else []}
    if default_tab == "contact":
        return templates.TemplateResponse("quick_add.html", {
            "request": request, **_contact_edit_context(conn, None), **context, "contact": None, "organisation_items": _organisation_items(conn, "")})
    return templates.TemplateResponse("quick_add.html", {
        **_task_context(request), **_task_edit_context(conn, None), **_event_edit_context(conn, "", None, None), **new_time_context(), **context,
        "task": None, "event": None, "next_rows": _quick_next_rows(conn, ""), "q": "",
        "default_reminders": app_defaults.event_reminders(conn), "linked_tasks": [], "linked_events": []})


from .. import welcome as _welcome  # noqa: E402  (the first-run guide lives beside Home)

router.include_router(_welcome.router)
