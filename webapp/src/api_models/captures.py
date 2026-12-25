"""Captures: pictures, videos, albums, people, uploads. canon: 10. Captures (photos)"""

from __future__ import annotations

from typing import Any, Literal

from .common import Model, Number

Kind = Literal["photo", "video"]


class CapturesItem(Model):
    """A picture or a video. `theirs` and `by` are there only for another account's, shared with this one."""

    uid: str
    kind: Kind
    mime: str
    width: int
    height: int
    duration: Number
    taken_at: str
    taken_day: str
    camera: str
    place: str
    favourite: bool
    archived: bool
    filesize: int
    name: str
    raw: bool
    theirs: bool = False
    by: str = ""


class CapturesMonth(Model):
    month: str
    count: int


class CapturesTimeline(Model):
    """`next` is the cursor of the page after this one, empty at the end. `count` and `months` come with the first page of a search."""

    items: list[CapturesItem]
    next: str
    count: int = 0
    months: list[CapturesMonth] = []


class CapturesItemAlbum(Model):
    uid: str
    name: str
    kind: Literal["manual", "auto"]


class CapturesItemDetail(CapturesItem):
    binned: bool
    albums: list[CapturesItemAlbum]


class CapturesDay(Model):
    day: str
    count: int
    photos: int
    videos: int


class CapturesDays(Model):
    days: list[CapturesDay]
    total: int
    photos: int
    videos: int


class CapturesMonths(Model):
    months: list[CapturesMonth]


class CapturesPlace(Model):
    place: str
    count: int
    latest: str


class CapturesPlaces(Model):
    places: list[CapturesPlace]


class CapturesSideAlbum(Model):
    uid: str
    name: str
    kind: Literal["manual", "auto"]
    count: int
    cover: str
    pinned: bool


class CapturesOffered(Model):
    """What the AI gives this account now."""

    search: bool
    faces: bool
    alike: bool


class CapturesSummary(Model):
    """What the page around the timeline shows. `immich` is the state of an import from Immich, empty without one."""

    total: int
    photos: int
    videos: int
    months: list[CapturesMonth]
    places: list[CapturesPlace]
    albums: list[CapturesSideAlbum]
    ai: CapturesOffered
    videos_playable: bool
    immich: str


class CapturesSuggestion(Model):
    label: str
    filter: dict[str, Any]
    count: int = 0
    face: int | None = None
    face_uid: str | None = None
    auto: bool = False
    cover: str = ""
    uid: str = ""


class CapturesSuggestionGroup(Model):
    kind: str
    title: str
    entries: list[CapturesSuggestion]


class CapturesSuggestions(Model):
    groups: list[CapturesSuggestionGroup]


class CapturesCrumb(Model):
    name: str
    path: str


class CapturesFolder(Model):
    name: str
    path: str
    count: int
    first: str
    last: str
    cover: str


class CapturesFolderListing(Model):
    path: str
    name: str
    crumbs: list[CapturesCrumb]
    folders: list[CapturesFolder]
    count: int


class CapturesAlbumChoices(Model):
    years: list[int]
    places: list[str]
    countries: list[str]
    cameras: list[str]


class CapturesChoiceAlbum(Model):
    uid: str
    name: str
    auto: bool


class CapturesChoicePerson(Model):
    uid: str
    name: str
    face_uid: str | None


class CapturesSearchChoices(CapturesAlbumChoices):
    """`folders` are paths inside Photos, each taking in its subfolders; `people` the named ones, empty while faces are off."""

    albums: list[CapturesChoiceAlbum]
    folders: list[str] = []
    people: list[CapturesChoicePerson] = []


class CapturesOwnAlbum(Model):
    """An album of the account's own. An auto album's `rules` say what it gathers."""

    uid: str
    name: str
    description: str
    kind: Literal["manual", "auto"]
    sort: Literal["newest", "oldest"]
    rules: dict[str, Any]
    cover: str
    cover_set: bool
    count: int
    first: str
    last: str
    excluded: int
    created_at: str
    pinned: bool


class CapturesAlbum(CapturesOwnAlbum):
    """An album, the account's own or one shared with it. `shared` marks an own album that has members."""

    role: Literal["owner", "viewer", "contributor"]
    shared: bool
    owner_name: str


class CapturesAlbums(Model):
    albums: list[CapturesAlbum]


class CapturesAlbumIds(Model):
    """The manual albums a picture is in, by uid."""

    albums: list[str]


class CapturesMember(Model):
    id: int
    name: str
    role: Literal["viewer", "contributor"]


class CapturesShareAccount(Model):
    id: int
    name: str
    username: str


class CapturesShareAccounts(Model):
    accounts: list[CapturesShareAccount]


class CapturesMembers(Model):
    members: list[CapturesMember]


class CapturesAlbumMembers(CapturesMembers):
    accounts: list[CapturesShareAccount]


class CapturesCount(Model):
    count: int


class CapturesAlbumItemsChanged(Model):
    added: int
    removed: int


class CapturesChanged(Model):
    changed: int


class CapturesDatesChanged(Model):
    """`before` holds the dates to send back as `exact` to undo it."""

    changed: int
    before: dict[str, str]


class CapturesSimilarGroup(Model):
    day: str
    items: list[CapturesItem]


class CapturesSimilar(Model):
    """`by_look`: compared by the AI over all days, not by the day's small copies."""

    groups: list[CapturesSimilarGroup]
    waiting: int
    by_look: bool


class CapturesKept(Model):
    kept: int


class CapturesRestored(Model):
    restored: int


class CapturesKnown(Model):
    """Hash to uid, for the files that are already kept."""

    known: dict[str, str]


class CapturesUploadStarted(Model):
    """`duplicate` (the item's uid) alone when the file is already kept, else `id` and how much is `received`."""

    id: str = ""
    received: int = 0
    duplicate: str = ""


class CapturesUploadStatus(Model):
    id: str
    size: int
    received: int


class CapturesReceived(Model):
    received: int


class CapturesFileKept(Model):
    uid: str
    new: bool


class CapturesScan(Model):
    added: int
    known: int
    moved: int
    gone: int
    skipped: int


class CapturesPerson(Model):
    """`face` is the face shown for them. `id` and `face` are the numbers `uid` and `face_uid` replace."""

    id: int
    uid: str
    name: str
    hidden: bool
    face: int | None
    face_uid: str | None


class CapturesCountedPerson(CapturesPerson):
    count: int


class CapturesPeople(Model):
    """`hidden`: how many are hidden. `smart`: search by look works. `off`: faces are off."""

    people: list[CapturesCountedPerson]
    hidden: int
    smart: bool
    off: bool


class CapturesFace(Model):
    """`uid` is the picture it is in."""

    id: int
    face_uid: str
    uid: str


class CapturesPersonFaces(CapturesPerson):
    faces: list[CapturesFace]


class CapturesPersonName(Model):
    id: int
    uid: str
    name: str


class CapturesPeopleIn(Model):
    people: list[CapturesPersonName]
