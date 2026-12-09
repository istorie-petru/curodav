"""Notes are Markdown files in Collections/Notes: <space>/<tag>/<title>.md, a note with no tag in its space's folder, one with
no space in Unfiled, a journal entry in Journal/<year>.

The file holds no id. The note's type, tags, journal week, pin, creation time and fields are a short header; the title is the
file name (the header names it only when the name cannot hold it). Curodav knows which note a file is by its path, then its
inode, then its content, then its name, so a renamed or moved file stays the same note with its history. Moving a file
changes the note's space and tag, renaming it changes its title (links to it follow); a new .md file is a new note. When the
file and the note both changed, the later one wins and the other is kept as a version; a Syncthing conflict copy becomes a
version and is removed. Pictures sit in a hidden .attachments folder beside the note. The database keeps the note as the
app works on it; this module keeps the two in line, in the background and shortly after a save.

Feature document: curodav-notes/documentation/features/notes-as-files.md
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import files_tree, notebook_markdown, notebook_markdown_names
from .log import get_logger

logger = get_logger(__name__)
FOLDER = "Collections/Notes"
UNFILED = "Unfiled"
JOURNAL = "Journal"
ATTACHMENTS = ".attachments"
CONFLICT = re.compile(r"^(?P<stem>.*)\.sync-conflict-\d{8}-\d{6}-[A-Z0-9]{7}(?P<ext>\.md)$", re.I)
COPY = re.compile(r" \((\d+)\)$")
EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}
_lock = threading.RLock()
written: list[str] = []  # the files the last pass wrote, inside Notes, for Syncthing to look at

SCHEMA_SQL = "CREATE TABLE IF NOT EXISTS note_files (uid TEXT PRIMARY KEY, path TEXT NOT NULL, inode INTEGER NOT NULL DEFAULT 0, " \
             "file_digest TEXT NOT NULL DEFAULT '', doc_digest TEXT NOT NULL DEFAULT '')"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _schema(conn) -> None:
    conn.execute(SCHEMA_SQL)


# The file's text

def _note_row(conn, uid: str) -> dict[str, Any] | None:
    from . import db

    doc = db.get_notebook_document(conn, uid)
    if doc is None or doc.get("is_template"):
        return None
    row = conn.execute("SELECT space FROM object_spaces WHERE object_type = 'notebook' AND object_id = ?", (uid,)).fetchone()
    doc["space"] = row["space"] if row else ""
    doc["tags"] = [t if isinstance(t, str) else t.get("name", "") for t in doc.get("tags") or []]
    if not doc["space"] and doc["tags"]:  # a note whose tags give it a space sits in that space
        from . import tags as tags_mod

        doc["space"] = (tags_mod.spaces_of(conn, doc["tags"]) or [""])[0]
    return doc


def _attachment_name(image_id: str, mime: str) -> str:
    return image_id[:16] + EXTENSIONS.get(mime, ".img")


def _to_files(conn, blocks: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """The blocks with stored pictures pointing into .attachments, and the attachments they need (name -> image id)."""
    from . import db

    blocks = json.loads(json.dumps(blocks))
    needed: dict[str, str] = {}
    for data in db.notebook._image_blocks({"blocks": blocks}):
        for entry in data.get("images") or []:
            src = entry.get("src", "") if isinstance(entry, dict) else ""
            if src.startswith(db.IMAGE_URL_PREFIX):
                image_id = src[len(db.IMAGE_URL_PREFIX):]
                row = conn.execute("SELECT mime FROM notebook_images WHERE id = ?", (image_id,)).fetchone()
                if row:
                    name = _attachment_name(image_id, row["mime"])
                    needed[name] = image_id
                    entry["src"] = f"{ATTACHMENTS}/{name}"
    return blocks, needed


def _from_files(conn, blocks: list[dict], folder: Path | None) -> None:
    """Pictures the file points at beside it (or by the stored picture's short id) go back into the store, in place."""
    from . import db

    for data in db.notebook._image_blocks({"blocks": blocks}):
        for entry in data.get("images") or []:
            src = entry.get("src", "") if isinstance(entry, dict) else ""
            if not src or "://" in src or src.startswith(("/", "data:")):
                continue
            path = (folder / src) if folder is not None else None
            image_id = ""
            if path is not None and path.is_file() and ".." not in Path(src).parts:
                mime = mimetypes.guess_type(path.name)[0] or ""
                if mime in EXTENSIONS:
                    image_id = db.store_notebook_image(conn, path.read_bytes(), mime)
            if not image_id:
                stem = Path(src).stem
                if re.fullmatch(r"[0-9a-f]{16,64}", stem):
                    row = conn.execute("SELECT id FROM notebook_images WHERE id LIKE ?", (stem + "%",)).fetchone()
                    image_id = row["id"] if row else ""
            if image_id:
                entry["src"] = db.IMAGE_URL_PREFIX + image_id


def _value(value) -> Any:
    if isinstance(value, str) and value.startswith("["):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list) and json.dumps(parsed) == value:
                return parsed
        except ValueError:
            pass
    return value


