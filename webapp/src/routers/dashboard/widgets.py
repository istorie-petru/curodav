"""Widget renderers and the filters they share.

Part of the package whose __init__ re-exports every name.
"""

from __future__ import annotations
from ... import i18n

import calendar as py_calendar
import uuid
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from ... import clock, db, derived_state, habit_view, recurrence_expand
from ...deps import EDIT_MODE_KEY, PAGE_HEADER_BANNER_SCOPE, get_db, templates

def _now() -> str:
    return clock.now().isoformat()


def _hours_between(start_at: str | None, end_at: str | None) -> float:
    """Local copy of db._hours_between's trivial duration math -- same
    "not worth exposing db's private helper across module boundaries for
    one two-line calculation" reasoning routers/today.py's own copy used
    (that module is retired -- 1.9 side work, "Today folded into the
    Dashboard" -- this is where the calculation now lives)."""
    if not start_at or not end_at:
        return 0.0
    try:
        start = datetime.fromisoformat(start_at)
        end = datetime.fromisoformat(end_at)
    except ValueError:
        return 0.0
    return max((end - start).total_seconds() / 3600.0, 0.0)


def _tags_list(tags: str) -> list[str]:
    return [t.strip() for t in tags.split(",") if t.strip()]


def _combine_tags(tags: str, tags_labels: list[str]) -> str:
    """-- the widget builder/
        Filters form's Labels field is now a chip multiselect (checkboxes
        named `tags_labels`, one per known label name -- see
        _widget_list_multiselect.html's reuse in _widget_builder_fields.html/
        _widget_edit_form.html) instead of a free-text `tags` input. Rather
        than reshape `_config_from_form`/`_tags_list`'s str-in contract (which
        every caller below still posts, including any stale/no-JS form and
        every existing test that calls add_widget/edit_widget directly with
        tags="a, b"), this folds the two sources back into that same
        comma-separated string before _config_from_form ever sees it -- the
        stored config["tags"] shape is completely unchanged. `tags` stays
        first so a hidden carry-forward value (e.g. _widget_edit_form.html's
        hidden `tags` field for a Project-filter uid that isn't a pickable
        label) keeps its relative position; duplicates are harmless, dedup
        already happens in _config_from_form's project_uid append and
        _passes_filters treats tags as a set. `tags_labels` is defensively
        coerced to a list -- every test in this suite that predates this
        field calls add_widget/edit_widget/preview_widget as a plain Python
        function (bypassing FastAPI's request parsing) without passing it, so
        the parameter's own `Form([])` default -- a FastAPI marker object, not
        an actual empty list, outside of real request handling -- would
        otherwise blow up every one of those pre-existing calls.
    """
    if not isinstance(tags_labels, list):
        tags_labels = []
    parts = _tags_list(tags) if tags else []
    parts.extend(t.strip() for t in tags_labels if t and t.strip())
    return ",".join(parts)


def _with_project(conn, tags: str, project, project_field) -> str:
    """The task/event forms' Project dropdown folded into the same comma-separated `tags` string
        _combine_tags produces, via db.apply_project_choice. Only applied when
        the form actually carried the dropdown (`project_field` == "1"), so
        every other writer (inline edits, bulk actions, quick capture, tests
        calling the route directly) keeps its tags exactly as posted. The
        isinstance guards cover direct calls, where an unset param is still
        FastAPI's Form marker object.
    """
    if not (isinstance(project_field, str) and project_field == "1"):
        return tags
    project = project if isinstance(project, str) else ""
    return ",".join(db.apply_project_choice(conn, _tags_list(tags) if tags else [], project))


def _greeting_for_hour(hour: int, display_name: str | None = None) -> str:
    """Time-of-day greeting.
        Takes the hour as a plain int rather than reading
        `clock.local_now()` itself so it's directly testable with fixed hour
        values, no time-freezing needed -- same "compute from an explicit
        param, not a hidden clock read" shape `_render_mini_month_calendar`'s
        `nav` param already uses for its own "what month" question. The real
        caller (dashboard_view below) passes `clock.local_now().hour` -- local
        server time, the same convention `clock.today()` already uses
        everywhere else in this app for "today" (no separate timezone
        handling introduced here).
    """
    if hour < 12:
        base = "Good morning"
    elif hour < 18:
        base = "Good afternoon"
    else:
        base = "Good evening"
    return f"{base}, {display_name}" if display_name else base


# --------------------------------------------------------------------- #
# Filtering -- shared by every widget type that reads tasks/events.
# --------------------------------------------------------------------- #


