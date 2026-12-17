"""Sound's Library care: the reads and changes behind duplicates, genres, artists, lyrics, matching, file names and the
list of changes (music_care.py). Signed in by the normal session.
"""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from .. import db, music_acoustid, music_add, music_care, music_fill, music_lyrics
from ..deps import get_db
from ..media_metadata import LookupError_

router = APIRouter(prefix="/sound/care", tags=["sound"])
Body_ = Annotated[dict[str, Any], Body()]
MAX_COVER = 10 * 1024 * 1024


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise HTTPException(404, "That is no longer here") from None
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from None
    except LookupError_ as exc:
        said = "is busy right now. Try again in a minute." if exc.status in (429, 503) else "could not be reached. Try again later."
        raise HTTPException(502, f"MusicBrainz {said}") from None
    except OSError as exc:
        raise HTTPException(500, f"The files could not be changed: {exc.strerror}") from None


def _ids(body: dict[str, Any]) -> list[int]:
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        raise HTTPException(422, "ids is a list of songs")
    return ids


def _names(body: dict[str, Any]) -> list[str]:
    names = body.get("from")
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise HTTPException(422, "from is a list of names")
    return names


def _brainz_on(conn) -> None:
    if "musicbrainz" in db.sources_off(conn):
        raise HTTPException(422, "MusicBrainz is off. Turn it on in Curodav: Settings, Library, Find details.")


@router.get("/duplicates")
def duplicates(artist: bool = True, title: bool = True, duration: bool = True, conn=Depends(get_db)):
    return {"groups": _run(music_care.duplicates, conn, artist, title, duration)}


@router.post("/trash")
def trash(body: Body_, conn=Depends(get_db)):
    keep = body.get("keep")
    return {"removed": _run(music_care.trash, conn, _ids(body), keep if isinstance(keep, int) else None)}


@router.get("/genres")
def genres(conn=Depends(get_db)):
    return _run(music_care.genres, conn)


@router.post("/genres")
def change_genres(body: Body_, conn=Depends(get_db)):
    return {"changed": _run(music_care.set_genre, conn, _names(body), str(body.get("to") or ""))}


@router.get("/match-songs")
def match_songs(title: str = "", artist: str = "", album: str = "", conn=Depends(get_db)):
    _brainz_on(conn)
    if not title.strip():
        raise HTTPException(422, "Type a title first")
    return _run(music_care.find_songs, title.strip(), artist.strip(), album.strip())


@router.get("/identify/{track_id}")
def identify(track_id: int, conn=Depends(get_db)):
    """MusicBrainz's candidates for a song recognised by its sound (AcoustID)."""
    return _run(music_acoustid.identify, conn, track_id)


@router.get("/origins")
def origins(conn=Depends(get_db)):
    """What Sound could not fill in by itself: artists without a country, albums without a language (music_fill.py)."""
    return music_fill.review(conn)


@router.post("/origins/artist")
def origin_artist(body: Body_, conn=Depends(get_db)):
    """Body: {"name": "...", "country": "RO"}. The artist's country, chosen by the user."""
    _run(music_fill.set_country, conn, str(body.get("name") or ""), str(body.get("country") or ""))
    return {"kept": True}


@router.post("/origins/album")
def origin_album(body: Body_, conn=Depends(get_db)):
    """Body: {"ids": [...], "language": "jpn"}. Written into the album's files, as a song's Language row does."""
    language = str(body.get("language") or "").strip()
    if not language:
        raise HTTPException(422, "Choose a language")
    return {"changed": _run(music_care.edit_many, conn, _ids(body), {"language": language})}


@router.get("/songs/{track_id}")
def song(track_id: int, conn=Depends(get_db)):
    return _run(music_care.details, conn, track_id)


@router.post("/songs/{track_id}")
def change_song(track_id: int, body: Body_, conn=Depends(get_db)):
    lyrics, cover = body.get("lyrics"), body.get("cover")
    if cover is not None:
        try:
            cover = base64.b64decode(str(cover), validate=True)
        except binascii.Error:
            raise HTTPException(422, "The cover could not be read") from None
        if len(cover) > MAX_COVER:
            raise HTTPException(422, "The cover is over 10 MB")
    artists = body.get("artists")
    if artists is not None and not isinstance(artists, list):
        raise HTTPException(422, "artists is a list of names")
    return {"changed": _run(music_care.edit, conn, track_id, body, None if lyrics is None else str(lyrics), cover, artists)}


