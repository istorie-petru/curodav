"""Feeds, their articles and the saved links. canon: 11. Feeds"""

from __future__ import annotations

from typing import Literal

from .common import Model

FeedImportance = Literal["high", "medium", "low"]


class FeedSource(Model):
    """`last_fetch` is empty before the first refresh; `last_error` is empty when the last one went well, `failures` counts those in a row."""

    uid: str
    url: str
    site_url: str
    title: str
    keyword: str
    importance: FeedImportance
    keep_limit: int
    last_fetch: str
    failures: int
    last_error: str
    unread: int


class FeedRefreshed(FeedSource):
    """`added` is how many articles are new."""

    added: int


class FeedSources(Model):
    items: list[FeedSource]


class FeedItem(Model):
    """An article; `source` is the uid of its feed."""

    uid: str
    source: str
    source_title: str
    keyword: str
    importance: FeedImportance
    title: str
    link: str
    author: str
    published: str
    summary: str
    read: bool
    starred: bool


class FeedItems(Model):
    """`next` is what `before` takes for the page after this one, empty at the end."""

    items: list[FeedItem]
    next: str


class FeedMarked(Model):
    marked: int


class FeedDeleted(Model):
    """The uid of what was deleted."""

    deleted: str


class FeedImported(Model):
    """`skipped` says for each feed that was not added why."""

    added: int
    skipped: list[str]


class FeedLink(Model):
    """`cover` is the uid of a picture, empty when the link has none; linkCover sends it."""

    uid: str
    url: str
    title: str
    keywords: list[str]
    note: str
    summary: str
    created_at: str
    updated_at: str
    cover: str
    position: int


class FeedLinks(Model):
    items: list[FeedLink]
