"""The bridge from a signed-in browser to /api/v1: POST /web-token/{app} gives a page of Sound, Plack or Pineart a token of its own.

/api/v1 never reads the session cookie, so a page asks here first, with its cookie, behind the normal sign-in and the cross-site
check. The token lives half an hour, the page keeps it in memory only and asks for the next one before it runs out
(static/api/curodav-api.js). Asking changes nothing about the session. With the token comes the app's media cookie, for the files
that <img>, <audio> and <video> load from /api/v1 (api_contract.media_cookie).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import access_tokens, api_contract, modules, web_apps
from ..auth import is_secure_request
from ..deps import get_db

router = APIRouter(tags=["web-token"])


@router.post("/web-token/{app}")
def web_token(app: str, request: Request, conn=Depends(get_db)):
    module = next((m for key, *_, m in web_apps.APPS if key == app), "library")  # Pineart has its own module, the others follow the Library
    on = modules.is_enabled(module) and app in access_tokens.WEB_APPS and web_apps.is_on(request.app.state.settings.db_path, app)
    made = access_tokens.create_web_token(conn, app) if on else None
    if made is None:
        raise HTTPException(404, detail={"error": "not_found", "message": "There is no such web app."})
    media = made.pop("media")
    response = JSONResponse(made, headers={"Cache-Control": "no-store"})
    api_contract.set_media_cookie(response, app, access_tokens.WEB_APPS[app]["paths"][0], media, int(access_tokens.MEDIA_TTL.total_seconds()),
                                  is_secure_request(request))
    return response
