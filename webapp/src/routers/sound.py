"""Curodav Sound in the browser: its one page and the data its script reads and writes, signed in by the normal session.
Its host name, set under Settings > Modules or starting with "sound.", opens it at its root, as Pineart's does. Feature document: curodav-notes/documentation/features/web-sound.md
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse, Response

from .. import book_stats, clock, db, modules, music, music_care, music_fill, music_latin, music_listening, music_lyrics, music_m3u, video, web_apps, web_themes
from ..deps import get_db, templates

router = APIRouter(prefix="/sound", tags=["sound"])
Body_ = Annotated[dict[str, Any], Body()]
MAX_PICTURE = 10 * 1024 * 1024


async def host_home(request: Request, call_next):
    """Opens an app at the root of its own host name, and answers nothing under a deactivated app's path."""
    settings = getattr(request.app.state, "settings", None)
    if settings is None:  # an app built without settings serves every app
        return await call_next(request)
    db_path = settings.db_path
    first = request.url.path.split("/")[1]
    if first in {key for key, *_ in web_apps.APPS} and not web_apps.is_on(db_path, first):
        return PlainTextResponse("This web app is deactivated. Activate it under Settings > Modules.", status_code=404)
    if request.method == "GET" and request.url.path == "/":
        app = web_apps.at_root(db_path, request.url.hostname or "")
        if app:
            return RedirectResponse(f"/{app}", status_code=303)
    return await call_next(request)


