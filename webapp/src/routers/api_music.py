"""Music over /api/v1/media/music for the phone Media app: the track index, streams and covers, lyrics, plays,
favourites, playlists, collections and listening figures. Reading needs read:media, changes write:media.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Annotated, Any

import anyio

from fastapi import APIRouter, Body, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from .. import book_stats, clock, modules, music, music_fill, music_latin, music_listening, music_lyrics
from ..api_auth import require
from ..deps import get_db

router = APIRouter(prefix="/api/v1/media/music", tags=["api-v1"])
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))
Body_ = Annotated[dict[str, Any], Body()]
MAX_PICTURE = 15 * 1024 * 1024


def _fail(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": code, "message": message})


def _run(call, *args):
    try:
        return call(*args)
    except KeyError:
        raise _fail(404, "not_found", "Nothing has that id.") from None
    except (ValueError, TypeError) as exc:
        raise _fail(422, "invalid", str(exc)) from None


def _ready(conn=Depends(get_db)):
    if not modules.is_enabled(music.MODULE_KEY):
        raise _fail(404, "not_found", "The Library is switched off on this server.")
    return conn


def _file(conn, track_id: int):
    t = music.track(conn, track_id)
    path = music.inside(music.folder(), t["path"]) if t else None
    if path is None:
        raise _fail(404, "not_found", "No such track.")
    return t, path


@router.get("/tracks")
def tracks(conn=Depends(_ready), token=Read):
    root, read = music.folder(), music.reader()
    found = music_listening.tracks(conn)
    if not found and root is not None and read is not None:  # a phone may ask before anything scanned the folder
        music.scan(conn, root, read)
        found = music_listening.tracks(conn)
    from .. import music_care

    # Artists with their own picture (artist.jpg in their folder, set on the web), each with the picture's time.
    owner = lambda t: t["albumartist"] or t["artist"] or "Unknown artist"  # noqa: E731
    pictures = music_care.artist_pictures({owner(t) for t in found})
    if music_latin.shown(conn):  # titles and names in Latin letters; a picture follows its artist's shown name
        shown = music_listening.in_latin(found)
        for before, after in zip(found, shown):
            if owner(before) in pictures:
                pictures.setdefault(owner(after), pictures[owner(before)])
        found = shown
    return {"items": found, "scannable": read is not None, "moved": music.moves(conn), "artist_pictures": pictures}


@router.get("/artists/picture")
def artist_picture(name: str = "", conn=Depends(_ready), token=Read):
    """An artist's own picture, as the web keeps it; 404 when they have none."""
    from .. import music_care

    name = music_latin.original(conn, name)
    return Response(_run(music_care.artist_picture, name), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


@router.post("/scan")
def scan(conn=Depends(_ready), token=Write):
    root, read = music.folder(), music.reader()
    if root is None or read is None:
        raise _fail(422, "invalid", "The server cannot read tags: the mutagen package is missing, or there is no music folder.")
    return music.scan(conn, root, read)


@router.get("/tracks/{track_id}/stream")
def stream(track_id: int, conn=Depends(_ready), token=Read):
    path = _file(conn, track_id)[1]
    return FileResponse(path, media_type=music.media_type(path))  # answers Range requests


@router.get("/tracks/{track_id}/cover")
async def cover(track_id: int, size: int = 0, conn=Depends(_ready), token=Read):
    path = _file(conn, track_id)[1]
    found = await anyio.to_thread.run_sync(music.cover_answer, path, size, limiter=music.cover_limiter())  # the covers' own threads
    if found is None:
        raise _fail(404, "not_found", "This track has no cover.")
    headers = {"Cache-Control": "private, max-age=86400"}
    return Response(found[0], media_type=found[1], headers=headers) if isinstance(found, tuple) else FileResponse(found, headers=headers)


@router.get("/tracks/{track_id}/lyrics")
def lyrics(track_id: int, again: bool = False, conn=Depends(_ready), token=Read):
    t, path = _file(conn, track_id)
    rel = music_listening.relative(music.folder(), t["path"])
    found = music_lyrics.find(conn, rel, path, t, again)
    if music_latin.shown(conn):  # Japanese, Korean, Chinese and Cyrillic words in Latin letters, the originals beside them
        latin = music_fill.lyrics_in_latin(conn, t, found)
        if latin["synced"] or latin["plain"]:
            found = {**found, "original": {"synced": found["synced"], "plain": found["plain"]},
                     "synced": latin["synced"] or found["synced"], "plain": latin["plain"] or found["plain"]}
    return {**found, "online": music_lyrics.online(conn)}


@router.get("/lyrics-online")
def lyrics_online_state(conn=Depends(_ready), token=Read):
    return {"online": music_lyrics.online(conn)}


@router.put("/lyrics-online")
def lyrics_online(body: Body_, conn=Depends(_ready), token=Write):
    """Body: {"on": true}. Whether missing lyrics may be asked of LRCLIB."""
    music_lyrics.set_online(conn, bool(body.get("on")))
    return {"online": music_lyrics.online(conn)}


@router.post("/plays")
def plays(body: Body_, conn=Depends(_ready), token=Write):
    return {"added": _run(music_listening.add_plays, conn, body.get("plays"))}


@router.put("/favourites")
def favourite(body: Body_, conn=Depends(_ready), token=Write):
    path = str(body.get("path") or "")
    if not path:
        raise _fail(422, "invalid", "path is needed")
    return {"path": music_listening.set_favourite(conn, path, bool(body.get("on", True)))}


@router.get("/playlists")
def playlists(conn=Depends(_ready), token=Read):
    return {"items": music_listening.playlists(conn), "collections": music_listening.collections(conn, clock.today())}


@router.post("/playlists", status_code=201)
def new_playlist(body: Body_, conn=Depends(_ready), token=Write):
    return {"uid": _run(music_listening.save_playlist, conn, body)}


@router.patch("/playlists/{uid}")
def change_playlist(uid: str, body: Body_, conn=Depends(_ready), token=Write):
    return {"uid": _run(music_listening.save_playlist, conn, body, uid)}


@router.delete("/playlists/{uid}", status_code=204)
def delete_playlist(uid: str, conn=Depends(_ready), token=Write):
    music_listening.delete_playlist(conn, uid)
    return Response(status_code=204)


@router.post("/playlists/{uid}/restore")
def restore_playlist(uid: str, conn=Depends(_ready), token=Write):
    _run(music_listening.restore_playlist, conn, uid)
    return {"uid": uid}


@router.get("/playlists/{uid}/picture")
def picture(uid: str, conn=Depends(_ready), token=Read):
    return Response(_run(music_listening.picture, conn, uid), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.put("/playlists/{uid}/picture")
async def set_picture(uid: str, file: UploadFile | None = File(None), conn=Depends(_ready), token=Write):
    """Sends the picture; without a file the picture is removed."""
    data = await file.read(MAX_PICTURE + 1) if file is not None else b""
    if len(data) > MAX_PICTURE:
        raise _fail(422, "invalid", "The picture is too large.")
    _run(music_listening.set_picture, conn, uid, data)
    return {"uid": uid}


@router.get("/stats")
def stats(range: str = "year", conn=Depends(_ready), token=Read):
    start, end = book_stats.period(range if range in ("week", "month", "year", "all") else "year", clock.today())
    return music_listening.stats(conn, start, end)
