"""Curodav Plack in the browser: its one page and the reader inside it. What the page reads, changes and shows is /api/v1/media
(api_plack.py, api_video.py), with a token and a media cookie of its own (web_tokens.py).

Its host name, set under Settings > Modules or starting with "plack.", opens it at its root, as Sound's does.
canon: 7. Library, reader and Plack
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import plack_web
from ..deps import get_db, templates

router = APIRouter(prefix="/plack", tags=["plack"])

# Plack's parts (István 2026-12-23): each its own page with its own sidebar, Home and tracker, all with the same Plack look.
# The key is the address (/plack/<key>), then the name shown and what the part holds.
PARTS = {
    "books": ("Plack Books", "Books, comics and articles"),
    "asiart": ("Plack Asiart", "Manga and anime"),
    "video": ("Plack Video", "Films and series"),
    "games": ("Plack Games", "Games"),
}


@router.get("")
def page(request: Request):
    """/plack alone opens Plack Books; an entry asked for (?open=<uid>) goes along and the page sends it to its own part."""
    query = request.url.query
    return RedirectResponse("/plack/books" + (f"?{query}" if query else ""), status_code=307)


@router.get("/read/{uid}")
def read(request: Request, uid: str, conn=Depends(get_db)):
    """The Library's reader full screen inside Plack (István 2026-12-13): the same reading engine, highlights and progress."""
    from .media import reader_response
    return reader_response(request, conn, uid, plack=True)


@router.get("/{part}")
def part_page(request: Request, part: str):
    if part not in PARTS:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse("plack.html", {"request": request, "add_accept": plack_web.ADD_ACCEPT, "part": part, "part_name": PARTS[part][0]})
