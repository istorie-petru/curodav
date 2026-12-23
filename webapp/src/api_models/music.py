"""Music: tracks, artists, lyrics, playlists, collections and listening figures. canon: 8. Sound"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import Model


class MusicNames(Model):
    """A song's names in one writing. Only the names that have a reading in Latin letters are there."""

    title: str = ""
    album: str = ""
    artist: str = ""
    albumartist: str = ""
    artists: list[str] = []
    album_artists: list[str] = []


class MusicTrack(Model):
    """`path` is told from the music folder. `duration` is in seconds, `version` is the file's time (it changes with the file).
    `latin` (library) holds the readings in Latin letters; `original` (tracks) the names the readings took the place of."""

    id: int
    uid: str
    path: str
    title: str
    artist: str
    albumartist: str
    album: str
    track: int
    disc: int
    date: str
    genre: str
    duration: float
    added_at: str
    has_cover: bool
    version: int
    plays: int
    last_played: str
    favourite: bool
    artists: list[str]
    album_artists: list[str]
    country: str
    language: str
    matched: bool
    gain: float | None = None
    latin: MusicNames = None
    original: MusicNames = None


class MusicTracks(Model):
    """`moved` tells old paths' present ones; `artist_pictures` the artists with a picture of their own and the picture's time.
    Asked with `since=<cursor>` (feature changes.since), `items` holds only the songs new or changed since, `removed` the paths of
    those gone, and `partial` is true; a cursor that cannot be served gets every song with `partial` false."""

    items: list[MusicTrack]
    scannable: bool
    moved: dict[str, str]
    artist_pictures: dict[str, int]
    cursor: str = ""
    partial: bool = False
    removed: list[str] = []


class MusicRules(Model):
    """What a playlist by rules picks; a rule left out does not count."""

    artist: str = ""
    genre: str = ""
    year_from: int = 0
    year_to: int = 0
    favourite: bool = False
    min_plays: int = 0
    added_days: int = 0
    order: Literal["recently_added", "most_played", "title", "year", "random"] = "recently_added"
    limit: int = 0


class MusicPlaylist(Model):
    """`tracks` are paths, also of songs that are gone; `rules` is null for a playlist made by hand. `picture` changes with the
    picture and is empty without one."""

    uid: str
    name: str
    description: str
    rules: MusicRules | None
    picture: str
    updated_at: str
    tracks: list[str]


class MusicCollection(Model):
    """Made from listening, never empty. `since` is the first day it counts, empty when nothing was played."""

    key: str
    name: str
    since: str
    tracks: list[str]


class MusicPlaylists(Model):
    items: list[MusicPlaylist]
    collections: list[MusicCollection]


class MusicLibrary(Model):
    """`reading` while files are still being read again; `letters` when other scripts show in Latin letters."""

    tracks: list[MusicTrack]
    playlists: list[MusicPlaylist]
    collections: list[MusicCollection]
    reading: bool
    artist_pictures: dict[str, int]
    letters: bool


class MusicKept(Model):
    kept: bool


class MusicScan(Model):
    added: int
    changed: int
    moved: int
    removed: int
    unreadable: int


class MusicGain(Model):
    gain: float | None


class MusicWords(Model):
    """A song's words: with times (LRC lines or a TTML document) or plain, empty when it has none of that kind."""

    synced: str
    plain: str


class MusicLyrics(MusicWords):
    """`source` is "file", "tags", "LRCLIB" or empty. `original` is there when `synced` and `plain` are in Latin letters instead of
    the song's own; `latin` when both were asked for."""

    source: str
    online: bool
    original: MusicWords = None
    latin: MusicWords = None


class MusicOnline(Model):
    online: bool


class MusicLetters(Model):
    on: bool


class MusicGenreNames(Model):
    genres: list[str]


class MusicGenreList(MusicGenreNames):
    built_in: list[str]


class MusicAdded(Model):
    added: int


class MusicPath(Model):
    path: str


class MusicImported(Model):
    """`missing` names at most 50 of the `missing_count` songs that were not found."""

    uid: str
    name: str
    found: int
    missing: list[str]
    missing_count: int


class MusicTopSong(Model):
    path: str
    title: str
    artist: str
    plays: int
    seconds: int


class MusicTopArtist(Model):
    artist: str
    plays: int
    seconds: int


class MusicTopAlbum(Model):
    album: str
    artist: str
    plays: int
    seconds: int


class MusicStats(Model):
    from_: str = Field(alias="from")
    to: str
    plays: int
    seconds: int
    days: int
    songs: list[MusicTopSong]
    artists: list[MusicTopArtist]
    albums: list[MusicTopAlbum]
