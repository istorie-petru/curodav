"""The Files folder of the explorer: the file tree (files_tree.py) as it is on disk (plan-next-2026-11-26/file-tree.md).

Folder keys are `files` and `files:<path>`. The root holds the volumes: α (Collections/Notes on disk: notes and any file of the
user's, in folders of their own; Templates shows inside it), then the Syncthing volumes, then the Bin. α, a volume and Templates take
new folders, renames, moves and deletes; a delete moves the file to System/Bin. The apps' folders (Books, Music, Photos...) are not
listed. A kept file opens the item it comes from. Paths never leave the root, except into the real folders sync linked in. Paths
under Home, where the user's files were before α (2026-12-17), are read as α's.
Feature document: curodav-notes/documentation/features/files-explorer.md
"""

from __future__ import annotations
from . import i18n

import io
import os
import re

import shutil
import uuid
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote_plus, urlencode

from .log import get_logger
from . import captures, drops, files_tree, music_watch, note_templates, uploads, volumes

logger = get_logger(__name__)
BIN = BIN_FOLDER = files_tree.BIN
ORIGIN = ".origin"
ICONS = {**{e: "file-text" for e in ("txt", "md", "tex", "bib", "json", "xml", "toml", "yml", "yaml", "csv", "centry")},
         **{e: "file-text" for e in ("doc", "docx", "odt", "ods", "pdf")}, **{e: "book" for e in ("epub", "mobi", "azw3")},
         **{e: "music" for e in ("mp3", "flac", "wav", "ogg", "opus", "m4a")}, **{e: "film" for e in ("mp4", "mkv", "webm")},
         **{e: "image" for e in ("jpg", "jpeg", "png", "svg", "webp", "gif")}, "vcf": "user", "kdbx": "lock"}
INLINE = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif",
          "svg": "image/svg+xml", "txt": "text/plain", "md": "text/plain", "csv": "text/plain", "centry": "text/plain", "json": "text/plain",
          "mp3": "audio/mpeg", "flac": "audio/flac", "ogg": "audio/ogg", "opus": "audio/ogg", "m4a": "audio/mp4", "wav": "audio/wav",
          "mp4": "video/mp4", "webm": "video/webm"}
VIEWERS = {**{e: "text" for e in ("txt", "md", "tex", "bib", "sty", "cls", "json", "xml", "toml", "yml", "yaml", "csv", "centry", "log", "ini", "py", "js", "css", "html", "sh")},
           **{e: "image" for e in ("jpg", "jpeg", "png", "webp", "gif")}, **{e: "video" for e in ("mp4", "webm", "mkv", "mov")},
           **{e: "audio" for e in ("mp3", "flac", "ogg", "opus", "m4a", "wav")}, **{e: "book" for e in ("epub", "mobi", "azw3", "fb2", "cbz", "pdf")}}
MAX_IMAGE = 100 * 1024 * 1024  # an edited picture is held in memory
TEXT_LIMIT = 2 * 1024 * 1024
THUMBS = ("jpg", "jpeg", "png", "webp", "gif")  # pictures the list and grid show small (api_files.thumbnail)
OPEN = {"note": "/notebook/{uid}", "entry": "/library/{uid}", "contact": "/contacts/{uid}", "book-file": "/library/{uid}/read", "entry-file": "/library/{uid}/read"}


HOME = "Home"  # the user's volume before α: its files moved into α, and paths kept elsewhere (documents, the Bin) still name it


def alias(rel: str) -> str:
    """A path as it is now: one under Home (from before α) is the same path in α."""
    rel = (rel or "").strip("/")
    if rel == HOME or rel.startswith(HOME + "/"):
        return (volumes.ROOT + rel[len(HOME):]).rstrip("/")
    return rel


def resolve(conn: sqlite3.Connection, rel: str) -> Path | None:
    """The path for a relative path in the tree, when it stays inside the root or inside a real folder or file sync linked in
    at that path or above it."""
    root = files_tree.root_for(conn)
    if root is None:
        return None
    rel = (rel or "").strip("/")
    if (rel == HOME or rel.startswith(HOME + "/")) and not (root / HOME).is_dir():
        rel = alias(rel)
    if "\0" in rel or any(p in ("..", "") for p in rel.split("/") if rel) or rel.split("/")[0] == ".bin" or rel.startswith(BIN + "/"):
        return None  # the Bin's own folders are listed by the Bin, never opened
    path = root / rel if rel else root
    try:
        real = path.resolve()
    except OSError:
        return None
    base = root.resolve()
    if real == base or base in real.parents:
        return path
    parts = rel.split("/")
    prefixes = ["/".join(parts[: i + 1]) for i in range(len(parts))]
    files_tree._schema(conn)
    linked = conn.execute(f"SELECT path FROM file_tree WHERE digest LIKE 'link:%' AND path IN ({', '.join('?' * len(prefixes))})", prefixes).fetchall()
    for (link,) in linked:
        try:
            target = (root / link).resolve()
        except OSError:
            continue
        if real == target or target in real.parents:
            return path
    return None


STANDARD: tuple[str, ...] = ()  # folders that keep their names: none in α
OWN_COLLECTIONS = ("Music", "Videos", "Photos")  # the managed folders that hold the user's real files (songs, videos, pictures you took)
ARRANGED = ("Notes",) + OWN_COLLECTIONS + files_tree.MOVABLE  # the collections the user arranges in folders of their own


def _parts(rel: str) -> list[str]:
    return (rel or "").strip("/").split("/")


