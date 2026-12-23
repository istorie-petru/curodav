"""The picture collection as every app reads it: pages, albums and slots. canon: 9. Pineart"""

from __future__ import annotations

from typing import Literal

from .common import Model


class ImageItem(Model):
    """`version` changes with the file."""

    uid: str
    title: str
    width: int
    height: int
    color: str
    version: str
    added_at: str
    tags: list[str]


class ImagePage(Model):
    """`next` is the cursor of the page after this one, empty at the end."""

    items: list[ImageItem]
    next: str


class ImageAlbum(Model):
    """`cover` is the uid of a picture, empty for an album without any."""

    uid: str
    name: str
    count: int
    cover: str
    by_hand: bool


class ImageAlbums(Model):
    albums: list[ImageAlbum]


class ImageSlot(Model):
    kind: Literal["profile", "contact", "banner", "cover", "playlist"]
    target: str
    uid: str
