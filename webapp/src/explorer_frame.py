"""The explorer's frame around an opened file: the folder tree in the sidebar, open at the file's folder, and the address bar
with the file's real path. Notes, books and the viewers all open inside it (routers/explorer_open.py).

Feature document: curodav-notes/documentation/features/explorer-hand-off.md
"""

from __future__ import annotations

import sqlite3
from typing import Any
from urllib.parse import quote, urlencode

from . import explorer_files


def url(rel: str) -> str:
    return "/explorer/open/" + quote(rel)


def folder_of(rel: str) -> str:
    parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
    return "files:" + parent if parent else "files"


def context(conn: sqlite3.Connection, rel: str) -> dict[str, Any]:
    """What a page needs to sit in the frame: base.html draws the tree, the header draws the address bar."""
    folder = folder_of(rel)
    parent = explorer_files._rel(folder)
    path = [dict(c) for c in explorer_files.path_crumbs(folder, conn)]
    path[-1]["href"] = "/explorer?" + urlencode({"folder": folder})
    path.append({"name": rel.rsplit("/", 1)[-1], "href": ""})
    return {"folder": folder, "explorer_frame": {
        "rel": rel, "folder": folder, "folder_href": "/explorer?" + urlencode({"folder": folder}), "path": path,
        "tree": {"disk": explorer_files.tree_nodes(conn, "", parent, 1)}, "tree_current": parent}}


def item(conn: sqlite3.Connection, rel: str) -> dict[str, Any] | None:
    """The file as its folder lists it: what it is (a note, a library book, a plain file) and which viewer shows it."""
    return next((i for i in explorer_files.items(conn, folder_of(rel)) if i["uid"] == rel), None)


def note_path(conn: sqlite3.Connection, uid: str) -> str:
    row = conn.execute("SELECT path FROM note_files WHERE uid = ?", (uid,)).fetchone() if _has(conn, "note_files") else None
    return row[0] if row else ""


def book_path(conn: sqlite3.Connection, citation_uid: str) -> str:
    """The book file of a library entry in Collections/Books, the first one the folders list."""
    from . import book_store

    return next((path for path, uid in book_store.files_by_path(conn, "Collections/Books").items() if uid == citation_uid), "")


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None
