"""One file tree for everything Curodav shows (plan-next-2026-11-26/file-tree.md).

The root is `files/` next to the database, or `CC_FILES_DIR`: Collections, Templates and System, the folders on disk
(canon.md, Explorer). Collections/Notes is α, the user's own volume: notes (the Markdown files themselves, notes_files.py) and any
file of theirs, in folders of their own. The other collections are the apps' (Books, Music, Pictures, Photos, Videos, Maps); the
explorer does not show them. Home, the user's folder before α, moves into α once (`migrate_home`, 2026-12-17). System holds the Bin, backups, logs and the vault file. Apps open
from the sidebar, not from the tree. Sync writes the files kept from database items and links (local build) or copies (server)
real files kept elsewhere. `file_tree` records what sync wrote and where it is now: a book or picture the user moved stays where
they put it, one they deleted is not written again, and sync only ever removes its own files.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

OWN, GENERATED, PROTECTED, MANAGED = "own", "generated", "protected", "managed"
TOP = (("Collections", MANAGED), ("Templates", OWN), ("System", PROTECTED))
ALPHA = "Collections/Notes"  # α on disk (volumes.ROOT)
COLLECTIONS = ("Notes", "Books", "Articles", "Library", "Music", "Pictures", "Photos", "Videos", "Maps")  # the managed folders; Maps holds the maps Atlas built, shown inside α
COLLECTIONS_MADE = ("Notes", "Books", "Articles", "Music", "Pictures", "Videos")  # always there; Library appears with its first item
MOVABLE = ("Books", "Articles", "Pictures")  # collections whose kept files the user may rename and move inside the collection; file_tree follows
MOVABLE_SOURCES = ("entry", "entry-file", "book-file", "art")
ARTICLE_TYPES = ("article-journal", "article", "conference-paper", "report", "thesis", "webpage")  # Library entries kept in Articles
BIN = "System/Bin"
BINNED = "binned"  # the digest of a kept file the user put in the Bin: it is not written again while its item lasts
# The starter files of the Templates folder. Each is written once: removed or changed, it stays that way.
STARTERS = {
    "Markdown note.md": "# Title\n\n",
    "Meeting notes.md": "# Meeting\n\nDate:\nPresent:\n\n## Agenda\n\n- \n\n## Notes\n\n\n## Decisions\n\n- \n\n## Actions\n\n- [ ] Who: what, by when\n",
    "Reading notes.md": "# Title of the work\n\nAuthor:\nYear:\n\n## Summary\n\n\n## Key ideas\n\n- \n\n## Quotes\n\n> Quote (p. )\n\n## My thoughts\n\n",
    "To-do list.md": "# To do\n\n## Today\n\n- [ ] \n\n## This week\n\n- [ ] \n\n## Later\n\n- [ ] \n",
    "Project readme.md": "# Project\n\nOne sentence on what this is.\n\n## Goals\n\n- \n\n## Status\n\n\n## Next steps\n\n- [ ] \n\n## Links\n\n- \n",
    "Text file.txt": "",
    "Letter.txt": "Your name\nYour address\n\nDate\n\nRecipient\nTheir address\n\nSubject: \n\nDear ,\n\n\n\nKind regards,\n\n",
    "Checklist.txt": "CHECKLIST\n\n[ ] \n[ ] \n[ ] \n",
    "LaTeX document.tex": "\\documentclass{article}\n\\usepackage[utf8]{inputenc}\n\n\\title{Title}\n\\author{}\n\\date{\\today}\n\n\\begin{document}\n\\maketitle\n\n\\end{document}\n",
}
SEEDED = ".starters"  # which starters were already written, so a removed one does not come back
FILLED = ("Books", "Articles", "Library", "Pictures")  # filled from the database: nothing is dropped in as a file
_BAD = '/\\\0:*?"<>|'
NAME_LIMIT = 120
LAYOUT = "collections-3"  # changes when the tree's layout changes, so an existing tree is rewritten once


@dataclass(frozen=True)
class Entry:
    """One thing sync puts in the tree: bytes to write, or a real file or folder to link (local) or copy (server)."""
    path: str
    source: str
    uid: str = ""
    data: bytes | None = None
    target: Path | None = None


def root_for(conn: sqlite3.Connection) -> Path | None:
    override = os.environ.get("CC_FILES_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    row = conn.execute("PRAGMA database_list").fetchone()
    return Path(row[2]).parent / "files" if row and row[2] else None


def linking() -> bool:
    """A local build links real files where they are; a server imports them into the tree."""
    return os.environ.get("CC_DEPLOY_MODE", "local") == "local"


def migrate_layout(root: Path) -> None:
    """The 5.2.0 development layout kept Videos in Home: the files move into Collections/Videos."""
    old, new = root / "Home" / "Videos", root / "Collections" / "Videos"
    if not old.is_dir() or old.is_symlink():
        return
    new.mkdir(parents=True, exist_ok=True)
    for item in sorted(old.iterdir()):
        dest, n = new / item.name, 1
        while dest.exists():
            n += 1
            dest = new / f"{item.stem} ({n}){item.suffix}"
        shutil.move(str(item), str(dest))
    try:
        old.rmdir()
    except OSError:
        pass


def _merge(source: Path, dest: Path, moves: list[tuple[str, str]], root: Path) -> None:
    """Moves everything in `source` into `dest`: a folder of the same name is merged, a file of the same name gets " (Home)"."""
    dest.mkdir(parents=True, exist_ok=True)
    for item in sorted(source.iterdir(), key=lambda p: p.name):
        target = dest / item.name
        if target.exists() and target.is_dir() and item.is_dir() and not item.is_symlink() and not target.is_symlink():
            _merge(item, target, moves, root)
            try:
                item.rmdir()
            except OSError:
                pass
            continue
        n = 1
        while target.exists() or target.is_symlink():
            n += 1
            label = " (Home)" if n == 2 else f" (Home {n - 1})"
            target = dest / (f"{item.name}{label}" if item.is_dir() else f"{item.stem}{label}{item.suffix}")
        os.replace(item, target)
        moves.append((item.relative_to(root).as_posix(), target.relative_to(root).as_posix()))


def migrate_home(conn: sqlite3.Connection, root: Path) -> list[tuple[str, str]]:
    """Home goes into α (István 2026-12-17): its files and folders move into Collections/Notes, keeping their paths inside it, so a
    device that synced Home with Syncthing sees the same files and nothing deleted. Syncthing's Home folder is paused while they
    move and then points at α (or its devices join the folder that already syncs α). When Curodav's Syncthing should run but does
    not answer, the move waits for a later pass. Every move is written to System/alpha-move-<time>.json; nothing is deleted."""
    import json

    from .log import get_logger
    from . import syncthing_hold, syncthing_service

    home = root / "Home"
    if not home.is_dir() or home.is_symlink():
        return []
    log = get_logger(__name__)
    try:
        shared = syncthing_service.home_folder(conn)
    except syncthing_service.SyncthingError:
        log.info("Home waits to move into α until Syncthing answers")
        return []
    alpha = root / ALPHA
    moves: list[tuple[str, str]] = []
    if shared is not None:
        syncthing_service.pause_folder(conn, shared["id"], True)
    try:
        with syncthing_hold.hold(conn, [home, alpha], "Home moves into α") as held:  # Curodav's own Home folder is paused above; this holds the others
            held.moved(home, alpha)
            _merge(home, alpha, moves, root)
            try:
                home.rmdir()
            except OSError:
                log.warning("Home still holds files that could not move into α")
    finally:
        if moves:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            (root / "System").mkdir(parents=True, exist_ok=True)
            (root / "System" / f"alpha-move-{stamp}.json").write_text(json.dumps([{"from": a, "to": b} for a, b in moves], indent=1), encoding="utf-8")
        if shared is not None:
            syncthing_service.home_to_alpha(conn, shared, alpha)
    if moves:
        log.info("Home moved into α: %d items", len(moves))
    return moves


ALPHA_STARTERS = ("Documents",)  # made in α once: Documents keeps the designed documents and their exports (texign)


def _alpha_starters(conn: sqlite3.Connection, root: Path) -> None:
    """α's first folders, made once: removed or renamed, they stay that way."""
    from . import db

    done = set((db.get_app_meta(conn, "alpha_starters") or "").split("|"))
    new = [name for name in ALPHA_STARTERS if name not in done]
    for name in new:
        (root / ALPHA / name).mkdir(parents=True, exist_ok=True)
    if new:
        db.set_app_meta(conn, "alpha_starters", "|".join(sorted((done | set(new)) - {""})))


