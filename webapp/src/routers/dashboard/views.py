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
from ... import clock, db, derived_state, habit_view, recurrence_expand, user_profile
from ...deps import EDIT_MODE_KEY, PAGE_HEADER_BANNER_SCOPE, get_db, templates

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
    return {
        "banner": db.get_page_banner(conn, PAGE_HEADER_BANNER_SCOPE),
        "has_own_banner": False,
        "banner_scope": scope,
        "banner_image_scope": PAGE_HEADER_BANNER_SCOPE,
    }


@router.get("/")
def dashboard_view(request: Request, conn=Depends(get_db)):
    """Home: always the Secretariat, with its Agenda and Board views."""
    from .. import label_pages, secretariat_page, welcome

    if "text/html" in request.headers.get("accept", "") and welcome.first_visit(conn):
        return RedirectResponse("/welcome", status_code=303)
    banner_ctx = _page_banner_context(conn, "")
    mine = db.get_page_banner(conn, user_profile.BANNER_SCOPE)
    if mine:  # the profile's banner sits behind the user's picture in Home's top bar
        banner_ctx.update(banner=mine, banner_image_scope=user_profile.BANNER_SCOPE)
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
    request: Request, default_tab: str = "task", scope: str = "", label: str = "", focus: str = "", conn=Depends(get_db)
):
    from ..labels import COLORS, LABEL_ICON_GROUPS
    from ..tasks import STATUS_ITEMS, STATUSES

    if default_tab not in ("task", "event", "contact", "label"):
        default_tab = "task"

    tag_names = db.list_tag_names_in_use(conn)
    if scope:
        allowed = db.label_selector_scope(conn, scope)
        if allowed is not None:
            tag_names = allowed
    label = (label or "").strip()
    if label and label not in tag_names:
        tag_names = sorted(tag_names + [label], key=str.lower)
    return templates.TemplateResponse(
        "quick_add.html",
        {
            "request": request,
            "active_tab": "dashboard",
            "next_rows": _quick_next_rows(conn, ""),
            "focus_search": focus == "search",
            "q": "",
            "default_tab": default_tab,
            # Task-side context -- the shared field-grid partial
            # (_task_form_fields.html) needs the same items new_task_form
            # passes; task is None, so the edit-only branches don't render.
            # (Importance/Urgency have no items here anymore -- side work,
            # post-1.1, both are computed, not manually set.)
            "task": None,
            "statuses": STATUSES,
            "status_items": STATUS_ITEMS,
            "tag_names": tag_names,
            "tag_name_items": [{"uid": n, "name": n} for n in tag_names],
            "prefill_tags": [label] if label else [],
            **db.project_picker_context(conn),
            "today": clock.today().isoformat(),
            # Event-side context -- same union new_event_form passes, all
            # blank so the event form starts empty.
            "event": None,
            "prefill_start": None,
            "prefill_end": None,
            "prefill_all_day": False,
            "holiday_calendar_names": db.list_holiday_calendar_names(conn),
            # Contact-side context -- same union new_contact_form
            # (routers/contacts.py) passes; contact is None, so the
            # edit-only branches (remove-photo checkbox) don't render.
            "contact": None,
            "phone_types": db.CONTACT_PHONE_TYPES,
            "email_types": db.CONTACT_EMAIL_TYPES,
            "website_types": db.CONTACT_WEBSITE_TYPES,
            "address_types": db.CONTACT_ADDRESS_TYPES,
            "social_types": db.CONTACT_SOCIAL_TYPES,
            # Label-side context -- same union new_label_modal
            # (routers/labels.py) passes; l is None, so the edit-only
            # banner branch doesn't render and role starts "none" (a
            # brand-new label is always a plain label until Role is
            # changed client-side).
            "l": None,
            "colors": COLORS,
            "icon_groups": LABEL_ICON_GROUPS,  # nav icons reserved (UI audit L3)
            "role": "none",
            "group_options": [g["name"] for g in db.list_groups(conn)],
        },
    )


from .. import welcome as _welcome  # noqa: E402  (the first-run guide lives beside Home)

router.include_router(_welcome.router)
