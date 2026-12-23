"""Settings > Storage and Settings > Backups (István 2026-12-22: Data split into Storage, Backups and Data). Backups: the database
copies and the differences-only snapshots, each with Compare and restore (all of it, or one note or discipline), the backup
password, the restore check and the second disk.

Feature document: curodav-notes/documentation/features/api-and-mcp.md (Backups)
"""

from __future__ import annotations

import threading
import time
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from pathlib import Path

from .. import auth, auto_backups, backup_watch, data_health, picture_backups, restic_backup, storage_use, two_step
from ..api_write import EditError
from ..deps import get_db, templates, wants_json

router = APIRouter(tags=["settings-backups"])

PATH = "/settings/backups"
STORAGE = "/settings/storage"
_CRUMBS = [{"url": "/settings", "name": "Settings"}]


def _dir(request: Request):
    return request.app.state.settings.backup_dir


def _back(message: str, error: bool = False) -> RedirectResponse:
    return RedirectResponse(url=f"{PATH}?{'error' if error else 'note'}={quote(message)}", status_code=303)


def storage_view(settings) -> dict:
    """The last storage count, drawn; a new count starts in the background when it is old."""
    data = storage_use.read(settings.backup_dir)
    if storage_use.stale(data):
        cache = getattr(settings, "photo_cache_dir", None) or Path(settings.db_path).parent / "photo_cache"
        storage_use.refresh_in_background(settings.db_path, settings.backup_dir, cache)
    return {**storage_use.view(data), "running": storage_use.running()}


@router.get(STORAGE)
def storage_page(request: Request):
    ctx = {"active_tab": "settings_storage", "crumbs": _CRUMBS, "title": "Storage", "disk_use": storage_view(request.app.state.settings)}
    return templates.TemplateResponse(request, "settings_storage.html", ctx)


@router.get(PATH)
def backups_page(request: Request, conn=Depends(get_db)):
    settings = request.app.state.settings
    ctx = {"active_tab": "settings_backups", "crumbs": _CRUMBS, "title": "Backups",
           "kept_backups": auto_backups.list_backups(settings.backup_dir), "watch": backup_watch.status(settings.backup_dir),
           "daily": auto_backups.DAILY, "picture_backup_items": [{"uid": key, "name": name} for key, name in picture_backups.LEVELS],
           "picture_backup_level": picture_backups.level(settings.db_path)}
    older = data_health.list_backups(settings.backup_dir)
    ctx["latest_backup"] = older[0] if older else None
    ctx["latest_verified_backup"] = next((b for b in older if b["verification"] is not None), None)
    return templates.TemplateResponse(request, "settings_backups.html", ctx)


@router.post(PATH + "/now")
def back_up_now(request: Request):
    settings = request.app.state.settings
    auto_backups.make(settings.db_path, settings.backup_dir, "manual")
    restic_backup.after_backup(settings.db_path, settings.backup_dir)
    return _back("Backed up")


@router.post("/settings/storage/count")
def count_storage(request: Request):
    """Counts what takes room again, in the background; the Storage section shows it when done."""
    settings = request.app.state.settings
    storage_use.refresh_in_background(settings.db_path, settings.backup_dir, settings.photo_cache_dir)
    return RedirectResponse(url=f"{STORAGE}?note={quote('Counting the storage again. Reload in a moment')}", status_code=303)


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


# The backup password (src/restic_backup.py): shown only after the account's password, and a code when two-step sign-in is on, so a
# browser left signed in does not give it away. A right answer opens the window once, for that session, within a few minutes.
SHOW_SECONDS = 120
_may_see: dict[str, float] = {}


def _session(request: Request) -> str:
    return request.cookies.get(auth.SESSION_COOKIE) or ""


@router.get(PATH + "/password")
def backup_password_window(request: Request, conn=Depends(get_db)):
    settings = request.app.state.settings
    secret = restic_backup.password(settings.db_path)
    if not secret:
        return _back("There is no backup password yet", error=True)
    shown = not auth.auth_enabled(settings, conn)  # no login on this install: nothing to ask for
    if not shown and not wants_json(request.headers.get("x-requested-with")):  # a fetch that only follows the redirect uses nothing up
        shown = _may_see.pop(_session(request), 0) > time.monotonic()
    answer = templates.TemplateResponse(request, "settings_backup_password_modal.html", {
        "password": secret if shown else "", "two_step": two_step.is_on(conn)})
    answer.headers["Cache-Control"] = "no-store"
    return answer


@router.post(PATH + "/password")
def ask_backup_password(request: Request, password: str = Form(""), code: str = Form(""), conn=Depends(get_db)):
    settings, key = request.app.state.settings, "backup-password:" + auth.client_ip(request)
    if auth.login_rate_limited(key):
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    name = settings.auth_username if settings.auth_username and settings.auth_password else (auth.get_persisted_credentials(conn) or ("",))[0]
    if not auth.verify_credentials(settings, name, password, conn) or not two_step.check(conn, code):
        auth.record_failed_login(key)
        raise HTTPException(400, "The password or the code is not correct." if two_step.is_on(conn) else "The password is not correct.")
    auth.clear_login_attempts(key)
    _may_see.clear()
    _may_see[_session(request)] = time.monotonic() + SHOW_SECONDS
    return RedirectResponse(url=PATH + "/password", status_code=303)


