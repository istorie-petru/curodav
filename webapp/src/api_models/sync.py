"""What /api/v1/sync answers (Curodav for GNOME). canon: 23. Spheres and the ecosystem"""

from __future__ import annotations

from typing import Any

from .common import Model


class SyncKind(Model):
    kind: str
    name: str


class SyncStatus(Model):
    running: bool
    installed: bool
    device_id: str
    sync_port: int
    devices: list[dict[str, Any]]
    folders: list[dict[str, Any]]
    home_shared: bool
    error: str
    kinds: list[SyncKind]


class SyncRunning(Model):
    running: bool


class SyncPaired(Model):
    paired: str


class SyncFolder(Model):
    folder_id: str
    name: str


class SyncShared(Model):
    folder_id: str
    label: str
    receive_only: bool
