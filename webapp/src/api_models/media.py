"""Plack: books, films, series, anime and manga. canon: 7. Library, reader and Plack, 23. Spheres and the ecosystem"""

from __future__ import annotations

from typing import Literal

from .common import Model, Number


# ---- films and episodes on the server

class VideoSubtitle(Model):
    id: str
    label: str


class Video(Model):
    """A film or an episode in the Videos folder; `year` is a film's, `show`, `season` and `episode` an episode's ("" and 0 otherwise).
    `play`: direct opens as it is, repack once prepared, unsupported not at all. `reading`: its length and codecs are not known yet.
    `version` changes with the file. `entry` is the uid of its Library entry, or ""."""

    id: int
    uid: str
    kind: Literal["film", "episode"]
    title: str
    show: str
    season: int
    episode: int
    year: str
    path: str
    added_at: str
    version: int
    duration: Number
    play: Literal["direct", "repack", "unsupported"]
    hevc: bool
    reading: bool
    subtitles: list[VideoSubtitle]
    position: Number
    watched: bool
    played_at: str
    entry: str


class VideoDetail(Video):
    """`state`: "ready", "running", or why the video cannot be prepared."""

    state: str


class VideoList(Model):
    items: list[Video]


class VideoState(Model):
    """`state`: "ready", "running", or why the video cannot be prepared."""

    state: str


# ---- the library

class MediaScale(Model):
    """How ratings are shown: from `step` to `top`."""

    key: str
    label: str
    top: int
    step: Number


class MediaFile(Model):
    edition: str
    format: str


class MediaNextVideo(Model):
    id: int
    uid: str
    season: int
    episode: int
    position: Number
    duration: Number


class MediaScreen(Model):
    """An entry's videos on the server; `next` is the first not watched, null when all are."""

    count: int
    watched: int
    played_at: str
    next: MediaNextVideo | None


class MediaLibraryEntry(Model):
    """`score` is 0 to 100 whatever the scale. `screen` is null without videos on the server. `read_fraction` is 0 to 1."""

    uid: str
    type: str
    kind_name: str
    verb: str
    unit: str
    title: str
    authors: list[str]
    year: str
    series: str
    volume: str
    tags: list[str]
    genres: list[str]
    status: str
    score: Number | None
    cover: str
    added_at: str
    updated_at: str
    started_on: str
    finished_on: str
    files: list[MediaFile]
    read_fraction: Number | None
    read_at: str | None
    readable: bool
    screen: MediaScreen | None


class MediaWords(Model):
    """What each status is called, by status key ("" is no status), for what is read, watched, played or listened to."""

    read: dict[str, str]
    watch: dict[str, str]
    play: dict[str, str]
    listen: dict[str, str]


class MediaCollectionRules(Model):
    """Only the rules that are set. `view`: books, comics or shows; `status`: a status key, or none for no status;
    `order`: added, title, year, rating or recent."""

    view: str = ""
    genre: str = ""
    status: str = ""
    author: str = ""
    year_from: int = 0
    year_to: int = 0
    order: str = ""
    limit: int = 0


class MediaCollection(Model):
    """`rules` is null for a hand-picked one. `picture` is the address of its own picture, or ""."""

    uid: str
    name: str
    description: str
    icon: str
    rules: MediaCollectionRules | None
    entries: list[str]
    picture: str
    created_at: str = ""  # the sidebar shows the five newest


class MediaLibrary(Model):
    items: list[MediaLibraryEntry]
    words: MediaWords
    scale: MediaScale
    genres: list[str]
    collections: list[MediaCollection]


# ---- one entry

class MediaCriterion(Model):
    name: str
    value: Number | None


class MediaRating(Model):
    """`rating` is the one set by hand, `overall` what the criteria add up to (or the one set by hand)."""

    scale: MediaScale
    rating: Number | None
    overall: Number | None
    criteria: list[MediaCriterion]