def _scope_child_names(conn, label_name: str | None) -> set[str] | None:
    """`None` means "no scope restriction" (Home, unscoped) -- NOT "matches
        nothing"; see `_passes_scope` below, the only thing that should ever
        interpret this return value.
    """
    if not label_name:
        return None
    group = db.group_from_page_key(label_name)
    if group is not None:
        return set(db.group_member_names(conn, group))
    return {label_name}


def _passes_scope(item_tags: list[str] | None, scope_names: set[str] | None) -> bool:
    """The hard top-level page-scope check every item-listing widget now
        goes through (`_filtered_tasks`/`_filtered_events`/`_render_contact_
        list`/`_render_habit_checkin`) -- `scope_names` is `_scope_child_names`'s
        return value, resolved once per call from `config["label_name"]`.
        `None` (Home, unscoped) always passes; otherwise an item must carry at
        least one of `scope_names`' tags.
    """
    if scope_names is None:
        return True
    return bool(set(item_tags or []) & scope_names)


def _effective_tags_filter(config: dict) -> list[str]:
    """A widget's own OPTIONAL extra tag narrowing -- just `config["tags"]`
        now. No longer takes `conn` -- nothing here touches the
        database anymore.
    """
    return list(config.get("tags") or [])


def _passes_filters(item_tags: list[str], tags_filter: list[str]) -> bool:
    """Phase 1 dropped `task_lists`/
        `calendars` -- the project/space/list filters below used to resolve
        through a task's/event's collection membership (`list_path`/
        `calendar_path`, both gone -- see db.py's Phase 1 comments), so only
        the tags filter still applies here. Project/space filtering returns
        in Phase 2/3 as a label filter once object_labels is backfilled and
        routers/labels.py exists; any `project_uid`/`group_uid`/`list_uids`
        already saved in an old widget's config is now silently ignored
        rather than excluding everything. `tags_filter` is `_effective_tags_
        filter`'s return value, computed once per `_filtered_tasks`/`_filtered_events` call
        rather than per item.

        NO_LABEL_SENTINEL is an OR'd-in alternative match, not a
        real tag: an item passes if it has no tags at all AND the sentinel is
        selected, *or* it shares a real tag with whatever else is selected --
        same "matches any selected option" semantics multi-select filtering
        already has elsewhere, just with "no label" as one more option instead
        of a separate exclusive mode. Selecting only "No label" (real_tags
        empty) means only unlabeled items pass.
    """
    from .views import NO_LABEL_SENTINEL
    if not tags_filter:
        return True
    item_tags_set = set(item_tags or [])
    real_tags = set(tags_filter) - {NO_LABEL_SENTINEL}
    if NO_LABEL_SENTINEL in tags_filter and not item_tags_set:
        return True
    return bool(real_tags and (item_tags_set & real_tags))


def _agenda_with_grace(conn, config: dict, predicate) -> list[dict]:
    """`_filtered_tasks(conn, config)` (open_only=True) plus any task that
    would otherwise have just been excluded for being done/archived, but
    was completed within the last `TASK_GRACE_MINUTES` and still passes
    `predicate` (the same due-date/window test the open-task list already
    applies) -- so a task checked off from an Agenda widget row (Overdue,
    or the flat Tasks list in every Range) stays in that same list, shown
    checked and struck through, instead of disappearing the instant the
    widget re-fetches. Deliberately local to the Agenda widget's own task
    lists (see TASK_GRACE_MINUTES' own comment) rather than folded into
    `_filtered_tasks` itself."""
    from .views import TASK_GRACE_MINUTES
    open_tasks = _filtered_tasks(conn, config)
    cutoff_iso = (clock.now() - timedelta(minutes=TASK_GRACE_MINUTES)).isoformat()
    done_recent = [
        t for t in _filtered_tasks(conn, config, open_only=False)
        if t["status"] in ("done", "archived") and t.get("completed_at") and t["completed_at"] >= cutoff_iso
    ]
    return [t for t in (open_tasks + done_recent) if predicate(t)]


def _filtered_tasks(conn, config: dict, open_only: bool = True) -> list[dict]:
    tags_filter = _effective_tags_filter(config)
    scope_names = _scope_child_names(conn, config.get("label_name"))
    tasks = db.list_tasks(conn)
    out = []
    for t in tasks:
        if open_only and t["status"] in ("done", "archived"):
            continue
        if not _passes_scope(t.get("tags"), scope_names):
            continue
        if not _passes_filters(t.get("tags"), tags_filter):
            continue
        out.append(t)
    return out


