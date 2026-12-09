"""Settings: Published Lists -- share a filtered subset of your data via a
unique link.

A List has one of three visibility states:

  - `private` (default) -- a saved filter with no link; nothing outside the
    app can read it.
  - `public` -- a standalone, unguessable link (`GET /public/lists/{token}.ics`
    or `.vcf`, routers/public_lists.py) that serves a live read-only feed with
    no login, built on request from the label filter. Calendar apps subscribe
    to it.
  - `archived` -- paused. The link stops serving, but the List's definition
    (name, filter, and its `public_token` if it had one) stays so
    re-activating it later needs no reconfiguring.

Until 5.4.1 a List was also pushed into a Radicale collection; Radicale is
gone (Curodav Mini syncs the calendar and contacts to Android). The
`radicale_collection_path` column stays only as the List's unique slug.
"""

from __future__ import annotations
from .. import i18n

import re
import uuid

from fastapi import APIRouter, Depends, Form, Header, Request
from fastapi.responses import RedirectResponse

from .. import clock, db
from ..deps import get_db, respond, templates, validation_response
from ..published_lists import new_public_token

router = APIRouter(prefix="/published-lists", tags=["published-lists"])

ENTITY_TYPES = ["task", "event", "contact"]
ENTITY_LABELS = {"task": i18n.N_("Tasks"), "event": "Events", "contact": "Contacts"}
VISIBILITIES = ["private", "public", "archived"]
CONTACT_NAME_FIELDS = ("full_name", "pseudonym")
_PUBLIC_FEED_EXT = {"task": "ics", "event": "ics", "contact": "vcf"}

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _now() -> str:
    return clock.now().isoformat()


def _slugify(name: str) -> str:
    slug = _SLUG_RE.sub("-", (name or "").strip().lower()).strip("-")
    return slug or "list"


def _unique_collection_path(conn, name: str, existing_id: str | None = None) -> str:
    """`published-{slug}`, unique among Lists (the column is UNIQUE).
    Appends -2/-3/... on a slug collision with a *different* List (editing
    a List's own name keeps its own slug, handled by the caller passing
    `existing_id`)."""
    base = f"published-{_slugify(name)}"
    candidate = base
    n = 2
    taken = {
        row["radicale_collection_path"]
        for row in db.list_published_lists(conn)
        if row["id"] != existing_id
    }
    while candidate in taken:
        candidate = f"{base}-{n}"
        n += 1
    return candidate


def _filter_from_form(labels: list[str], exclude_labels: list[str] | None = None) -> dict:
    """Simple filter: items matching ANY selected label, minus anything
        carrying any of the excluded labels. `none` key is only set when there's
        something to exclude, matching `all_names`/`any_names`'s existing
        "empty list, not an empty-but-present key" convention for the
        unused groups.
    """
    result: dict[str, list[str]] = {"any": [n for n in labels if n]}
    excluded = [n for n in (exclude_labels or []) if n]
    if excluded:
        result["none"] = excluded
    return result


def _public_feed_url(request: Request, row: dict) -> str | None:
    """The standalone public link for a `visibility == "public"` row, or
    None otherwise. Built off the request's own base URL; the feed is
    served by this app directly."""
    if row.get("visibility") != "public" or not row.get("public_token"):
        return None
    ext = _PUBLIC_FEED_EXT[row["entity_type"]]
    return str(request.base_url).rstrip("/") + f"/public/lists/{row['public_token']}.{ext}"


@router.get("")
def list_index(request: Request, conn=Depends(get_db)):
    lists = db.list_published_lists(conn)
    for row in lists:
        row["public_url"] = _public_feed_url(request, row)
        # Convert label_filter to simple label lists for display
        if "label_filter" in row and isinstance(row["label_filter"], dict):
            row["filter_labels"] = row["label_filter"].get("any", [])
            row["exclude_filter_labels"] = row["label_filter"].get("none", [])
        else:
            row["filter_labels"] = []
            row["exclude_filter_labels"] = []
    return templates.TemplateResponse(
        "published_lists.html",
        {
            "request": request,
            "active_tab": "published_lists",
            "crumbs": [{"url": "/settings", "name": "Settings"}],
            "title": "Published Lists",
            "lists": lists,
            "all_labels": db.list_all_label_names(conn),
            "entity_types": ENTITY_TYPES,
            "entity_labels": ENTITY_LABELS,
            "visibilities": VISIBILITIES,
        },
    )


@router.get("/new")
def new_list_modal(request: Request, conn=Depends(get_db)):
    """Modal entry point for creating a new published list."""
    labels = db.list_all_label_names(conn)
    return templates.TemplateResponse(
        "published_list_create_modal.html",
        {
            "request": request,
            "all_labels": labels,
            "entity_types": ENTITY_TYPES,
            "entity_labels": ENTITY_LABELS,
        },
    )