def render(conn, doc: dict, stem: str, names=None) -> tuple[str, dict[str, str]]:
    """The note's file text for a file named `stem`.md, and the attachments it points at."""
    from . import db

    head: dict[str, Any] = {}
    if _name(doc) != stem:
        head["title"] = doc["title"] or ""
    if doc.get("note_type"):
        head["type"] = doc["note_type"]
    if doc.get("tags"):
        head["tags"] = list(doc["tags"])
    if doc.get("journal_week"):
        head["journal"] = doc["journal_week"]
    if doc.get("pinned"):
        head["pinned"] = True
    if doc.get("created_at"):
        head["created"] = str(doc["created_at"])
    for prop in doc.get("properties") or []:
        head[prop["key"]] = _value(prop["value"])
    blocks = (db.get_notebook_document_content(conn, doc["uid"]) or {}).get("blocks", [])
    blocks, needed = _to_files(conn, blocks)
    body = notebook_markdown.blocks_to_markdown(blocks, names or notebook_markdown_names.from_db(conn))
    front = "\n".join(f"{k}: {notebook_markdown._yaml(v)}" for k, v in head.items())
    return (f"---\n{front}\n---\n\n" if front else "") + body, needed


def _text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return json.dumps([_text(v) for v in value])
    return "" if value is None else str(value)


def parse(text: str, stem: str, names=None) -> dict[str, Any]:
    """A note from a file's text and its name: what the header and the name say, and the blocks."""
    meta, body = notebook_markdown.split_frontmatter(text)
    journal = str(meta.get("journal") or meta.get("week") or "")
    named = meta.get("title")
    title = named if isinstance(named, str) and files_tree.safe_name(named or journal) in (stem, COPY.sub("", stem)) else stem
    tags = meta.get("tags", meta.get("labels", []))
    tags = tags if isinstance(tags, list) else [tags] if tags else []
    properties = [{"key": k, "value": _text(v)} for k, v in meta.items() if k.lower() not in notebook_markdown.RESERVED]
    created = str(meta.get("created") or "")
    return {"title": str(title), "note_type": _text(meta.get("type") or ""), "tags": [str(t) for t in tags if str(t).strip()],
            "journal_week": journal, "pinned": 1 if notebook_markdown._bool(meta.get("pinned")) else 0,
            "created_at": created, "properties": properties, "body": body, "blocks": notebook_markdown.markdown_to_blocks(body, names, cite_notes=True)}


def resolve(conn, note: dict, names=None) -> list[dict]:
    """The note's blocks with each citation note generated from the library; if one cannot be, citations stay as written."""
    from . import api_endnotes

    blocks = note["blocks"]
    try:
        api_endnotes.resolve(conn, blocks)
    except api_endnotes.CiteError:
        blocks = notebook_markdown.markdown_to_blocks(note["body"], names)
    return blocks


