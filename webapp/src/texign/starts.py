"""Where a new document starts (István 2026-12-17, New is a menu): a kind (designer.kind_start), one of your templates (files in
Templates/Documents, made with ⋯ > Save as template) or an example (texign/examples, one per kind)."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from pathlib import Path, PurePosixPath

from .. import explorer_files
from . import settings
from .designer import (
    FOLDER,
    KINDS,
    MAX_BYTES,
    NEW_KINDS,
    SUFFIX,
    DocumentError,
    _root,
    _write_new,
    kind_of_doc,
    new_uid,
    normalize,
)

TEMPLATE_FOLDER = "Templates/Documents"
EXAMPLES = Path(__file__).parent / "examples"


def _starts_from(doc: dict, title: str = "") -> dict:
    """A document made from a template or an example: its own id, made today, never printed."""
    return {**doc, "title": title or doc["title"], "uid": new_uid(), "created": date.today().isoformat(), "date": date.today().isoformat(),
            "printed": {"count": 0}}


def my_templates(conn: sqlite3.Connection) -> list[dict]:
    """Your document templates, by name."""
    folder = explorer_files.resolve(conn, TEMPLATE_FOLDER)
    if folder is None or not folder.is_dir():
        return []
    out = []
    for p in sorted(folder.rglob("*" + SUFFIX), key=lambda x: x.name.casefold()):
        if p.is_file() and p.stat().st_size <= MAX_BYTES and not any(part.startswith(".") for part in p.relative_to(folder).parts):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            out.append({"path": f"{TEMPLATE_FOLDER}/{p.relative_to(folder).as_posix()}", "name": p.name[: -len(SUFFIX)],
                        "kind": kind_of_doc(data if isinstance(data, dict) else {})})
    return out[:40]


def save_template(conn: sqlite3.Connection, data: dict) -> str:
    """⋯ > Save as template: the document as it is now, a file in Templates/Documents named after it."""
    folder = explorer_files.resolve(conn, TEMPLATE_FOLDER)
    if folder is None:
        raise DocumentError("Files is not set up on this server")
    folder.mkdir(parents=True, exist_ok=True)
    doc = _starts_from({k: v for k, v in normalize(conn, data).items() if k != "ai"})
    return _write_new(conn, TEMPLATE_FOLDER, doc)


def from_template(conn: sqlite3.Connection, path: str, title: str = "") -> str:
    """A new document from one of your templates, with its own title when the New window gave one."""
    path = (path or "").strip("/")
    if not path.startswith(TEMPLATE_FOLDER + "/") or not path.endswith(SUFFIX) or ".." in PurePosixPath(path).parts:
        raise DocumentError("A template is a .document.json file in Templates > Documents")
    found = explorer_files.resolve(conn, path)
    if found is None or not found.is_file():
        raise DocumentError("That template is gone")
    try:
        doc = normalize(conn, json.loads(found.read_text(encoding="utf-8")))
    except ValueError as exc:
        raise DocumentError(f"The template is not a document: {exc}") from exc
    _root(conn)
    return _write_new(conn, FOLDER, _starts_from(doc, title))


def examples() -> list[dict]:
    """The examples New offers, one per kind: {key, name, kind}."""
    out = []
    for p in sorted(EXAMPLES.glob("*" + SUFFIX)):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        kind = str(data.get("kind") or "article")
        if kind in NEW_KINDS:
            out.append({"key": p.name[: -len(SUFFIX)], "name": str(data.get("title") or p.name), "kind": kind})
    order = list(KINDS)
    return sorted(out, key=lambda e: (order.index(e["kind"]) if e["kind"] in order else 99, e["name"]))


def from_example(conn: sqlite3.Connection, key: str, title: str = "") -> str:
    if not re.fullmatch(r"[a-z0-9-]{1,60}", key or ""):
        raise DocumentError("No such example")
    found = EXAMPLES / (key + SUFFIX)
    if not found.is_file():
        raise DocumentError("No such example")
    raw = json.loads(found.read_text(encoding="utf-8"))
    from .designer import KINDS, default_look

    if raw.get("kind", "article") not in NEW_KINDS:
        raise DocumentError("No such example")

    # an example takes its kind's look, as New gives it (a plan in landscape), with what it sets itself on top (a diploma's Ceremony)
    raw["look"] = {**default_look(conn, raw.get("kind") if raw.get("kind") in KINDS else "article"), **(raw.get("look") or {})}
    doc = normalize(conn, raw)
    doc["author"] = doc["author"] or settings.front(conn).get("author", "")
    _root(conn)
    return _write_new(conn, FOLDER, _starts_from(doc, title))


def docx(conn: sqlite3.Connection, doc: dict) -> bytes:
    """The document as a Word file (István 2026-12-17): its text, tables, questions, letters' parts and terms, in Word's own look,
    not Texign's. Made by pandoc from the document's Markdown."""
    import shutil
    import subprocess
    import tempfile

    from .designer import markdown

    pandoc = shutil.which("pandoc")
    if not pandoc:
        raise DocumentError("Word files need pandoc on the server. On the server run: sudo curodav-ctl texign install")
    with tempfile.TemporaryDirectory(prefix="curodav-docx-") as tmp:
        source, out = Path(tmp) / "document.md", Path(tmp) / "document.docx"
        source.write_text(markdown(conn, doc), encoding="utf-8")
        done = subprocess.run([pandoc, "--from", "markdown-smart", "--to", "docx", "--output", str(out), str(source)], capture_output=True, text=True,
                              timeout=120, check=False)
        if done.returncode != 0 or not out.is_file():
            raise DocumentError("The Word file could not be made. " + (done.stderr or "")[-300:])
        return out.read_bytes()
