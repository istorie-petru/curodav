"""Music over /api/v1/media/music for the phone Media app: the track index, streams and covers, lyrics, plays,
favourites, playlists, collections and listening figures. Reading needs read:media, changes write:media.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

import anyio

from fastapi import Body, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from .. import api_contract, book_stats, clock, modules, music, music_fill, music_latin, music_listening, music_loudness, music_lyrics, music_m3u, stable_ids
from ..api_auth import require
from ..api_answers import etagged
from ..api_contract import takes
from ..api_models import bodies_media
from ..api_models import music as m
from ..api_models.common import Uid
from ..deps import get_db

router = api_contract.router("/api/v1/media/music")
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))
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


async def _picture(file: UploadFile | None) -> bytes:
    data = await file.read(MAX_PICTURE + 1) if file is not None else b""
    if len(data) > MAX_PICTURE:
        raise _fail(422, "invalid", "The picture is too large.")
    return data


def _ready(conn=Depends(get_db)):
    if not modules.is_enabled(music.MODULE_KEY):
        raise _fail(404, "not_found", "The Library is switched off on this server.")
    return conn


def _track(track_id: str, token=Read, conn=Depends(_ready)) -> int:
    """A song by its uid, or by its number until 6.0. The token is checked first, so nobody without one learns which songs exist."""
    return _run(stable_ids.number, conn, "music_tracks", track_id)


Track = Annotated[int, Depends(_track)]


def _file(conn, track_id: int):
    t = music.track(conn, track_id)
    path = music.inside(music.folder(), t["path"]) if t else None
    if path is None:
        raise _fail(404, "not_found", "No such track.")
    return t, path


@router.get("/tracks", response_model=m.MusicTracks, operation_id="musicTracks")
def tracks(since: str = Query("", description="A cursor from an earlier answer: only what changed since then"), conn=Depends(_ready), token=Read):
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
    from .. import list_changes

    return {**list_changes.answer(conn, "music tracks", found, "path", since), "scannable": read is not None, "moved": music.moves(conn),
            "artist_pictures": pictures}


@router.get("/library", response_model=m.MusicLibrary, operation_id="musicLibrary")
def library(request: Request, conn=Depends(_ready), token=Read):
    """The whole library as Sound in the browser shows it: songs, playlists, collections, favourites and pictures. Sent with an
    ETag: asked again with If-None-Match, an unchanged library is a short 304."""
    return etagged(request, music_listening.library(conn, clock.today()))


@router.get("/artists/picture", operation_id="musicArtistPicture", **api_contract.binary("image/jpeg", page=True))
def artist_picture(name: str = "", conn=Depends(_ready), token=Read):
    """An artist's own picture, as the web keeps it; 404 when they have none."""
    from .. import music_care

    name = music_latin.original(conn, name)
    return Response(_run(music_care.artist_picture, name), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=604800"})


@router.put("/artists/picture", response_model=m.MusicKept, operation_id="musicSetArtistPicture")
async def set_artist_picture(name: str = Form(""), file: UploadFile | None = File(None), conn=Depends(_ready), token=Write):
    """The artist's own picture, kept as artist.jpg in their folder; without a file it is removed."""
    from .. import music_care

    data = await _picture(file)
    return {"kept": _run(music_care.set_artist_picture, music_latin.original(conn, name), data)}


@router.post("/scan", response_model=m.MusicScan, operation_id="musicScan")
def scan(conn=Depends(_ready), token=Write):
    root, read = music.folder(), music.reader()
    if root is None or read is None:
        raise _fail(422, "invalid", "The server cannot read tags: the mutagen package is missing, or there is no music folder.")
    return music.scan(conn, root, read)


@router.get("/tracks/{track_id}/stream", operation_id="musicStream", **api_contract.binary("audio/mpeg", page=True))
def stream(track_id: Track, conn=Depends(_ready), token=Read):
    path = _file(conn, track_id)[1]
    return FileResponse(path, media_type=music.media_type(path))  # answers Range requests


@router.get("/tracks/{track_id}/cover", operation_id="musicCover", **api_contract.binary("image/jpeg", page=True))
async def cover(request: Request, track_id: Track, size: int = 0, conn=Depends(_ready), token=Read):
    path = _file(conn, track_id)[1]
    etag = music.cover_etag(path, size)
    headers = {"Cache-Control": "private, max-age=86400", **({"ETag": etag} if etag else {})}
    if etag and request.headers.get("if-none-match") == etag:  # the phone or page has it: nothing read or scaled
        return Response(status_code=304, headers=headers)
    found = await anyio.to_thread.run_sync(music.cover_answer, path, size, limiter=music.cover_limiter())  # the covers' own threads
    if found is None:
        raise _fail(404, "not_found", "This track has no cover.")
    return Response(found[0], media_type=found[1], headers=headers) if isinstance(found, tuple) else FileResponse(found, headers=headers)


@router.get("/tracks/{track_id}/gain", response_model=m.MusicGain, operation_id="musicGain")
def gain(track_id: Track, conn=Depends(_ready), token=Read):
    """The song's own volume correction (ReplayGain, in dB), null when its file says none."""
    found = music_loudness.of_track(conn, track_id)
    if found is None:  # not measured yet: the file's own tags, if it has them
        tagged = music_loudness.measure(_file(conn, track_id)[1], None)
        found = music_loudness.gain(*tagged) if tagged else None
    return {"gain": found}


@router.get("/tracks/{track_id}/lyrics", response_model=m.MusicLyrics, operation_id="musicLyrics")
def lyrics(track_id: Track, again: bool = False, beside: bool = False, conn=Depends(_ready), token=Read):
    """The words, in Latin letters when Settings say so, with the ones the song has under `original`. `beside` always gives the
    song's own words, with their Latin letters under `latin`."""
    t, path = _file(conn, track_id)
    rel = music_listening.relative(music.folder(), t["path"])
    found = music_lyrics.find(conn, rel, path, t, again)
    if beside:
        return {**found, "latin": music_fill.lyrics_in_latin(conn, t, found), "online": music_lyrics.online(conn)}
    if music_latin.shown(conn):  # Japanese, Korean, Chinese and Cyrillic words in Latin letters, the originals beside them
        latin = music_fill.lyrics_in_latin(conn, t, found)
        if latin["synced"] or latin["plain"]:
            found = {**found, "original": {"synced": found["synced"], "plain": found["plain"]},
                     "synced": latin["synced"] or found["synced"], "plain": latin["plain"] or found["plain"]}
    return {**found, "online": music_lyrics.online(conn)}


@router.get("/lyrics-online", response_model=m.MusicOnline, operation_id="musicLyricsOnlineState")
def lyrics_online_state(conn=Depends(_ready), token=Read):
    return {"online": music_lyrics.online(conn)}


@router.put("/lyrics-online", response_model=m.MusicOnline, operation_id="musicLyricsOnline")
def lyrics_online(body: takes(bodies_media.MusicSwitchBody), conn=Depends(_ready), token=Write):
    """Body: {"on": true}. Whether missing lyrics may be asked of LRCLIB."""
    music_lyrics.set_online(conn, bool(body.get("on")))
    return {"online": music_lyrics.online(conn)}


@router.put("/letters", response_model=m.MusicLetters, operation_id="musicLetters")
def letters(body: takes(bodies_media.MusicSwitchBody), conn=Depends(_ready), token=Write):
    """Body: {"on": false}. Whether Japanese, Korean, Chinese and Cyrillic show in Latin letters (web and phone)."""
    music_latin.set_shown(conn, bool(body.get("on")))
    return {"on": music_latin.shown(conn)}


@router.get("/genres", response_model=m.MusicGenreList, operation_id="musicGenreList")
def genre_list(conn=Depends(_ready), token=Read):
    return {"genres": music.genres(conn), "built_in": sorted(music.GENRES, key=str.casefold)}


@router.put("/genres", response_model=m.MusicGenreNames, operation_id="musicSetGenreList")
def set_genre_list(body: takes(bodies_media.MusicGenresBody), conn=Depends(_ready), token=Write):
    """The genre list songs pick from; null goes back to the built-in one. Songs keep the genres they have."""
    return {"genres": _run(music.set_genres, conn, body.get("genres"))}


@router.post("/plays", response_model=m.MusicAdded, operation_id="musicPlays")
def plays(body: takes(bodies_media.MusicPlaysBody), conn=Depends(_ready), token=Write):
    return {"added": _run(music_listening.add_plays, conn, body.get("plays"))}


@router.put("/favourites", response_model=m.MusicPath, operation_id="musicFavourite")
def favourite(body: takes(bodies_media.MusicFavouriteBody), conn=Depends(_ready), token=Write):
    path = str(body.get("path") or "")
    if not path:
        raise _fail(422, "invalid", "path is needed")
    return {"path": music_listening.set_favourite(conn, path, bool(body.get("on", True)))}


@router.get("/playlists", response_model=m.MusicPlaylists, operation_id="musicPlaylists")
def playlists(conn=Depends(_ready), token=Read):
    return {"items": music_listening.playlists(conn), "collections": music_listening.collections(conn, clock.today())}


@router.post("/playlists", status_code=201, response_model=Uid, operation_id="musicNewPlaylist")
def new_playlist(body: takes(bodies_media.PlaylistBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(music_listening.save_playlist, conn, body)}


@router.post("/playlists/import", status_code=201, response_model=m.MusicImported, operation_id="musicImportPlaylist")
async def import_playlist(file: UploadFile = File(...), conn=Depends(_ready), token=Write):
    """A new playlist from an M3U or M3U8 file of any player."""
    return _run(music_m3u.import_, conn, file.filename or "", await file.read(music_m3u.MAX_BYTES + 1))


@router.get("/playlists/{uid}/m3u", operation_id="musicPlaylistM3u", **api_contract.binary("audio/x-mpegurl"))
def playlist_m3u(uid: str, conn=Depends(_ready), token=Read):
    """The playlist as an M3U file, its paths relative to the music folder."""
    name, text = _run(music_m3u.export, conn, uid)
    return Response(text, media_type="audio/x-mpegurl; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.patch("/playlists/{uid}", response_model=Uid, operation_id="musicChangePlaylist")
def change_playlist(uid: str, body: takes(bodies_media.PlaylistBody), conn=Depends(_ready), token=Write):
    return {"uid": _run(music_listening.save_playlist, conn, body, uid)}


@router.delete("/playlists/{uid}", status_code=204, operation_id="musicDeletePlaylist")
def delete_playlist(uid: str, conn=Depends(_ready), token=Write):
    music_listening.delete_playlist(conn, uid)
    return Response(status_code=204)


@router.post("/playlists/{uid}/restore", response_model=Uid, operation_id="musicRestorePlaylist")
def restore_playlist(uid: str, conn=Depends(_ready), token=Write):
    _run(music_listening.restore_playlist, conn, uid)
    return {"uid": uid}


@router.get("/playlists/{uid}/picture", operation_id="musicPicture", **api_contract.binary("image/jpeg", page=True))
def picture(uid: str, conn=Depends(_ready), token=Read):
    return Response(_run(music_listening.picture, conn, uid), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.put("/playlists/{uid}/picture", response_model=Uid, operation_id="musicSetPicture")
async def set_picture(uid: str, file: UploadFile | None = File(None), conn=Depends(_ready), token=Write):
    """Sends the picture; without a file the picture is removed."""
    data = await _picture(file)
    _run(music_listening.set_picture, conn, uid, data)
    return {"uid": uid}


@router.get("/stats", response_model=m.MusicStats, operation_id="musicStats")
def stats(range: str = "year", conn=Depends(_ready), token=Read):
    start, end = book_stats.period(range if range in ("week", "month", "year", "all") else "year", clock.today())
    return music_listening.stats(conn, start, end)