def migrate_bin(root: Path) -> Path:
    """The Bin is the real folder System/Bin; what an older tree kept in the hidden `.bin` moves there once."""
    new = root / BIN
    new.mkdir(parents=True, exist_ok=True)
    old = root / ".bin"
    if old.is_dir() and not old.is_symlink():
        for item in sorted(old.iterdir()):
            dest, n = new / item.name, 1
            while dest.exists():
                n += 1
                dest = new / f"{item.name}-{n}"
            shutil.move(str(item), str(dest))
        try:
            old.rmdir()
        except OSError:
            pass
    return new


def movable(rel: str) -> bool:
    """Inside a collection whose kept files the user may arrange (Books, Pictures), below the collection itself."""
    parts = rel.strip("/").split("/")
    return len(parts) > 2 and parts[0] == "Collections" and parts[1] in MOVABLE


def tracked(conn: sqlite3.Connection, rel: str) -> list[sqlite3.Row]:
    """The rows of what sync wrote at this path or inside it."""
    _schema(conn)
    rel = rel.strip("/")
    return conn.execute("SELECT path, source, uid, digest FROM file_tree WHERE path = ? OR substr(path, 1, ?) = ?", (rel, len(rel) + 1, rel + "/")).fetchall() if rel else []


def follow(conn: sqlite3.Connection, old: str, new: str) -> None:
    """A kept file or a folder holding some moved or renamed by the user: their rows move with them, so sync keeps them there."""
    from . import book_store

    old, new = old.strip("/"), new.strip("/")
    for row in tracked(conn, old):
        conn.execute("UPDATE file_tree SET path = ? WHERE path = ?", (new + row["path"][len(old):], row["path"]))
    _remember_move(conn, old, new)
    conn.commit()
    book_store.follow(conn, old, new)


