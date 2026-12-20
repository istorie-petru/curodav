"""Notebook templates as Markdown files in Templates/Notes, with the note type and fields in the file's header.

The files are what templates are: one added, edited or removed there is a template added, edited or removed. The
database keeps a copy of each (a note marked as template) so the editor, New note, the journal, University and the phone
work on the same ids. An unchanged file leaves that copy exactly as it is. What a sync would overwrite or delete is
first written to template-backups beside the database.

Feature document: curodav-notes/documentation/features/notebook-templates.md
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import files_tree, notebook_markdown, notebook_markdown_names
from .log import get_logger

logger = get_logger(__name__)
_lock = threading.RLock()
FOLDER = "Notes"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _docs(conn) -> dict[str, dict[str, Any]]:
    from . import db

    return {r["uid"]: db.get_notebook_document(conn, r["uid"]) for r in conn.execute("SELECT uid FROM notebook_documents WHERE is_template = 1").fetchall()}


def render(conn, doc: dict, names=None) -> str:
    """The template's file: the header (uid first, so a renamed file stays the same template), then the body."""
    from . import db

    names = names or notebook_markdown_names.from_db(conn)
    blocks = (db.get_notebook_document_content(conn, doc["uid"], names) or {}).get("blocks", [])
    head = {k: doc.get(k) for k in ("title", "note_type", "properties")}
    text = notebook_markdown.note_to_markdown({**head, "uid": doc["uid"]}, blocks, names)
    return text.replace("---\n", f"---\nuid: {doc['uid']}\n", 1)


def _data_folder(conn) -> Path:
    return Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent


def _backup(conn, name: str, text: str) -> None:
    folder = _data_folder(conn) / "template-backups"
    folder.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (folder / f"{stamp}-{files_tree.safe_name(name)}-{uuid.uuid4().hex[:4]}.md").write_text(text, encoding="utf-8")


def _keep_original(conn, doc: dict) -> None:
    """The template as the database had it before it first became a file, kept once."""
    from . import db

    target = _data_folder(conn) / "template-backups" / f"original-{files_tree.safe_name(doc['uid'])}.json"
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        target.write_text(json.dumps({**doc, "content": db.get_notebook_document_content(conn, doc["uid"])}, ensure_ascii=False, default=str), encoding="utf-8")


def _import(conn, uid: str, text: str, filename: str) -> None:
    from . import db

    note = notebook_markdown.parse_note(text, filename, notebook_markdown_names.from_db(conn))
    meta, _ = notebook_markdown.split_frontmatter(text)
    # A template's empty fields are the ones to fill in, so they are kept.
    properties = [{"key": k, "value": "" if v is None else json.dumps(v) if isinstance(v, list) else str(v)}
                  for k, v in meta.items() if k.lower() not in notebook_markdown.RESERVED]
    now = datetime.now(timezone.utc).isoformat()
    old = db.get_notebook_document(conn, uid)
    content = {"blocks": note["blocks"]}
    db.upsert_notebook_document(conn, {"uid": uid, "title": note["title"], "blocks": content["blocks"], "document_type": "full",
                                       "note_type": note["note_type"], "is_template": 1, "created_at": old["created_at"] if old else now,
                                       "updated_at": now, "properties": properties})
    db.set_notebook_document_content(conn, uid, content)


def _files(folder: Path) -> dict[str, str]:
    out = {}
    for path in sorted(folder.rglob("*.md")) if folder.is_dir() else []:
        rel = path.relative_to(folder)
        if path.is_file() and not path.is_symlink() and not any(p.startswith(".") for p in rel.parts):
            try:
                out[rel.as_posix()] = path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                logger.warning("A template file could not be read: %s", rel)
                out[rel.as_posix()] = None  # there, but left alone
    return out


def _header_uid(text: str | None) -> str:
    return str(notebook_markdown.split_frontmatter(text)[0].get("uid") or "") if text else ""


def _free_name(folder: Path, title: str, mine: str = "") -> str:
    stem = files_tree.safe_name(title)
    name, n = f"{stem}.md", 1
    while name != mine and (folder / name).exists():
        n += 1
        name = f"{stem} ({n}).md"
    return name


def sync(conn: sqlite3.Connection) -> None:
    """Brings the files and the database's copies in line. Cheap when nothing changed; never raises."""
    root = files_tree.root_for(conn)
    if root is None:
        return
    with _lock:
        try:
            _sync(conn, root)
        except Exception:
            logger.exception("Note templates could not be synced")


