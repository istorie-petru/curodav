"""The music folder (Settings > Library) and the Syncthing that brings music and the Calibre library from the user's computer (Settings > Connections)."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from .. import files_tree, media_books, music
from .. import syncthing_service as st
from ..deps import get_db

router = APIRouter(prefix="/settings/libraries", tags=["settings"])


def _back(**msg) -> RedirectResponse:
    return RedirectResponse("/settings/connections" + ("?" + urlencode(msg) if msg else ""), status_code=303)


def _db_path(request: Request):
    return request.app.state.settings.db_path


def library_context(request: Request, conn) -> dict:
    """What Settings, Library shows about the music folder and the sync (templates/_library_sync.html)."""
    folder = music.folder()
    place = music.place()
    return {"music_folder": folder, "music_link": place.resolve() if place.is_symlink() else None, "music_counts": music.counts(conn),
            "music_reader": music.reader() is not None, "sync": st.status(conn, _db_path(request)), "local": files_tree.linking(),
            "kinds": [{"uid": k, "name": v[0]} for k, v in st.TARGETS.items()]}


@router.get("/sync")
def sync_modal(request: Request, conn=Depends(get_db)):
    from ..deps import templates

    return templates.TemplateResponse("settings_library_sync_modal.html", {"request": request, **library_context(request, conn)})


@router.get("")
def libraries_page():
    return RedirectResponse("/settings/library", status_code=303)  # folded into Settings, Library


@router.post("/syncthing")
def syncthing_switch(request: Request, on: str = Form(""), conn=Depends(get_db)):
    try:
        if on == "1":
            st.start(conn, _db_path(request))
        else:
            st.stop(conn)
    except st.SyncthingError as exc:
        return _back(error=str(exc))
    return _back(note="Syncthing is running" if on == "1" else "Syncthing is stopped")


@router.post("/device")
def device(request: Request, device: str = Form(""), name: str = Form(""), action: str = Form("accept"), conn=Depends(get_db)):
    try:
        if action == "remove":
            st.remove_device(conn, device)
        else:
            st.accept_device(conn, device.strip(), name)
    except st.SyncthingError as exc:
        return _back(error=str(exc))
    return _back(note="Computer removed" if action == "remove" else "Computer paired. Now share your folders from it.")


@router.post("/folder")
def folder(request: Request, folder: str = Form(""), device: str = Form(""), kind: str = Form(""), action: str = Form("accept"), conn=Depends(get_db)):
    db_path = _db_path(request)
    try:
        if action == "remove":
            st.remove_folder(conn, folder)
        else:
            st.accept_folder(conn, db_path, folder, device, kind)
            if kind == "calibre":
                kept = media_books.use_synced_library(conn, st.target(db_path, "calibre"))
                if kept:
                    return _back(note=f"The folder is syncing, but Curodav still reads the books in {kept}. To use the synced ones, set the Library folder to {st.target(db_path, 'calibre')}")
    except st.SyncthingError as exc:
        return _back(error=str(exc))
    return _back(note="Syncing stopped; the files already here stay" if action == "remove" else "The folder is syncing")
