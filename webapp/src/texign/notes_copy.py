"""Notes are copied into a document, never linked (István 2026-12-17: the Notebook is for notes, Documents for documents). A document
from before then that prints notes through a live link (a Notes part, Chapters from tags, a Glossary of its notes, an appendix with
notes) has them copied in as text the first time it opens; designer.load keeps the document as it was among its versions first.
"""

from __future__ import annotations

import re
import sqlite3

from .. import i18n, notebook_markdown


def walk(modules):
    from .designer import walk as _walk

    return _walk(modules)


def linked_notes(modules) -> bool:
    """Whether a document still prints notes through a live link (a Notes, Chapters or Glossary part, an appendix with notes), as
    documents did before 2026-12-17."""
    return any(isinstance(m, dict) and (m.get("type") in ("notes", "chapters", "glossary") or (m.get("type") == "appendix" and m.get("sources")))
               for m in walk(modules if isinstance(modules, list) else []))


def note_text(conn: sqlite3.Connection, source: str, names) -> list[dict]:
    """The notes a source names, each as {title, body (Markdown), uid}; a note that is gone gives its name and no text."""
    from . import sources

    try:
        notes = sources.resolve(conn, [source])
    except sources.SourceError:
        return [{"title": source.partition(":")[2] or source, "body": "", "uid": ""}]
    return [{"title": n.get("title") or "", "body": notebook_markdown.blocks_to_markdown(n.get("blocks") or [], names), "uid": n.get("uid") or ""} for n in notes]


def _deeper(body: str) -> str:
    """A note's headings one level down, under the chapter that now holds it."""
    return re.sub(r"(?m)^(#{1,5}) ", lambda m: "#" + m.group(1) + " ", body)


def copy_notes_in(conn: sqlite3.Connection, modules: list, lang: str | None = None) -> list:
    """Notes are copied into a document, never linked (István 2026-12-17): a Notes part becomes one Text part per note, an
    appendix keeps its own text with its notes after it as Text parts, a recap's Chapters from tags become a Text part per tag
    (its notes under it, an "In this chapter" callout and the key terms), and a Glossary the Terms its notes had then."""
    from .. import notebook_markdown_names
    from .designer import LAYOUT, _glossary

    if not linked_notes(modules):
        return modules
    names = notebook_markdown_names.from_db(conn)
    uids: list[str] = []
    lang = lang if lang in i18n.LANGS else None

    def text(mid: str, heading: str, body: str, m: dict) -> dict:
        return {"id": mid, "type": "text", "heading": heading, "body": body, **{k: m[k] for k in LAYOUT if k in m}}

    def unfold(items) -> list:
        out = []
        for m in (items if isinstance(items, list) else []):
            if not isinstance(m, dict):
                continue
            kind, mid = m.get("type"), str(m.get("id") or "n")[:14]
            if kind == "section":
                out.append({**m, "children": unfold(m.get("children"))})
            elif kind == "columns":
                out.append({**m, "cols": [unfold(c) for c in (m.get("cols") or [])]})
            elif kind in ("notes", "appendix"):
                notes = [n for src in (m.get("sources") or []) if isinstance(src, str) for n in note_text(conn, src, names)]
                uids.extend(n["uid"] for n in notes if n["uid"])
                if kind == "appendix":
                    out.append({**m, "sources": []})
                out += [text(f"{mid}-{k}", n["title"], n["body"], m) for k, n in enumerate(notes, 1)]
            elif kind == "chapters":
                for c, src in enumerate(x for x in (m.get("sources") or []) if isinstance(x, str)):
                    notes = sorted(note_text(conn, src, names), key=lambda n: (n["title"] or "").casefold())
                    chapter_uids = [n["uid"] for n in notes if n["uid"]]
                    uids.extend(chapter_uids)
                    body = "\n\n".join(f"# {n['title'] or 'Untitled'}\n\n{_deeper(n['body'])}".strip() for n in notes)
                    out.append(text(f"{mid}-c{c}", src.partition(":")[2], "", m))
                    if m.get("intro", True) and notes:
                        out.append({"id": f"{mid}-i{c}", "type": "callout", "label": i18n.translate("In this chapter", lang), "look": "box",
                                    "body": "\n".join(f"{k}. {n['title'] or 'Untitled'}" for k, n in enumerate(notes, 1))})
                    if body:
                        out.append(text(f"{mid}-n{c}", "", body, m))
                    terms = _glossary(conn, chapter_uids) if m.get("terms", True) else []
                    if terms:
                        out.append({"id": f"{mid}-t{c}", "type": "terms", "title": i18n.translate("Key terms", lang),
                                    "rows": [{"t": t["term"], "d": t["definition"]} for t in terms]})
            elif kind == "glossary":
                out.append({"id": m.get("id"), "type": "terms", "title": m.get("title") or "", "glossary_of_notes": True})
            else:
                out.append(m)
        return out

    out = unfold(modules)
    for m in walk(out):  # the glossary of the notes this document held, as it was when they were copied in
        if m.get("glossary_of_notes"):
            m.pop("glossary_of_notes")
            m["rows"] = [{"t": t["term"], "d": t["definition"]} for t in _glossary(conn, list(dict.fromkeys(uids)))]
    return out