MOVES_KEPT = 2000  # the newest renames and moves made in Curodav, so an app that kept an old path finds the file


def _remember_move(conn: sqlite3.Connection, old: str, new: str) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS file_moves (old TEXT PRIMARY KEY, new TEXT NOT NULL, at TEXT NOT NULL)")
    if not old or old == new:
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for row in conn.execute("SELECT old, new FROM file_moves WHERE new = ? OR substr(new, 1, ?) = ?", (old, len(old) + 1, old + "/")).fetchall():
        conn.execute("UPDATE file_moves SET new = ? WHERE old = ?", (new + row["new"][len(old):], row["old"]))  # older names follow to the newest
    conn.execute("INSERT OR REPLACE INTO file_moves (old, new, at) VALUES (?, ?, ?)", (old, new, now))
    conn.execute("DELETE FROM file_moves WHERE old = new OR old = ? OR substr(old, 1, ?) = ?", (new, len(new) + 1, new + "/"))
    conn.execute("DELETE FROM file_moves WHERE old NOT IN (SELECT old FROM file_moves ORDER BY at DESC LIMIT ?)", (MOVES_KEPT,))


def moved_to(conn: sqlite3.Connection, rel: str) -> str:
    """Where a path renamed or moved in Curodav (itself, or a folder above it) is now; "" when it was not."""
    rel = rel.strip("/")
    if not rel:
        return ""
    conn.execute("CREATE TABLE IF NOT EXISTS file_moves (old TEXT PRIMARY KEY, new TEXT NOT NULL, at TEXT NOT NULL)")
    found = ""
    for _ in range(10):  # a folder renamed, then a file inside it moved: each step from the last
        row = conn.execute("SELECT old, new FROM file_moves WHERE old = ? OR substr(?, 1, length(old) + 1) = old || '/' ORDER BY length(old) DESC LIMIT 1",
                           (rel, rel)).fetchone()
        if row is None:
            break
        rel = found = row["new"] + rel[len(row["old"]):]
    return found


