"""What to fix before a document is built, after mdpdf's `lint` and `stats`: unknown sources, links to notes that do not exist,
figures without a caption, headings that skip a level and empty notes; and how long the document is. Pure reading, nothing is changed."""

from __future__ import annotations

import html
import re
import sqlite3

from .. import citation_handles, notebook_latex
from . import citations, sources

WORDS_PER_MINUTE = 200
WORDS_PER_PAGE = 400  # an A4 Texign page of body text, without figures
_TAG = re.compile(r"<[^>]+>")
_BROKEN_LINK = re.compile(r'class="cdx-wikilink"[^>]*data-target-uid=""[^>]*data-target-title="([^"]*)"')


def _text(markup: str) -> str:
    return html.unescape(_TAG.sub(" ", markup or ""))


def _block_texts(block: dict) -> list[str]:
    data = block.get("data") or {}
    kind = block.get("type")
    if kind in ("paragraph", "header"):
        return [data.get("text") or ""]
    if kind == "list":
        out, todo = [], list(data.get("items") or [])
        while todo:
            item = todo.pop(0)
            if isinstance(item, dict):
                out.append(item.get("content") or item.get("text") or "")
                todo[:0] = item.get("items") or []
            else:
                out.append(str(item))
        return out
    if kind == "quote":
        return [data.get("text") or "", data.get("caption") or ""]
    if kind == "callout":
        return [data.get("title") or "", data.get("message") or ""]
    if kind == "table":
        return [str(c) for row in data.get("content") or [] for c in row]
    if kind == "timeline":
        return [str(i.get(k) or "") for i in data.get("items") or [] for k in ("title", "description")]
    return []


def _note_problems(note: dict) -> list[dict]:
    title, blocks = note["title"], note.get("blocks") or []
    found: list[dict] = []
    if not any(t.strip() for b in blocks for t in _block_texts(b)):
        found.append({"kind": "empty", "note": title, "message": f"{title} has no text"})
    last = None
    for block in blocks:
        data = block.get("data") or {}
        if block.get("type") == "header":
            level = int(data.get("level") or 2)
            if last is not None and level > last + 1:
                found.append({"kind": "heading", "note": title,
                              "message": f"The heading “{_text(data.get('text', '')).strip()[:60]}” in {title} skips a level"})
            last = level
        if block.get("type") == "image" and not (data.get("caption") or "").strip():
            found.append({"kind": "caption", "note": title, "message": f"A figure in {title} has no caption"})
        for text in _block_texts(block):
            for target in _BROKEN_LINK.findall(text or ""):
                found.append({"kind": "link", "note": title, "message": f"{title} links to {html.unescape(target)}, which is not a note"})
    return found


def _map_problems(conn: sqlite3.Connection, notes: list[dict]) -> list[dict]:
    """A figure showing an Atlas map that is gone or not built: the PDF would leave it out."""
    from ..atlas import maps

    found = []
    for note in notes:
        for block in note.get("blocks") or []:
            if block.get("type") != "image":
                continue
            for image in (block.get("data") or {}).get("images") or []:
                name = maps.name_from_src(image.get("src", "") if isinstance(image, dict) else "")
                if name and maps.file_for(conn, name, "print") is None:
                    found.append({"kind": "map", "note": note["title"], "message": f"The map {name} in {note['title']} is not in C: > Maps or not built yet; it is left out"})
    return found


def stats(notes: list[dict]) -> dict:
    words = sum(len(_text(t).split()) for n in notes for b in n.get("blocks") or [] for t in _block_texts(b))
    return {"words": words, "minutes": max(1, round(words / WORDS_PER_MINUTE)) if words else 0, "pages": max(1, -(-words // WORDS_PER_PAGE)) if words else 0}


def run(conn: sqlite3.Connection, spec: dict) -> dict:
    """{problems: [{kind, note, message}], words, minutes, pages} for a normalized spec. A source that cannot be read is a problem too."""
    try:
        notes = sources.resolve(conn, spec["sources"])
    except sources.SourceError as exc:
        return {"problems": [{"kind": "source", "note": "", "message": str(exc)}], **stats([])}
    problems = [p for n in notes for p in _note_problems(n)]
    problems += _map_problems(conn, notes)
    citer = citations.Citer(conn)
    notebook_latex.document(notes, notebook_latex.Options(), citer=citer)
    written = [h for n in notes for b in n.get("blocks") or [] for t in _block_texts(b)
               for m in notebook_latex._INLINE_CITE.finditer(_text(t)) for h in (m.group(2), m.group(3)) if h]
    unknown = citer.unknown + [h for h in written if citation_handles.resolve_ref(conn, h) is None]
    for handle in dict.fromkeys(unknown):
        problems.append({"kind": "citation", "note": "", "message": f"@{handle} is not a source in the Library; it is printed as written"})
    return {"problems": problems, **stats(notes)}