@router.post("/create")
def create_list(
    name: str = Form(...),
    entity_type: str = Form(...),
    labels: list[str] = Form([]),
    exclude_labels: list[str] = Form([]),
    visibility: str = Form("private"),
    contact_name_field: str = Form("full_name"),
    x_requested_with: str | None = Header(default=None),
    conn=Depends(get_db),
):
    name = (name or "").strip()
    if not name or entity_type not in ENTITY_TYPES:
        return validation_response({"field": "name", "message": "A list needs a name and a type"}, _fetch(x_requested_with), "/published-lists")
    if visibility not in VISIBILITIES:
        visibility = "private"
    list_id = uuid.uuid4().hex
    collection_path = _unique_collection_path(conn, name)
    row = {
        "id": list_id,
        "name": name,
        "entity_type": entity_type,
        "label_filter": _filter_from_form(labels, exclude_labels),
        "radicale_collection_path": collection_path,
        "sync_direction": "read_only",
        "created_at": _now(),
        "visibility": visibility if visibility != "archived" else "private",
        "public_token": new_public_token() if visibility == "public" else None,
        "contact_name_field": contact_name_field if contact_name_field in CONTACT_NAME_FIELDS else "full_name",
    }
    db.upsert_published_list(conn, row)
    return respond(_fetch(x_requested_with), "/published-lists", status_code=201, **_list_addresses(list_id))


def _fetch(x_requested_with):
    return x_requested_with if isinstance(x_requested_with, str) else None


def _list_addresses(list_id: str) -> dict:
    """Where a list's view saves and reopens (rules/modals-and-inputs.md)."""
    return {"uid": list_id, "save_url": f"/published-lists/{list_id}/update", "view_url": f"/published-lists/{list_id}/edit"}


@router.get("/{list_id}/edit")
def edit_list_modal(list_id: str, request: Request, conn=Depends(get_db)):
    """Modal entry point for editing an existing List -- reuses the create
    modal template (`editing` in context switches its Name/Visibility/
    Labels fields to pre-filled and its form action to `update_list`
    below). Type is not editable here -- see that template's own header
    comment for why -- so entity_types/entity_labels are still passed
    only for the read-only pill it renders instead of a picker."""
    existing = db.get_published_list(conn, list_id)
    if existing is None:
        return RedirectResponse(url="/published-lists", status_code=303)
    label_filter = existing.get("label_filter")
    selected_labels = label_filter.get("any", []) if isinstance(label_filter, dict) else []
    selected_exclude_labels = label_filter.get("none", []) if isinstance(label_filter, dict) else []
    return templates.TemplateResponse(
        "published_list_create_modal.html",
        {
            "request": request,
            "all_labels": db.list_all_label_names(conn),
            "entity_types": ENTITY_TYPES,
            "entity_labels": ENTITY_LABELS,
            "editing": existing,
            "selected_labels": selected_labels,
            "selected_exclude_labels": selected_exclude_labels,
        },
    )


@router.post("/{list_id}/update")
def update_list(
    list_id: str,
    name: str = Form(...),
    labels: list[str] = Form([]),
    exclude_labels: list[str] = Form([]),
    visibility: str = Form("private"),
    contact_name_field: str = Form("full_name"),
    x_requested_with: str | None = Header(default=None),
    conn=Depends(get_db),
):
    """Save edits to an existing List -- Name, label filter, and
    Visibility (Type is fixed once created; the edit form never submits
    one). A rename re-derives the List's slug. Visibility changes go
    through `set_visibility` so the token logic lives in one place."""
    existing = db.get_published_list(conn, list_id)
    if existing is None:
        return RedirectResponse(url="/published-lists", status_code=303)

    name = (name or "").strip()
    if not name:
        return validation_response({"field": "name", "message": "A list needs a name"}, _fetch(x_requested_with), "/published-lists")
    if visibility not in VISIBILITIES:
        visibility = "private"

    new_collection_path = _unique_collection_path(conn, name, existing_id=list_id)

    row = dict(existing)
    row["name"] = name
    row["label_filter"] = _filter_from_form(labels, exclude_labels)
    row["radicale_collection_path"] = new_collection_path
    if contact_name_field in CONTACT_NAME_FIELDS:
        row["contact_name_field"] = contact_name_field
    db.upsert_published_list(conn, row)

    if visibility != (existing.get("visibility") or "private"):
        set_visibility(list_id, visibility=visibility, conn=conn)

    return respond(_fetch(x_requested_with), "/published-lists", **_list_addresses(list_id))


@router.post("/{list_id}/visibility")
def set_visibility(
    list_id: str,
    visibility: str = Form(...),
    conn=Depends(get_db),
):
    """Change a List's visibility (private/public/archived, see the
    module docstring). Going public mints the link's token once."""
    existing = db.get_published_list(conn, list_id)
    if existing is None or visibility not in VISIBILITIES:
        return RedirectResponse(url="/published-lists", status_code=303)

    public_token = None
    if visibility == "public" and not existing.get("public_token"):
        public_token = new_public_token()
    db.set_published_list_visibility(conn, list_id, visibility, public_token)

    return RedirectResponse(url="/published-lists", status_code=303)


@router.post("/{list_id}/delete")
def delete_list(list_id: str, conn=Depends(get_db)):
    """Permanently delete a published list; its link stops at once."""
    if db.get_published_list(conn, list_id) is not None:
        db.delete_published_list(conn, list_id)
    return RedirectResponse(url="/published-lists", status_code=303)