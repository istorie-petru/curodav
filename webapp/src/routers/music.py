"""The Music module's pages: its Settings page with the scan, and the stream and covers the hub's own
pages play and show (the Explorer). Sound's page takes them from /api/v1/media/music."""

from __future__ import annotations

from urllib.parse import urlencode

import anyio

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from .. import explorer_music, media_calibre_audit, music, music_brainz
from ..media_metadata import LookupError_
from ..deps import get_db, templates

router = APIRouter(prefix="/music", tags=["music"])
settings_router = APIRouter(prefix="/settings/music", tags=["music"])


@settings_router.get("")
def settings_page():
    return RedirectResponse("/settings/web-apps/sound", status_code=303)  # the music folder is part of Settings > Web apps > Sound


@settings_router.post("/scan")
def scan(conn=Depends(get_db)):
    root, read = music.folder(), music.reader()
    if root is None or not root.is_dir():
        return RedirectResponse("/settings/web-apps/sound?" + urlencode({"error": "The music folder is not ready"}), status_code=303)
    if read is None:
        return RedirectResponse("/settings/web-apps/sound?" + urlencode({"error": "Tags cannot be read until mutagen is installed"}), status_code=303)
    media_calibre_audit.start_job(conn, "music_scan", queue=True)
    return RedirectResponse("/settings/web-apps/sound?" + urlencode({"note": "Scanning the music folder in the background"}), status_code=303)


def _file(conn, track_id: int):
    t = music.track(conn, track_id)
    path = music.inside(music.folder(), t["path"]) if t else None
    if path is None:
        raise HTTPException(404, "Not found")
    return path


@router.get("/track/{track_id}/stream")
def stream(track_id: int, conn=Depends(get_db)):
    path = _file(conn, track_id)
    return FileResponse(path, media_type=music.media_type(path))  # answers Range requests, so the player can seek


@router.get("/track/{track_id}/cover")
async def cover(request: Request, track_id: int, size: int = 0, conn=Depends(get_db)):
    path = _file(conn, track_id)
    etag = music.cover_etag(path, size)
    headers = {"Cache-Control": "private, max-age=86400", **({"ETag": etag} if etag else {})}
    if etag and request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    # Run on the covers' own threads: a page of hundreds of songs never keeps the rest of the app waiting.
    found = await anyio.to_thread.run_sync(music.cover_answer, path, size, limiter=music.cover_limiter())
    if found is None:
        raise HTTPException(404, "Not found")
    if isinstance(found, tuple):
        return Response(found[0], media_type=found[1], headers=headers)
    return FileResponse(found, headers=headers)


def _album(conn, folder: str) -> list[dict]:
    tracks = explorer_music.items(conn, folder) if folder.startswith("music:album:") else []
    if not tracks:
        raise HTTPException(404, "Not found")
    return tracks


@router.get("/playlist/{uid}/picture")
def playlist_picture(uid: str, conn=Depends(get_db)):
    from .. import music_listening

    try:
        data = music_listening.picture(conn, uid)
    except KeyError:
        raise HTTPException(404) from None
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/album/match")
def album_match(request: Request, folder: str = "", conn=Depends(get_db)):
    tracks = _album(conn, folder)
    who, _, what = folder[len("music:album:"):].partition("|")
    error = ""
    from .. import db

    if "musicbrainz" in db.sources_off(conn):
        found, error = [], "MusicBrainz is off. Turn it on in Settings, Library, Find details."
        return templates.TemplateResponse("music_match_modal.html", {"request": request, "folder": folder, "album": what, "artist": who,
                                                                     "count": len(tracks), "found": found, "error": error})
    try:
        found = music_brainz.search("" if who == "Unknown artist" else who, "" if what == "Unknown album" else what, len(tracks))
    except LookupError_:
        found, error = [], "MusicBrainz could not be reached. Try again later."
    return templates.TemplateResponse("music_match_modal.html", {"request": request, "folder": folder, "album": what, "artist": who,
                                                                 "count": len(tracks), "found": found, "error": error})


@router.post("/album/apply")
def album_apply(folder: str = Form(""), release: str = Form(""), conn=Depends(get_db)):
    tracks = _album(conn, folder)
    try:
        rel = music_brainz.release(release)
    except LookupError_:
        rel = None
    if rel is None:
        return RedirectResponse("/explorer?" + urlencode({"folder": folder, "error": "MusicBrainz could not be reached"}), status_code=303)
    if len(rel["tracks"]) != len(tracks):
        return RedirectResponse("/explorer?" + urlencode({"folder": folder, "error": "That release has a different number of tracks"}), status_code=303)
    music_brainz.apply(conn, [int(t["uid"]) for t in tracks], rel, music_brainz.cover(rel["id"]))
    root, read = music.folder(), music.reader()
    if root is not None and read is not None:
        music.scan(conn, root, read)
    return RedirectResponse("/explorer?" + urlencode({"folder": "music:album:" + rel["artist"] + "|" + rel["title"]}), status_code=303)
