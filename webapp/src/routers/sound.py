"""Curodav Sound in the browser: its one page. What the page reads and writes is /api/v1/media/music, with a token of its own
(web_tokens.py); the songs, covers and pictures its players and images load are there too, opened by its media cookie.
Its host name, set under Settings > Modules or starting with "sound.", opens it at its root, as Pineart's does.
canon: 8. Sound
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse, RedirectResponse

from .. import web_apps, web_themes
from ..deps import templates

router = APIRouter(prefix="/sound", tags=["sound"])


async def host_home(request: Request, call_next):
    """Opens an app at the root of its own host name, and answers nothing under a deactivated app's path."""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:  # an app built without settings serves every app
        return await call_next(request)
    db_path = settings.db_path
    first = request.url.path.split("/")[1]
    if first in {key for key, *_ in web_apps.APPS} and not web_apps.is_on(db_path, first):
        return PlainTextResponse("This web app is deactivated. Activate it under Settings > Modules.", status_code=404)
    if request.method == "GET" and request.url.path == "/":
        app = web_apps.at_root(db_path, request.url.hostname or "")
        if app:
            return RedirectResponse(f"/{app}", status_code=303)
    return await call_next(request)


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("sound.html", {"request": request, "themes": web_themes.choices(request)})
