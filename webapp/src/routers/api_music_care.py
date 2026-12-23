"""Sound's Library care: the reads and changes behind duplicates, genres, artists, lyrics, matching, file names and the
list of changes (music_care.py), at /api/v1/media/music/care. Reading needs read:media, changing write:media.
canon: 8. Sound, 23. Spheres and the ecosystem
"""

from __future__ import annotations

import base64
import binascii
from typing import Any

from fastapi import Body, Depends, File, Request, UploadFile
from fastapi.responses import Response

from .. import api_contract, db, music_acoustid, music_add, music_care, music_fill, music_lyrics, stable_ids
from ..api_auth import require
from ..api_contract import takes
from ..api_models import bodies_media
from ..api_models import music_care as m
from ..api_models.music import MusicKept, MusicWords
from ..media_metadata import LookupError_
from ..music_tags import UnsupportedFormatError
from .api_music import Track, _fail, _ready

router = api_contract.router("/api/v1/media/music/care")
Read = Depends(require("read:media"))
Write = Depends(require("write:media"))
MAX_COVER = 10 * 1024 * 1024


def _run(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except KeyError:
        raise _fail(404, "not_found", "That is no longer here") from None
    except (ValueError, TypeError, UnsupportedFormatError) as exc:
        raise _fail(422, "invalid", str(exc)) from None
    except LookupError_ as exc:
        said = "is busy right now. Try again in a minute." if exc.status in (429, 503) else "could not be reached. Try again later."
        raise _fail(502, "source_down", f"MusicBrainz {said}") from None
    except OSError as exc:
        raise _fail(500, "server_error", f"The files could not be changed: {exc.strerror}") from None


def _ids(conn, body: dict[str, Any]) -> list[int]:
    """The songs a body names, each by its uid, or by its number until 6.0. One that is gone meanwhile is passed over."""
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, (int, str)) for i in ids):
        raise _fail(422, "invalid", "ids is a list of songs")
    found = []
    for ref in ids:
        try:
            found.append(stable_ids.number(conn, "music_tracks", ref))
        except KeyError:
            continue
    if not found:
        raise _fail(404, "not_found", "That is no longer here")
    return found


def _number(conn, ref: int | str) -> int:
    return _run(stable_ids.number, conn, "music_tracks", ref)


def _named(conn, answer):
    return stable_ids.named(conn, "music_tracks", answer)


def _names(body: dict[str, Any]) -> list[str]:
    names = body.get("from")
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise _fail(422, "invalid", "from is a list of names")
    return names


def _brainz_on(conn) -> None:
    if "musicbrainz" in db.sources_off(conn):
        raise _fail(422, "invalid", "MusicBrainz is off. Turn it on in Curodav: Settings, Library, Find details.")


@router.get("/duplicates", response_model=m.MusicDuplicates, operation_id="musicCareDuplicates")
def duplicates(artist: bool = True, title: bool = True, duration: bool = True, conn=Depends(_ready), token=Read):
    return _named(conn, {"groups": _run(music_care.duplicates, conn, artist, title, duration)})


@router.post("/trash", response_model=m.MusicRemoved, operation_id="musicCareTrash")
def trash(body: takes(bodies_media.SongsTrashBody), conn=Depends(_ready), token=Write):
    keep = body.get("keep")
    return {"removed": _run(music_care.trash, conn, _ids(conn, body), None if keep is None else _number(conn, keep))}


@router.get("/genres", response_model=m.MusicCareGenres, operation_id="musicCareGenres")
def genres(conn=Depends(_ready), token=Read):
    return _run(music_care.genres, conn)


@router.post("/genres", response_model=m.MusicChanged, operation_id="musicCareChangeGenres")
def change_genres(body: takes(bodies_media.MusicNamesBody), conn=Depends(_ready), token=Write):
    return {"changed": _run(music_care.set_genre, conn, _names(body), str(body.get("to") or ""))}


