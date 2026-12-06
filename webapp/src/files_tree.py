"""One file tree for everything Curodav shows (plan-next-2026-11-26/file-tree.md).

The root is `files/` next to the database, or `CC_FILES_DIR`, in two halves like a Linux system (István, 2026-12-02):
Collections is what Curodav manages (Notes, Books, Contacts, Library, Finance, Music, Pictures, Videos), locked: nobody renames,
moves or deletes those folders and they hold no folders of their own. Home is the user's (Documents and Downloads to start with):
folders and files of any name, anywhere in it. Applications lists the apps, each opening its own view (explorer_files); System
holds backups, logs and the vault file. Sync writes the decorative files, which are read-only copies of database items, rewritten
when the item changes, and real files kept elsewhere are linked in a local build (`CC_DEPLOY_MODE=local`) or copied in on a
server. The database stays the truth; `file_tree` records what sync wrote, so sync only ever removes its own files.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

OWN, GENERATED, PROTECTED, MANAGED = "own", "generated", "protected", "managed"
TOP = (("Collections", MANAGED), ("Home", OWN), ("Templates", OWN), ("Applications", PROTECTED), ("System", PROTECTED))
HOME = ("Documents", "Downloads")  # made on every pass, never removed or renamed
COLLECTIONS = ("Notes", "Books", "Contacts", "Library", "Finance", "Music", "Pictures", "Videos")  # the managed folders
COLLECTIONS_MADE = ("Notes", "Books", "Contacts", "Music", "Pictures", "Videos")  # always there; Library and Finance appear with their first item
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
FILLED = ("Notes", "Books", "Contacts", "Library", "Finance", "Pictures")  # filled from the database: nothing is dropped in as a file
_BAD = '/\\\0:*?"<>|'
NAME_LIMIT = 120
LAYOUT = "collections-1"  # changes when the tree's layout changes, so an existing tree is rewritten once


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


def kind_of(rel: str) -> str:
    parts = rel.strip("/").split("/")
    if parts[0] == "Volumes":
        return OWN  # the volumes are the user's, like Home
    kind = dict(TOP).get(parts[0], PROTECTED if parts[0] else GENERATED)
    if kind == MANAGED and len(parts) > 2 and parts[1] in ("Music", "Videos"):
        return OWN  # the songs and videos in them are the user's own files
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
    conn.execute("CREATE TABLE IF NOT EXISTS file_tree (path TEXT PRIMARY KEY, source TEXT NOT NULL, uid TEXT NOT NULL DEFAULT '', digest TEXT NOT NULL)")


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


def _notes(conn, names: _Names) -> Iterator[Entry]:
    from . import db, notebook_markdown
    from .db import notebook as db_notebook

    for row in sorted(db_notebook.notebook_rows(conn), key=lambda r: r["uid"]):
        space = row.get("space") or ""
        if row["folder"][0] == "journal":
            folders = ["Collections/Notes/Journal/" + row["folder"][1]]
        elif space:  # a note sits in a folder for each of its tags (folders are tags, as in the Notebook); only a note with no tag sits in the space's own folder
            home = "Collections/Notes/" + safe_name(space)
            folders = [home + "/" + safe_name(t) for t in row.get("tags") or []] or [home]
        else:
            folders = ["Collections/Notes"]
        doc = db.get_notebook_document(conn, row["uid"])
        content = db.get_notebook_document_content(conn, row["uid"]) or {}
        text = notebook_markdown.note_to_markdown(doc, content.get("blocks", [])) if doc else ""
        for folder in folders:
            yield Entry(names.take(folder, safe_name(row["title"] or row["journal_week"] or ""), ".md"), "note", row["uid"], text.encode())


def _authors(c: dict) -> str:
    from . import db

    try:
        return db.format_citation_authors(c.get("authors") or [])
    except Exception:
        return ""


def _library(conn, names: _Names) -> Iterator[Entry]:
    from . import db

    try:
        from . import media_books

        calibre = media_books.library(conn)
    except Exception:
        calibre = None
    editions: dict[str, list[dict]] = {}
    for e in conn.execute("SELECT * FROM citation_editions ORDER BY created_at, uid"):
        editions.setdefault(e["citation_uid"], []).append(dict(e))
    files = db.files_dir(conn) if hasattr(db, "files_dir") else None
    for c in sorted(db.list_citations(conn), key=lambda c: c["uid"]):
        who = _authors(c)
        kind = (c.get("type") or "other").replace("_", " ")
        space = safe_name(c["space"]) + "/" if kind == "book" and c.get("space") else ""
        folder = (f"Collections/Books/{space}" if kind == "book" else "Collections/Library/" + safe_name(kind.capitalize()) + "/") + safe_name(who, "Unknown author")
        name = safe_name(c.get("title") or "")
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
            if calibre is not None and e.get("calibre_uuid"):
                book = calibre.book(e["calibre_uuid"]) or {}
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


def _contacts(conn, names: _Names) -> Iterator[Entry]:
    from . import db
    from .vcard_rows import contact_row_to_vcard

    for c in sorted(db.list_contacts(conn, include_archived=True), key=lambda c: c["uid"]):
        folder = "Collections/Contacts/Archived" if c.get("archived_at") else "Collections/Contacts"
        try:
            card = contact_row_to_vcard(c)
        except Exception:
            continue
        yield Entry(names.take(folder, safe_name(c.get("full_name") or "", "Unnamed"), ".vcf"), "contact", c["uid"], card.encode())


def _finance(conn, names: _Names) -> Iterator[Entry]:
    from . import finance, modules

    if not modules.is_enabled("finance"):
        return
    import csv
    import io

    accounts = {a["uid"]: a for a in finance.list_accounts(conn)}
    months: dict[tuple[str, str], list[dict]] = {}
    for t in finance.list_transactions(conn, {"sort": "date", "dir": "asc"}):
        months.setdefault((t.get("account_uid") or "", (t.get("date") or "")[:7] or "undated"), []).append(t)
    for (acct, month), rows in sorted(months.items()):
        buffer = io.StringIO()
        out = csv.writer(buffer)
        out.writerow(["date", "type", "description", "amount", "currency", "to account", "tags"])
        account = accounts.get(acct, {})
        for t in rows:
            out.writerow([t.get("date") or "", t.get("type") or "", t.get("description") or "", t.get("amount") or 0, account.get("currency", ""),
                          accounts.get(t.get("to_account_uid"), {}).get("name", "") if t.get("to_account_uid") else "", ", ".join(t.get("tags") or [])])
        folder = "Collections/Finance/" + safe_name(account.get("name") or "No account") + "/" + month[:4]
        yield Entry(names.take(folder, month, ".csv"), "finance", acct, buffer.getvalue().encode())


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
    if modules.is_enabled("notebook"):
        out += _notes(conn, names)
    if modules.is_enabled("library"):
        out += _library(conn, names)
    if modules.is_enabled("library"):
        out += _pictures(conn, names)
    out += _contacts(conn, names)
    out += _finance(conn, names)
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
    st = entry.target.stat()
    return f"{'link' if link else 'copy'}:{entry.target}:{st.st_size}:{int(st.st_mtime)}"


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
    keep = {root / "Collections" / sub for sub in COLLECTIONS} | {root / "Home" / sub for sub in HOME} | {root / name for name, _ in TOP}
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


def sync(conn: sqlite3.Connection) -> dict:
    """Brings the tree in line with the data and returns what changed. Own folders are never touched."""
    root = root_for(conn)
    if root is None:
        return {"written": 0, "removed": 0, "kept": 0}
    _schema(conn)
    root.mkdir(parents=True, exist_ok=True)
    from . import note_templates

    note_templates.sync(conn)
    ensure_templates(root)
    for name, _kind in TOP:
        if not (root / name).is_symlink():
            (root / name).mkdir(exist_ok=True)
    migrate_layout(root)
    for sub in HOME:
        (root / "Home" / sub).mkdir(parents=True, exist_ok=True)
    for sub in COLLECTIONS_MADE:
        if not (root / "Collections" / sub).is_symlink():
            (root / "Collections" / sub).mkdir(parents=True, exist_ok=True)
    link = linking()
    known = {r[0]: r[1] for r in conn.execute("SELECT path, digest FROM file_tree")}
    wanted, written, kept = set(), 0, 0
    for entry in plan(conn):
        path = safe_join(root, entry.path)
        if path is None:
            continue
        wanted.add(entry.path)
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
    for old in ("Notebook", "Library", "Music", "Contacts", "Finance", "Accounts", "Spaces", "Home/Music", "Home/Pictures", "Home/Videos",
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
            with db.connect(Path(db_path)) as c:
                sync_if_changed(c)
        except Exception:
            get_logger(__name__).exception("File tree refresh failed")
        finally:
            _running.release()

    threading.Thread(target=work, args=(row[2],), daemon=True, name="file-tree-kick").start()


def start_scheduler(db_path) -> "threading.Event":
    """Keeps the tree current in the background: a pass every two minutes, from the first one a short while after start."""
    import threading

    from . import db
    from .log import get_logger

    logger = get_logger(__name__)
    stop = threading.Event()

    def loop():
        if stop.wait(20):
            return
        seen = None
        while True:
            try:
                with db.connect(db_path) as conn:
                    now = _signature(conn)
                    if now == seen and _running.acquire(blocking=False):  # the data has been still for a whole interval: not while someone is typing
                        try:
                            sync_if_changed(conn)
                        finally:
                            _running.release()
                    seen = now
            except Exception:
                logger.exception("File tree sync failed")
            if stop.wait(INTERVAL):
                return

    threading.Thread(target=loop, daemon=True, name="file-tree").start()
    return stop