class MediaEntry(Model):
    """`reference` is HTML."""

    uid: str
    summary: str
    publisher: str
    title: str
    authors: list[str]
    year: str
    series: str
    volume: str
    isbn: str
    keywords: list[str]
    genres: list[str]
    url: str
    started_on: str
    finished_on: str
    rating: MediaRating
    videos: list[Video]
    reference: str
    own_cover: bool
    own_details: bool = False
    # What the entry's page shows as text besides (2026-12-23); empty when not known.
    subtitle: str = ""
    edition: str = ""
    pages: str = ""
    place: str = ""
    container_title: str = ""
    issue: str = ""
    doi: str = ""
    editors: str = ""
    added: str = ""
    editions: int = 0


class MediaMarked(Model):
    uid: str
    rating: MediaRating


class MediaDeleted(Model):
    uid: str
    binned: int


class MediaCollectionAdded(Model):
    uid: str
    added: int


# ---- Library care

class MediaLacking(Model):
    uid: str
    title: str
    type: str
    authors: list[str]
    year: str
    genres: list[str]
    lacks: list[Literal["Author", "Year", "Cover", "Genres"]]
    own: bool = False


class MediaMissing(Model):
    items: list[MediaLacking]


class MediaAuthorSpelling(Model):
    name: str
    entries: int


class MediaAuthorGroup(Model):
    """`sure`: the names differ only in accents, case, dots or order, and the whole-library run merges them by itself."""

    names: list[MediaAuthorSpelling]
    sure: bool = False


class MediaAuthorGroups(Model):
    items: list[MediaAuthorGroup]


class MediaDuplicate(Model):
    uid: str
    title: str
    type: str
    year: str
    authors: list[str]
    status: str
    files: int


class MediaDuplicateGroup(Model):
    entries: list[MediaDuplicate]


class MediaDoublesRule(Model):
    """What counts as a double besides the same title: the same kind, a shared author, the same volume."""

    kind: bool = True
    author: bool = True
    volume: bool = True


class MediaDuplicates(Model):
    items: list[MediaDuplicateGroup]
    rule: MediaDoublesRule = MediaDoublesRule()


class MediaProposedFields(Model):
    """Only the details that would be filled."""

    authors: list[str] = []
    year: str = ""
    publisher: str = ""
    isbn: str = ""
    summary: str = ""
    genres: list[str] = []
    cover_url: str = ""


class MediaProposal(Model):
    """`source` is where the details come from, `match` the title found there."""

    uid: str
    title: str
    source: str
    match: str
    why: str = ""
    fields: MediaProposedFields


class MediaReview(Model):
    items: list[MediaProposal]


class MediaCareFile(Model):
    """`edition` comes with a gone one, `want` (the folder its details give) with a moved one; `uid` is "" for a new one."""

    kind: Literal["new", "gone", "moved"]
    uid: str
    book: str
    edition: str = ""
    title: str
    authors: list[str]
    path: str
    want: str = ""


class MediaCareFiles(Model):
    items: list[MediaCareFile]


class MediaChange(Model):
    """A run of Library care. `undoes` is the uid of the change this one took back, or ""."""

    uid: str
    at: str
    source: str
    tool: str
    summary: str
    undone_at: str | None
    undoes: str
    token_name: str


class MediaChanges(Model):
    items: list[MediaChange]


class MediaLookedUp(Model):
    found: int
    looked: int
    failed: int


class MediaApplied(Model):
    """`change` is the uid to undo it with, "" when nothing was written."""

    applied: int
    change: str


class MediaDismissed(Model):
    left: int


class MediaMerged(Model):
    changed: int
    change: str


class MediaStarted(Model):
    started: bool


class MediaTidied(Model):
    """`change` is the uid to undo it with, "" when nothing moved."""

    moved: int
    change: str


class MediaForgotten(Model):
    forgotten: int


class MediaUndone(Model):
    change: str


# ---- finding and adding

class MediaYear(Model):
    seconds: int
    finished: int


class MediaAuthorName(Model):
    family: str
    given: str


class MediaFound(Model):
    """A work a source knows. `total` counts its pages, chapters or episodes, 0 when unknown; `in_library` is the uid of the entry the
    library holds for it, or ""."""

    provider: str
    id: str
    title: str
    subtitle: str
    authors: list[MediaAuthorName]
    year: str
    publisher: str
    isbn: str
    doi: str
    container_title: str
    volume: str
    issue: str
    pages: str
    url: str
    total: int
    summary: str
    cover_url: str
    type: str
    genres: list[str] = []
    in_library: str