@router.get("/match-songs", response_model=m.MusicFoundSongs, operation_id="musicCareMatchSongs")
def match_songs(title: str = "", artist: str = "", album: str = "", conn=Depends(_ready), token=Read):
    _brainz_on(conn)
    if not title.strip():
        raise _fail(422, "invalid", "Type a title first")
    return _run(music_care.find_songs, title.strip(), artist.strip(), album.strip())


@router.get("/identify/{track_id}", response_model=m.MusicFoundSongs, operation_id="musicCareIdentify")
def identify(track_id: Track, conn=Depends(_ready), token=Read):
    """MusicBrainz's candidates for a song recognised by its sound (AcoustID)."""
    return _run(music_acoustid.identify, conn, track_id)


@router.get("/origins", response_model=m.MusicOrigins, operation_id="musicCareOrigins")
def origins(conn=Depends(_ready), token=Read):
    """What Sound could not fill in by itself: artists without a country, albums without a language (music_fill.py)."""
    return _named(conn, music_fill.review(conn))


@router.post("/origins/artist", response_model=MusicKept, operation_id="musicCareOriginArtist")
def origin_artist(body: takes(bodies_media.ArtistCountryBody), conn=Depends(_ready), token=Write):
    """Body: {"name": "...", "country": "RO"}. The artist's country, chosen by the user."""
    _run(music_fill.set_country, conn, str(body.get("name") or ""), str(body.get("country") or ""))
    return {"kept": True}


@router.post("/origins/album", response_model=m.MusicChanged, operation_id="musicCareOriginAlbum")
def origin_album(body: takes(bodies_media.SongsLanguageBody), conn=Depends(_ready), token=Write):
    """Body: {"ids": [...], "language": "jpn"}. Written into the album's files, as a song's Language row does."""
    language = str(body.get("language") or "").strip()
    if not language:
        raise _fail(422, "invalid", "Choose a language")
    return {"changed": _run(music_care.edit_many, conn, _ids(conn, body), {"language": language})}


@router.get("/songs/{track_id}", response_model=m.MusicSong, operation_id="musicCareSong")
def song(track_id: Track, conn=Depends(_ready), token=Read):
    return _run(music_care.details, conn, track_id)


@router.post("/songs/{track_id}", response_model=m.MusicChanged, operation_id="musicCareChangeSong")
def change_song(track_id: Track, body: takes(bodies_media.SongBody), conn=Depends(_ready), token=Write):
    lyrics, cover = body.get("lyrics"), body.get("cover")
    if cover is not None:
        try:
            cover = base64.b64decode(str(cover), validate=True)
        except binascii.Error:
            raise _fail(422, "invalid", "The cover could not be read") from None
        if len(cover) > MAX_COVER:
            raise _fail(422, "invalid", "The cover is over 10 MB")
    artists = body.get("artists")
    if artists is not None and not isinstance(artists, list):
        raise _fail(422, "invalid", "artists is a list of names")
    return {"changed": _run(music_care.edit, conn, track_id, body, None if lyrics is None else str(lyrics), cover, artists)}


def _cover(value) -> bytes | None:
    if value is None:
        return None
    try:
        cover = base64.b64decode(str(value), validate=True)
    except binascii.Error:
        raise _fail(422, "invalid", "The cover could not be read") from None
    if len(cover) > MAX_COVER:
        raise _fail(422, "invalid", "The cover is over 10 MB")
    return cover


@router.post("/incoming", status_code=201, response_model=m.MusicIncoming, operation_id="musicCareReceiveSong")
def receive_song(file: UploadFile = File(...), conn=Depends(_ready), token=Write):
    """Add a song, first step: the file waits aside and its own details come back to be checked."""
    return _named(conn, _run(music_add.receive, conn, file.filename or "", file.file))


