"""The file tree. canon: 5. Files, volumes and Syncthing"""

from __future__ import annotations

from typing import Literal

from .common import Model

FileType = Literal["folder", "file"]
FileKind = Literal["own", "managed", "generated", "protected"]


class FileItem(Model):
    """`size` is 0 for a folder. `kind`: own is the user's, managed and generated are kept by Curodav."""

    name: str
    path: str
    type: FileType
    size: int
    modified: str
    kind: FileKind
    can_change: bool


class FileChanged(Model):
    """`current` is the file or folder as it is now; null for another reason (`message` says which)."""

    error: str
    message: str
    current: FileItem | None = None


class FileConflict(Model):
    """The 409 of a change made from an older copy."""

    detail: FileChanged


class FileFolder(Model):
    path: str
    can_add: bool
    can_add_folder: bool
    items: list[FileItem]


class FileList(Model):
    items: list[FileItem]


class FileSearch(Model):
    query: str
    items: list[FileItem]


class FileUploaded(Model):
    """The file as FileItem gives it. Only `name` comes with `skipped` (the name was taken) or `imported` (what the app that owns the
    folder made of it, in words)."""

    name: str
    path: str = ""
    type: FileType = "file"
    size: int = 0
    modified: str = ""
    kind: FileKind = "own"
    can_change: bool = False
    skipped: bool = False
    imported: str = ""


class FileBinned(Model):
    """`trash_id` restores it."""

    trash_id: str


class FileInTrash(Model):
    """`origin` is the path it was deleted from; it and `deleted` are "" when not known."""

    id: str
    name: str
    type: FileType
    size: int
    deleted: str
    origin: str


class FileTrash(Model):
    items: list[FileInTrash]
