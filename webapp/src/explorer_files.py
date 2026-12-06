"""The Files folder of the explorer: the file tree (files_tree.py) as it is on disk (plan-next-2026-11-26/file-tree.md).

Folder keys are `files` and `files:<path>`. Every folder can be opened; Home takes uploads, new
folders, renames and deletes (Collections only songs and videos), and a delete moves the file to `.bin/` at the root. A decorative file opens the item it copies.
Paths never leave the root, except into the real folders sync linked in.
"""

from __future__ import annotations

import io

import shutil
import uuid
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote_plus, urlencode

from .log import get_logger
from . import drops, files_tree, music_watch, note_templates, uploads

logger = get_logger(__name__)
BIN = ".bin"
BIN_FOLDER = "System/Bin"  # how the bin shows in the tree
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


def resolve(conn: sqlite3.Connection, rel: str) -> Path | None:
    """The path for a relative path in the tree, when it stays inside the root or inside a real folder or file sync linked in
    at that path or above it."""
    root = files_tree.root_for(conn)
    if root is None:
        return None
    rel = (rel or "").strip("/")
    if "\0" in rel or any(p in ("..", "") for p in rel.split("/") if rel) or rel.split("/")[0] == BIN:
        return None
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


STANDARD = ("Home/Documents", "Home/Downloads")  # Home's own folders: they stay and keep their names
OWN_COLLECTIONS = ("Music", "Videos")  # the managed folders that hold the user's real files (songs, videos)


def _parts(rel: str) -> list[str]:
    return (rel or "").strip("/").split("/")


def writable(rel: str) -> bool:
    """Files may be added here: anywhere in Home and in a volume, and the Music and Videos collections."""
    parts = _parts(rel)
    if any(p.startswith(".") for p in parts):
        return False
    return parts[0] in ("Home", "Templates") or (parts[0] == "Volumes" and len(parts) >= 2) or (parts[0] == "Collections" and len(parts) >= 2 and parts[1] in OWN_COLLECTIONS)


def accepts(rel: str) -> bool:
    """Files may be dropped here: a folder of the user's, or a folder that imports what is dropped into it."""
    return writable(rel) or drops.accepts(rel)


def custom_area(rel: str) -> bool:
    """Folders may be made, renamed, moved and deleted here: Home, a volume, and the folders inside them."""
    return writable(rel) and _parts(rel)[0] in ("Home", "Volumes", "Templates")


def custom_folder(rel: str) -> bool:
    """A folder the user made: inside Home or a volume, and not Home's standard folders or the volume itself."""
    return custom_area(rel) and len(_parts(rel)) >= (3 if _parts(rel)[0] == "Volumes" else 2) and (rel or "").strip("/") not in STANDARD


def _in_music(*rels: str) -> bool:
    return any(_parts(r)[:2] == ["Collections", "Music"] for r in rels)


def changeable(conn, rel: str) -> bool:
    """This file or folder may be renamed, moved, edited or deleted: the user's own, not a copy sync keeps, not a standard folder."""
    rel = (rel or "").strip("/")
    if not writable(rel) or rel.count("/") < 1 or rel in STANDARD:
        return False
    path = resolve(conn, rel)
    if path is not None and path.is_dir() and not custom_folder(rel):
        return False  # folders are the user's only inside Home
    files_tree._schema(conn)
    return conn.execute("SELECT 1 FROM file_tree WHERE path = ? OR path LIKE ? LIMIT 1", (rel, rel + "/%")).fetchone() is None


def _href(rel: str) -> str:
    return "/explorer?" + urlencode({"folder": "files:" + rel if rel else "files"})


def _rel(folder: str) -> str:
    return folder[len("files:"):] if folder.startswith("files:") else ""


def _entries(path: Path) -> list[Path]:
    try:
        return sorted((p for p in path.iterdir() if not p.name.startswith(".")), key=lambda p: p.name.lower())
    except OSError:
        return []


APPS = (("notebook", "Notebook", "notebook", "notebook"), ("library", "Library", "library", "library"), ("music", "Music", "music", "library"), ("pictures", "Pictures", "image", "library"), ("feeds", "Feeds", "rss", ""), ("contacts", "Contacts", "address-book", ""),
        ("finance", "Finance", "dollar-sign", "finance"), ("vault", "Accounts", "lock", "accounts"))