def _sync(conn, root: Path) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS note_template_files (uid TEXT PRIMARY KEY, path TEXT NOT NULL, file_digest TEXT NOT NULL, doc_digest TEXT NOT NULL)")
    docs = _docs(conn)
    records = {r["uid"]: dict(r) for r in conn.execute("SELECT * FROM note_template_files")}
    folder = root / "Templates" / FOLDER
    if not docs and not records and not folder.is_dir():
        return
    existed = folder.is_dir()
    files_tree.ensure_templates(root)
    folder.mkdir(parents=True, exist_ok=True)
    files = _files(folder)
    names = notebook_markdown_names.from_db(conn)
    claimed: set[str] = set()
    moved = {uid: rel for rel, text in files.items() if (uid := _header_uid(text))}

    def keep(uid: str, rel: str, text: str) -> None:
        from . import db

        doc = db.get_notebook_document(conn, uid)
        conn.execute("INSERT OR REPLACE INTO note_template_files (uid, path, file_digest, doc_digest) VALUES (?, ?, ?, ?)",
                     (uid, rel, _digest(text), _digest(render(conn, doc))))
        conn.commit()
        claimed.add(rel)

    def write(doc: dict, rel: str) -> None:
        text = render(conn, doc, names)
        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        keep(doc["uid"], rel, text)

    for uid, record in records.items():
        doc = docs.get(uid)
        rel = record["path"] if record["path"] in files else moved.get(uid)
        if rel is None:
            if doc is not None and not existed:  # the whole folder was lost, not this template removed
                write(doc, _free_name(folder, doc["title"]))
                continue
            if doc is not None:
                from . import db

                _backup(conn, doc["title"], render(conn, doc, names))
                db.delete_notebook_document(conn, uid)
            conn.execute("DELETE FROM note_template_files WHERE uid = ?", (uid,))
            conn.commit()
            continue
        claimed.add(rel)
        text = files[rel]
        if text is None:
            continue
        if doc is None:  # deleted in the app, or turned back into a note
            _backup(conn, Path(rel).stem, text)
            (folder / rel).unlink()
            conn.execute("DELETE FROM note_template_files WHERE uid = ?", (uid,))
            conn.commit()
            continue
        now = render(conn, doc, names)
        file_changed, doc_changed = _digest(text) != record["file_digest"], _digest(now) != record["doc_digest"]
        if file_changed and doc_changed:  # both: the later one wins, the other is kept as a backup
            saved = datetime.fromisoformat(doc["updated_at"]).timestamp()
            file_changed = (folder / rel).stat().st_mtime >= saved
            doc_changed = not file_changed
            _backup(conn, doc["title"], now if file_changed else text)
        if file_changed:
            _import(conn, uid, text, rel)
            keep(uid, rel, text)
        elif doc_changed:
            # The file follows a new title when it was named by the old one.
            old_title = str(notebook_markdown.split_frontmatter(text)[0].get("title") or "")
            if Path(rel).stem == files_tree.safe_name(old_title) and old_title != doc["title"]:
                new = (Path(rel).parent / _free_name(folder / Path(rel).parent, doc["title"])).as_posix()
                (folder / rel).unlink()
                rel = new
            write(doc, rel)
        elif rel != record["path"]:
            keep(uid, rel, text)

    taken = {r[0] for r in conn.execute("SELECT uid FROM notebook_documents")}
    for rel, text in files.items():
        if rel in claimed or text is None:
            continue
        uid = _header_uid(text)
        if not uid or uid in records or (uid in taken and uid not in docs):
            uid = str(uuid.uuid4())
        if uid in docs and any(r[0] == uid for r in conn.execute("SELECT uid FROM note_template_files")):
            uid = str(uuid.uuid4())
        _import(conn, uid, text, rel)
        keep(uid, rel, text)
        docs[uid] = {"uid": uid}

    recorded = {r[0] for r in conn.execute("SELECT uid FROM note_template_files")}
    for uid, doc in docs.items():
        if uid not in recorded and "title" in doc:
            _keep_original(conn, doc)
            write(doc, _free_name(folder, doc["title"]))


def plain_copy(text: str) -> str:
    """A template's text for an ordinary file: without the lines that make it a template."""
    if not text.startswith("---\n"):
        return text
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        return text
    kept = [line for line in head.split("\n") if line.split(":")[0] not in ("uid", "template")]
    return "---\n" + "\n".join(kept) + sep + body