def _cover(value) -> bytes | None:
    if value is None:
        return None
    try:
        cover = base64.b64decode(str(value), validate=True)
    except binascii.Error:
        raise HTTPException(422, "The cover could not be read") from None
    if len(cover) > MAX_COVER:
        raise HTTPException(422, "The cover is over 10 MB")
    return cover


@router.post("/incoming", status_code=201)
def receive_song(file: UploadFile = File(...), conn=Depends(get_db)):
    """Add a song, first step: the file waits aside and its own details come back to be checked."""
    return _run(music_add.receive, conn, file.filename or "", file.file)


@router.post("/incoming/{token}")
def add_song(token: str, body: Body_, conn=Depends(get_db)):
    """Add a song, second step: the checked details go into the file, which moves into the music."""
    artists = body.get("artists")
    if artists is not None and not isinstance(artists, list):
        raise HTTPException(422, "artists is a list of names")
    tags = body.get("tags")
    if not isinstance(tags, dict):
        raise HTTPException(422, "tags is an object")
    return _run(music_add.add, conn, token, tags, artists, _cover(body.get("cover")), str(body.get("playlist") or ""))


@router.post("/incoming/{token}/drop", status_code=204)
def drop_song(token: str):
    music_add.drop(token)


@router.post("/bulk")
def change_songs(body: Body_, conn=Depends(get_db)):
    changes, artists = body.get("changes"), body.get("artists")
    if not isinstance(changes, dict) or artists is not None and not isinstance(artists, list):
        raise HTTPException(422, "changes is a set of fields, artists a list of names")
    return {"changed": _run(music_care.edit_many, conn, _ids(body), changes, artists, _cover(body.get("cover")))}


@router.get("/artists")
def artists(conn=Depends(get_db)):
    return {"suggestions": _run(music_care.artist_suggestions, conn), "merges": music_care.merges(conn)}


@router.post("/artists/merges/{batch}/undo")
def undo_merge(batch: str, conn=Depends(get_db)):
    return _run(music_care.undo_merge, conn, batch)


@router.post("/artists")
def change_artists(body: Body_, conn=Depends(get_db)):
    return {"changed": _run(music_care.set_artist, conn, str(body.get("kind") or ""), _names(body), str(body.get("to") or ""))}


@router.get("/lyrics")
def lyrics(conn=Depends(get_db)):
    return _run(music_care.lyrics_overview, conn)


@router.get("/lyrics/{track_id}")
def lyrics_of(track_id: int, conn=Depends(get_db)):
    return _run(music_care.lyrics_of, conn, track_id)


@router.get("/lyrics/{track_id}/search")
def lyrics_search(track_id: int, conn=Depends(get_db)):
    return _run(music_care.lyrics_search, conn, track_id)


@router.post("/lyrics/{track_id}")
def set_lyrics(track_id: int, body: Body_, conn=Depends(get_db)):
    _run(music_care.set_lyrics, conn, track_id, str(body.get("text") or ""))
    music_care.rescan(conn)
    return {"id": track_id}


@router.post("/fetch-lyrics")
def fetch_lyrics(body: Body_, request: Request, conn=Depends(get_db)):
    if not music_lyrics.online(conn):
        raise HTTPException(422, "Online lyrics are switched off")
    ids = _ids(body)
    return _run(music_care.start, request.app.state.settings.db_path, "Finding lyrics", lambda c, progress: music_care.fetch_lyrics(c, ids, progress))


@router.get("/job")
def job():
    return music_care.job()


@router.get("/albums")
def albums(conn=Depends(get_db)):
    return {"albums": _run(music_care.albums, conn)}


@router.get("/match")
def match(artist: str = "", album: str = "", tracks: int = 0, conn=Depends(get_db)):
    _brainz_on(conn)
    if not (artist.strip() or album.strip()):
        raise HTTPException(422, "Type an artist or an album first")
    return _run(music_care.find_releases, artist.strip(), album.strip(), tracks)


@router.get("/release/{release_id}")
def release(release_id: str, conn=Depends(get_db)):
    """One MusicBrainz release with its tracks, for Add an album."""
    _brainz_on(conn)
    found = _run(music_care.music_brainz.release, release_id)
    if not found:
        raise HTTPException(404, "MusicBrainz has no such release")
    return found


@router.get("/release/{release_id}/cover")
def release_cover(release_id: str, conn=Depends(get_db)):
    _brainz_on(conn)
    data = _run(music_care.music_brainz.cover, release_id)
    if not data:
        raise HTTPException(404, "That release has no cover")
    return Response(data, media_type="image/png" if data[:4] == b"\x89PNG" else "image/jpeg")