def binned(conn: sqlite3.Connection, rel: str) -> None:
    """A kept file (or a folder of them) the user put in the Bin: sync does not write it again. Put back, it is kept up to date again."""
    for row in tracked(conn, rel):
        conn.execute("UPDATE file_tree SET digest = ? WHERE path = ?", (BINNED, row["path"]))
    conn.commit()


def place(conn: sqlite3.Connection, source: str, uid: str, folder: str) -> None:
    """Where the next sync writes an item's kept files: the folder of Books or Pictures it was added in, instead of the usual one."""
    folder = folder.strip("/")
    if not movable(folder + "/x"):
        return
    from . import modules

    root = root_for(conn)
    names = _Names()
    made = _library(conn, names) if source == "entry" and modules.is_enabled("library") else _pictures(conn, names) if source == "art" else ()
    _schema(conn)
    for entry in made:
        if entry.uid == uid and entry.source in MOVABLE_SOURCES:
            path = folder + "/" + entry.path.rsplit("/", 1)[-1]
            if root is None or (root / path).exists():
                continue
            conn.execute("INSERT OR IGNORE INTO file_tree (path, source, uid, digest) VALUES (?, ?, ?, '')", (path, entry.source, entry.uid))
    conn.commit()


def kind_of(rel: str) -> str:
    parts = rel.strip("/").split("/")
    if parts[0] == "Volumes":
        return OWN  # the volumes are the user's, like Home
    kind = dict(TOP).get(parts[0], PROTECTED if parts[0] else GENERATED)
    if kind == MANAGED and len(parts) > 2 and parts[1] in ("Notes", "Music", "Videos", "Photos", "Maps", *MOVABLE):
        return OWN  # what is inside them is the user's to arrange
    return kind


def safe_name(text: str, fallback: str = "Untitled") -> str:
    clean = "".join("-" if c in _BAD or ord(c) < 32 else c for c in (text or "")).strip(" .")
    return (clean or fallback)[:NAME_LIMIT].rstrip(" .")


def safe_join(root: Path, rel: str) -> Path | None:
    """The path under root for a relative path, or None when it would leave root. Links that sync made may point outside."""
    rel = (rel or "").strip("/")
    if "\0" in rel or any(part == ".." for part in rel.split("/")):
        return None
    target = root / rel
    base = root.resolve()
    parent = target.parent.resolve()
    return target if parent == base or base in parent.parents or target == root else None


def _schema(conn) -> None:
    from .db.core import memo

    def make() -> bool:
        conn.execute("CREATE TABLE IF NOT EXISTS file_tree (path TEXT PRIMARY KEY, source TEXT NOT NULL, uid TEXT NOT NULL DEFAULT '', digest TEXT NOT NULL)")
        return True

    memo(conn, ("file_tree made",), make)  # once a request, not once for each file a list asks about


class _Names:
    """Unique file names per folder: a second item with the same title gets " (2)", in a stable order."""
    def __init__(self):
        self.used: set[str] = set()

    def take(self, folder: str, name: str, ext: str) -> str:
        n, candidate = 1, f"{folder}/{name}{ext}"
        while candidate.lower() in self.used:
            n += 1
            candidate = f"{folder}/{name} ({n}){ext}"
        self.used.add(candidate.lower())
        return candidate


def _authors(c: dict) -> str:
    from . import db

    try:
        return db.format_citation_authors(c.get("authors") or [])
    except Exception:
        return ""


