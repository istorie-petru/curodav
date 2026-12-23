"""Library care: duplicates, genres, artists, lyrics, matching, file names and the list of changes.
canon: 8. Sound, 23. Spheres and the ecosystem"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import Model, Number

MusicLookup = Literal["", "own", "choice", "none"]
MusicWordsState = Literal["synced", "plain", "none"]


class MusicChanged(Model):
    """How many songs (or albums) were changed."""

    changed: int


class MusicRemoved(Model):
    removed: int


class MusicMoved(Model):
    moved: int


class MusicFreed(Model):
    """Bytes."""

    freed: int


class MusicUndone(Model):
    undone: int
    failed: int


class MusicTrackId(Model):
    id: int
    uid: str


class MusicCopy(Model):
    """One of several copies of a song. `size` is in bytes, 0 when the file is gone; `format` is the ending in capitals."""

    id: int
    uid: str
    path: str
    title: str
    artist: str
    album: str
    duration: float
    size: int
    format: str
    plays: int
    favourite: bool


class MusicDuplicates(Model):
    """In each group the copy to keep comes first."""

    groups: list[list[MusicCopy]]


class MusicGenreCount(Model):
    name: str
    songs: int


class MusicGenreSuggestion(Model):
    from_: list[str] = Field(alias="from")
    to: str
    songs: int


class MusicCareGenres(Model):
    genres: list[MusicGenreCount]
    without: int
    suggestions: list[MusicGenreSuggestion]
    allowed: list[str]


class MusicFoundSong(Model):
    """A song on one release as MusicBrainz has it. The ids (release, recording, group, albumartist_id) are MusicBrainz's."""

    title: str
    artist: str
    artists: list[str]
    albumartist: str
    album: str
    tracknumber: str
    discnumber: str
    date: str
    country: str
    release: str
    recording: str
    group: str
    albumartist_id: str


class MusicFoundSongs(Model):
    """`asked` is what was looked for; `instead` the words without marks that were asked after it found nothing, or empty."""

    songs: list[MusicFoundSong]
    asked: str
    instead: str


class MusicFoundRelease(Model):
    id: str
    title: str
    artist: str
    date: str
    country: str
    tracks: int
    score: int
    group: str


class MusicFoundReleases(Model):
    releases: list[MusicFoundRelease]
    asked: str
    instead: str


class MusicReleaseTrack(Model):
    disc: int
    number: int
    title: str
    artist: str
    recording: str
    id: str


class MusicRelease(Model):
    id: str
    title: str
    artist: str
    artist_id: str
    date: str
    country: str
    group: str
    tracks: list[MusicReleaseTrack]
    discs: int


class MusicPair(Model):
    """A file's title beside the track it would become, empty when it keeps its own details."""

    file: str
    track: str


class MusicPairs(Model):
    tracks: int
    files: int
    by_title: int
    kept: int
    pairs: list[MusicPair]


class MusicArtistOrigin(Model):
    name: str
    songs: int


class MusicAlbumOrigin(Model):
    artist: str
    album: str
    ids: list[int]
    uids: list[str]


class MusicOrigins(Model):
    artists: list[MusicArtistOrigin]
    albums: list[MusicAlbumOrigin]


class MusicTags(Model):
    """The details a song's file holds, as text."""

    title: str
    artist: str
    albumartist: str
    album: str
    tracknumber: str
    discnumber: str
    date: str
    genre: str
    releasecountry: str
    language: str


class MusicSong(Model):
    path: str
    tags: MusicTags
    cover: bool
    artists: list[str]
    genres: list[str]


class MusicIncomingTags(Model):
    """As MusicTags, but a file that holds no details (WAV) gives only the title, made from its name."""

    title: str
    artist: str = ""
    albumartist: str = ""
    album: str = ""
    tracknumber: str = ""
    discnumber: str = ""
    date: str = ""
    genre: str = ""
    releasecountry: str = ""
    language: str = ""


class MusicSameSong(Model):
    id: int
    uid: str
    title: str
    artist: str


class MusicIncoming(Model):
    """A sent song that waits under `token` until it is added. `same` is a song already in the music that looks like it."""

    token: str
    name: str
    tags: MusicIncomingTags
    artists: list[str]
    cover: bool
    duration: float
    taggable: bool
    same: MusicSameSong | None
    genres: list[str]


class MusicAddedSong(Model):
    """`id` is null when the file was put in its place but is not in the index yet."""

    id: int | None
    uid: str | None
    path: str


class MusicArtistSuggestion(Model):
    kind: Literal["spelling", "guests", "alike"]
    from_: list[str] = Field(alias="from")
    to: str
    ids: list[int]
    uids: list[str]


class MusicMerge(Model):
    from_: list[str] = Field(alias="from")
    to: str
    batch: str
    at: str


class MusicCareArtists(Model):
    suggestions: list[MusicArtistSuggestion]
    merges: list[MusicMerge]


class MusicWordsOf(Model):
    id: int
    uid: str
    title: str
    artist: str
    album: str
    state: MusicWordsState


class MusicWordsCounts(Model):
    synced: int
    plain: int
    none: int


class MusicCareLyrics(Model):
    songs: list[MusicWordsOf]
    counts: MusicWordsCounts
    online: bool


class MusicFoundLyrics(Model):
    title: str
    artist: str
    album: str
    duration: Number
    synced: str
    plain: str


class MusicLyricsResults(Model):
    results: list[MusicFoundLyrics]
    asked: str
    instead: str


class MusicProgress(Model):
    """A change to the files that a request waits for."""

    running: bool
    name: str
    done: int
    total: int


class MusicJob(Model):
    """The long work in the background, or the last one done; `message` says how it ended."""

    running: bool
    name: str
    done: int
    total: int
    note: str
    message: str
    edit: MusicProgress


class MusicAlbum(Model):
    """`state` is what the last look-up left: several releases fit (choice), nothing did (none), or it keeps its own details (own)."""

    artist: str
    album: str
    ids: list[int]
    uids: list[str]
    matched: bool
    cover: bool
    state: MusicLookup


class MusicAlbums(Model):
    albums: list[MusicAlbum]


class MusicLooseSong(Model):
    """`bare` when the artist or the album is missing; `state` as in MusicAlbum."""

    id: int
    uid: str
    title: str
    artist: str
    album: str
    path: str
    bare: bool
    state: MusicLookup


class MusicLooseSongs(Model):
    """`listens` when the server can recognise a song by its sound."""

    songs: list[MusicLooseSong]
    listens: bool


class MusicOwnNames(Model):
    title: str
    artist: str
    album: str


class MusicWrongMatch(Model):
    """`change` names the match to put back; `was` is what the song said before it."""

    change: int
    id: int
    uid: str
    title: str
    artist: str
    album: str
    was: MusicOwnNames


class MusicWrongMatches(Model):
    songs: list[MusicWrongMatch]


class MusicMove(Model):
    """`clash` when another file has or takes that name, so this one is left where it is."""

    id: int
    uid: str
    from_: str = Field(alias="from")
    to: str
    clash: bool


class MusicMovePlan(Model):
    folder: str
    file: str
    moves: list[MusicMove]


class MusicChange(Model):
    """One action, over `files` files. `undo` when some of it can still be put back."""

    batch: str
    at: str
    kind: Literal["tags", "lyrics", "move", "trash"]
    summary: str
    files: int
    undo: bool


class MusicChanges(Model):
    """`bin` is the size of the removed files, in bytes."""

    changes: list[MusicChange]
    bin: int
