"""Universal command surface -- 1.2 side work. Step 1 built the query
layer; this router exposes it: a JSON API the shared picker overlay
(static/command_palette.js) calls in every one of its invocation modes, plus
a standalone `/search` page for the "no JS yet, or you just want a URL to
bookmark" case.

Two invocation shapes share one endpoint (`GET /api/search`):

  - **Global mode** -- `q`/`types`/`labels` only, no `for_task`/`for_event`.
    Used by Ctrl-K and `/search`. Returns free-standing results the caller
    navigates to.
  - **Relation-picker mode** -- `for_task=<uid>` or `for_event=<uid>` (never
    both). This is the implicit-filter case the command-surface spec
    describes: the caller only wants candidates that (a) are the other
    type, (b) share at least one label with the source object -- the
    app's one relation rule, `_shares_label` in routers/tasks.py/
    calendar.py -- and (c) aren't already linked. Replaces the old
    `linkable_events`/`linkable_tasks` context lists that routers/tasks.py
    and routers/calendar.py used to precompute and hand the template a
    full `<select>` pool for; the picker now asks for exactly the page of
    candidates it needs, filtered server-side the same way.
"""

from __future__ import annotations
from .. import i18n

from typing import Annotated, Optional

from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from .. import db, modules, search_index
from ..deps import get_db, templates

router = APIRouter(tags=["search"])

_STATIC_PAGES = [
    {"title": "Dashboard", "url": "/", "subtitle": i18n.N_("Home")},
    {"title": "Calendar", "url": "/calendar", "subtitle": ""},
    {"title": i18n.N_("Tasks"), "url": "/tasks", "subtitle": ""},
    {"title": "Contacts", "url": "/contacts", "subtitle": ""},
    {"title": "Settings", "url": "/settings", "subtitle": ""},
]

_GLOBAL_SEARCH_TYPES = ["task", "event", "contact"]


def _matching_pages(conn, q: str, limit: int = 5) -> list[dict]:
    pages = list(_STATIC_PAGES)
    for group in db.list_groups(conn):
        pages.append({"title": group["name"], "url": f"/groups/{group['name']}", "subtitle": "Group"})
    if not q:
        return pages[:limit]
    q_lower = q.lower()
    return [p for p in pages if q_lower in p["title"].lower()][:limit]


def _notebook_pages(conn, q: str, limit: int = 5) -> list[dict]:
    """Notes matching the query by full text and notebook folders by name, as plain navigation results."""
    if not q:
        return []
    q_lower = q.lower()
    notes = [{"title": d["title"] or "Untitled", "url": f"/notebook/{d['uid']}", "subtitle": "Note"}
             for d in search_index.search_notes(conn, q, limit)]
    folders = db.list_notebook_folders(conn)
    named = [f for kind in ("spaces",) for f in folders[kind] if f.get("kind") != "unfiled" and q_lower in f["name"].lower()]
    found = [{"title": f["name"], "url": f"/notebook/folder?kind=space&name={quote(f['name'])}", "subtitle": "Notebook folder"} for f in named]
    return notes + found[:limit]


def _page_result(page: dict) -> dict:
    return {"type": "page", "uid": page["url"], "url": page["url"], "title": page["title"], "subtitle": page["subtitle"], "tags": [], "status": None, "date": None}


def _picker_result(row: dict) -> dict:
    entity = row["entity"]
    date = None
    if row["type"] == "task":
        date = entity.get("due_at")
    elif row["type"] == "event":
        date = entity.get("start_at")
    return {
        "type": row["type"],
        "uid": row["uid"],
        "title": row["title"],
        "subtitle": row["subtitle"],
        "tags": row["tags"],
        "status": entity.get("status") if row["type"] == "task" else None,
        "date": date,
    }


@router.get("/api/search")
def api_search(
    q: str = "",
    types: Annotated[Optional[list[str]], Query()] = None,
    labels: Annotated[Optional[list[str]], Query()] = None,
    for_task: str = "",
    for_event: str = "",
    limit: int = 20,
    conn=Depends(get_db),
):
    context_title: str | None = None
    exclude_uids: dict[str, set[str]] | None = None
    effective_types = types or _GLOBAL_SEARCH_TYPES
    effective_labels = labels or None

    if for_task and for_event:
        return JSONResponse({"results": [], "context": None, "error": "for_task and for_event are mutually exclusive"}, status_code=400)

    if for_task:
        task = db.get_task(conn, for_task)
        if task is None:
            return JSONResponse({"results": [], "context": None})
        context_title = task["title"]
        effective_types = ["event"]
        effective_labels = task.get("tags") or []
        if not effective_labels:
            # No labels -> the shared-label rule can never match anything;
            # short-circuit rather than run a query that's guaranteed empty
            # (same "Add a label to relate" case the old template branch
            # handled -- see _task_relations.html's has_labels check).
            return JSONResponse({"results": [], "context": context_title, "no_labels": True})
        already = {e["uid"] for e in db.related_events_for_task(conn, for_task)}
        exclude_uids = {"event": already}
    elif for_event:
        event = db.get_event(conn, for_event)
        if event is None:
            return JSONResponse({"results": [], "context": None})
        context_title = event["title"]
        effective_types = ["task"]
        effective_labels = event.get("tags") or []
        if not effective_labels:
            return JSONResponse({"results": [], "context": context_title, "no_labels": True})
        already = {t["uid"] for t in db.related_tasks_for_event(conn, for_event)}
        exclude_uids = {"task": already}

    results = db.search_entities(
        conn,
        q=q or None,
        types=effective_types,
        labels=effective_labels,
        exclude_uids=exclude_uids,
        exclude_past_events=not q and not for_task and not for_event,
        limit=limit,
    )
    picked = [_picker_result(r) for r in results]
    if not for_task and not for_event and not types:
        # Global mode only, and only when the caller hasn't already
        # narrowed to specific entity types (relation-picker mode always
        # does; a caller that explicitly asked for just tasks/events/
        # contacts gets exactly that, no pages mixed in) -- a page isn't
        # linkable to anything, and a type-filtered request has already
        # said it doesn't want anything outside that filter.
        picked.extend(_page_result(p) for p in _matching_pages(conn, q) + _notebook_pages(conn, q))
        if q:
            picked.extend(_page_result({"url": r["url"], "title": r["title"], "subtitle": r.get("subtitle", "")}) for r in modules.search(conn, q))
    return JSONResponse({"results": picked, "context": context_title})


@router.get("/search")
def search_page(request: Request, q: str = "", type: str = "", conn=Depends(get_db)):
    # Server-rendered first page (works with no JS, bookmarkable); once
    # loaded, command_palette.js takes over live filtering against
    # /api/search the same way Ctrl-K does, so this page and the overlay
    # share one client-side implementation instead of two. `types=` matches
    # /api/search's own global-mode default (_GLOBAL_SEARCH_TYPES).
    type = type if type in _GLOBAL_SEARCH_TYPES else ""
    results = db.search_entities(conn, q=q or None, types=[type] if type else _GLOBAL_SEARCH_TYPES, limit=40) if q else []
    return templates.TemplateResponse(
        "search.html",
        {
            "request": request,
            "q": q,
            "type": type,
            "results": [_picker_result(r) for r in results],
            "active_tab": "search",
        },
    )