def _filtered_events(conn, config: dict, start: str | None = None, end: str | None = None) -> list[dict]:
    tags_filter = _effective_tags_filter(config)
    scope_names = _scope_child_names(conn, config.get("label_name"))
    events = db.list_events(conn, start=start, end=end)
    out = []
    for e in events:
        if not _passes_scope(e.get("tags"), scope_names):
            continue
        if not _passes_filters(e.get("tags"), tags_filter):
            continue
        out.append(e)
    return out


def _filtered_events_expanded(conn, config: dict, window_start: date, window_end: date) -> list[dict]:
    """Same pool `_filtered_events` returns, but with every recurring row
    expanded into its real occurrences inside [window_start, window_end]
    first (routers/calendar.py's month/week/day views already do this via
    `recurrence_expand.expand_events` -- the Agenda widget never did, so a
    recurring event only ever showed up on the literal day its master row
    happened to be created on, then vanished from Today/This week/All
    upcoming forever after that one date passed. `db.list_events`'s own
    bounds clause already lets every recurring master row through
    regardless of `start`/`end` -- see its own docstring -- so the pool
    passed to `expand_events` here already has every candidate recurring
    row in it; this just turns each one into 0+ real occurrence rows dated
    inside the window instead of leaving it as its own unexpanded anchor)."""
    events = _filtered_events(conn, config)
    expanded = recurrence_expand.expand_events(
        events,
        window_start,
        window_end,
        db.list_holidays_by_calendar(conn),
        db.list_event_occurrence_overrides_by_master(conn),
    )
    return db.annotate_item_colors(conn, expanded)






def _agenda_habits(conn, config: dict, show: set[str]) -> list[dict]:
    """Habits H7: today's still-to-do build habits for the Agenda widget
    (habit_view.habit_items rows, page-scoped like every item widget)."""
    if "habits" not in show:
        return []
    scope_names = _scope_child_names(conn, config.get("label_name"))
    return [
        h for h in habit_view.habit_items(conn)
        if h["due_today"] and not h["is_avoid"] and _passes_scope(h["tags"], scope_names)
    ]




def _render_at_a_glance(conn, config: dict, nav: dict | None = None) -> dict:
    """At-a-glance stats strip --
        counts over the exact same open-tasks pool `_render_overdue_tasks`/
        `_render_today_agenda`/`_render_weekly_overview` already query (via
        `_filtered_tasks`, so this is correctly scoped to a label page now that
        the `_effective_tags_filter` fix applies there too): Overdue, Due
        today, Due this week. Every widget type here renders a *list*; this is
        the one that renders a *number*, so "how am I doing" is answerable in
        under two seconds without reading through any other widget's content.

        Zero counts still render (not hidden/suppressed) -- confirming
        "nothing's overdue" is itself useful information for an at-a-glance
        widget, not an empty state to hide.

        The counts come from src/derived_state.py's shared aggregation service: ONE pass over
        the scoped pool computing every per-state count through `count_by_state`
        -- state names match `count_by_state`'s own keys, so "3 overdue" is a
        real, already-filtered destination, not a number you have to go
        re-derive yourself, and the count and the filter view can never
        disagree.

        Tasks page filter cleanup: `overdue` moved
        from a `date_filter` value to a `status_filter` value.
    """
    tasks = _filtered_tasks(conn, config)
    counts = derived_state.count_by_state(tasks)

    def _tasks_link(param: str | None = None, value: str | None = None) -> str:
        if not param:
            return "/tasks"
        return f"/tasks?{param}={value}"

    return {
        "overdue_count": counts["overdue"],
        "today_count": counts["today"],
        "week_count": counts["this_week"],
        "overdue_link": _tasks_link(),
        "today_link": _tasks_link("date_filter", "today"),
        "week_link": _tasks_link("date_filter", "this_week"),
    }