@router.post("/incoming/{waiting}", response_model=m.MusicAddedSong, operation_id="musicCareAddSong")
def add_song(waiting: str, body: takes(bodies_media.SongAddBody), conn=Depends(_ready), token=Write):
    """Add a song, second step: the checked details go into the file, which moves into the music."""
    artists = body.get("artists")
    if artists is not None and not isinstance(artists, list):
        raise _fail(422, "invalid", "artists is a list of names")
    tags = body.get("tags")
    if not isinstance(tags, dict):
        raise _fail(422, "invalid", "tags is an object")
    return _named(conn, _run(music_add.add, conn, waiting, tags, artists, _cover(body.get("cover")), str(body.get("playlist") or "")))


@router.post("/incoming/{waiting}/drop", status_code=204, operation_id="musicCareDropSong")
def drop_song(waiting: str, token=Write):
    music_add.drop(waiting)


@router.post("/bulk", response_model=m.MusicChanged, operation_id="musicCareChangeSongs")
def change_songs(body: takes(bodies_media.SongsChangeBody), conn=Depends(_ready), token=Write):
    changes, artists = body.get("changes"), body.get("artists")
    if not isinstance(changes, dict) or artists is not None and not isinstance(artists, list):
        raise _fail(422, "invalid", "changes is a set of fields, artists a list of names")
    return {"changed": _run(music_care.edit_many, conn, _ids(conn, body), changes, artists, _cover(body.get("cover")))}


@router.get("/artists", response_model=m.MusicCareArtists, operation_id="musicCareArtists")
def artists(conn=Depends(_ready), token=Read):
    return _named(conn, {"suggestions": _run(music_care.artist_suggestions, conn), "merges": music_care.merges(conn)})


@router.post("/artists/merges/{batch}/undo", response_model=m.MusicUndone, operation_id="musicCareUndoMerge")
def undo_merge(batch: str, conn=Depends(_ready), token=Write):
    return _run(music_care.undo_merge, conn, batch)


@router.post("/artists", response_model=m.MusicChanged, operation_id="musicCareChangeArtists")
def change_artists(body: takes(bodies_media.MusicArtistNamesBody), conn=Depends(_ready), token=Write):
    return {"changed": _run(music_care.set_artist, conn, str(body.get("kind") or ""), _names(body), str(body.get("to") or ""))}


@router.get("/lyrics", response_model=m.MusicCareLyrics, operation_id="musicCareLyrics")
def lyrics(conn=Depends(_ready), token=Read):
    return _named(conn, _run(music_care.lyrics_overview, conn))


@router.get("/lyrics/{track_id}", response_model=MusicWords, operation_id="musicCareLyricsOf")
def lyrics_of(track_id: Track, conn=Depends(_ready), token=Read):
    return _run(music_care.lyrics_of, conn, track_id)


@router.get("/lyrics/{track_id}/search", response_model=m.MusicLyricsResults, operation_id="musicCareLyricsSearch")
def lyrics_search(track_id: Track, conn=Depends(_ready), token=Read):
    return _run(music_care.lyrics_search, conn, track_id)


@router.post("/lyrics/{track_id}", response_model=m.MusicTrackId, operation_id="musicCareSetLyrics")
def set_lyrics(track_id: Track, body: takes(bodies_media.LyricsBody), conn=Depends(_ready), token=Write):
    _run(music_care.set_lyrics, conn, track_id, str(body.get("text") or ""))
    music_care.rescan(conn)
    return _named(conn, {"id": track_id})


@router.post("/fetch-lyrics", response_model=m.MusicJob, operation_id="musicCareFetchLyrics")
def fetch_lyrics(body: takes(bodies_media.SongsBody), request: Request, conn=Depends(_ready), token=Write):
    if not music_lyrics.online(conn):
        raise _fail(422, "invalid", "Online lyrics are switched off")
    ids = _ids(conn, body)
    return _run(music_care.start, request.app.state.settings.db_path, "Finding lyrics", lambda c, progress: music_care.fetch_lyrics(c, ids, progress))


@router.get("/job", response_model=m.MusicJob, operation_id="musicCareJob")
def job(token=Read):
    return music_care.job()