def _library(conn, names: _Names) -> Iterator[Entry]:
    from . import db

    try:
        from . import book_store, media_books

        calibre = media_books.library(conn)
        own = book_store.in_use(conn)
    except Exception:
        calibre, own = None, False
    editions: dict[str, list[dict]] = {}
    for e in conn.execute("SELECT * FROM citation_editions ORDER BY created_at, uid"):
        editions.setdefault(e["citation_uid"], []).append(dict(e))
    from .db.citation_library import files_dir

    files = files_dir(conn)  # the files attached to entries in Curodav's own store (articles, documents)
    books = {b["uuid"]: b for b in calibre.books()} if calibre is not None else {}  # read once: a book at a time cost four queries each
    for c in sorted(db.list_citations(conn), key=lambda c: c["uid"]):
        who = _authors(c)
        kind = (c.get("type") or "other").replace("_", " ")
        space = safe_name(c["space"]) + "/" if kind == "book" and c.get("space") else ""
        folder = (f"Collections/Books/{space}" if kind == "book" else "Collections/Articles/" if c.get("type") in ARTICLE_TYPES
                  else "Collections/Library/" + safe_name(kind.capitalize()) + "/") + safe_name(who, "Unknown author")
        name = safe_name(c.get("title") or "")
        stored = next((books.get(e["calibre_uuid"]) for e in editions.get(c["uid"], []) if own and e.get("calibre_uuid")), None)
        if stored:  # its files are the real ones in its own folder of Books: the card sits beside them
            folder = "Collections/Books/" + stored["path"]
        card = names.take(folder, name, ".centry")
        lines = [f"Title: {c.get('title') or ''}", f"By: {who}", f"Type: {c.get('type') or ''}", f"Year: {c.get('year') or ''}",
                 f"Status: {c.get('status') or ''}", f"Curodav: /library/{c['uid']}"]
        if c.get("summary"):
            lines += ["", c["summary"]]
        yield Entry(card, "entry", c["uid"], ("\n".join(lines) + "\n").encode())
        for e in editions.get(c["uid"], []):
            real = files / e["file_name"] if files and e.get("file_name") else None
            if real is not None and real.is_file():
                yield Entry(names.take(folder, name, real.suffix.lower()), "entry-file", c["uid"], target=real)
            if calibre is not None and e.get("calibre_uuid") and not own:
                book = books.get(e["calibre_uuid"]) or {}
                for f in book.get("formats", []):
                    if f["path"].is_file():
                        yield Entry(names.take(folder, name, f["path"].suffix.lower()), "book-file", c["uid"], target=f["path"])


def _pictures(conn, names: _Names) -> Iterator[Entry]:
    """The picture library's pictures as files in Collections/Pictures, so the folder and the Pictures application are one place."""
    try:
        from . import art

        rows = conn.execute("SELECT uid, title, file FROM art_items WHERE deleted_at = '' AND version_of = '' ORDER BY added_at, uid").fetchall()
        base = art.folder()
    except Exception:
        return
    for r in rows:
        real = base / r["file"]
        if real.is_file():
            yield Entry(names.take("Collections/Pictures", safe_name(r["title"] or r["uid"][:8]), real.suffix.lower()), "art", r["uid"], target=real)