def _run(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise HTTPException(404, "Not found") from None
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("")
def page(request: Request):
    return templates.TemplateResponse("sound.html", {"request": request, "themes": web_themes.choices(request)})


@router.get("/data/library")
def library(request: Request, conn=Depends(get_db)):
    """Sent with an ETag: the browser keeps its copy and asks again with If-None-Match, so an unchanged library is a short 304."""
    body = json.dumps(music_listening.library(conn, clock.today()), ensure_ascii=False, separators=(",", ":")).encode()
    tag = '"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    headers = {"ETag": tag, "Cache-Control": "private, no-cache"}
    if tag in request.headers.get("if-none-match", ""):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def _track(conn, track_id: int):
    t = music.track(conn, track_id)
    path = music.inside(music.folder(), t["path"]) if t else None
    if path is None:
        raise HTTPException(404, "Not found")
    return t, path


@router.get("/data/lyrics/{track_id}")
def lyrics(track_id: int, again: bool = False, conn=Depends(get_db)):
    t, path = _track(conn, track_id)
    found = music_lyrics.find(conn, music_listening.relative(music.folder(), t["path"]), path, t, again)
    return {**found, "latin": music_fill.lyrics_in_latin(conn, t, found)}


@router.get("/data/lyrics-online")
def lyrics_online_state(conn=Depends(get_db)):
    return {"online": music_lyrics.online(conn)}


@router.post("/data/lyrics-online")
def lyrics_online(body: Body_, conn=Depends(get_db)):
    music_lyrics.set_online(conn, bool(body.get("on")))
    return {"online": music_lyrics.online(conn)}


@router.post("/data/letters")
def letters(body: Body_, conn=Depends(get_db)):
    """Body: {"on": false}. Whether Japanese, Korean, Chinese and Cyrillic show in Latin letters (web and phone)."""
    music_latin.set_shown(conn, bool(body.get("on")))
    return {"on": music_latin.shown(conn)}


@router.get("/data/genres")
def genre_list(conn=Depends(get_db)):
    return {"genres": music.genres(conn), "built_in": sorted(music.GENRES, key=str.casefold)}


@router.post("/data/genres")
def set_genre_list(body: Body_, conn=Depends(get_db)):
    """The genre list songs pick from; null goes back to the built-in one. Songs keep the genres they have."""
    return {"genres": _run(music.set_genres, conn, body.get("genres"))}


@router.get("/data/artist-picture")
def artist_picture(name: str = "", conn=Depends(get_db)):
    name = music_latin.original(conn, name)  # an artist shown in Latin letters keeps their picture under their own name
    return Response(_run(music_care.artist_picture, name), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


@router.post("/data/artist-picture")
async def set_artist_picture(name: str = Form(""), file: UploadFile | None = File(None), conn=Depends(get_db)):
    """The artist's own picture, kept as artist.jpg in their folder; without a file it is removed."""
    name = music_latin.original(conn, name)
    data = await file.read(MAX_PICTURE + 1) if file is not None else b""
    if len(data) > MAX_PICTURE:
        raise HTTPException(422, "The picture is too large.")
    return {"kept": _run(music_care.set_artist_picture, name, data)}


@router.get("/data/gain/{track_id}")
def gain(track_id: int, conn=Depends(get_db)):
    return {"gain": music.replay_gain(_track(conn, track_id)[1])}


@router.get("/data/stats")
def stats(range: str = "month", conn=Depends(get_db)):
    start, end = book_stats.period(range if range in ("week", "month", "year", "all") else "month", clock.today())
    return music_listening.stats(conn, start, end)


@router.post("/data/plays")
def plays(body: Body_, conn=Depends(get_db)):
    return {"added": _run(music_listening.add_plays, conn, body.get("plays"))}


@router.post("/data/favourite")
def favourite(body: Body_, conn=Depends(get_db)):
    path = str(body.get("path") or "")
    if not path:
        raise HTTPException(422, "path is needed")
    music_listening.set_favourite(conn, path, bool(body.get("on")))
    return {"path": path}


@router.post("/data/playlists", status_code=201)
def new_playlist(body: Body_, conn=Depends(get_db)):
    return {"uid": _run(music_listening.save_playlist, conn, body)}


@router.post("/data/playlists/import", status_code=201)
async def import_playlist(file: UploadFile = File(...), conn=Depends(get_db)):
    """A new playlist from an M3U or M3U8 file of any player."""
    return _run(music_m3u.import_, conn, file.filename or "", await file.read(music_m3u.MAX_BYTES + 1))


@router.post("/data/playlists/{uid}")
def change_playlist(uid: str, body: Body_, conn=Depends(get_db)):
    return {"uid": _run(music_listening.save_playlist, conn, body, uid)}


@router.get("/data/playlists/{uid}/m3u")
def playlist_m3u(uid: str, conn=Depends(get_db)):
    """The playlist as an M3U file, its paths relative to the music folder."""
    name, text = _run(music_m3u.export, conn, uid)
    return Response(text, media_type="audio/x-mpegurl; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.post("/data/playlists/{uid}/picture")
async def playlist_picture(uid: str, file: UploadFile | None = File(None), conn=Depends(get_db)):
    """Keeps the sent picture; without a file the picture is removed."""
    data = await file.read(MAX_PICTURE + 1) if file is not None else b""
    if len(data) > MAX_PICTURE:
        raise HTTPException(422, "The picture is too large.")
    _run(music_listening.set_picture, conn, uid, data)
    return {"uid": uid}


@router.post("/data/playlists/{uid}/delete", status_code=204)
def delete_playlist(uid: str, conn=Depends(get_db)):
    music_listening.delete_playlist(conn, uid)
    return Response(status_code=204)


@router.post("/data/playlists/{uid}/restore")
def restore_playlist(uid: str, conn=Depends(get_db)):
    _run(music_listening.restore_playlist, conn, uid)
    return {"uid": uid}


# ---------------------------------------------------------------- films and series


@router.get("/data/videos")
def videos(request: Request, tasks: BackgroundTasks, conn=Depends(get_db)):
    video.scan(conn)
    tasks.add_task(video.probe_pending, request.app.state.settings.db_path)
    posters = {}
    for c in db.list_citations(conn):
        if c.get("type") in ("film", "tv", "anime"):
            posters[(c.get("title") or "").casefold()] = {"cover": db.cover_url(c), "url": f"/library/{c['uid']}"}
    return {"items": video.listing(conn), "library": posters}


@router.get("/video/{video_id}/file")
def video_file(video_id: int, conn=Depends(get_db)):
    path, state = _run(video.prepared, conn, video_id)
    if state != "ready":
        raise HTTPException(409, "This video is not prepared yet")
    kind = {".webm": "video/webm", ".mkv": "video/x-matroska"}.get(path.suffix.lower(), "video/mp4")
    return FileResponse(path, media_type=kind)  # answers Range requests, so the player can seek


@router.get("/video/{video_id}/state")
def video_state(video_id: int, conn=Depends(get_db)):
    item = _run(video.read_now, conn, video_id)
    return {"state": _run(video.prepared, conn, video_id)[1], "item": item}


@router.post("/video/{video_id}/prepare")
def video_prepare(video_id: int, conn=Depends(get_db)):
    return {"state": _run(video.prepare, conn, video_id)}


@router.get("/video/{video_id}/subtitles/{which}")
def video_subtitles(video_id: int, which: str, conn=Depends(get_db)):
    return Response(_run(video.subtitles, conn, video_id, which), media_type="text/vtt; charset=utf-8")


@router.get("/video/{video_id}/poster")
def video_poster(video_id: int, conn=Depends(get_db)):
    return FileResponse(_run(video.poster, conn, video_id), headers={"Cache-Control": "private, max-age=86400"})


@router.post("/video/{video_id}/place")
def video_place(video_id: int, body: Body_, conn=Depends(get_db)):
    if "watched" in body:
        _run(video.set_watched, conn, video_id, bool(body["watched"]))
    else:
        _run(video.save_place, conn, video_id, body.get("position") or 0, body.get("duration") or 0)
    return {"id": video_id}
