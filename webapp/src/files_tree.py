"""One file tree for everything Curodav shows (plan-next-2026-11-26/file-tree.md).

The root is `files/` next to the database, or `CC_FILES_DIR`, laid out like a home computer (István, 2026-11-28), not by
space or tag: Home holds Documents (Notes, Books, Library, Contacts, Finance), Music (always there; the music folder is linked
in when there is one), Pictures, Videos and Downloads; Applications lists the apps, each opening its own view (explorer_files);
System holds backups, logs and the vault file. Home is the user's: they add files and folders anywhere in
it, but the files sync wrote stay read-only. Applications and System are protected. Sync writes the decorative files, which are
read-only copies of database items, rewritten when the item changes, and real files kept elsewhere are linked in a local build
(`CC_DEPLOY_MODE=local`) or copied in on a server. The database stays the truth; `file_tree` records what sync wrote, so sync
only ever removes its own files.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

OWN, GENERATED, PROTECTED = "own", "generated", "protected"
TOP = (("Home", OWN), ("Applications", PROTECTED), ("System", PROTECTED))
HOME = ("Documents", "Documents/Notes", "Documents/Books", "Documents/Contacts", "Music", "Pictures", "Videos", "Downloads")  # made on every pass, never removed
_BAD = '/\\\0:*?"<>|'
NAME_LIMIT = 120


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


def kind_of(rel: str) -> str:
    top = rel.strip("/").split("/", 1)[0]
    return dict(TOP).get(top, PROTECTED if top else GENERATED)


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
        folder = "Home/Documents/Notes/Journal/" + row["folder"][1] if row["folder"][0] == "journal" else "Home/Documents/Notes"
        doc = db.get_notebook_document(conn, row["uid"])
        content = db.get_notebook_document_content(conn, row["uid"]) or {}
        text = notebook_markdown.note_to_markdown(doc, content.get("blocks", [])) if doc else ""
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
        folder = ("Home/Documents/Books/" if kind == "book" else "Home/Documents/Library/" + safe_name(kind.capitalize()) + "/") + safe_name(who, "Unknown author")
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


def _contacts(conn, names: _Names) -> Iterator[Entry]:
    from . import db
    from .vcard_rows import contact_row_to_vcard

    for c in sorted(db.list_contacts(conn, include_archived=True), key=lambda c: c["uid"]):
        folder = "Home/Documents/Contacts/Archived" if c.get("archived_at") else "Home/Documents/Contacts"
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
        folder = "Home/Documents/Finance/" + safe_name(account.get("name") or "No account") + "/" + month[:4]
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
            yield Entry("Home/Music", "music", target=folder)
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
    keep = {root / "Home"} | {root / "Home" / sub for sub in HOME} | {root / name for name, _ in TOP}
    while folder != root and folder not in keep and folder.is_dir():
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def _signature(conn) -> str:
    parts = []
    for table, column in (("notebook_documents", "updated_at"), ("citations", "updated_at"), ("contacts", "updated_at"),
                          ("finance_transactions", "updated_at"), ("object_labels", "rowid"), ("object_spaces", "rowid"), ("citation_editions", "rowid")):
        try:
            parts.append(str(conn.execute(f"SELECT COUNT(*), MAX({column}) FROM {table}").fetchone()))
        except sqlite3.Error:
            parts.append("-")
    return "|".join(parts)


def sync_if_changed(conn: sqlite3.Connection) -> dict | None:
    """Runs sync only when the data looks changed since the last run, for the periodic background pass."""
    from . import db

    signature = _signature(conn)
    if db.get_app_meta(conn, "file_tree_signature") == signature:
        return None
    result = sync(conn)
    db.set_app_meta(conn, "file_tree_signature", signature)
    return result


def sync(conn: sqlite3.Connection) -> dict:
    """Brings the tree in line with the data and returns what changed. Own folders are never touched."""
    root = root_for(conn)
    if root is None:
        return {"written": 0, "removed": 0, "kept": 0}
    _schema(conn)
    root.mkdir(parents=True, exist_ok=True)
    for name, _kind in TOP:
        if not (root / name).is_symlink():
            (root / name).mkdir(exist_ok=True)
    for sub in HOME:
        (root / "Home" / sub).mkdir(parents=True, exist_ok=True)
    for old in ("Notebook", "Library", "Music", "Contacts", "Finance", "Accounts", "Spaces"):  # the first layout's folders, once empty
        try:
            (root / old).rmdir()
        except OSError:
            pass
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
    conn.commit()
    return {"written": written, "removed": len(gone), "kept": kept}


def status(conn: sqlite3.Connection) -> dict:
    _schema(conn)
    root = root_for(conn)
    rows = conn.execute("SELECT source, COUNT(*) FROM file_tree GROUP BY source").fetchall()
    return {"root": root, "linking": linking(), "counts": {r[0]: r[1] for r in rows}, "total": sum(r[1] for r in rows)}


INTERVAL = 120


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
        while True:
            try:
                with db.connect(db_path) as conn:
                    sync_if_changed(conn)
            except Exception:
                logger.exception("File tree sync failed")
            if stop.wait(INTERVAL):
                return

    threading.Thread(target=loop, daemon=True, name="file-tree").start()
    return stop