def _links(conn) -> Iterator[Entry]:
    """Real folders that live elsewhere: the music folder, the vault file (encrypted), backups and service logs."""
    row = conn.execute("PRAGMA database_list").fetchone()
    data_dir = Path(row[2]).parent if row and row[2] else None
    from . import modules

    if modules.is_enabled("library"):
        from . import music

        folder = music.folder()
        if folder and folder.is_dir():
            yield Entry("Collections/Music", "music", target=folder)
    if modules.is_enabled("captures") and "Photos" in COLLECTIONS:
        from . import captures

        row_ = conn.execute("PRAGMA database_list").fetchone()
        if row_ and row_[2]:
            yield Entry("Collections/Photos", "photos", target=captures.folder(row_[2]))
    if data_dir:
        from . import syncthing_service

        for folder_id, volume in sorted(syncthing_service.volumes(conn).items()):
            path = syncthing_service.volume_path(data_dir / "x", folder_id)
            if path.is_dir():
                yield Entry("Volumes/" + safe_name(volume["name"], folder_id), "volume", folder_id, target=path)
    if data_dir and (data_dir / "accounts.kdbx").is_file():
        yield Entry("System/Vault/accounts.kdbx", "vault", target=data_dir / "accounts.kdbx")
    backups = Path(os.environ.get("CC_BACKUP_DIR", "")) if os.environ.get("CC_BACKUP_DIR") else (data_dir / "backups" if data_dir else None)
    for name, target in (("Backups", backups), ("Service logs", data_dir / "services" if data_dir else None)):
        if target and target.is_dir():
            yield Entry("System/" + name, "system", target=target)


def plan(conn: sqlite3.Connection) -> list[Entry]:
    from . import modules

    names = _Names()
    out: list[Entry] = []
    if modules.is_enabled("library"):
        out += _library(conn, names)
    if modules.is_enabled("pineart"):
        out += _pictures(conn, names)
    out += _links(conn)
    return out


def _inside_data(conn, target: Path | None) -> bool:
    row = conn.execute("PRAGMA database_list").fetchone()
    if target is None or not (row and row[2]):
        return False
    base = Path(row[2]).parent.resolve()
    try:
        return base in target.resolve().parents
    except OSError:
        return False


def _digest(entry: Entry, link: bool) -> str:
    if entry.data is not None:
        return hashlib.sha256(entry.data).hexdigest()
    if link:  # a link always shows what is there now: what changes inside the target needs no new link (a backup made in
        return f"link:{entry.target}"  # System/Backups had the link removed and made again, and two passes racing on it failed)
    st = entry.target.stat()
    return f"copy:{entry.target}:{st.st_size}:{int(st.st_mtime)}"


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        path.chmod(0o644) if not path.is_symlink() else None
        path.unlink()
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.chmod(0o444)
    tmp.replace(path)


def _place(path: Path, target: Path, link: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if link and not (path.is_dir() and not path.is_symlink()):  # made beside it and swapped in: the path is never missing
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.link")
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(target, target_is_directory=target.is_dir())
        os.replace(tmp, path)
        return
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)
    if link:
        path.symlink_to(target, target_is_directory=target.is_dir())
    elif target.is_dir():
        shutil.copytree(target, path, symlinks=False)
    else:
        shutil.copy2(target, path)


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        if not path.is_symlink():
            path.chmod(0o644)
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _prune(root: Path, rel: str) -> None:
    folder = (root / rel).parent
    keep = {root / "Collections" / sub for sub in COLLECTIONS} | {root / name for name, _ in TOP} | {root / BIN}
    while folder != root and folder not in keep and folder.is_dir():
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def _signature(conn) -> str:
    parts = []
    for table, column in (("notebook_documents", "updated_at"), ("citations", "updated_at"), ("contacts", "updated_at"),
                          ("finance_transactions", "updated_at"), ("object_labels", "rowid"), ("object_spaces", "rowid"), ("citation_editions", "rowid"),
                          ("art_items", "updated_at")):
        try:
            parts.append(str(tuple(conn.execute(f"SELECT COUNT(*), MAX({column}) FROM {table}").fetchone())))  # the values, not the row object (whose text changes every time)
        except sqlite3.Error:
            parts.append("-")
    try:
        row = conn.execute("SELECT value FROM app_meta WHERE key = 'syncthing_volumes'").fetchone()
        parts.append(row[0] if row else "")
    except sqlite3.Error:
        parts.append("-")
    return LAYOUT + "|" + "|".join(parts)


def sync_if_changed(conn: sqlite3.Connection) -> dict | None:
    """Runs sync only when the data looks changed since the last run, for the periodic background pass."""
    from . import db

    signature = _signature(conn)
    if db.get_app_meta(conn, "file_tree_signature") == signature:
        return None
    result = sync(conn)
    db.set_app_meta(conn, "file_tree_signature", signature)
    return result