@router.get("/albums", response_model=m.MusicAlbums, operation_id="musicCareAlbums")
def albums(conn=Depends(_ready), token=Read):
    return _named(conn, {"albums": _run(music_care.albums, conn)})


@router.get("/match", response_model=m.MusicFoundReleases, operation_id="musicCareMatch")
def match(artist: str = "", album: str = "", tracks: int = 0, conn=Depends(_ready), token=Read):
    _brainz_on(conn)
    if not (artist.strip() or album.strip()):
        raise _fail(422, "invalid", "Type an artist or an album first")
    return _run(music_care.find_releases, artist.strip(), album.strip(), tracks)


@router.get("/release/{release_id}", response_model=m.MusicRelease, operation_id="musicCareRelease")
def release(release_id: str, conn=Depends(_ready), token=Read):
    """One MusicBrainz release with its tracks, for Add an album."""
    _brainz_on(conn)
    found = _run(music_care.music_brainz.release, release_id)
    if not found:
        raise _fail(404, "not_found", "MusicBrainz has no such release")
    return found


@router.get("/release/{release_id}/cover", operation_id="musicCareReleaseCover", **api_contract.binary("image/jpeg", page=True))
def release_cover(release_id: str, conn=Depends(_ready), token=Read):
    _brainz_on(conn)
    data = _run(music_care.music_brainz.cover, release_id)
    if not data:
        raise _fail(404, "not_found", "That release has no cover")
    return Response(data, media_type="image/png" if data[:4] == b"\x89PNG" else "image/jpeg")


@router.post("/match-albums", response_model=m.MusicJob, operation_id="musicCareMatchAlbums")
def match_albums(body: takes(bodies_media.AlbumsBody), request: Request, conn=Depends(_ready), token=Write):
    _brainz_on(conn)
    wanted = body.get("albums")
    if wanted is not None and not (isinstance(wanted, list) and wanted and all(
            isinstance(a, list) and len(a) == 2 and all(isinstance(x, str) for x in a) for a in wanted)):
        raise _fail(422, "invalid", "albums is a list of [artist, album]")
    pairs = None if wanted is None else [tuple(a) for a in wanted]
    return _run(music_care.start, request.app.state.settings.db_path, "Matching albums", lambda c, progress: music_care.match_albums(c, pairs, progress))


def _albums(body: dict[str, Any]) -> list[tuple[str, str]]:
    wanted = body.get("albums")
    if not (isinstance(wanted, list) and wanted and all(isinstance(a, list) and len(a) == 2 and all(isinstance(x, str) for x in a) for a in wanted)):
        raise _fail(422, "invalid", "albums is a list of [artist, album]")
    return [tuple(a) for a in wanted]


@router.post("/albums/own", response_model=m.MusicChanged, operation_id="musicCareKeepOwn")
def keep_own(body: takes(bodies_media.AlbumsOwnBody), conn=Depends(_ready), token=Write):
    """Albums kept with their own details, never matched by themselves again; own false makes them matchable again."""
    return {"changed": _run(music_care.keep_own, conn, _albums(body), bool(body.get("own", True)))}


@router.get("/loose", response_model=m.MusicLooseSongs, operation_id="musicCareLoose")
def loose(conn=Depends(_ready), token=Read):
    """Songs not matched on MusicBrainz (Library care, Tags, Songs)."""
    return _named(conn, {"songs": _run(music_care.loose, conn)}) | {"listens": music_care._can_listen(conn)}


@router.get("/loose/{track_id}/find", response_model=m.MusicFoundSongs, operation_id="musicCareFindLoose")
def find_loose(track_id: Track, sound: bool = False, title: str = "", artist: str = "", album: str = "", conn=Depends(_ready), token=Read):
    _brainz_on(conn)
    if not sound and not title.strip():
        raise _fail(422, "invalid", "Type a title first")
    return _run(music_care.find_song, conn, track_id, sound, title.strip(), artist.strip(), album.strip())