@router.post(PATH + "/password/written")
def backup_password_written(request: Request, conn=Depends(get_db)):
    restic_backup.mark_written_down(conn, request.app.state.settings.backup_dir)
    return _back("The reminders about the backup password stop")


# The differences-only snapshots, opened like the database copies (their database is taken out of the snapshot first)

@router.get(PATH + "/snapshots")
def snapshots_window(request: Request):
    settings = request.app.state.settings
    rows, problems = restic_backup.every_snapshot(settings.db_path, settings.backup_dir)
    for row in rows:
        row["where_name"] = restic_backup.NAMES[row["where"]]
    return templates.TemplateResponse(request, "settings_snapshots_modal.html", {"rows": rows, "problems": problems})


def _snapshot_id(sid: str) -> str:
    if not restic_backup._ID.match(sid) or sid == "latest":
        raise HTTPException(status_code=404)
    return sid


@router.get(PATH + "/snapshots/{sid}")
def snapshot_window(sid: str, request: Request, conn=Depends(get_db)):
    settings = request.app.state.settings
    try:
        row, raw = restic_backup.opened_database(settings.db_path, settings.backup_dir, _snapshot_id(sid))
    except (restic_backup.ResticError, OSError) as exc:
        return _back(str(exc), error=True)
    with auto_backups.opened_file(raw) as old:
        diff = auto_backups.compare_with(conn, old)
    base = f"{PATH}/snapshots/{row['id']}"
    folder = Path(settings.backup_dir) / "restored" / row["short"]
    return templates.TemplateResponse(request, "settings_backup_modal.html", {
        "backup": row, "diff": diff, "base": base, "snapshot_at": row["at"],
        "whole_path": "/put-back",
        "whole": "Put this snapshot back, files and database? A snapshot of now is made first, files made since stay, and syncing waits until it is done. Sign-ins, API tokens and paired phones stay as they are.",
        "extra_menu": [{"label": "Only the database", "icon": "database", "form_action": base + "/restore",
                        "confirm": "Replace only the database with this snapshot's? What is there now is kept as a backup first. Files are not changed."},
                       {"label": "Put into a folder", "icon": "folder", "form_action": base + "/folder",
                        "confirm": f"Restore the whole snapshot into {folder}? The live data is not changed. The bell says when it is there."}]})


@router.post(PATH + "/snapshots/{sid}/restore")
def restore_snapshot(sid: str, request: Request):
    settings = request.app.state.settings
    try:
        restic_backup.restore_database(settings.db_path, settings.backup_dir, _snapshot_id(sid))
    except (restic_backup.ResticError, OSError, auto_backups.BackupError) as exc:
        return _back(f"Nothing was restored. {exc}", error=True)
    return _back("Restored. The state before is kept as a backup too")


@router.post(PATH + "/snapshots/{sid}/put-back")
def put_snapshot_back(sid: str, request: Request):
    """The whole snapshot over the live data, in the background (restic_backup.put_back); the bell says when it is done."""
    settings = request.app.state.settings
    if not restic_backup.put_back_in_background(settings.db_path, settings.backup_dir, _snapshot_id(sid)):
        return _back("A snapshot is already being put back")
    return _back("Putting the snapshot back. A snapshot of now is made first; the bell says when it is done")


@router.post(PATH + "/snapshots/{sid}/note")
def restore_snapshot_note(sid: str, request: Request, uid: str = Form(...), conn=Depends(get_db)):
    return _restore_snapshot_one(request, conn, sid, "note", uid)


@router.post(PATH + "/snapshots/{sid}/discipline")
def restore_snapshot_discipline(sid: str, request: Request, semester_uid: str = Form(...), discipline: str = Form(...), conn=Depends(get_db)):
    return _restore_snapshot_one(request, conn, sid, "discipline", [semester_uid, discipline])


def _restore_snapshot_one(request: Request, conn, sid: str, kind: str, key):
    settings = request.app.state.settings
    try:
        row, raw = restic_backup.opened_database(settings.db_path, settings.backup_dir, _snapshot_id(sid))
        with auto_backups.opened_file(raw) as old:
            auto_backups.restore_one_from(conn, old, f"the snapshot of {row['at']}", kind, key)
    except (restic_backup.ResticError, OSError) as exc:
        return _back(str(exc), error=True)
    except EditError as exc:
        return _back(str(exc), error=True)
    return _back("Restored. Undo it under Settings, API access, Changes")


@router.post(PATH + "/snapshots/{sid}/folder")
def snapshot_to_folder(sid: str, request: Request):
    settings = request.app.state.settings
    if not restic_backup.to_folder_in_background(settings.db_path, settings.backup_dir, _snapshot_id(sid)):
        return _back("A snapshot is already being put into a folder")
    return _back("Putting the snapshot into a folder. The bell says where when it is done")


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
    except auto_backups.BackupError as exc:
        return _back(f"Nothing was restored. {exc}", error=True)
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