@router.post("/match-albums")
def match_albums(body: Body_, request: Request, conn=Depends(get_db)):
    _brainz_on(conn)
    wanted = body.get("albums")
    if wanted is not None and not (isinstance(wanted, list) and wanted and all(
            isinstance(a, list) and len(a) == 2 and all(isinstance(x, str) for x in a) for a in wanted)):
        raise HTTPException(422, "albums is a list of [artist, album]")
    pairs = None if wanted is None else [tuple(a) for a in wanted]
    return _run(music_care.start, request.app.state.settings.db_path, "Matching albums", lambda c, progress: music_care.match_albums(c, pairs, progress))


def _albums(body: dict[str, Any]) -> list[tuple[str, str]]:
    wanted = body.get("albums")
    if not (isinstance(wanted, list) and wanted and all(isinstance(a, list) and len(a) == 2 and all(isinstance(x, str) for x in a) for a in wanted)):
        raise HTTPException(422, "albums is a list of [artist, album]")
    return [tuple(a) for a in wanted]


@router.post("/albums/own")
def keep_own(body: Body_, conn=Depends(get_db)):
    """Albums kept with their own details, never matched by themselves again; own false makes them matchable again."""
    return {"changed": _run(music_care.keep_own, conn, _albums(body), bool(body.get("own", True)))}


@router.get("/loose")
def loose(conn=Depends(get_db)):
    """Songs not matched on MusicBrainz (Library care, Tags, Songs)."""
    return {"songs": _run(music_care.loose, conn), "listens": music_care._can_listen(conn)}


@router.get("/loose/{track_id}/find")
def find_loose(track_id: int, sound: bool = False, title: str = "", artist: str = "", album: str = "", conn=Depends(get_db)):
    _brainz_on(conn)
    if not sound and not title.strip():
        raise HTTPException(422, "Type a title first")
    return _run(music_care.find_song, conn, track_id, sound, title.strip(), artist.strip(), album.strip())


@router.post("/loose/{track_id}")
def apply_loose(track_id: int, body: Body_, conn=Depends(get_db)):
    _brainz_on(conn)
    return {"changed": _run(music_care.apply_song, conn, track_id, body.get("row"))}


@router.post("/loose-own")
def keep_own_songs(body: Body_, conn=Depends(get_db)):
    return {"changed": _run(music_care.keep_own_songs, conn, _ids(body), bool(body.get("own", True)))}


@router.post("/match-loose")
def match_loose(body: Body_, request: Request, conn=Depends(get_db)):
    _brainz_on(conn)
    wanted = None if body.get("ids") is None else _ids(body)
    return _run(music_care.start, request.app.state.settings.db_path, "Matching songs", lambda c, progress: music_care.match_songs(c, wanted, progress))


@router.post("/match/pairs")
def match_pairs(body: Body_, conn=Depends(get_db)):
    _brainz_on(conn)
    return _run(music_care.release_pairs, conn, _ids(body), str(body.get("release") or ""))


@router.post("/match")
def apply_match(body: Body_, conn=Depends(get_db)):
    _brainz_on(conn)
    return {"changed": _run(music_care.apply_release, conn, _ids(body), str(body.get("release") or ""))}


@router.get("/wrong-matches")
def wrong_matches(conn=Depends(get_db)):
    """Songs a match made into other songs, with the details they had (Library care, Review)."""
    return {"songs": _run(music_care.wrong_matches, conn)}


@router.post("/wrong-matches/put-back")
def put_back(body: Body_, conn=Depends(get_db)):
    changes = body.get("changes")
    if not isinstance(changes, list) or not changes or not all(isinstance(c, int) for c in changes):
        raise HTTPException(422, "changes is a list of matches")
    return {"changed": _run(music_care.put_back, conn, changes)}


@router.get("/names")
def names(folder: str = "", file: str = "", conn=Depends(get_db)):
    kept = music_care.templates(conn)
    folder, file = folder or kept["folder"], file or kept["file"]
    return {"folder": folder, "file": file, "moves": _run(music_care.plan_moves, conn, folder, file)}


@router.post("/names")
def apply_names(body: Body_, conn=Depends(get_db)):
    return {"moved": _run(music_care.apply_moves, conn, str(body.get("folder") or ""), str(body.get("file") or ""), _ids(body))}


@router.get("/changes")
def changes(conn=Depends(get_db)):
    return {"changes": music_care.changes(conn), "bin": music_care.bin_size()}


@router.post("/changes/{batch}/undo")
def undo(batch: str, conn=Depends(get_db)):
    return _run(music_care.undo, conn, batch)


@router.post("/bin/empty")
def empty_bin(conn=Depends(get_db)):
    return {"freed": _run(music_care.empty_bin, conn)}