def ensure_templates(root: Path) -> None:
    """The Templates folder, with each starter file written the first time it is known."""
    templates = root / "Templates"
    if templates.is_symlink():
        return
    templates.mkdir(parents=True, exist_ok=True)
    marker = templates / SEEDED
    done = set(marker.read_text(encoding="utf-8").splitlines()) if marker.is_file() else set()
    new = [name for name in STARTERS if name not in done]
    for name in new:
        if not (templates / name).exists():
            (templates / name).write_text(STARTERS[name], encoding="utf-8")
    if new:
        marker.write_text("\n".join(sorted(done | set(new))) + "\n", encoding="utf-8")


_syncing = threading.Lock()  # one pass at a time: Settings' "sync now", a folder opened and the scheduler may ask together


def sync(conn: sqlite3.Connection) -> dict:
    """Brings the tree in line with the data and returns what changed. Own folders are never touched."""
    with _syncing:
        return _sync(conn)


def _sync(conn: sqlite3.Connection) -> dict:
    root = root_for(conn)
    if root is None:
        return {"written": 0, "removed": 0, "kept": 0}
    _schema(conn)
    root.mkdir(parents=True, exist_ok=True)
    from . import note_templates, notes_files

    note_templates.sync(conn)
    notes_files.sync(conn)
    ensure_templates(root)
    for name, _kind in TOP:
        if not (root / name).is_symlink():
            (root / name).mkdir(exist_ok=True)
    migrate_layout(root)
    migrate_bin(root)
    migrate_home(conn, root)
    _alpha_starters(conn, root)
    for sub in COLLECTIONS_MADE:
        if not (root / "Collections" / sub).is_symlink():
            (root / "Collections" / sub).mkdir(parents=True, exist_ok=True)
    link = linking()
    rows = conn.execute("SELECT path, source, uid, digest FROM file_tree").fetchall()
    known = {r[0]: r[3] for r in rows}
    planned = plan(conn)
    usual = {entry.path for entry in planned}
    moved: dict[tuple, list[str]] = {}  # kept files the user moved inside Books or Pictures, by what they are
    for r in rows:
        if r[1] in MOVABLE_SOURCES and r[0] not in usual and movable(r[0]):
            moved.setdefault((r[1], r[2], Path(r[0]).suffix.lower()), []).append(r[0])
    wanted, written, kept = set(), 0, 0
    for entry in planned:
        if entry.path not in known and moved.get((entry.source, entry.uid, Path(entry.path).suffix.lower())):
            entry = Entry(moved[(entry.source, entry.uid, Path(entry.path).suffix.lower())].pop(0), entry.source, entry.uid, entry.data, entry.target)
        path = safe_join(root, entry.path)
        if path is None:
            continue
        wanted.add(entry.path)
        if known.get(entry.path) == BINNED and not (path.exists() or path.is_symlink()):
            kept += 1
            continue
        here = link or _inside_data(conn, entry.target)  # what already lives next to the database is linked, never copied twice
        digest = _digest(entry, here)
        if known.get(entry.path) == digest and (path.exists() or path.is_symlink()):
            kept += 1
            continue
        if entry.path not in known and (path.is_symlink() or (path.exists() and not (path.is_dir() and not any(path.iterdir())))):
            continue  # something the user put there first (a file, or a folder with their files) is never replaced
        if entry.data is not None:
            _write(path, entry.data)
        else:
            _place(path, entry.target, here)
        conn.execute("INSERT INTO file_tree (path, source, uid, digest) VALUES (?, ?, ?, ?) ON CONFLICT(path) DO UPDATE SET source = excluded.source,"
                     " uid = excluded.uid, digest = excluded.digest", (entry.path, entry.source, entry.uid, digest))
        written += 1
    gone = [p for p in known if p not in wanted]
    for rel in gone:
        path = safe_join(root, rel)
        if path is not None:
            _remove(path)
            _prune(root, rel)
        conn.execute("DELETE FROM file_tree WHERE path = ?", (rel,))
    spaces = root / "Spaces"  # spaces are not folders: their empty folders go
    if spaces.is_dir() and not spaces.is_symlink():
        for sub in spaces.iterdir():
            try:
                sub.rmdir()
            except OSError:
                pass
    for old in ("Collections/Contacts/Archived", "Collections/Contacts", "Collections/Finance", "Applications",
                "Notebook", "Library", "Music", "Contacts", "Finance", "Accounts", "Spaces", "Home/Music", "Home/Pictures", "Home/Videos",
                "Home/Documents/Notes/Journal", "Home/Documents/Notes", "Home/Documents/Books", "Home/Documents/Contacts/Archived", "Home/Documents/Contacts",
                "Home/Documents/Library", "Home/Documents/Finance"):  # earlier layouts' folders, once empty
        try:
            (root / old).rmdir()
        except OSError:
            pass
    conn.commit()
    return {"written": written, "removed": len(gone), "kept": kept}


