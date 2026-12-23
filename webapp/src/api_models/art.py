"""Pineart: the picture collection with its boards, keywords, graph rules, links and bin. canon: 9. Pineart"""

from __future__ import annotations

from .common import Model


class ArtVersion(Model):
    """One file of a picture that has several. `version` changes with the file; `label` is the user's own name for it."""

    uid: str
    width: int
    height: int
    filesize: int
    label: str
    version: str


class ArtItem(Model):
    """`shown` is the uid of the version shown, the picture's own when none was chosen; `width`, `height`, `filesize` and `version` are
    that file's. `versions` starts with the picture itself and is empty when it has no other."""

    uid: str
    title: str
    description: str
    source_url: str
    width: int
    height: int
    color: str
    added_at: str
    version: str
    tags: list[str]
    filesize: int
    shown: str
    versions: list[ArtVersion]


class ArtBoard(Model):
    """`items` are uids of pictures. An automatic board (this day, a busy keyword) has no `query` and no `match_mode`. `cover` is empty
    for a board without pictures."""

    uid: str
    name: str
    description: str
    automatic: bool
    by_hand: bool
    cover: str
    sub_tags: list[str]
    items: list[str]
    query: list[str] = []
    match_mode: str = ""


class ArtKeyword(Model):
    name: str
    color: str
    category: str
    sensitive: bool
    link_url: str
    icon: str


class ArtCategory(Model):
    name: str
    color: str
    icon: str
    links_enabled: bool


class ArtRule(Model):
    """Pictures of two categories are joined in the graph through a third."""

    uid: str
    name: str
    from_category: str
    to_category: str
    via_category: str


class ArtLink(Model):
    """`cover` is the uid of a picture, empty when the link has none."""

    uid: str
    title: str
    url: str
    description: str
    group_name: str
    icon: str
    cover: str
    keywords: list[str]
    nsfw: bool


class ArtProfile(Model):
    """`avatar` and `banner` are picture uids for artImage, empty when there is none."""

    display_name: str
    description: str
    avatar: str
    banner: str


class ArtBinned(Model):
    uid: str
    title: str
    deleted_at: str
    version: str
    width: int
    height: int
    color: str


class ArtCollection(Model):
    """`synced` is when Pineart was last imported, empty when never. Asked with `since=<cursor>` (feature changes.since), `items`
    holds only the pictures new or changed since, `removed` the uids of those gone, and `partial` is true; the rest is always
    whole, and a cursor that cannot be served gets every picture with `partial` false."""

    items: list[ArtItem]
    boards: list[ArtBoard]
    synced: str
    keywords: list[ArtKeyword]
    categories: list[ArtCategory]
    rules: list[ArtRule]
    links: list[ArtLink]
    profile: ArtProfile
    trash: list[ArtBinned]
    cursor: str = ""
    partial: bool = False
    removed: list[str] = []


class ArtRelated(Model):
    """Uids of pictures, the closest first."""

    items: list[str]


class ArtSaved(Model):
    """`new` is false for a picture that was already kept."""

    uid: str
    new: bool


class ArtNearDuplicates(Model):
    """Pairs of picture uids."""

    pairs: list[list[str]]


class ArtName(Model):
    """The name as it is kept, which may differ from the one sent."""

    name: str