# Folders: space, tag, journal

def _space_folders(conn) -> dict[str, str]:
    return {files_tree.safe_name(r["name"]).lower(): r["name"] for r in conn.execute("SELECT name FROM label_groups")}


def where(rel: str) -> tuple[str, str, bool]:
    """(space folder, tag folder, in the journal) for a path in the tree."""
    parts = rel[len(FOLDER) + 1:].split("/")[:-1]
    if not parts or parts[0] == UNFILED:
        return "", "", False
    if parts[0] == JOURNAL:
        return "", "", True
    return parts[0], parts[1] if len(parts) > 1 else "", False


def home(doc: dict) -> str:
    """The folder a note's file belongs in."""
    if doc.get("journal_week"):
        return f"{FOLDER}/{JOURNAL}/{doc['journal_week'][:4]}"
    if not doc.get("space"):
        return f"{FOLDER}/{UNFILED}"
    folder = f"{FOLDER}/{files_tree.safe_name(doc['space'])}"
    return folder + (f"/{files_tree.safe_name(sorted(doc['tags'], key=str.lower)[0])}" if doc.get("tags") else "")


def fits(rel: str, doc: dict) -> bool:
    """The file may stay where it is: its folder says what the note is (a tag folder of any of its tags will do)."""
    space, tag, journal = where(rel)
    if journal or doc.get("journal_week"):
        return journal and bool(doc.get("journal_week")) and rel.startswith(home(doc) + "/")
    if (space or "").lower() != files_tree.safe_name(doc.get("space") or "", "").lower():
        return False
    return not tag or tag.lower() in {files_tree.safe_name(t).lower() for t in doc.get("tags") or []}


def _name(doc: dict) -> str:
    """The file name a note's title gives (a journal entry with no title is named by its week)."""
    return files_tree.safe_name(doc.get("title") or doc.get("journal_week") or "")


def _stem_fits(rel: str, doc: dict) -> bool:
    return _name(doc) in (Path(rel).stem, COPY.sub("", Path(rel).stem))


def _free(root: Path, folder: str, doc: dict, mine: str = "") -> str:
    stem = _name(doc)
    rel, n = f"{folder}/{stem}.md", 1
    while rel != mine and (root / rel).exists():
        n += 1
        rel = f"{folder}/{stem} ({n}).md"
    return rel


def _space_named(conn, folder: str) -> str:
    """The space a folder stands for; a folder of the user's own makes a space of that name."""
    if not folder:
        return ""
    found = _space_folders(conn).get(folder.lower())
    if found:
        return found
    conn.execute("INSERT OR IGNORE INTO label_groups (name, color, created_at) VALUES (?, 'gray', datetime('now'))", (folder,))
    return folder


def _tag_named(conn, space: str, folder: str) -> str:
    """The tag a folder inside a space stands for; one of the user's own becomes a tag there, unless the name is taken elsewhere."""
    from . import tags as tags_mod

    if not (space and folder):
        return ""
    for r in conn.execute("SELECT name FROM label_config WHERE COALESCE(label_group, '') = ? COLLATE NOCASE", (space,)):
        if files_tree.safe_name(r["name"]).lower() == folder.lower():
            return r["name"]
    if tags_mod.get_tag(conn, folder):
        return ""
    tags_mod.add_tag(conn, folder, space=space)
    return folder


# Database side

def _keep_version(conn, uid: str, title: str, blocks: list[dict], summary: str) -> None:
    from . import clock, note_versions

    note_versions.ensure_schema(conn)
    conn.execute("INSERT INTO note_versions (uid, note_uid, title, content_json, revision, source, token_uid, summary, created_at) "
                 "VALUES (?, ?, ?, ?, '', 'file', '', ?, ?)", (str(uuid.uuid4()), uid, title, json.dumps({"blocks": blocks}), summary[:200], clock.now().isoformat()))


