"""The settings pages of Documents, Atlas and Captures (Settings > Modules) and of Feeds (Settings > Core). The values come from
settings_apps.py; the choices of a new document are saved by texign.settings, the ones of a new feed by feeds.new_defaults."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request, UploadFile
from fastapi.responses import RedirectResponse, Response

from .. import feeds, settings_apps
from ..deps import get_db, templates
from ..texign import settings as texign_settings

documents_router = APIRouter(prefix="/settings/documents", tags=["settings"])
atlas_router = APIRouter(prefix="/settings/atlas", tags=["settings"])
captures_router = APIRouter(prefix="/settings/captures", tags=["settings"])
feeds_router = APIRouter(prefix="/settings/feeds", tags=["settings"])

_CRUMBS = [{"url": "/settings", "name": "Settings"}]


def _page(request: Request, template: str, tab: str, title: str, **values):
    return templates.TemplateResponse(template, {"request": request, "active_tab": tab, "crumbs": _CRUMBS, "title": title, **values})


def _back(url: str, note: str = "", error: str = "") -> RedirectResponse:
    query = f"?error={quote(error)}" if error else (f"?note={quote(note)}" if note else "")
    return RedirectResponse(url + query, status_code=303)


@documents_router.get("")
def documents_page(request: Request, conn=Depends(get_db)):
    return _page(request, "settings_documents.html", "settings_documents", "Documents", s=settings_apps.documents(conn))


@documents_router.post("")
async def save_documents(request: Request, conn=Depends(get_db)):
    form = await request.form()
    try:
        texign_settings.update(conn, {k: str(form.get(k)) for k in texign_settings.DEFAULTS if form.get(k)})
    except ValueError as exc:
        return _back("/settings/documents", error=str(exc))
    return _back("/settings/documents")


@atlas_router.get("")
def atlas_page(request: Request, conn=Depends(get_db)):
    return _page(request, "settings_atlas.html", "settings_atlas", "Atlas", s=settings_apps.atlas(conn))


@captures_router.get("")
def captures_page(request: Request, conn=Depends(get_db)):
    return _page(request, "settings_captures.html", "settings_captures", "Captures", s=settings_apps.captures(conn, request.app.state.settings.db_path))


@feeds_router.get("")
def feeds_page(request: Request, conn=Depends(get_db)):
    return _page(request, "settings_feeds.html", "settings_feeds", "Feeds", s=settings_apps.feeds(conn))


@feeds_router.post("/new")
def save_feed_defaults(keep_limit: str = Form(""), importance: str = Form(""), conn=Depends(get_db)):
    fields: dict = {}
    if keep_limit:
        fields["keep_limit"] = int(keep_limit) if keep_limit.isdigit() else keep_limit
    if importance:
        fields["importance"] = importance
    try:
        feeds.set_new_defaults(conn, fields)
    except feeds.FeedsError as exc:
        return _back("/settings/feeds", error=str(exc))
    return _back("/settings/feeds")


@feeds_router.get("/import")
def import_window(request: Request):
    return templates.TemplateResponse("settings_feeds_import_modal.html", {"request": request, "active_tab": "settings_feeds"})


@feeds_router.post("/import")
async def import_opml(file: UploadFile, conn=Depends(get_db)):
    data = await file.read()
    if not data:
        return _back("/settings/feeds", error="Choose an OPML file first")
    try:
        done = feeds.import_opml(conn, data)
    except feeds.FeedsError as exc:
        return _back("/settings/feeds", error=str(exc))
    skipped = len(done["skipped"])
    note = f"{done['added']} feed{'s' if done['added'] != 1 else ''} added" + (f", {skipped} skipped" if skipped else "")
    return _back("/settings/feeds", note=note)


@feeds_router.get("/export.opml")
def export_opml(conn=Depends(get_db)):
    return Response(feeds.export_opml(conn), media_type="text/x-opml", headers={"Content-Disposition": 'attachment; filename="curodav-feeds.opml"'})