def status(conn: sqlite3.Connection) -> dict:
    _schema(conn)
    root = root_for(conn)
    rows = conn.execute("SELECT source, COUNT(*) FROM file_tree GROUP BY source").fetchall()
    return {"root": root, "linking": linking(), "counts": {r[0]: r[1] for r in rows}, "total": sum(r[1] for r in rows)}


INTERVAL = 15  # a look at the data every 15 seconds; the tree is rewritten only when the data has settled (see start_scheduler)


_running = threading.Lock()


def kick(conn) -> None:
    """Opening a folder: if the data changed, bring the tree up to date in the background. The page never waits for it (a rewrite of a big
    tree takes seconds), so it shows what is there and the next look shows the change."""
    row = conn.execute("PRAGMA database_list").fetchone()
    if not (row and row[2]) or _running.locked():
        return

    def work(db_path: str) -> None:
        from . import db
        from .log import get_logger

        if not _running.acquire(blocking=False):
            return
        try:
            with db.connect(Path(db_path), reuse_schema=True) as c:  # the schema is set up at start; a page view must not redo it
                sync_if_changed(c)
        except Exception:
            get_logger(__name__).exception("File tree refresh failed")
        finally:
            _running.release()

    threading.Thread(target=work, args=(row[2],), daemon=True, name="file-tree-kick").start()


def start_scheduler(db_path) -> "threading.Event":
    """Keeps the tree current in the background: a pass every two minutes, from the first one a short while after start."""
    import threading

    from . import db, notes_files
    from .log import get_logger

    logger = get_logger(__name__)
    stop = threading.Event()
    notes_files.ACTIVE = True

    def loop():
        if stop.wait(3):
            notes_files.stop()
            return
        try:  # the first pass after a start renders every note to compare it with its file: done here, not when a note is opened
            with db.connect(db_path, reuse_schema=True) as conn:
                notes_files.warm(conn)
        except Exception:
            logger.warning("Notes could not be prepared for the first pass", exc_info=True)
        if stop.wait(17):
            notes_files.stop()
            return
        from . import heartbeat

        seen = None
        while True:
            heartbeat.beat("files tree", 300)  # a pass over a big library can take minutes
            try:
                with db.connect(db_path, reuse_schema=True) as conn:
                    now = _signature(conn)
                    if now == seen and _running.acquire(blocking=False):  # the data has been still for a whole interval: not while someone is typing
                        try:
                            sync_if_changed(conn)
                            db.refresh_renamed_references(conn)  # a note naming something renamed since shows the new name
                            notes_files.sync_if_changed(conn)  # a note file changed on disk (another device, an editor)
                        finally:
                            _running.release()
                    seen = now
            except Exception:
                logger.exception("File tree sync failed")
            if stop.wait(INTERVAL):
                heartbeat.forget("files tree")
                notes_files.stop()
                return

    threading.Thread(target=loop, daemon=True, name="file-tree").start()
    return stop