def _apply(conn, uid: str, rel: str, note: dict, moved_from: str, mtime: float, folder: Path | None = None) -> None:
    """Writes what the file says into the note; a move or rename is read from the path."""
    from . import db, note_versions
    from . import tags as tags_mod

    old = _note_row(conn, uid)
    space_folder, tag_folder, journal = where(rel)
    space = _space_named(conn, space_folder)
    folder_tag = _tag_named(conn, space, tag_folder) if space else ""
    wanted = list(note["tags"])
    if old is not None and moved_from and where(moved_from) != (space_folder, tag_folder, journal):
        _, old_tag, was_journal = where(moved_from)
        wanted = [t for t in wanted if files_tree.safe_name(t).lower() != (old_tag or "").lower()]
        if was_journal and not journal:
            note["journal_week"] = ""
        if (old.get("space") or "").lower() != space.lower():
            wanted = [t for t in wanted if (tags_mod.get_tag(conn, t) or {}).get("space", "").lower() == space.lower()]
    if folder_tag and folder_tag.lower() not in {t.lower() for t in wanted}:
        wanted.append(folder_tag)
    known = []
    for name in wanted:
        tag = tags_mod.get_tag(conn, name)
        if tag is None and space:
            tags_mod.add_tag(conn, name, space=space)
            tag = tags_mod.get_tag(conn, name)
        if tag is not None:
            known.append(tag["name"])
    try:
        tags_mod.check_space(conn, known)
    except tags_mod.SpaceConflict:
        known = [t for t in known if (tags_mod.get_tag(conn, t) or {}).get("space", "").lower() == space.lower()]
    blocks = resolve(conn, note)
    _from_files(conn, blocks, folder)
    content = {"blocks": blocks}
    if old is not None:
        same = old["title"] == note["title"] and (db.get_notebook_document_content(conn, uid) or {}).get("blocks") == blocks
        if not same:
            note_versions.save(conn, uid, source="file", summary="Before a change made in its file")
    stamp = datetime.fromtimestamp(mtime, timezone.utc).isoformat()
    db.upsert_notebook_document(conn, {
        "uid": uid, "title": note["title"], "content_json": json.dumps(content), "document_type": "full", "note_type": note["note_type"],
        "is_template": 0, "created_at": note["created_at"] or (old or {}).get("created_at") or stamp, "updated_at": stamp,
        "journal_week": note["journal_week"], "pinned": note["pinned"], "properties": note["properties"], "tags": known})
    db.set_notebook_document_content(conn, uid, content)
    conn.execute("UPDATE notebook_documents SET updated_at = ? WHERE uid = ?", (stamp, uid))
    target = space or tags_mod.check_space(conn, known) or ""
    try:
        tags_mod.set_item_space(conn, "notebook", uid, target)
    except tags_mod.SpaceConflict:
        tags_mod.sync_space(conn, "notebook", uid)
    conn.commit()


# Disk side

def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _attach(conn, folder: Path, needed: dict[str, str]) -> None:
    from . import db

    for name, image_id in needed.items():
        target = folder / ATTACHMENTS / name
        if not target.exists():
            image = db.get_notebook_image(conn, image_id)
            if image:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(image["data"])


def _scan(root: Path) -> tuple[dict[str, os.stat_result], list[str]]:
    """The note files under Notes and the Syncthing conflict copies; hidden files and folders are not notes."""
    files, conflicts = {}, []
    base = root / FOLDER
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if name.startswith(".") or not name.lower().endswith(".md"):
                continue
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            if CONFLICT.match(name):
                conflicts.append(rel)
                continue
            try:
                if not path.is_symlink():
                    files[rel] = path.stat()
            except OSError:
                pass
    return files, conflicts


def _read(root: Path, rel: str) -> str | None:
    try:
        return (root / rel).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        logger.warning("A note file could not be read: %s", rel)
        return None


