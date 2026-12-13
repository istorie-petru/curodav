"""Settings, Appearance: the sidebar's app links (sidebar_apps.py), how the explorer's volumes are named and whether it shows the
folders other apps show (volumes.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Header, Request
from fastapi.responses import JSONResponse

from .. import sidebar_apps, volumes
from ..deps import get_db, respond

router = APIRouter(prefix="/settings/appearance", tags=["settings"])


@router.post("/sidebar")
async def save_sidebar(request: Request, conn=Depends(get_db)):
    """The whole list at once, as the settings card shows it: [{"key", "shown"}, ...] in order."""
    payload = await request.json()
    try:
        rows = sidebar_apps.save(conn, payload.get("apps") if isinstance(payload, dict) else payload)
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({"error": "The sidebar could not be saved"}, status_code=400)
    return JSONResponse({"ok": True, "apps": rows})


@router.post("/sidebar/reset")
def reset_sidebar(x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    sidebar_apps.reset(conn)
    return respond(x_requested_with, "/settings/appearance#sidebar")


@router.post("/volumes")
def set_volume_names(names: str = Form(volumes.DEFAULT), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    try:
        volumes.set_style(conn, names)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return respond(x_requested_with, "/settings/appearance")


@router.post("/hide-app-folders")
def set_hide_app_folders(hide: str = Form(""), x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    volumes.set_hide_app_folders(conn, hide == "1")
    return respond(x_requested_with, "/settings/appearance")
