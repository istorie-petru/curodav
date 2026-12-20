"""Settings > Backups: the automatic backups of the last week on a timeline, and restoring all of one or one thing from it.

Feature document: curodav-notes/documentation/features/api-and-mcp.md (Backups)
"""

from __future__ import annotations

import threading
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from .. import auto_backups, backup_watch, storage_use
from ..api_write import EditError
from ..deps import get_db, templates

router = APIRouter(tags=["settings-backups"])

PATH = "/settings/backups"
DATA_PAGE = "/settings/data-maintenance"


def _dir(request: Request):
    return request.app.state.settings.backup_dir


def _back(message: str, error: bool = False) -> RedirectResponse:
    return RedirectResponse(url=f"{DATA_PAGE}?{'error' if error else 'note'}={quote(message)}#backups", status_code=303)


@router.get(PATH)
def backups_page():
    return RedirectResponse(url=DATA_PAGE + "#backups", status_code=303)


@router.post(PATH + "/now")
def back_up_now(request: Request):
    settings = request.app.state.settings
    auto_backups.make(settings.db_path, settings.backup_dir, "manual")
    return _back("Backed up")


@router.post("/settings/storage/count")
def count_storage(request: Request):
    """Counts what takes room again, in the background; the Storage section shows it when done."""
    settings = request.app.state.settings
    storage_use.refresh_in_background(settings.db_path, settings.backup_dir, settings.photo_cache_dir)
    return RedirectResponse(url=f"{DATA_PAGE}?note={quote('Counting the storage again. Reload in a moment')}#storage", status_code=303)


@router.post(PATH + "/rehearse")
def rehearse_now(request: Request):
    """Restores the newest backup into a throw-away copy in the background; the bell shows it running and its result."""
    settings = request.app.state.settings
    if backup_watch.status(settings.backup_dir)["running"]:
        return _back("A rehearsal is already running")
    threading.Thread(target=backup_watch.rehearse_safely, args=(settings.db_path, settings.backup_dir), daemon=True,
                     name="backup-rehearsal").start()
    return _back("Rehearsing a restore of the newest backup. The result shows here and in the bell")


@router.post(PATH + "/copy")
def copy_now(request: Request):
    settings = request.app.state.settings
    result = backup_watch.copy_to_disk(settings.db_path, settings.backup_dir)
    if result is None:
        return _back("No second disk is set up", error=True)
    return _back("Copied to the second disk" if result["ok"] else result["detail"], error=not result["ok"])


@router.get(PATH + "/{name}")
def backup_window(name: str, request: Request, conn=Depends(get_db)):
    try:
        diff = auto_backups.compare(conn, _dir(request), name)
    except FileNotFoundError:
        return _back("That backup is no longer kept", error=True)
    entry = next((e for e in auto_backups.list_backups(_dir(request)) if e["name"] == name), None)
    return templates.TemplateResponse(request, "settings_backup_modal.html", {"backup": entry, "diff": diff})


@router.post(PATH + "/{name}/restore")
def restore_everything(name: str, request: Request):
    settings = request.app.state.settings
    try:
        auto_backups.restore_all(settings.db_path, settings.backup_dir, name)
    except FileNotFoundError:
        return _back("That backup is no longer kept", error=True)
    return _back("Restored. The state before is kept as a backup too")


@router.post(PATH + "/{name}/note")
def restore_note(name: str, request: Request, uid: str = Form(...), conn=Depends(get_db)):
    return _restore_one(request, conn, name, "note", uid)


@router.post(PATH + "/{name}/discipline")
def restore_discipline(name: str, request: Request, semester_uid: str = Form(...), discipline: str = Form(...), conn=Depends(get_db)):
    return _restore_one(request, conn, name, "discipline", [semester_uid, discipline])


def _restore_one(request: Request, conn, name: str, kind: str, key):
    try:
        auto_backups.restore_one(conn, _dir(request), name, kind, key)
    except FileNotFoundError:
        return _back("That backup is no longer kept", error=True)
    except EditError as exc:
        return _back(str(exc), error=True)
    return _back("Restored. Undo it under Settings, API access, Changes")
