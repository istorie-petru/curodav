"""Exporting notes: one or many, as a Texign PDF, the LaTeX source, Markdown, or the plain print view (features/notebook-export.md).

The Texign build runs Curodav's own Texign (`texign/` beside `webapp/`, the maintained copy; the standalone repository is archived).
A test may point elsewhere with CC_TEXIGN_DIR. A build takes about ten seconds a document, so separate PDFs are capped.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from . import module_workers, notebook_latex, notebook_markdown
from .atlas import maps as atlas_maps
from .texign import citations, settings as texign_settings, sources, themes

TEXIGN_TOOLS = ("lualatex", "biber")
FORMATS = {"texign": "PDF with Texign", "print": "Simple PDF (print view)", "tex": "LaTeX source", "markdown": "Markdown"}
MAX_SEPARATE = 25


class ExportError(RuntimeError):
    pass


BUNDLED = Path(__file__).resolve().parents[2] / "texign"


def texign_root(conn) -> Path | None:
    """The Texign folder holding tools/texign-build: Curodav's own, unless CC_TEXIGN_DIR names another for a test."""
    for c in (os.environ.get("CC_TEXIGN_DIR", ""), str(BUNDLED)):
        if c and (Path(c).expanduser() / "tools" / "texign-build").is_file():
            return Path(c).expanduser()
    return None


def texign_ready(conn) -> bool:
    """Whether a PDF can be built here: Texign itself and the TeX programs every build runs."""
    return texign_root(conn) is not None and all(shutil.which(tool) for tool in TEXIGN_TOOLS)


def _name(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", title or "Untitled").strip(" .")[:120] or "Untitled"


def _texign_pdf(conn, root: Path, notes: list[dict], options: notebook_latex.Options, title: str) -> bytes:
    source, collected = notebook_latex.document(notes, options, title, citer=citations.Citer(conn),
                                                palette=themes.palette(conn, options.theme), front=texign_settings.front(conn),
                                                maps=atlas_maps.for_print(conn))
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


def _tex_zip(conn, notes: list[dict], options: notebook_latex.Options, title: str) -> bytes:
    source, collected = notebook_latex.document(notes, options, title, citer=citations.Citer(conn),
                                                palette=themes.palette(conn, options.theme), front=texign_settings.front(conn),
                                                maps=atlas_maps.for_print(conn))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(_name(title or notes[0]["title"]) + ".tex", source)
        for name, data in collected.images.items():
            z.writestr(name, data)
    return buffer.getvalue()


def export(conn, uids: list[str], fmt: str, together: bool, options: notebook_latex.Options, title: str = "") -> tuple[bytes, str, str]:
    """Builds the export and returns (bytes, file name, media type). `uids` are note uids or sources (texign/sources.py).
    Several notes become one document when `together`, otherwise one file each, in a zip."""
    if fmt not in ("texign", "tex", "markdown"):
        raise ExportError("Choose a format")
    try:
        themes.palette(conn, options.theme)
        notes = sources.resolve(conn, uids)
    except (sources.SourceError, themes.ThemeError) as exc:
        raise ExportError(str(exc)) from exc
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
            return _tex_zip(conn, notes, options, title), base + ".zip", "application/zip"
        return _zip({_name(n["title"]) + ".zip": _tex_zip(conn, [n], options, "") for n in notes}), base + ".zip", "application/zip"
    if not texign_ready(conn):
        raise ExportError("Texign or TeX Live (LuaLaTeX, Biber) is not installed on the server. On a server run: sudo curodav-ctl texign install")
    root = texign_root(conn)
    if single or together:
        return _texign_pdf(conn, root, notes, options, title), base + ".pdf", "application/pdf"
    if len(notes) > MAX_SEPARATE:
        raise ExportError(f"Separate PDFs are limited to {MAX_SEPARATE} notes at a time; export them as one document or in smaller groups")
    return _zip({_name(n["title"]) + ".pdf": _texign_pdf(conn, root, [n], options, "") for n in notes}), base + ".zip", "application/zip"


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