# The folders of the applications (the keys of APPS, the Notebook's own folders, Music and Pictures): they open from /Applications, and the
# Explorer shows them under it.
APP_FOLDERS = frozenset({"notebook", "journal", "terms", "templates", "pinned", "recent", "library", "contacts", "finance", "vault", "music", "pictures", "feeds"})
APPLICATIONS_HREF = "/explorer?folder=files%3AApplications"


def in_application(folder: str) -> bool:
    return folder.split(":")[0] in APP_FOLDERS


def applications() -> list[dict[str, Any]]:
    """The Applications folder: one folder per app that is on, opening that app's own view in the explorer."""
    from . import modules

    return [{"name": name, "href": "/explorer?" + urlencode({"folder": key}), "count": "", "icon": icon, "color": "", "drop_space": "", "drop_tag": "",
             "sub": "Application", "cover": "", "upload": ""} for key, name, icon, module in APPS if not module or modules.is_enabled(module)]


def applications_count() -> int:
    return len(applications())


def _ensure_templates(conn) -> None:
    """A tree written before there were templates gets the folder the first time it is looked at."""
    root = files_tree.root_for(conn)
    if root is not None and root.is_dir():
        try:
            files_tree.ensure_templates(root)
        except OSError:
            logger.exception("The Templates folder could not be made")


def subfolders(conn: sqlite3.Connection, folder: str) -> list[dict[str, Any]]:
    _ensure_templates(conn)
    rel = _rel(folder)
    if rel == BIN_FOLDER:
        return []
    if rel == "Applications":
        return applications()
    path = resolve(conn, rel)
    if path is None or not path.is_dir():
        return []
    out = []
    for p in _entries(path):
        if p.is_dir():
            child = (rel + "/" if rel else "") + p.name
            kind = files_tree.kind_of(child)
            count = applications_count() if child == "Applications" else sum(1 for _ in _entries(p))
            out.append({"name": p.name, "href": _href(child), "count": count, "color": "",
                        "icon": "hard-drive" if child == "Volumes" or (child.startswith("Volumes/") and child.count("/") == 1) else
                                {"own": "folder", "generated": "folder-cog", "protected": "folder-lock", "managed": "folder-lock"}[kind],  # a linked folder (Music) is a folder like any other
                        "drop_space": "", "drop_tag": "", "sub": "", "cover": "", "upload": child if accepts(child) else ""})
            out[-1]["path"] = child
    if rel == "System":
        out.insert(0, {"name": "Bin", "href": _href(BIN_FOLDER), "count": len(_binned(conn)), "color": "", "icon": "trash-2",
                       "drop_space": "", "drop_tag": "", "sub": "", "cover": "", "upload": ""})
    return out


def _has_folders(conn, rel: str) -> bool:
    if rel in ("System", "Applications"):  # they list things that are not folders on disk
        return True
    path = resolve(conn, rel) if rel != BIN_FOLDER else None
    return path is not None and any(p.is_dir() for p in _entries(path))


def tree_nodes(conn: sqlite3.Connection, rel: str = "", open_rel: str = "", ready: int = 0) -> list[dict[str, Any]]:
    """The sidebar's branch under one folder: the same folders the list shows, filled in `ready` levels down and along
    the way to `open_rel`; other branches are fetched when they are opened."""
    out = []
    for folder in subfolders(conn, "files:" + rel if rel else "files"):
        child = folder["href"].partition("folder=")[2]
        child = unquote_plus(child)
        child = child[len("files:"):] if child.startswith("files:") else None
        node = {**folder, "rel": child, "children": [], "has": child is not None and rel != "Applications" and _has_folders(conn, child),
                "open": child is not None and (open_rel == child or open_rel.startswith(child + "/"))}
        if node["has"] and (node["open"] or ready):
            node["children"] = tree_nodes(conn, child, open_rel, max(ready - 1, 0))
        out.append(node)
    return out


def _binned(conn) -> list[dict[str, Any]]:
    from . import api_files

    return api_files.trash_list(conn)["items"]


