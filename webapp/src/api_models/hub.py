"""What the hub answers every app beside it: spaces and tags, the links registry and the changes feed (SP-6).
canon: 3. Spaces and tags, 23. Spheres and the ecosystem"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from .common import Model


class Space(Model):
    name: str
    icon: str
    color: str


class Spaces(Model):
    items: list[Space]


class Tag(Model):
    name: str
    space: str = Field(description="the space it belongs to, \"\" for an old tag that has none")
    color: str
    icon: str
    archived: bool


class Tags(Model):
    items: list[Tag]


class AppLink(Model):
    """An app's item as the hub knows it. `item` is the app's own id for it; `uid` the hub's."""

    uid: str
    app: str
    kind: str
    item: str
    title: str
    url: str
    day: str
    space: str
    tags: list[str]
    created_at: str
    updated_at: str


class AppLinkPage(Model):
    """`next` is the cursor of the page after this one, "" at the end."""

    items: list[AppLink]
    next: str


class AppLinkGone(Model):
    gone: bool


class AppLinkRefused(Model):
    kind: str
    item: str
    error: str
    message: str


class AppLinksKept(Model):
    kept: int
    gone: int
    refused: list[AppLinkRefused]


class Change(Model):
    """`key` is a space's or tag's name, `<app>/<kind>/<item>` of a link, or the uid of a task or event."""

    seq: int
    at: str
    area: Literal["space", "tag", "link", "task", "event"]
    key: str
    action: Literal["set", "gone"]


class Changes(Model):
    """`reset`: the cursor was missing or too old, so read everything once and go on from `cursor`. `more`: ask again at once."""

    cursor: str
    reset: bool
    more: bool
    items: list[Change]


class AppNotified(Model):
    """`told` is false when the app's key was told before."""

    told: bool