def writable(rel: str) -> bool:
    """Files may be added here: anywhere in α, Templates and a volume, and in the apps' own folders that take files."""
    parts = _parts(alias(rel))
    if any(p.startswith(".") for p in parts):
        return False
    return parts[0] in ("Home", i18n.N_("Templates")) or (parts[0] == "Volumes" and len(parts) >= 2) or (parts[0] == "Collections" and len(parts) >= 2 and parts[1] in ARRANGED)


def _collection(rel: str) -> str:
    """The collection a path is in (Books, Music...), or ""."""
    parts = _parts(rel)
    return parts[1] if parts[0] == "Collections" and len(parts) >= 2 else ""


def accepts(rel: str) -> bool:
    """Files may be dropped here: a folder of the user's, or a folder that imports what is dropped into it."""
    return writable(rel) or drops.accepts(rel)


def custom_area(rel: str) -> bool:
    """Folders may be made, renamed, moved and deleted here: α, a volume, Templates, the arranged collections and the folders inside them."""
    rel = alias(rel)
    return writable(rel) and (_parts(rel)[0] in ("Volumes", "Templates") or _collection(rel) in ARRANGED)


def custom_folder(rel: str) -> bool:
    """A folder the user made: not a volume itself or a collection itself."""
    rel = alias(rel)
    return custom_area(rel) and len(_parts(rel)) >= (3 if _parts(rel)[0] in ("Volumes", "Collections") else 2) and (rel or "").strip("/") not in STANDARD


def _in_music(*rels: str) -> bool:
    return any(_parts(r)[:2] == ["Collections", "Music"] for r in rels)


def _in_photos(*rels: str) -> bool:
    return any(_parts(r)[:2] == ["Collections", "Photos"] for r in rels)


def _notify(conn: sqlite3.Connection, *rels: str) -> None:
    """A change in the notes, music or photos folder is followed by a look at it, once things are quiet."""
    if any(_parts(r)[:2] == ["Collections", "Notes"] for r in rels):
        from . import notes_files

        notes_files.sync(conn)
    if _in_music(*rels):
        music_watch.notify(conn)
    if _in_photos(*rels):
        captures.changed()  # the Captures worker looks at the admin's folder


def changeable_rules(rel: str) -> bool:
    """What the path alone says about changeable: not a standard folder, a volume or a collection itself."""
    return writable(rel) and rel.count("/") >= 1 and rel not in STANDARD and not (_parts(rel)[0] == "Collections" and len(_parts(rel)) < 3)


def changeable(conn, rel: str) -> bool:
    """This file or folder may be renamed, moved or deleted: not a standard folder or a collection itself, and what sync keeps only
    inside Books and Pictures, where the tree follows it."""
    rel = (rel or "").strip("/")
    if not changeable_rules(rel):
        return False
    path = resolve(conn, rel)
    if path is not None and path.is_dir() and not custom_folder(rel):
        return False
    rows = files_tree.tracked(conn, rel)
    return not rows or (files_tree.movable(rel) and all(r["source"] in files_tree.MOVABLE_SOURCES for r in rows))


def _kept(conn, rel: str) -> bool:
    return bool(files_tree.tracked(conn, rel))


def _href(rel: str) -> str:
    return "/explorer?" + urlencode({"folder": "files:" + rel if rel else "files"})


def _rel(folder: str) -> str:
    return folder[len("files:"):] if folder.startswith("files:") else ""


def natural(name: str) -> list:
    """A sort key that puts report-2 before report-10."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", name.lower())]


def _entries(path: Path) -> list[Path]:
    try:
        return sorted((p for p in path.iterdir() if not p.name.startswith(".")), key=lambda p: natural(p.name))
    except OSError:
        return []


# The folders of the applications' own views (the Notebook's folders, Library, Music, Pictures, Feeds, Contacts, Finance, Accounts):
# they open from the sidebar and are not part of the file tree.
APP_FOLDERS = frozenset({"notebook", "journal", "terms", "templates", "pinned", "recent", "library", "contacts", "finance", "vault", "music", "pictures", "feeds"})
APP_TABS = {"journal": "notebook", "terms": "notebook", "templates": "notebook", "pinned": "notebook", "recent": "notebook", "lib": "library",
            "vault": "accounts"}


def in_application(folder: str) -> bool:
    return folder.split(":")[0] in APP_FOLDERS


def app_tab(folder: str) -> str:
    """The sidebar entry an application's view belongs to."""
    top = folder.split(":")[0]
    return APP_TABS.get(top, top) if top in APP_FOLDERS or top == "lib" else ""


def _ensure_templates(conn) -> None:
    """A tree written before there were templates gets the folder the first time it is looked at."""
    root = files_tree.root_for(conn)
    if root is not None and root.is_dir():
        try:
            files_tree.ensure_templates(root)
        except OSError:
            logger.exception("The Templates folder could not be made")


SEARCH_MOST = 300


