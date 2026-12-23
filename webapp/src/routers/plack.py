"""Curodav Plack in the browser: its one page and the reader inside it. What the page reads, changes and shows is /api/v1/media
(api_plack.py, api_video.py), with a token and a media cookie of its own (web_tokens.py).

Its host name, set under Settings > Modules or starting with "plack.", opens it at its root, as Sound's does.
canon: 7. Library, reader and Plack
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from .. import plack_web
from ..deps import get_db, templates

router = APIRouter(prefix="/plack", tags=["plack"])


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("plack.html", {"request": request, "add_accept": plack_web.ADD_ACCEPT})


@router.get("/read/{uid}")
def read(request: Request, uid: str, conn=Depends(get_db)):
    """The Library's reader full screen inside Plack (István 2026-12-13): the same reading engine, highlights and progress."""
    from .media import reader_response
    return reader_response(request, conn, uid, plack=True)