def _render_mini_month_calendar(conn, config: dict, nav: dict | None = None) -> dict:
    """Small month-at-a-glance -- day numbers and a plain busy/not-busy
    dot, current day highlighted, no drag-create or event chips (that's
    what the real Calendar page is for). Same Monday-first grid math as
    routers/calendar.py's month view (`py_calendar.Calendar
    (firstweekday=0)`), so it reads as the same calendar, just smaller.
    Defaults to half-width  so it
    sits next to Today's Agenda out of the box, but that's just a
    starting point -- each widget's own width is user-editable now, not
    hardcoded per type.

    `nav` (year/month) lets the Dashboard's own ?cal_year=&cal_month=
    query params (dashboard_view below) page this forward/back, same
    prev/next convention routers/calendar.py's month_view already uses --
    plain full-page links, no JS required. Defaults to the real today's
    month when nav is absent (first load, or any other widget type)."""
    from ...deps import WEEK_START_KEY

    week_start = db.get_app_meta(conn, WEEK_START_KEY) or "monday"
    today = clock.today()
    year = (nav or {}).get("year") or today.year
    month = (nav or {}).get("month") or today.month
    cal = py_calendar.Calendar(firstweekday=6 if week_start == "sunday" else 0)
    weeks_raw = cal.monthdatescalendar(year, month)
    month_start = weeks_raw[0][0].isoformat()
    month_end = weeks_raw[-1][-1].isoformat()

    tasks = [t for t in _filtered_tasks(conn, config) if t.get("due_at") and month_start <= t["due_at"][:10] <= month_end]
    events = _filtered_events(conn, config, start=f"{month_start}T00:00:00", end=f"{month_end}T23:59:59")
    busy_days = {t["due_at"][:10] for t in tasks} | {e["start_at"][:10] for e in events if e.get("start_at")}

    today_iso = today.isoformat()
    weeks = [
        [
            {
                "date": d.isoformat(),
                "day": d.day,
                "in_month": d.month == month,
                "is_today": d.isoformat() == today_iso,
                "has_activity": d.isoformat() in busy_days,
            }
            for d in week
        ]
        for week in weeks_raw
    ]
    prev_month, prev_year = (12, year - 1) if month == 1 else (month - 1, year)
    next_month, next_year = (1, year + 1) if month == 12 else (month + 1, year)
    weekday_initials = ["M", "T", "W", "T", "F", "S", "S"]
    if week_start == "sunday":
        weekday_initials = weekday_initials[6:] + weekday_initials[:6]
    return {
        "weeks": weeks,
        "weekday_initials": weekday_initials,
        "month_label": i18n.strftime(date(year, month, 1), "%B %Y"),
        "prev_year": prev_year,
        "prev_month": prev_month,
        "next_year": next_year,
        "next_month": next_month,
    }






def _render_group_members(conn, config: dict, nav: dict | None = None) -> dict:
    """Item 20: redesigns
        the group page's old always-visible "group-labels" toolbar
        (label_detail.html used to render a plain row of pill links
        unconditionally -- "the collapsed sidebar can't expand a group, so
        this is the always-available way in") as a real dashboard widget. Each
        member label/project is now a row card, not a bare pill, showing its
        own related data -- open task count, upcoming event count, and the
        nearest upcoming due date/event start across both -- "in the same
        spirit as the Unscheduled Work mockup" per the item's own wording.

        Auto-scoped to the group page it's seeded on via `config["label_name"]`
        (the normal per-page auto-scope every widget type gets -- see
        `add_widget`/`widget_page_context`); `db.group_from_page_key` recovers
        the group name from that key. Deliberately renders an empty row list
        rather than raising if it's ever placed somewhere that isn't a group
        page (label_name unset, or a plain label's key, which has no group) --
        `_SCOPE_EXCLUDED_TYPES` already keeps the picker from offering it
        there, this is just defense in depth for a manually-forged config.

        Deliberately independent of `_render_spaces_projects`'s own
        `widget_pin` filtering just above -- item 20 wants EVERY member
        visible, the same guarantee the toolbar it replaces gave, not just the
        ones a user has separately opted into showing on Home.
    """
    group = db.group_from_page_key(config.get("label_name"))
    if not group:
        return {"rows": []}
    now = clock.now().isoformat()
    all_tasks = db.list_tasks(conn)
    all_events = db.list_events(conn)
    rows = []
    for name in db.group_member_names(conn, group):
        lbl = db.effective_label_config(conn, name)
        open_tasks = [
            t for t in all_tasks
            if name in (t.get("tags") or []) and t.get("status") not in ("done", "archived")
        ]
        upcoming_events = [
            e for e in all_events
            if name in (e.get("tags") or []) and e.get("start_at") and e["start_at"] >= now
        ]
        due_candidates = [t["due_at"] for t in open_tasks if t.get("due_at")]
        due_candidates += [e["start_at"] for e in upcoming_events]
        rows.append({
            "label": lbl,
            "open_task_count": len(open_tasks),
            "upcoming_event_count": len(upcoming_events),
            "next_due": min(due_candidates) if due_candidates else None,
        })
    return {"rows": rows}