@router.post("/loose/{track_id}", response_model=m.MusicChanged, operation_id="musicCareApplyLoose")
def apply_loose(track_id: Track, body: takes(bodies_media.SongMatchBody), conn=Depends(_ready), token=Write):
    _brainz_on(conn)
    return {"changed": _run(music_care.apply_song, conn, track_id, body.get("row"))}


@router.post("/loose-own", response_model=m.MusicChanged, operation_id="musicCareKeepOwnSongs")
def keep_own_songs(body: takes(bodies_media.SongsOwnBody), conn=Depends(_ready), token=Write):
    return {"changed": _run(music_care.keep_own_songs, conn, _ids(conn, body), bool(body.get("own", True)))}


@router.post("/match-loose", response_model=m.MusicJob, operation_id="musicCareMatchLoose")
def match_loose(body: takes(bodies_media.SongsMatchBody), request: Request, conn=Depends(_ready), token=Write):
    _brainz_on(conn)
    wanted = None if body.get("ids") is None else _ids(conn, body)
    return _run(music_care.start, request.app.state.settings.db_path, "Matching songs", lambda c, progress: music_care.match_songs(c, wanted, progress))


@router.post("/match/pairs", response_model=m.MusicPairs, operation_id="musicCareMatchPairs")
def match_pairs(body: takes(bodies_media.SongsReleaseBody), conn=Depends(_ready), token=Write):
    _brainz_on(conn)
    return _run(music_care.release_pairs, conn, _ids(conn, body), str(body.get("release") or ""))


@router.post("/match", response_model=m.MusicChanged, operation_id="musicCareApplyMatch")
def apply_match(body: takes(bodies_media.SongsReleaseBody), conn=Depends(_ready), token=Write):
    _brainz_on(conn)
    return {"changed": _run(music_care.apply_release, conn, _ids(conn, body), str(body.get("release") or ""))}


@router.get("/wrong-matches", response_model=m.MusicWrongMatches, operation_id="musicCareWrongMatches")
def wrong_matches(conn=Depends(_ready), token=Read):
    """Songs a match made into other songs, with the details they had (Library care, Review)."""
    return _named(conn, {"songs": _run(music_care.wrong_matches, conn)})


@router.post("/wrong-matches/put-back", response_model=m.MusicChanged, operation_id="musicCarePutBack")
def put_back(body: takes(bodies_media.SongsPutBackBody), conn=Depends(_ready), token=Write):
    changes = body.get("changes")
    if not isinstance(changes, list) or not changes or not all(isinstance(c, int) for c in changes):
        raise _fail(422, "invalid", "changes is a list of matches")
    return {"changed": _run(music_care.put_back, conn, changes)}


@router.get("/names", response_model=m.MusicMovePlan, operation_id="musicCareNames")
def names(folder: str = "", file: str = "", conn=Depends(_ready), token=Read):
    kept = music_care.templates(conn)
    folder, file = folder or kept["folder"], file or kept["file"]
    return _named(conn, {"folder": folder, "file": file, "moves": _run(music_care.plan_moves, conn, folder, file)})


@router.post("/names", response_model=m.MusicMoved, operation_id="musicCareApplyNames")
def apply_names(body: takes(bodies_media.SongsNamesBody), conn=Depends(_ready), token=Write):
    return {"moved": _run(music_care.apply_moves, conn, str(body.get("folder") or ""), str(body.get("file") or ""), _ids(conn, body))}


@router.get("/changes", response_model=m.MusicChanges, operation_id="musicCareChanges")
def changes(conn=Depends(_ready), token=Read):
    return {"changes": music_care.changes(conn), "bin": music_care.bin_size()}


@router.post("/changes/{batch}/undo", response_model=m.MusicUndone, operation_id="musicCareUndo")
def undo(batch: str, conn=Depends(_ready), token=Write):
    return _run(music_care.undo, conn, batch)


@router.post("/bin/empty", response_model=m.MusicFreed, operation_id="musicCareEmptyBin")
def empty_bin(conn=Depends(_ready), token=Write):
    return {"freed": _run(music_care.empty_bin, conn)}
