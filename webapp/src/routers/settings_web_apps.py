"""Settings > Web apps (István 2026-12-13): Sound, Plack, Pineart and Captures in one place. The first view lists them; each app then has a
view of its own that starts with the same card (address, profile menu, on or off, phone app) and goes on with that app's settings. Plack's
view is the old Settings > Library, which retires into Plack; Captures' is the old Settings > Modules > Captures. The values come from
web_apps.py and settings_apps.py, so this router runs no SQL.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import music_lyrics, settings_apps, web_apps
from ..deps import get_db, respond, templates, validation_response
from ..header_views import WEB_APPS

router = APIRouter(tags=["settings"])
_CRUMBS = [{"url": "/settings", "name": "Settings"}]


def _db_path(request: Request):
    return request.app.state.settings.db_path


def _app(request: Request, key: str) -> dict:
    """The app as Settings shows it; 404 for an unknown one or one whose module is off."""
    app = next((a for a in web_apps.listed(_db_path(request), request.url.scheme) if a["key"] == key), None)
    if app is None:
        raise HTTPException(404, "No such web app")
    return app


def _page(key: str) -> str:
    return f"{WEB_APPS}/{key}"


@router.get(WEB_APPS)
def apps_page(request: Request):
    return templates.TemplateResponse("settings_web_apps.html", {
        "request": request, "active_tab": "settings_web_apps", "crumbs": _CRUMBS, "title": "Web apps",
        "web_apps": web_apps.listed(_db_path(request), request.url.scheme)})


@router.get(WEB_APPS + "/{key}")
def app_page(key: str, request: Request, view: str = "", conn=Depends(get_db)):
    app = _app(request, key)
    card = {"app": app, "phone": settings_apps.phone_app(conn, key)}
    if key == "plack":
        from .media import library_settings_page

        return library_settings_page(request, view, conn, **card)
    common = {"request": request, "active_tab": "settings_web_apps", "crumbs": _CRUMBS, "title": app["title"], **card}
    if key == "captures":
        return templates.TemplateResponse("settings_captures.html", {**common, "s": settings_apps.captures(conn, _db_path(request))})
    from .settings_libraries import library_context

    values = settings_apps.sound(conn) if key == "sound" else settings_apps.pineart(conn)
    feeds = settings_apps.feeds(conn) if key == "pineart" else {}
    return templates.TemplateResponse("settings_web_app.html", {**common, "v": values, "f": feeds, "sync": library_context(request, conn)["sync"]})


@router.post(WEB_APPS + "/{key}/address")
def save_address(key: str, request: Request, address: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    _app(request, key)
    try:
        web_apps.set_address(conn, _db_path(request), key, address)
    except ValueError as exc:
        return validation_response({"field": "address", "message": str(exc)}, x_requested_with, _page(key))
    return respond(x_requested_with, _page(key))


@router.post(WEB_APPS + "/{key}/menu")
def save_menu(key: str, request: Request, on: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    _app(request, key)
    web_apps.set_menu(conn, _db_path(request), key, bool(on))
    return respond(x_requested_with, _page(key))


@router.post(WEB_APPS + "/{key}/active")
def save_active(key: str, request: Request, on: str = Form(""), back: str = Form(""), x_requested_with: str | None = Header(default=None),
                conn=Depends(get_db)):
    _app(request, key)
    web_apps.set_on(conn, _db_path(request), key, on == "1")
    return respond(x_requested_with, WEB_APPS if back == "list" else _page(key))  # the list's ⋯ menu shows the list again


@router.post(WEB_APPS + "/sound/lyrics-online")
def save_lyrics_online(request: Request, on: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    _app(request, "sound")
    music_lyrics.set_online(conn, bool(on))
    return respond(x_requested_with, _page("sound"))


@router.get(WEB_APPS + "/plack/needs/{gap}")
def plack_needs(gap: str, request: Request, conn=Depends(get_db)):
    """One gap of "Needs a look": every book that has it, each opening its page to fix it."""
    from .. import book_details

    _app(request, "plack")
    if gap not in book_details.NEEDS:
        raise HTTPException(404, "Not found")
    rows = book_details.needs_a_look(conn)[gap]
    return templates.TemplateResponse("settings_plack_needs_modal.html", {"request": request, "title": book_details.NEEDS[gap], "rows": rows})


# The old addresses of what moved here.
@router.get("/settings/captures")
def old_captures():
    return RedirectResponse(_page("captures"), status_code=303)


@router.get("/settings/library")
def old_library(request: Request):
    query = request.url.query
    return RedirectResponse(_page("plack") + (f"?{query}" if query else ""), status_code=303)
