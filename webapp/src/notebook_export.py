"""Exporting notes: one or many, as a Texign PDF, the LaTeX source, Markdown, or the plain print view (features/notebook-export.md).

The Texign build runs the clone's or the installed `tools/texign-build`, found from the CC_TEXIGN_DIR setting, the Notebook setting
`texign_dir`, or a `texign` command on the PATH. A build takes about ten seconds a document, so separate PDFs are capped.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from . import db, module_workers, notebook_latex, notebook_markdown

TEXIGN_KEY = "notebook_texign_dir"
FORMATS = {"texign": "PDF with Texign", "print": "Simple PDF (print view)", "tex": "LaTeX source", "markdown": "Markdown"}
MAX_SEPARATE = 25


class ExportError(RuntimeError):
    pass


def texign_root(conn) -> Path | None:
    """The Texign folder holding tools/texign-build, or None when Texign is not installed."""
    candidates = [os.environ.get("CC_TEXIGN_DIR", ""), db.get_app_meta(conn, TEXIGN_KEY) or ""]
    found = shutil.which("texign")
    if found:
        candidates.append(str(Path(found).resolve().parent.parent))
    candidates.append(str(Path.home() / ".local/share/texign/current"))
    for c in candidates:
        if c and (Path(c).expanduser() / "tools" / "texign-build").is_file():
            return Path(c).expanduser()
    return None


def _name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title or "Untitled").strip(" .")[:120] or "Untitled"


def _notes(conn, uids: list[str], inline_images: bool) -> list[dict]:
    out = []
    for uid in uids:
        doc = db.get_notebook_document(conn, uid)
        if doc is None:
            continue
        content = db.get_notebook_document_content(conn, uid) or {}
        if inline_images:
            content = db.inline_content_images(conn, content)
        out.append({"uid": uid, "doc": doc, "title": doc["title"] or "Untitled", "blocks": content.get("blocks", []), "date": (doc.get("updated_at") or "")[:10]})
    return out


def _texign_pdf(root: Path, notes: list[dict], options: notebook_latex.Options, title: str) -> bytes:
    source, collected = notebook_latex.document(notes, options, title)
    with tempfile.TemporaryDirectory(prefix="curodav-texign-") as tmp:
        folder = Path(tmp)
        (folder / "note.tex").write_text(source, encoding="utf-8")
        for name, data in collected.images.items():
            (folder / name).write_bytes(data)
        code, log = module_workers.run_limited(["bash", str(root / "tools" / "texign-build"), str(folder / "note.tex")], cwd=folder, timeout=300)
        pdf = folder / "note.pdf"
        if code != 0 or not pdf.is_file():
            lines = [l.strip() for l in log.splitlines() if l.strip()]
            raise ExportError("Texign could not build the PDF. " + " ".join(lines[-6:])[:600])
        return pdf.read_bytes()


def _tex_zip(notes: list[dict], options: notebook_latex.Options, title: str) -> bytes:
    source, collected = notebook_latex.document(notes, options, title)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(_name(title or notes[0]["title"]) + ".tex", source)
        for name, data in collected.images.items():
            z.writestr(name, data)
    return buffer.getvalue()


def export(conn, uids: list[str], fmt: str, together: bool, options: notebook_latex.Options, title: str = "") -> tuple[bytes, str, str]:
    """Builds the export and returns (bytes, file name, media type). Several notes become one document when `together`,
    otherwise one file each, in a zip."""
    if fmt not in ("texign", "tex", "markdown"):
        raise ExportError("Choose a format")
    notes = _notes(conn, uids, inline_images=True)
    if not notes:
        raise ExportError("No notes to export")
    single = len(notes) == 1
    base = _name(title or (notes[0]["title"] if single else "Notes"))
    if fmt == "markdown":
        if single:
            return notebook_markdown.note_to_markdown(notes[0]["doc"], notes[0]["blocks"]).encode(), base + ".md", "text/markdown; charset=utf-8"
        if together:
            text = "\n\n".join(notebook_markdown.note_to_markdown(n["doc"], n["blocks"]) for n in notes)
            return text.encode(), base + ".md", "text/markdown; charset=utf-8"
        return _zip({_name(n["title"]) + ".md": notebook_markdown.note_to_markdown(n["doc"], n["blocks"]).encode() for n in notes}), base + ".zip", "application/zip"
    if fmt == "tex":
        if single or together:
            return _tex_zip(notes, options, title), base + ".zip", "application/zip"
        return _zip({_name(n["title"]) + ".zip": _tex_zip([n], options, "") for n in notes}), base + ".zip", "application/zip"
    root = texign_root(conn)
    if root is None:
        raise ExportError("Texign is not installed. Set its folder in Settings, Notebook, or install it with texign-ctl.")
    if single or together:
        return _texign_pdf(root, notes, options, title), base + ".pdf", "application/pdf"
    if len(notes) > MAX_SEPARATE:
        raise ExportError(f"Separate PDFs are limited to {MAX_SEPARATE} notes at a time; export them as one document or in smaller groups")
    return _zip({_name(n["title"]) + ".pdf": _texign_pdf(root, [n], options, "") for n in notes}), base + ".zip", "application/zip"


def _zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    seen: dict[str, int] = {}
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            stem, dot, ext = name.rpartition(".")
            n = seen.get(name, 0)
            seen[name] = n + 1
            z.writestr(name if not n else f"{stem} ({n + 1}).{ext}", data)
    return buffer.getvalue()