def search(conn: sqlite3.Connection, folder: str, query: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The files and folders anywhere below a folder whose names hold every word searched for, nearest first, each file
    showing the folder it is in. Hidden files and the Bin are left out; at most SEARCH_MOST of each are found."""
    rel = _rel(folder)
    root = resolve(conn, rel) if rel != BIN_FOLDER else None
    words = query.lower().split()
    if root is None or not root.is_dir() or not words:
        return [], []
    hit_files: dict[str, set[str]] = {}
    hit_folders: dict[str, set[str]] = {}
    found = 0
    seen = set()
    hidden = volumes.hidden(conn)
    level = [(root, rel)]
    while level and found < SEARCH_MOST:
        below = []
        for path, here in level:
            try:
                real = path.resolve()
            except OSError:
                continue
            if real in seen:
                continue
            seen.add(real)
            for p in _entries(path):
                child = (here + "/" if here else "") + p.name
                if child == BIN_FOLDER or child in hidden:
                    continue
                if all(w in p.name.lower() for w in words):
                    (hit_folders if p.is_dir() else hit_files).setdefault(here, set()).add(child)
                    found += 1
                if p.is_dir():
                    below.append((p, child))
        level = below
    files_out: list[dict[str, Any]] = []
    for here, wanted in hit_files.items():
        for item in items(conn, "files:" + here if here else "files"):
            if item["uid"] in wanted:
                if here != rel:
                    item["sub"] = here + " · " + item["sub"]
                files_out.append(item)
    folders_out: list[dict[str, Any]] = []
    for here, wanted in hit_folders.items():
        for row in subfolders(conn, "files:" + here if here else "files"):
            if row["path"] in wanted:
                if here != rel:
                    row["sub"] = here
                folders_out.append(row)
    return files_out[:SEARCH_MOST], folders_out[:SEARCH_MOST]


def custom_volumes(conn: sqlite3.Connection) -> list[str]:
    """The folders shown as volumes after α: each Syncthing volume (Home went into α, 2026-12-17)."""
    root = files_tree.root_for(conn)
    out: list[str] = []
    if root is not None and (root / "Volumes").is_dir():
        out += ["Volumes/" + p.name for p in _entries(root / "Volumes") if p.is_dir()]
    return out


def _volume_names(conn) -> list[str]:
    return [rel.rsplit("/", 1)[-1] for rel in custom_volumes(conn)]


def volume_list(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """The volumes in their order, each with the folder it is on disk."""
    rels = custom_volumes(conn)
    listed = volumes.listing(conn, _volume_names(conn))
    for v, rel in zip(listed[1:], rels):
        v["rel"] = rel
    return listed


def _root_rows(conn) -> list[dict[str, Any]]:
    """The explorer's root: the volumes, then the Bin. Templates shows inside α (subfolders); System is managed in Settings."""
    out = []
    for v in volume_list(conn):
        path = resolve(conn, v["rel"])
        if path is None or not path.is_dir():
            continue
        hidden = volumes.hidden(conn) if v["managed"] else frozenset()
        count = _count(path, v["rel"], hidden) + (len(_inside_alpha_rows(conn)) if v["managed"] else 0)
        out.append({"name": v["label"], "href": _href(v["rel"]), "count": count, "color": "", "icon": "hard-drive",
                    "drop_space": "", "drop_tag": "", "sub": i18n.N_("Your notes and files") if v["managed"] else i18n.N_("Synced volume"), "cover": "",
                    "upload": v["rel"] if accepts(v["rel"]) else "", "path": v["rel"], "draggable": False, "volume": True})
    out.append({"name": i18n.N_("Bin"), "href": _href(BIN_FOLDER), "count": _bin_count(conn), "color": "", "icon": "trash-2", "drop_space": "", "drop_tag": "",
                "sub": "", "cover": "", "upload": "", "path": BIN_FOLDER, "draggable": False})
    return out


def subfolders(conn: sqlite3.Connection, folder: str) -> list[dict[str, Any]]:
    _ensure_templates(conn)
    rel = _rel(folder)
    if rel == BIN_FOLDER:
        return []
    if not rel:
        return _root_rows(conn)
    path = resolve(conn, rel)
    if path is None or not path.is_dir():
        return []
    out = _folder_rows(conn, rel, _split(path)[0])
    if rel == volumes.ROOT:  # Templates shows inside α, though it is kept at the top of the tree
        out += _inside_alpha_rows(conn)
    return out


def _split(path: Path) -> tuple[list[Path], list[Path]]:
    """A folder's folders and its files, each in name order, hidden ones left out. One read of the folder: whether an entry is a
    folder comes with the listing, so a folder of thousands of files is split without a stat for each."""
    folders: list[Path] = []
    files: list[Path] = []
    try:
        with os.scandir(path) as listing:
            for e in listing:
                if e.name.startswith("."):
                    continue
                try:
                    (folders if e.is_dir() else files).append(Path(e.path))
                except OSError:
                    continue
    except OSError:
        return [], []
    key = lambda p: natural(p.name)  # noqa: E731
    return sorted(folders, key=key), sorted(files, key=key)


def _count(path: Path, rel: str = "", hidden: frozenset[str] = frozenset()) -> int:
    try:
        with os.scandir(path) as listing:
            return sum(1 for e in listing if not e.name.startswith(".") and not (hidden and rel + "/" + e.name in hidden))
    except OSError:
        return 0


def _changeable_folders(conn, rel: str, names: list[str]) -> set[str]:
    """Which of these folders inside `rel` may be renamed, moved or deleted (changeable, for folders): one read of what sync keeps
    below `rel` serves them all, instead of a look through the whole file tree for each (a Books folder holds thousands)."""
    here = rel + "/" if rel else ""
    maybe = [n for n in names if custom_folder(here + n) and changeable_rules(here + n)]
    if not maybe:
        return set()
    files_tree._schema(conn)
    kept: dict[str, list[str]] = {}
    for path, source in conn.execute("SELECT path, source FROM file_tree WHERE path >= ? AND path < ?", (here, here[:-1] + "0" if here else "\uffff")):
        kept.setdefault(path[len(here):].split("/", 1)[0], []).append(source)
    return {n for n in maybe if n not in kept or (files_tree.movable(here + n) and all(src in files_tree.MOVABLE_SOURCES for src in kept[n]))}


def _folder_rows(conn, rel: str, folders: list[Path]) -> list[dict[str, Any]]:
    hidden = volumes.hidden(conn) if rel == volumes.ROOT else frozenset()
    folders = [p for p in folders if ((rel + "/" if rel else "") + p.name) not in hidden]  # Settings, Appearance: the folders other apps show are left out
    movable = _changeable_folders(conn, rel, [p.name for p in folders])
    binned = None
    out = []
    for p in folders:
        child = (rel + "/" if rel else "") + p.name
        kind = files_tree.kind_of(child)
        if child == BIN_FOLDER:
            binned = _bin_count(conn) if binned is None else binned
        count = binned if child == BIN_FOLDER else _count(p)
        out.append({"name": p.name, "href": _href(child), "count": count, "color": "",
                    "icon": "trash-2" if child == BIN_FOLDER else volumes.ICONS.get(p.name, "folder") if rel == volumes.ROOT else "hard-drive" if child == "Volumes" or (child.startswith("Volumes/") and child.count("/") == 1) else
                            {"own": "folder", "generated": "folder-cog", "protected": "folder-lock", "managed": "folder-lock"}[kind],  # a linked folder (Music) is a folder like any other
                    "drop_space": "", "drop_tag": "", "sub": "", "cover": "", "upload": child if accepts(child) else "",
                    "path": child, "draggable": p.name in movable})
    return out


# Folders kept elsewhere on disk that show inside α: Templates, and the maps Atlas built (ordinary PDF, PNG and SVG files since Atlas
# left Curodav, AT-22, 2026-12-20), shown while that folder holds something. Folder -> the name it shows.
MAPS = "Collections/Maps"
INSIDE_ALPHA = {volumes.TEMPLATES: volumes.TEMPLATES, MAPS: i18n.N_("Maps")}


def _inside(rel: str) -> str:
    """The folder of INSIDE_ALPHA a path is in, or ""."""
    return next((top for top in INSIDE_ALPHA if rel == top or rel.startswith(top + "/")), "")


def _inside_alpha_rows(conn) -> list[dict[str, Any]]:
    out = []
    for rel, name in INSIDE_ALPHA.items():
        path = resolve(conn, rel)
        if path is None or not path.is_dir():
            continue
        count = sum(1 for _ in _entries(path))
        if rel == MAPS and not count:
            continue
        out.append({"name": name, "href": _href(rel), "count": count, "color": "", "icon": volumes.ICONS.get(rel.rsplit("/", 1)[-1], "folder"),
                    "drop_space": "", "drop_tag": "", "sub": "", "cover": "", "path": rel, "upload": rel if accepts(rel) else "", "draggable": False})
    return out


def _has_folders(conn, rel: str) -> bool:
    path = resolve(conn, rel) if rel != BIN_FOLDER else None
    return path is not None and _holds_folders(path)


def _holds_folders(path: Path) -> bool:
    """A folder in it, not counting hidden ones. One read that stops at the first folder: whether an entry is a folder comes with
    the listing, so a folder of thousands of pictures is not looked at file by file."""
    try:
        with os.scandir(path) as listing:
            for e in listing:
                try:
                    if not e.name.startswith(".") and e.is_dir():
                        return True
                except OSError:
                    continue
    except OSError:
        pass
    return False


def tree_nodes(conn: sqlite3.Connection, rel: str = "", open_rel: str = "", ready: int = 0) -> list[dict[str, Any]]:
    """The sidebar's branch under one folder: the same folders the list shows, filled in `ready` levels down and along
    the way to `open_rel`; other branches are fetched when they are opened."""
    out = []
    base = files_tree.root_for(conn)
    for folder in subfolders(conn, "files:" + rel if rel else "files"):
        child = folder["href"].partition("folder=")[2]
        child = unquote_plus(child)
        child = child[len("files:"):] if child.startswith("files:") else None
        # a folder listed here is inside its listed parent already: no need to resolve it again for each child
        has = child is not None and child != BIN_FOLDER and base is not None and (_holds_folders(base / child) if rel else _has_folders(conn, child))
        node = {**folder, "rel": child, "children": [], "has": has,
                "open": child is not None and (open_rel == child or open_rel.startswith(child + "/") or (child == volumes.ROOT and bool(_inside(open_rel))))}
        if node["has"] and (node["open"] or ready):
            node["children"] = tree_nodes(conn, child, open_rel, max(ready - 1, 0))
        out.append(node)
    return out


def _bin_count(conn) -> int:
    from . import api_files

    return api_files.trash_count(conn)


def _binned(conn) -> list[dict[str, Any]]:
    from . import api_files

    return api_files.trash_list(conn)["items"]


def binned_item(conn: sqlite3.Connection, trash_id: str, row: dict | None = None) -> dict[str, Any] | None:
    row = row or next((r for r in _binned(conn) if r["id"] == trash_id), None)
    if row is None:
        return None
    ext = row["name"].rsplit(".", 1)[-1].lower() if "." in row["name"] else ""
    origin = alias(row["origin"]).rsplit("/", 1)[0] if "/" in row["origin"] else volumes.ROOT
    return {"type": "binned", "uid": row["id"], "title": row["name"], "icon": "folder" if row["type"] == "folder" else ICONS.get(ext, "file"),
            "color": "gray", "tags": [], "space": "", "sub": "From " + origin, "updated": row["deleted"][:16], "cover": "", "progress": "",
            "open_url": "", "type_name": "Binned", "viewer": "", "src": "", "app": True, "writable": False,
            "facts": [("Was in", origin), ("Deleted", row["deleted"][:16].replace("T", " ")), ("Size", _size(row["size"]))]}


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def items(conn: sqlite3.Connection, folder: str) -> list[dict[str, Any]]:
    _ensure_templates(conn)
    rel = _rel(folder)
    if rel == BIN_FOLDER:
        return [binned_item(conn, r["id"], r) for r in _binned(conn)]
    path = resolve(conn, rel)
    if path is None or not path.is_dir():
        return []
    return _file_rows(conn, rel, _split(path)[1])


def window(conn: sqlite3.Connection, folder: str, start: int, stop: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Rows `start` to `stop` of a folder, its folders first and then its files, and how many rows it has in all. Only the rows
    of the page are looked at closer (counted, read for size and date), so a folder of thousands opens as fast as a small one
    and the rest comes in pages while the list scrolls (static/explorer.js)."""
    _ensure_templates(conn)
    rel = _rel(folder)
    if not rel or rel == BIN_FOLDER:
        folders, files = subfolders(conn, folder), items(conn, folder)
        n = len(folders)
        return folders[start:stop], files[max(0, start - n):max(0, stop - n)], n + len(files)
    path = resolve(conn, rel)
    if path is None or not path.is_dir():
        return [], [], 0
    dirs, files = _split(path)
    if rel == volumes.ROOT:
        hidden = volumes.hidden(conn)
        dirs = [p for p in dirs if rel + "/" + p.name not in hidden]
    extra = _inside_alpha_rows(conn) if rel == volumes.ROOT else []
    n = len(dirs) + len(extra)
    folder_rows = _folder_rows(conn, rel, dirs[start:stop]) + extra[max(0, start - len(dirs)):max(0, stop - len(dirs))]
    return folder_rows, _file_rows(conn, rel, files[max(0, start - n):max(0, stop - n)]), n + len(files)


def _file_rows(conn, rel: str, files: list[Path]) -> list[dict[str, Any]]:
    if not files:
        return []
    if _parts(rel)[0] == "Templates":
        note_templates.sync(conn)
    files_tree._schema(conn)
    here = rel + "/" if rel else ""
    made = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT path, source, uid FROM file_tree WHERE path LIKE ? AND path NOT LIKE ?", (here + "%", here + "%/%"))}
    if _collection(rel) == "Notes":
        from . import notes_files

        made.update({path: ("note", uid) for path, uid in notes_files.notes_by_path(conn, rel).items()})
    if _collection(rel) == "Books":
        from . import book_store

        made.update({path: ("book-file", uid) for path, uid in book_store.files_by_path(conn, rel).items()})
    out = []
    alpha = volumes.in_alpha(rel)
    for p in files:
        child = here + p.name
        try:
            st = p.stat()
        except OSError:
            continue
        ext = p.suffix.lower().lstrip(".")
        source, uid = made.get(child, ("", ""))
        open_url = OPEN[source].format(uid=uid) if source in OPEN else "/explorer/files/open?" + urlencode({"path": child})
        note = source == "note"  # a note's file is listed as the note: its title, not the file name and size
        send = [app for app, _ in volumes.send_targets(p.name)] if alpha and not note else []
        out.append({"type": "file", "uid": child, "title": p.stem if note else p.name, "icon": "notebook" if note else ICONS.get(ext, "file"), "color": "gray", "tags": [], "space": "",
                    "sub": "Note" if note else (ext.upper() + " · " if ext else "") + _size(st.st_size), "updated": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()[:16],
                    "cover": ("/explorer/files/thumbnail?" + urlencode({"path": child, "size": 256})) if ext in THUMBS and st.st_size <= 40 * 1024 * 1024 else "",
                    "progress": "", "open_url": open_url, "source": source, "type_name": "File",
                    "inline": ext in INLINE, "note_like": source == "note", "viewer": "" if source in OPEN else VIEWERS.get(ext, ""),
                    "src": "/explorer/files/open?" + urlencode({"path": child}), "ref": (source, uid), "send": send})
    return out


def _shown(conn, rel: str) -> list[tuple[str, str]]:
    """The parts of a path as the explorer names them, each with its own path: the volume first (α, β Laptop...), then the folders."""
    rel = (rel or "").strip("/")
    if not rel:
        return []
    if rel == BIN_FOLDER or rel.startswith(BIN_FOLDER + "/"):
        return [(i18n.N_("Bin"), BIN_FOLDER)] + [(p, BIN_FOLDER + "/" + p) for p in rel[len(BIN_FOLDER) + 1:].split("/") if p]
    listed = volume_list(conn) if conn is not None else []
    rel = alias(rel) if listed else rel
    top = _inside(rel) if listed else ""
    if top:  # shown inside α
        parts = rel[len(top):].strip("/").split("/") if rel != top else []
        return [(listed[0]["label"], listed[0]["rel"]), (INSIDE_ALPHA[top], top)] + [(p, top + "/" + "/".join(parts[: i + 1])) for i, p in enumerate(parts)]
    for v in listed:
        if rel == v["rel"] or rel.startswith(v["rel"] + "/"):
            rest = rel[len(v["rel"]):].strip("/")
            parts, out, here = rest.split("/") if rest else [], [(v["label"], v["rel"])], v["rel"]
            for p in parts:
                here += "/" + p
                out.append((p, here))
            return out
    parts = rel.split("/")
    return [(p, "/".join(parts[: i + 1])) for i, p in enumerate(parts)]


def title(folder: str, conn=None) -> str:
    rel = _rel(folder)
    shown = _shown(conn, rel)
    return shown[-1][0] if shown else "Files"


def parent(folder: str) -> str:
    rel = _rel(folder)
    if not rel:
        return ""
    if rel in INSIDE_ALPHA:
        return _href(volumes.ROOT)  # Templates and Maps show inside α
    if "/" not in rel or rel == volumes.ROOT or (rel.startswith("Volumes/") and rel.count("/") == 1):
        return _href("")  # a volume's parent is the root
    up = rel.rsplit("/", 1)[0]
    return _href(up)


def path_crumbs(folder: str, conn=None) -> list[dict[str, str]]:
    rel = _rel(folder)
    crumbs = [{"name": "/", "href": _href("")}] + [{"name": name, "href": _href(here)} for name, here in _shown(conn, rel)]
    crumbs[-1] = {**crumbs[-1], "href": ""}
    return crumbs


def folder_info(conn: sqlite3.Connection, rel: str) -> dict[str, Any] | None:
    """The information pane of a folder: what it is, how much it holds and where it is."""
    parent_rel = rel.rsplit("/", 1)[0] if "/" in rel else ""
    row = next((f for f in subfolders(conn, "files:" + parent_rel if parent_rel else "files") if f["path"] == rel), None)
    path = resolve(conn, rel) if rel != BIN_FOLDER else None
    if row is None:
        return None
    kind = files_tree.kind_of(rel)
    facts = [("Kind", "Bin" if rel == BIN_FOLDER else {"own": "Your folder", "generated": "Kept by Curodav from your data", "protected": "Protected", "managed": "Kept by Curodav from your data"}[kind]),
             ("Items", str(row["count"]))]
    if path is not None:
        try:
            facts.append(("Modified", datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()[:16].replace("T", " ")))
        except OSError:
            pass
    facts.append(("Path", rel))
    return {"type": "file", "uid": rel, "title": row["name"], "icon": row["icon"], "color": "gray", "app": True, "facts": facts, "ref": ("", ""),
            "writable": changeable(conn, rel)}


def info(conn: sqlite3.Connection, rel: str) -> dict[str, Any] | None:
    path = resolve(conn, rel) if rel != BIN_FOLDER else None
    if rel == BIN_FOLDER or (path is not None and path.is_dir()):
        return folder_info(conn, rel)
    if path is None or not path.is_file():
        return None
    folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
    item = next((i for i in items(conn, "files:" + folder if folder else "files") if i["uid"] == rel), None)
    if item is None:
        return None
    kind = files_tree.kind_of(rel)
    item["facts"] = [("Kind", {"own": "Your file", "generated": "Kept by Curodav from your data", "protected": "Protected", "managed": "Kept by Curodav from your data"}[kind]),
                     ("Size", _size(path.stat().st_size)), ("Modified", item["updated"].replace("T", " ")), ("Path", rel)]
    if path.is_symlink():
        item["facts"].append(("Links to", str(path.resolve())))
    item["app"] = True
    made = conn.execute("SELECT source, uid FROM file_tree WHERE path = ?", (rel,)).fetchone()
    item["ref"] = (made[0], made[1]) if made else item.get("ref") or ("", "")  # a note or a book file is known by its path
    item["writable"] = changeable(conn, rel)
    return item


def _clean(name: str) -> str:
    clean = files_tree.safe_name(name, "")
    if not clean or clean.startswith("."):
        raise ValueError("Choose another name")
    return clean


def make_folder(conn, rel: str, name: str) -> str:
    target = resolve(conn, rel)
    if target is None or not target.is_dir() or not custom_area(rel):
        raise PermissionError("Folders can be made in α, a volume and Templates")
    new = target / _clean(name)
    if new.exists():
        raise ValueError("That name is taken")
    new.mkdir()
    _notify(conn, rel)
    return (rel + "/" if rel else "") + new.name


def templates(conn) -> list[dict[str, str]]:
    """The files of the Templates folder (and its folders): what "New" offers to make."""
    _ensure_templates(conn)
    note_templates.sync(conn)
    folder = resolve(conn, "Templates")
    if folder is None or not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.rglob("*"), key=lambda p: p.as_posix().lower()):
        inside = path.relative_to(folder)
        if path.is_file() and not path.is_symlink() and not any(part.startswith(".") for part in inside.parts):
            ext = path.suffix.lower().lstrip(".")
            out.append({"path": inside.as_posix(), "name": inside.with_suffix("").as_posix(), "suffix": path.suffix, "icon": ICONS.get(ext, "file")})
    return out[:30]


def make_file(conn, rel: str, template: str, name: str) -> str:
    """A new file in a folder of the user's, copied from a template. The template's extension is kept unless the name
    has one of its own; a taken name gets a number."""
    if not writable(rel):
        raise PermissionError(drops.reason(rel, "added to") if drops.owner(rel) else "Your own files go in α or a volume")
    listed = next((t for t in templates(conn) if t["path"] == template), None)
    if listed is None:
        raise ValueError("That template is gone")
    source = resolve(conn, "Templates/" + template)
    clean = _clean(name)
    if not Path(clean).suffix:
        clean += listed["suffix"]
    with open(source, "rb") as stream:
        if template.startswith(note_templates.FOLDER + "/") and source.suffix.lower() == ".md" and not rel.startswith("Templates"):
            stream = io.BytesIO(note_templates.plain_copy(stream.read().decode("utf-8-sig")).encode("utf-8"))
        saved = save_upload(conn, rel, clean, stream)
    return saved


def save_upload(conn, rel: str, name: str, stream, conflict: str = "keep_both") -> str | None:
    """Saves an upload. When the name is taken: keep_both adds " (2)", replace overwrites, skip saves nothing and returns None."""
    if why := volumes.refusal(rel, Path(name).name):
        raise PermissionError(why)  # each folder of Curodav's own volume takes only its own kind of file
    if drops.accepts(rel):
        return drops.handle(conn, rel, name, stream)  # a filled folder: the app that owns it takes the file in
    target = resolve(conn, rel)
    if target is None or not target.is_dir() or not writable(rel):
        raise PermissionError(drops.reason(rel, "added to") if drops.owner(rel) else "Your own files go in α or a volume")
    clean = _clean(Path(name).name)
    stem, ext = Path(clean).stem, Path(clean).suffix
    dest, n = target / clean, 1
    if dest.exists() and conflict == "skip":
        return None
    while dest.exists() and conflict != "replace":
        n += 1
        dest = target / f"{stem} ({n}){ext}"
    tmp = target / ("." + dest.name + ".part")
    written, limit = 0, uploads.max_bytes()
    with open(tmp, "wb") as out:
        while chunk := stream.read(1024 * 1024):
            written += len(chunk)
            if written > limit:
                out.close()
                tmp.unlink()
                raise ValueError(uploads.too_large())
            out.write(chunk)
    tmp.replace(dest)
    _notify(conn, rel)
    return (rel + "/" if rel else "") + dest.name


def rename(conn, rel: str, name: str) -> str:
    path = resolve(conn, rel)
    if path is None or not changeable(conn, rel):
        raise PermissionError(why_not(conn, rel))
    new = path.with_name(_clean(name))
    if new.exists():
        raise ValueError("That name is taken")
    path.rename(new)
    renamed = rel.rsplit("/", 1)[0] + "/" + new.name
    files_tree.follow(conn, rel, renamed)
    _notify(conn, rel)
    return renamed


def bin_dir(conn) -> Path | None:
    root = files_tree.root_for(conn)
    return files_tree.migrate_bin(root) if root is not None else None


def move_to_bin(conn, path: Path, origin: str) -> Path | None:
    """Puts a file or folder Curodav itself looks after (a deleted entry's book) in the Bin, to be put back at `origin`.
    Returns where it went, or None when there is no Bin or nothing at `path`."""
    place_dir = bin_dir(conn)
    if place_dir is None or not path.exists():
        return None
    place = place_dir / (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    place.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(place / path.name))
    (place / ORIGIN).write_text(origin.strip("/"), encoding="utf-8")
    return place / path.name


def to_bin(conn, rel: str) -> bool:
    path = resolve(conn, rel)
    if path is None or not changeable(conn, rel):
        return False
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    place = bin_dir(conn) / stamp
    place.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(place / path.name))
    (place / ORIGIN).write_text(rel.strip("/"), encoding="utf-8")  # where it came from, so it can be put back
    files_tree.binned(conn, rel)
    _notify(conn, rel)
    return True


def why_not(conn, rel: str) -> str:
    """Why this file or folder cannot be deleted, renamed or moved here."""
    rel = (rel or "").strip("/")
    parts = _parts(rel)
    if parts[0] == "Collections" and _collection(rel) not in ARRANGED and drops.owner(rel):
        return drops.reason(rel, "change")
    if rel == volumes.ROOT:
        return "α is always there and keeps its name"
    if rel in STANDARD or rel in ("Collections", "Templates", "System") or (parts[0] == "Collections" and len(parts) == 2):
        return f"{rel.rsplit('/', 1)[-1]} is one of the standard folders and keeps its name"
    if parts[0] == "Volumes" and len(parts) <= 2:
        return "A volume is renamed or stopped in Settings, Connections, Syncthing"
    if parts[0] == "System":
        return "System is looked after by Curodav: backups, logs and the vault are managed in Settings"
    if parts[0] == "Collections" and _collection(rel) not in ARRANGED:
        return f"{_collection(rel)} is kept by Curodav from your data"
    if _kept(conn, rel):
        return "This is kept by Curodav from your data; change it where it comes from"
    return "Only your own files and folders can be changed"


def _into_kept(rel: str, dest_rel: str) -> str:
    """Why a file cannot go from `rel` into `dest_rel` across Books and Pictures, or "": their files belong to the Library and the
    pictures, so they stay in their collection, and a file from elsewhere is added by uploading it there."""
    source, dest = _collection(rel), _collection(dest_rel)
    if dest in files_tree.MOVABLE and source != dest:
        return f"Upload a file into {dest} to add it there"
    return ""


def _wrong_kind(path: Path, rel: str, dest_rel: str) -> str:
    """Why a file, or a file inside a folder, cannot go into this folder of Curodav's own volume, or "". Within one managed folder
    (Books to a folder in Books) everything may move: what is there already belongs there."""
    if volumes.accepted(dest_rel) is None or (volumes.kind_of(rel) and volumes.kind_of(rel) == volumes.kind_of(dest_rel)):
        return ""
    files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file() and not p.name.startswith(".")][:5000]
    return next((why for f in files if (why := volumes.refusal(dest_rel, f.name))), "")


def copy(conn, rel: str, dest_rel: str) -> str:
    """A copy of a file or folder in a folder of the user's; a taken name gets a number. Links are not followed."""
    path, dest = resolve(conn, rel), resolve(conn, dest_rel)
    if path is None or dest is None or not dest.is_dir() or not writable(dest_rel) or not rel.strip("/") or _collection(dest_rel) in files_tree.MOVABLE:
        raise PermissionError(_into_kept("", dest_rel) or "Copies go in your own folders")
    if path.is_dir() and (not custom_area(dest_rel) or dest.resolve().is_relative_to(path.resolve())):
        raise PermissionError("A folder cannot be copied there")
    if why := _wrong_kind(path, rel, dest_rel):
        raise PermissionError(why)
    new, n = dest / path.name, 1
    while new.exists():
        n += 1
        new = dest / (f"{path.name} ({n})" if path.is_dir() else f"{path.stem} ({n}){path.suffix}")
    if path.is_dir():
        if any(p.is_symlink() for p in path.rglob("*")):
            raise PermissionError("A folder with linked files cannot be copied")
        shutil.copytree(path, new)
    else:
        shutil.copyfile(path, new)
    _notify(conn, dest_rel)
    return (dest_rel.strip("/") + "/" if dest_rel.strip("/") else "") + new.name


def move(conn, rel: str, dest_rel: str) -> str:
    path, dest = resolve(conn, rel), resolve(conn, dest_rel)
    if path is None or not changeable(conn, rel):
        raise PermissionError(why_not(conn, rel))
    if dest is None or not dest.is_dir() or not writable(dest_rel) or (path.is_dir() and not custom_area(dest_rel)):
        raise PermissionError(drops.reason(dest_rel, "moved to") if drops.owner(dest_rel) and _collection(dest_rel) not in ARRANGED else "Files and folders move only into folders of your own")
    if why := _into_kept(rel, dest_rel) or ("Books and pictures stay in their collection" if _kept(conn, rel) and _collection(rel) != _collection(dest_rel) else ""):
        raise PermissionError(why)
    if why := _wrong_kind(path, rel, dest_rel):
        raise PermissionError(why)
    if (dest / path.name).exists():
        raise ValueError("A file with that name is already there")
    if path.is_dir() and (dest.resolve() == path.resolve() or path.resolve() in dest.resolve().parents):
        raise ValueError("A folder cannot move into itself")
    shutil.move(str(path), str(dest / path.name))
    moved = dest_rel.strip("/") + "/" + path.name
    files_tree.follow(conn, rel, moved)
    _notify(conn, rel, dest_rel)
    return moved


def send_to_app(conn, rel: str, app: str) -> str:
    """A book, song, photo or film in α goes to its app (István 2026-12-17): a book or article is added to the Library as one entry
    with this one file; a song, photo or film moves into the app's folder, where Sound, Photos or Plack find it. The file leaves α
    (a book's copy in α goes to the Bin, so it can be put back). Returns what to tell the user."""
    rel = alias(rel)
    path = resolve(conn, rel)
    if path is None or not path.is_file() or not volumes.in_alpha(rel) or not changeable(conn, rel):
        raise PermissionError("Only a file of your own in α can be added to an app")
    folder = next((f for a, f in volumes.send_targets(path.name) if a == app), "")
    if not folder:
        raise ValueError(f"{app or 'That app'} does not take files like {path.name}")
    if folder == "Books":
        with open(path, "rb") as stream:
            drops.handle(conn, "Collections/Books", path.name, stream)
        to_bin(conn, rel)
        return f"Added to Plack: {path.name}"
    root = files_tree.root_for(conn)
    dest_dir = root / "Collections" / folder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest, n = dest_dir / path.name, 1
    while dest.exists():
        n += 1
        dest = dest_dir / f"{path.stem} ({n}){path.suffix}"
    shutil.move(str(path), str(dest))
    _notify(conn, rel, f"Collections/{folder}")
    return f"Added to {app}"


def read_text(conn, rel: str) -> tuple[str, bool]:
    """The text of a file for the editor, and whether it may be saved. Files over 2 MB, or not text, are refused."""
    path = resolve(conn, rel)
    if path is None or not path.is_file():
        raise KeyError(rel)
    if path.stat().st_size > TEXT_LIMIT:
        raise ValueError("This file is too large to edit here")
    data = path.read_bytes()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("This file is not text") from exc
    return text, changeable(conn, rel) and not path.is_symlink() and not _kept(conn, rel)


def write_text(conn, rel: str, text: str) -> None:
    path = resolve(conn, rel)
    if path is None or not path.is_file() or not changeable(conn, rel) or path.is_symlink() or _kept(conn, rel):
        raise PermissionError("Only your own files can be saved")
    data = text.encode("utf-8")
    if len(data) > TEXT_LIMIT:
        raise ValueError("The text is larger than 2 MB")
    tmp = path.with_name("." + path.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def save_image(conn, rel: str, stream, replace: bool) -> str:
    """Saves an edited picture over the original, or as "<name> (edited)" beside it."""
    path = resolve(conn, rel)
    if path is None or not path.is_file() or not writable(rel) or _collection(rel) in files_tree.MOVABLE or (replace and not changeable(conn, rel)):
        raise PermissionError("Only your own pictures can be saved")
    data = stream.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE or not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[8:12] == b"WEBP"):
        raise ValueError("That is not a picture Curodav can save")
    if replace:
        target = path
    else:
        target, n = path.with_name(f"{path.stem} (edited){path.suffix}"), 1
        while target.exists():
            n += 1
            target = path.with_name(f"{path.stem} (edited {n}){path.suffix}")
    tmp = target.with_name("." + target.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(target)
    return rel.rsplit("/", 1)[0] + "/" + target.name
