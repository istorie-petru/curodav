"""The first-run guide: a short page shown once after the first sign-in, and reachable later at /welcome.

Feature document: curodav-notes/documentation/features/first-run.md
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from .. import db, demo_data
from ..deps import get_db, templates

router = APIRouter(prefix="/welcome", tags=["welcome"])
SEEN = "welcome_seen"


def first_visit(conn) -> bool:
    """True once: the first time Home is opened on an empty install. Marks the guide as seen."""
    return demo_data.first_visit(conn, SEEN)


@router.get("")
def guide(request: Request, conn=Depends(get_db)):
    db.set_app_meta(conn, SEEN, "1")
    return templates.TemplateResponse("welcome.html", {"request": request, "demo": demo_data.loaded(conn)})


@router.post("/demo")
def load_demo(conn=Depends(get_db)):
    demo_data.load(conn)
    return RedirectResponse("/welcome?note=The demo set is loaded", status_code=303)


@router.post("/demo/remove")
def remove_demo(conn=Depends(get_db)):
    demo_data.remove(conn)
    return RedirectResponse("/welcome?note=The demo set is gone", status_code=303)