def _to_bin(conn, root: Path, rel: str) -> None:
    """A note deleted in the app: its file goes to the Bin, where putting it back brings the note back."""
    from . import explorer_files

    bin_dir = files_tree.migrate_bin(root)
    place = bin_dir / (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    place.mkdir(parents=True, exist_ok=True)
    os.replace(root / rel, place / Path(rel).name)
    (place / explorer_files.ORIGIN).write_text(rel, encoding="utf-8")


def _when(doc: dict) -> float:
    try:
        moment = datetime.fromisoformat(str(doc.get("updated_at") or ""))
    except ValueError:
        return 0.0
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()


# The pass

def sync(conn: sqlite3.Connection, root: Path | None = None) -> dict[str, int]:
    """Brings the files and the notes in line; cheap when neither changed, never raises."""
    from . import modules

    root = root or files_tree.root_for(conn)
    if root is None or not modules.is_enabled("notebook"):
        return {}
    with _lock:
        try:
            written.clear()
            counts = _sync(conn, root)
            if counts["read"] or counts["new"]:  # a title read from a file changes how other notes link to it
                again = _sync(conn, root)
                counts = {k: counts[k] + again[k] for k in counts}
            return counts
        except Exception:
            logger.exception("Notes and their files could not be brought in line")
            conn.rollback()
            return {}


def _sync(conn, root: Path) -> dict[str, int]:
    _schema(conn)
    (root / FOLDER).mkdir(parents=True, exist_ok=True)
    counts = {"written": 0, "read": 0, "new": 0, "removed": 0, "binned": 0, "conflicts": 0}
    names = notebook_markdown_names.from_db(conn)
    uids = [r[0] for r in conn.execute("SELECT uid FROM notebook_documents WHERE is_template = 0")]
    records = {r["uid"]: dict(r) for r in conn.execute("SELECT * FROM note_files")}
    files, conflicts = _scan(root)
    texts: dict[str, str | None] = {}

    def text_of(rel: str) -> str | None:
        if rel not in texts:
            texts[rel] = _read(root, rel)
        return texts[rel]

    # Which file is which note: by path, then inode, then content, then name.
    found: dict[str, str] = {uid: r["path"] for uid, r in records.items() if r["path"] in files}
    free = set(files) - set(found.values())
    for match in (lambda r, rel: files[rel].st_ino == r["inode"], lambda r, rel: _digest(text_of(rel) or "") == r["file_digest"],
                  lambda r, rel: Path(rel).name == Path(r["path"]).name):
        for uid, record in records.items():
            if uid in found:
                continue
            rel = next((rel for rel in sorted(free) if match(record, rel)), None)
            if rel is not None:
                found[uid] = rel
                free.discard(rel)
    lost = [uid for uid in records if uid not in found]
    folder_lost = len(lost) > 5 and len(lost) * 2 > len(records)  # a folder gone at once (a sync gone wrong) is written again, not read as deletions

    def record(uid: str, rel: str, file_text: str, doc_text: str) -> None:
        try:
            inode = (root / rel).stat().st_ino
        except OSError:
            inode = 0
        conn.execute("INSERT INTO note_files (uid, path, inode, file_digest, doc_digest) VALUES (?, ?, ?, ?, ?) ON CONFLICT(uid) DO UPDATE SET "
                     "path = excluded.path, inode = excluded.inode, file_digest = excluded.file_digest, doc_digest = excluded.doc_digest",
                     (uid, rel, inode, _digest(file_text), _digest(doc_text)))

    def write(doc: dict, rel: str) -> None:
        text, needed = render(conn, doc, Path(rel).stem, names)
        _write(root / rel, text)
        _attach(conn, (root / rel).parent, needed)
        record(doc["uid"], rel, text, text)
        counts["written"] += 1
        written.append(rel[len(FOLDER) + 1:])

    def read(uid: str, rel: str, moved_from: str = "") -> None:
        text = text_of(rel)
        if text is None:
            return
        _apply(conn, uid, rel, parse(text, Path(rel).stem, names), moved_from, files[rel].st_mtime, (root / rel).parent)
        doc = _note_row(conn, uid)
        if doc is not None and not fits(rel, doc):  # the header puts it elsewhere (a tag of another space): the file follows
            new = _free(root, home(doc), doc)
            (root / new).parent.mkdir(parents=True, exist_ok=True)
            os.replace(root / rel, root / new)
            rel = new
        record(uid, rel, text, render(conn, doc, Path(rel).stem, names)[0] if doc else text)
        counts["read"] += 1

    for uid, rec in records.items():
        doc = _note_row(conn, uid)
        rel = found.get(uid)
        if rel is None:
            if doc is not None and folder_lost:
                write(doc, _free(root, home(doc), doc))
                continue
            if doc is not None:
                from . import db, note_versions

                note_versions.save(conn, uid, source="file", summary="Its file was deleted")
                db.delete_notebook_document(conn, uid)
                counts["removed"] += 1
            conn.execute("DELETE FROM note_files WHERE uid = ?", (uid,))
            continue
        if doc is None:
            _to_bin(conn, root, rel)
            conn.execute("DELETE FROM note_files WHERE uid = ?", (uid,))
            counts["binned"] += 1
            continue
        moved = rel != rec["path"]
        current = text_of(rel)
        if current is None:
            continue
        file_changed = _digest(current) != rec["file_digest"]
        now, _ = render(conn, doc, Path(rel).stem, names)
        doc_changed = _digest(now) != rec["doc_digest"]
        if file_changed and doc_changed:  # both: the later save wins, the other is kept as a version
            from . import db

            if files[rel].st_mtime >= _when(doc):
                doc_changed = False
            else:
                lost_note = parse(current, Path(rel).stem, names)
                _keep_version(conn, uid, lost_note["title"], resolve(conn, lost_note, names), "Its file, changed at the same time")
                file_changed = False
        if file_changed or moved:
            read(uid, rel, rec["path"] if moved else "")
        elif doc_changed:
            if not fits(rel, doc) or not _stem_fits(rel, doc):
                new = _free(root, home(doc) if not fits(rel, doc) else Path(rel).parent.as_posix(), doc, rel)
                if new != rel:
                    (root / new).parent.mkdir(parents=True, exist_ok=True)
                    os.replace(root / rel, root / new)
                    files_tree._prune(root, rel)
                    rel = new
            write(doc, rel)
        elif files[rel].st_ino != rec["inode"]:
            record(uid, rel, current, now)

    for rel in sorted(free):  # a file of its own: a new note
        text = text_of(rel)
        if text is None:
            continue
        uid = str(uuid.uuid4())
        read(uid, rel)
        counts["new"] += 1

    recorded = {r[0] for r in conn.execute("SELECT uid FROM note_files")}
    for uid in uids:
        if uid not in recorded and (doc := _note_row(conn, uid)) is not None:
            write(doc, _free(root, home(doc), doc))

    for rel in conflicts:
        m = CONFLICT.match(Path(rel).name)
        original = (Path(rel).parent / (m["stem"] + m["ext"])).as_posix()
        uid = next((u for u, r in ((u, r) for u, r in conn.execute("SELECT uid, path FROM note_files")) if r == original), None)
        text = text_of(rel)
        if uid is None or text is None:
            continue
        note = parse(text, Path(original).stem, names)
        _keep_version(conn, uid, note["title"], resolve(conn, note, names), "A copy from a sync conflict")
        (root / rel).unlink()
        counts["conflicts"] += 1
    conn.commit()
    if any(counts.values()):
        logger.info("Notes and files: %s", counts)
    return counts


def path_of(conn, uid: str) -> str:
    _schema(conn)
    row = conn.execute("SELECT path FROM note_files WHERE uid = ?", (uid,)).fetchone()
    return row[0] if row else ""


def notes_by_path(conn, prefix: str) -> dict[str, str]:
    """The notes whose files are under a folder of the tree, by path."""
    _schema(conn)
    return {r[0]: r[1] for r in conn.execute("SELECT path, uid FROM note_files WHERE path LIKE ?", ((prefix.rstrip("/") + "/" if prefix else "") + "%",))}


# When to run

def _disk_signature(root: Path) -> str:
    files, conflicts = _scan(root)
    return _digest("|".join(f"{rel}:{st.st_size}:{st.st_mtime_ns}:{st.st_ino}" for rel, st in sorted(files.items())) + "|" + ",".join(conflicts))


def _data_signature(conn) -> str:
    parts = []
    for sql in ("SELECT uid, title, updated_at, note_type, journal_week, pinned FROM notebook_documents WHERE is_template = 0 ORDER BY uid",
                "SELECT object_id, label_name FROM object_labels WHERE object_type = 'notebook' ORDER BY object_id, label_name",
                "SELECT object_id, space FROM object_spaces WHERE object_type = 'notebook' ORDER BY object_id",
                "SELECT notebook_uid, key, value FROM notebook_properties ORDER BY notebook_uid, position",
                "SELECT name, label_group FROM label_config ORDER BY name"):
        parts.append(repr(conn.execute(sql).fetchall()))
    return _digest("\n".join(parts))


_seen: dict[str, str] = {}


def sync_if_changed(conn, root: Path | None = None) -> dict[str, int] | None:
    """For the background pass: runs only when the folder or the notes changed since the last run."""
    from . import modules

    root = root or files_tree.root_for(conn)
    if root is None or not modules.is_enabled("notebook"):
        return None
    key = str(root)
    signature = _disk_signature(root) + _data_signature(conn)
    if _seen.get(key) == signature:
        return None
    result = sync(conn, root)
    _seen[key] = _disk_signature(root) + _data_signature(conn)
    if result.get("written"):
        _tell_syncthing(conn, list(written))
    return result


def read_through(conn) -> None:
    """Before a note is opened or read: a Markdown file changed since the last pass (on the server, by Syncthing, by hand) is read
    into its note now, so the note shown is always its file and never waits for the 15-second pass."""
    if not ACTIVE:
        return
    try:
        sync_if_changed(conn)
    except Exception:  # noqa: BLE001 -- opening a note never fails because the folder could not be read; the next pass retries
        logger.warning("Notes folder could not be read before opening a note", exc_info=True)


_timer: threading.Timer | None = None
PAUSE = 3.0  # after a save, the file is written once typing has paused this long
ACTIVE = False  # set when the app's background work starts (files_tree.start_scheduler); until then a save writes no file at once


def kick(conn) -> None:
    """After a save in the app: the file follows a short while later, once the saves stop."""
    global _timer
    row = conn.execute("PRAGMA database_list").fetchone()
    root = files_tree.root_for(conn)
    if not ACTIVE or not (row and row[2]) or root is None:
        return

    def work(db_path: str) -> None:
        from . import db

        try:
            with db.connect(Path(db_path), reuse_schema=True) as c:
                sync_if_changed(c, root)
        except Exception:
            logger.exception("A note's file could not be written")

    with _lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(PAUSE, work, args=(row[2],))
        _timer.daemon = True
        _timer.start()


def stop() -> None:
    """The app is stopping: no file is written after this."""
    global ACTIVE
    ACTIVE = False
    with _lock:
        if _timer is not None:
            _timer.cancel()


def _tell_syncthing(conn, rels: list[str]) -> None:
    """Syncthing looks at the files Curodav wrote at once, instead of waiting for its own watcher."""
    try:
        from . import syncthing_service

        syncthing_service.scan_notes(conn, rels)
    except Exception:
        pass