class MediaFoundSection(Model):
    key: str
    title: str
    items: list[MediaFound]


class MediaFoundByKind(Model):
    """`failed`: the kinds whose source did not answer."""

    sections: list[MediaFoundSection]
    failed: list[str]


class MediaFoundList(Model):
    """`note` says why there is nothing, or is ""."""

    items: list[MediaFound]
    note: str


class MediaStarterSection(MediaFoundSection):
    """`list` is the name of the source's list, such as Trending now."""

    list: str


class MediaStarter(Model):
    sections: list[MediaStarterSection]
    note: str


class MediaAdded(Model):
    """`file` comes with a film or an episode sent as a file; the counts with a manga folder."""

    uid: str
    file: str = ""
    chapters: int = 0
    added: int = 0
    moved: int = 0
    volumes: int = 0
    placed: int = 0


class MediaIncoming(Model):
    """A file kept aside until Add. All but `token` and `name` is what it says about itself, left out for one file of a manga folder;
    `kind` is book, manga, film or tv; `season` and `episode` come with a video only."""

    token: str
    name: str
    title: str = ""
    authors: list[str] = []
    year: str = ""
    kind: str = ""
    season: int = 0
    episode: int = 0


class MediaIncomingDropped(Model):
    token: str


# ---- Plack's own settings

class MediaScaleChoice(Model):
    key: str
    label: str


class MediaSource(Model):
    key: str
    name: str
    used_for: str
    on: bool
    needs_key: bool


class MediaSettings(Model):
    genres: list[str]
    built_in: list[str]
    scale: str
    scales: list[MediaScaleChoice]
    sources: list[MediaSource]


# ---- Library care's Review page and its whole-library run (István 2026-12-21)
class MediaCareJob(Model):
    """The run in the background, or the last one; `message` says how it ended."""

    running: bool
    name: str
    done: int
    total: int
    note: str
    message: str


class MediaCareProposalNow(Model):
    """What the entry has now, for each detail the proposal would fill."""

    authors: list[str] = []
    year: str = ""
    publisher: str = ""
    isbn: str = ""
    summary: str = ""
    genres: list[str] = []
    cover_url: str = ""


class MediaCareProposal(Model):
    """One thing to say yes or no to. `kind` details: found details for one entry (`uid`, `fields`, `now`, `why` it is not
    sure); authors: spellings of one author (`names`, most used first); duplicate: entries that look doubled (`entries`).
    `key` skips it."""

    key: str
    kind: Literal["details", "authors", "duplicate"]
    uid: str = ""
    title: str = ""
    type: str = ""
    authors: list[str] = []
    year: str = ""
    source: str = ""
    match: str = ""
    why: str = ""
    cover: bool = False
    fields: MediaProposedFields | None = None
    now: MediaCareProposalNow | None = None
    names: list[MediaAuthorSpelling] = []
    sure: bool = False
    entries: list[MediaDuplicate] = []


class MediaCareFileCounts(Model):
    new: int
    gone: int
    moved: int


class MediaCareOverview(Model):
    """Review in one call: the figures, the proposals not skipped, the book files to look at and the run."""

    total: int
    complete: int
    without_cover: int
    without_genres: int
    duplicates: int
    lookable: int
    files: MediaCareFileCounts
    proposals: list[MediaCareProposal]
    skipped: int
    job: MediaCareJob


class MediaSkipped(Model):
    skipped: int


class MediaDoublesMerged(Model):
    """`binned`: files of the others that went to the Explorer's Bin."""

    kept: str
    merged: int
    binned: int


class MediaOwnDetails(Model):
    own: int


class MediaFirstWords(Model):
    """The first words of the entry's book and a title read from them; `read_from` is the file's format, or "ocr" for a scan's
    searchable copy; all empty without a readable file."""

    words: str
    title: str
    authors: list[str]
    read_from: str
