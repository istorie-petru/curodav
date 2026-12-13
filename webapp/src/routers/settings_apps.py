"""The settings pages of the PDF engine (Documents and Atlas together) and Captures (Settings > Modules) and of Feeds (Settings > Core). The values come from
settings_apps.py; the choices of a new document are saved by texign.settings, the ones of a new feed by feeds.new_defaults."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse, Response

from .. import feeds, settings_apps
from ..deps import get_db, templates
from ..texign import settings as texign_settings

PDF = "/settings/pdf-engine"
DOCS = PDF + "/documents"
pdf_router = APIRouter(prefix=PDF, tags=["settings"])  # the page and its builds: open while Documents or Atlas is on
documents_router = APIRouter(prefix=PDF, tags=["settings"])  # what only Texign saves
moved_router = APIRouter(tags=["settings"])  # the old Settings > Documents and Settings > Atlas addresses
captures_router = APIRouter(prefix="/settings/captures", tags=["settings"])
feeds_router = APIRouter(prefix="/settings/feeds", tags=["settings"])

_CRUMBS = [{"url": "/settings", "name": "Settings"}]


def _page(request: Request, template: str, tab: str, title: str, **values):
    return templates.TemplateResponse(template, {"request": request, "active_tab": tab, "crumbs": _CRUMBS, "title": title, **values})


def _back(url: str, note: str = "", error: str = "") -> RedirectResponse:
    query = f"?error={quote(error)}" if error else (f"?note={quote(note)}" if note else "")
    return RedirectResponse(url + query, status_code=303)


def _engine_on() -> None:
    from .. import modules

    if not (modules.is_enabled("texign") or modules.is_enabled("atlas")):
        raise HTTPException(404, "Not found")


def _view(request: Request, template: str, **values):
    return templates.TemplateResponse(template, {"request": request, "active_tab": "settings_pdf_engine", "crumbs": _CRUMBS, **values})


def _atlas_on() -> None:
    from .. import modules

    if not modules.is_enabled("atlas"):
        raise HTTPException(404, "Not found")


@pdf_router.get("")
def pdf_engine_page(request: Request, conn=Depends(get_db)):
    """Settings > PDF engine (István 2026-12-12): its own page on the Settings home, in views: Engines (this one), Documents, Themes,
    Maps, Place database and Builds."""
    _engine_on()
    return _view(request, "settings_pdf_engine.html", s=settings_apps.pdf_engine(conn))


@pdf_router.get("/builds")
def pdf_builds_page(request: Request, conn=Depends(get_db)):
    """Every PDF printed and every map built, newest first, with what went wrong."""
    _engine_on()
    from .. import modules

    docs = maps = None
    if modules.is_enabled("texign"):
        from ..texign import page as texign_page

        docs = texign_page.build_rows(conn)
    if modules.is_enabled("atlas"):
        from ..atlas import page as atlas_page

        maps = atlas_page.build_rows(conn)
    return _view(request, "settings_pdf_engine_view.html", view="builds", title="Builds", docs=docs, maps=maps)


@pdf_router.get("/maps")
def pdf_maps_page(request: Request, conn=Depends(get_db)):
    _atlas_on()
    return _view(request, "settings_pdf_engine_maps.html", a=settings_apps.atlas(conn))


@pdf_router.post("/maps/defaults")
async def save_map_defaults(request: Request, conn=Depends(get_db)):
    """One map default from Settings > PDF engine > Maps: a choice (key, value) or a switch (key, on)."""
    _atlas_on()
    from ..atlas import defaults

    form = await request.form()
    key = str(form.get("key") or "")
    current = defaults.load(conn)
    if key not in defaults.BUILT_IN:
        return _back(PDF + "/maps", error="Unknown map default")
    if isinstance(defaults.BUILT_IN[key], bool):
        current[key] = form.get("on") == "1"
    else:
        current[key] = str(form.get("value") or "")
    defaults.save(conn, current)
    return _back(PDF + "/maps")


@pdf_router.get("/places")
def pdf_places_page(request: Request):
    """The place database as a Curodav page (István 2026-12-12); static/atlas/places.js talks to the engine's /api/db calls."""
    _atlas_on()
    from ..atlas import engine

    return _view(request, "settings_pdf_engine_places.html", ready=engine.ready(), mount=engine.MOUNT, install=settings_apps.ATLAS_INSTALL)


@documents_router.get("/documents")
def pdf_documents_page(request: Request, conn=Depends(get_db)):
    return _view(request, "settings_pdf_engine_documents.html", d=settings_apps.documents(conn))


MOVED = {"themes": "/themes", "cover": "/documents/cover", "recipes": "/documents/recipes", "builds": "/builds"}


@moved_router.get("/settings/documents")
@moved_router.get("/settings/atlas")
def moved_page(request: Request):
    return RedirectResponse(PDF + ("/maps" if request.url.path.endswith("atlas") else "/documents"), status_code=303)


@moved_router.get("/settings/documents/{view}")
def moved_view(view: str):
    return RedirectResponse(PDF + MOVED.get(view, ""), status_code=303)


@documents_router.post("/documents")
async def save_documents(request: Request, conn=Depends(get_db)):
    form = await request.form()
    try:
        texign_settings.update(conn, {k: str(form.get(k)) for k in texign_settings.DEFAULTS if form.get(k)})
    except ValueError as exc:
        return _back(DOCS, error=str(exc))
    return _back(DOCS)


@documents_router.post("/kind")
async def save_kind_default(request: Request, conn=Depends(get_db)):
    """A kind's default theme or style, or back to Texign's own for it (Settings > Documents, Each kind starts as)."""
    from ..texign import designer

    form = await request.form()
    kind = str(form.get("kind") or "")
    if kind not in designer.KINDS:
        return _back(DOCS, error="Unknown kind")
    if form.get("reset"):
        designer.reset_default_look(conn, kind)
        return _back(DOCS)
    look = designer.kind_default(conn, kind)
    theme, density = str(form.get("style") or ""), str(form.get("density") or "")
    if theme in designer.STYLES and not designer.STYLES[theme].get("print"):
        look["style"] = theme
    if density in designer.DENSITY:
        look["density"] = density
    designer.save_default_look(conn, look, kind)
    return _back(DOCS)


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