def _render_contact_list(conn, config: dict, nav: dict | None = None) -> dict:
    """Contacts filtered by tags -- tags that match project names in the
        space's group (or any tags explicitly set in config["tags"]). Designed
        for the Space widget grid where contacts are often tagged by project/
        course/organisation name (via the addressbook migration that tags every
        contact in a non-default book with that book's name).

        Phase 2 (label-space rework): `group_uid`/`project_uid` collapsed to
        one `label_name` config key. With `label_name` set to a Space label,
        its child labels' names (db.list_child_labels) are folded in as
        implicit tag filters, same as before. With `label_name` set to a
        plain (non-Space) label, that label itself is the implicit filter --
        a Project page shows contacts tagged with its own label directly,
        the same "direct object_labels membership only" rule every label page
        in this app follows.
    """
    scope_names = _scope_child_names(conn, config.get("label_name"))
    tags_filter = _effective_tags_filter(config)

    contacts = db.list_contacts(conn)
    contacts = [c for c in contacts if _passes_scope(c.get("tags"), scope_names)]

    if tags_filter:
        tags_lower = {t.lower() for t in tags_filter}
        contacts = [
            c for c in contacts
            if any(tag.lower() in tags_lower for tag in (c.get("tags") or []))
        ]
    _raw_limit = config.get("limit")
    limit = int(_raw_limit) if _raw_limit is not None else 8
    if not limit:
        limit = 8
    return {"contacts": contacts[:limit]}


def _render_notebook_list(conn, config: dict, nav: dict | None = None) -> dict:
    """Notebook documents tagged with this page's label/group scope --
        same shape as `_render_contact_list` immediately above (direct
        object_labels membership, no tasks/events involved, same hard-scope-
        then-optional-tags-filter-then-limit pipeline).
    """
    scope_names = _scope_child_names(conn, config.get("label_name"))
    tags_filter = _effective_tags_filter(config)

    documents = db.list_notebook_documents(conn)
    documents = [d for d in documents if _passes_scope(d.get("tags"), scope_names)]

    if tags_filter:
        tags_lower = {t.lower() for t in tags_filter}
        documents = [
            d for d in documents
            if any(tag.lower() in tags_lower for tag in (d.get("tags") or []))
        ]
    _raw_limit = config.get("limit")
    limit = int(_raw_limit) if _raw_limit is not None else 8
    if not limit:
        limit = 8
    # "New note" pre-attaching this page's label (roadmap Phase 3) only
    # makes sense on a plain label's own page, where there's exactly one
    # unambiguous label to attach -- a group page aggregates several
    # member labels (db.group_from_page_key returns non-None), so there's
    # no single correct label to pre-attach there; the widget template
    # omits its own "+ New document" action whenever this is None (Home
    # included, since label_name is None there too).
    label_name = config.get("label_name")
    create_label = label_name if label_name and db.group_from_page_key(label_name) is None else None
    # Already newest-updated-first (db.list_notebook_documents' own
    # ORDER BY) -- the right default for a "recent documents" widget,
    # same as every other list-shaped widget here.
    documents = documents[:limit]
    type_looks = db.notebook_note_type_looks(conn)
    for d in documents:
        look = type_looks.get(d.get("note_type") or "", db.NOTEBOOK_TYPE_LOOK_FALLBACK)
        d["type_icon"] = look["icon"]
        d["type_color"] = look["color"]
    return {"documents": documents, "create_label": create_label}


def _render_habit_checkin(conn, config: dict, nav: dict | None = None) -> dict:
    """Check-off-today for every active habit, right on the Dashboard.
        `target_per_day == 1` habits render as a plain checkbox (the toggle
        endpoint); `target_per_day > 1` ("8 glasses of water") as a count + a
        "+1" button posting the pre-computed `next_value`, so it works as a
        plain no-JS form.
    """
    scope_names = _scope_child_names(conn, config.get("label_name"))
    rows = [h for h in habit_view.habit_items(conn) if _passes_scope(h["tags"], scope_names)]
    todo = [h for h in rows if h["due_today"]]
    rest = [h for h in rows if not h["due_today"]]
    countable = [h for h in rows if not h.get("is_avoid") and not h.get("paused_today")]
    open_count = sum(1 for h in countable if h["due_today"])
    return {
        "rows": todo + rest,
        "todo_count": open_count,
        "total": len(countable),
        "done_count": len(countable) - open_count,
        "all_done": bool(countable) and not open_count,
    }






