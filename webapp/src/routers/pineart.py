"""Pineart in the browser: its one page. What it reads, changes and shows is /api/v1/media/art, with a token and a media cookie of its
own (web_tokens.py). /pineart/image is for the hub's own pages: the picture picker, signed in by the normal session.
canon: 9. Pineart
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response

from .. import art, user_profile, web_themes
from ..deps import get_db, templates

router = APIRouter(prefix="/pineart", tags=["pineart"])


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, "That is no longer here.") from None
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("pineart.html", {"request": request, "themes": web_themes.choices(request)})


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/image/{uid}")
def image(uid: str, size: int = 0, own: bool = False, conn=Depends(get_db)):
    """The picture; `size` asks for a smaller copy, `own` for this file even when another version is chosen."""
    headers = {"Cache-Control": "private, max-age=31536000"}
    mine = _run(user_profile.art_picture, conn, uid)
    if mine:
        return Response(mine[0], media_type=mine[1], headers=headers)
    if own:
        path, mime = _run(art.own_file, conn, uid)
        return FileResponse(path, media_type=mime, headers=headers)
    if size:
        return FileResponse(_run(art.thumbnail, conn, uid, size), headers=headers)
    path, mime = _run(art.file_of, conn, uid)
    return FileResponse(path, media_type=mime, headers=headers)
