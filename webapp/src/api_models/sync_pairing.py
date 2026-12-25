"""What the in-person pairing and the sync fuse calls answer (api_sync.py, canon 5.1). canon: 23. Spheres and the ecosystem"""

from __future__ import annotations

from .common import Model


class SyncChallenge(Model):
    challenge: str


class SyncComputerPaired(Model):
    """`computer_id` signs every later call; the desktop pairs its Syncthing with `server_syncthing_id` on `sync_port`."""

    computer_id: str
    server_syncthing_id: str
    sync_port: int
    token: str = ""  # the computer's own API connection (tasks, calendar, contacts, music), shown once


class SyncTrip(Model):
    """A folder the server's fuse paused: why, and how many files a device deleted or rewrote."""

    folder_id: str
    label: str
    reason: str
    deleted_count: int
    rewritten: int
    at: int


class SyncTrips(Model):
    items: list[SyncTrip]


class SyncAnswered(Model):
    said: str


class SyncBinItem(Model):
    path: str
    kept: str
    size: int
    at: int


class SyncBin(Model):
    items: list[SyncBinItem]


class SyncRestored(Model):
    restored: int


class SyncExpected(Model):
    expected: int


class SyncLeft(Model):
    left: bool