def binned_item(conn: sqlite3.Connection, trash_id: str, row: dict | None = None) -> dict[str, Any] | None:
    row = row or next((r for r in _binned(conn) if r["id"] == trash_id), None)
    if row is None:
        return None
    ext = row["name"].rsplit(".", 1)[-1].lower() if "." in row["name"] else ""
    origin = row["origin"].rsplit("/", 1)[0] if "/" in row["origin"] else "Home"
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
    if _parts(rel)[0] == "Templates":
        note_templates.sync(conn)
    path = resolve(conn, rel)
    if path is None or not path.is_dir():
        return []
    files_tree._schema(conn)
    made = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT path, source, uid FROM file_tree WHERE path LIKE ?", ((rel + "/" if rel else "") + "%",))}
    out = []
    for p in _entries(path):
        if p.is_dir():
            continue
        child = (rel + "/" if rel else "") + p.name
        try:
            st = p.stat()
        except OSError:
            continue
        ext = p.suffix.lower().lstrip(".")
        source, uid = made.get(child, ("", ""))
        open_url = OPEN[source].format(uid=uid) if source in OPEN else "/explorer/files/open?" + urlencode({"path": child})
        out.append({"type": "file", "uid": child, "title": p.name, "icon": ICONS.get(ext, "file"), "color": "gray", "tags": [], "space": "",
                    "sub": (ext.upper() + " · " if ext else "") + _size(st.st_size), "updated": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()[:16],
                    "cover": ("/explorer/files/thumbnail?" + urlencode({"path": child, "size": 256})) if ext in THUMBS and st.st_size <= 40 * 1024 * 1024 else "",
                    "progress": "", "open_url": open_url, "source": source, "type_name": "File",
                    "inline": ext in INLINE, "note_like": source == "note", "viewer": "" if source in OPEN else VIEWERS.get(ext, ""),
                    "src": "/explorer/files/open?" + urlencode({"path": child})})
    return out


def title(folder: str) -> str:
    rel = _rel(folder)
    return rel.rsplit("/", 1)[-1] if rel else "Files"


def parent(folder: str) -> str:
    rel = _rel(folder)
    if not rel:
        return ""
    if "/" not in rel:
        return _href("")
    up = rel.rsplit("/", 1)[0]
    return _href(up)


def path_crumbs(folder: str) -> list[dict[str, str]]:
    rel = _rel(folder)
    crumbs = [{"name": "/", "href": _href("")}]
    parts = rel.split("/") if rel else []
    for i, part in enumerate(parts):
        crumbs.append({"name": part, "href": _href("/".join(parts[: i + 1]))})
    crumbs[-1] = {**crumbs[-1], "href": ""}
    return crumbs


def info(conn: sqlite3.Connection, rel: str) -> dict[str, Any] | None:
    path = resolve(conn, rel)
    if path is None or not path.is_file():
        return None
    folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
    item = next((i for i in items(conn, "files:" + folder if folder else "files") if i["uid"] == rel), None)
    if item is None:
        return None
    kind = files_tree.kind_of(rel)
    item["facts"] = [("Kind", {"own": "Your file", "generated": "Kept by Curodav from your data", "protected": "Protected", "managed": "Kept by Curodav from your data"}[kind]),
                     ("Size", item["sub"].split(" · ")[-1]), ("Modified", item["updated"].replace("T", " ")), ("Path", rel)]
    if path.is_symlink():
        item["facts"].append(("Links to", str(path.resolve())))
    item["app"] = True
    made = conn.execute("SELECT source, uid FROM file_tree WHERE path = ?", (rel,)).fetchone()
    item["ref"] = (made[0], made[1]) if made else ("", "")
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
        raise PermissionError(drops.reason(rel, "added to") if drops.owner(rel) else "Folders can be made in Home and in volumes; Collections is looked after by Curodav")
    new = target / _clean(name)
    if new.exists():
        raise ValueError("That name is taken")
    new.mkdir()
    if _in_music(rel):
        music_watch.notify(conn)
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
        raise PermissionError(drops.reason(rel, "added to") if drops.owner(rel) else "Your own files go in Home or a volume; Collections is looked after by Curodav")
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
    if drops.accepts(rel):
        return drops.handle(conn, rel, name, stream)  # a filled folder: the app that owns it takes the file in
    target = resolve(conn, rel)
    if target is None or not target.is_dir() or not writable(rel):
        raise PermissionError(drops.reason(rel, "added to") if drops.owner(rel) else "Your own files go in Home or a volume; Collections is looked after by Curodav")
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
    if _in_music(rel):
        music_watch.notify(conn)
    return (rel + "/" if rel else "") + dest.name


def rename(conn, rel: str, name: str) -> str:
    path = resolve(conn, rel)
    if path is None or not changeable(conn, rel):
        raise PermissionError(drops.reason(rel, "rename") if drops.owner(rel) else "Only your own files and folders can be renamed")
    new = path.with_name(_clean(name))
    if new.exists():
        raise ValueError("That name is taken")
    path.rename(new)
    if _in_music(rel):
        music_watch.notify(conn)
    return rel.rsplit("/", 1)[0] + "/" + new.name


def to_bin(conn, rel: str) -> bool:
    path = resolve(conn, rel)
    if path is None or not changeable(conn, rel):
        return False
    root = files_tree.root_for(conn)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    bin_dir = root / BIN / stamp
    bin_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(bin_dir / path.name))
    (bin_dir / ORIGIN).write_text(rel.strip("/"), encoding="utf-8")  # where it came from, so it can be put back
    if _in_music(rel):
        music_watch.notify(conn)
    return True


def why_not(conn, rel: str) -> str:
    """Why this file or folder cannot be deleted, renamed or moved here."""
    if drops.owner(rel):
        return drops.reason(rel, "delete")
    if rel.strip("/") in STANDARD or rel.strip("/") in ("Home", "Collections"):
        return f"{rel.strip('/').rsplit('/', 1)[-1]} is one of the standard folders and stays"
    if _parts(rel)[0] == "Volumes" and len(_parts(rel)) <= 2:
        return "A volume is renamed or stopped in Settings, Connections, Syncthing"
    if _parts(rel)[0] == "Collections":
        return "Collections is looked after by Curodav; only the songs and videos in it can be changed, and your own folders go in Home"
    return "Only your own files and folders can be deleted"


def copy(conn, rel: str, dest_rel: str) -> str:
    """A copy of a file or folder in a folder of the user's; a taken name gets a number. Links are not followed."""
    path, dest = resolve(conn, rel), resolve(conn, dest_rel)
    if path is None or dest is None or not dest.is_dir() or not writable(dest_rel) or not rel.strip("/"):
        raise PermissionError(drops.reason(dest_rel, "added to") if drops.owner(dest_rel) else "Copies go in your own folders")
    if path.is_dir() and (not custom_area(dest_rel) or dest.resolve().is_relative_to(path.resolve())):
        raise PermissionError("A folder cannot be copied there")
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
    if _in_music(dest_rel):
        music_watch.notify(conn)
    return (dest_rel.strip("/") + "/" if dest_rel.strip("/") else "") + new.name


def move(conn, rel: str, dest_rel: str) -> str:
    path, dest = resolve(conn, rel), resolve(conn, dest_rel)
    if path is None or dest is None or not dest.is_dir() or not changeable(conn, rel) or not writable(dest_rel) or (path.is_dir() and not custom_area(dest_rel)):
        raise PermissionError(drops.reason(rel, "moved") if drops.owner(rel) else drops.reason(dest_rel, "moved to") if drops.owner(dest_rel) else "Only your own files move, and folders only move inside Home and volumes")
    if (dest / path.name).exists():
        raise ValueError("A file with that name is already there")
    if path.is_dir() and (dest.resolve() == path.resolve() or path.resolve() in dest.resolve().parents):
        raise ValueError("A folder cannot move into itself")
    shutil.move(str(path), str(dest / path.name))
    if _in_music(rel, dest_rel):
        music_watch.notify(conn)
    return dest_rel + "/" + path.name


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
    return text, changeable(conn, rel) and not path.is_symlink()


def write_text(conn, rel: str, text: str) -> None:
    path = resolve(conn, rel)
    if path is None or not path.is_file() or not changeable(conn, rel) or path.is_symlink():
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
    if path is None or not path.is_file() or not writable(rel) or (replace and not changeable(conn, rel)):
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
