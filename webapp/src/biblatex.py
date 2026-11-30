"""Cited library sources as a BibLaTeX `.bib` file, each keyed by its citation handle (citation_handles.py)."""

from __future__ import annotations

import sqlite3
from typing import Any

from . import citation_handles, db

TYPES = {"book": "book", "manga": "book", "article-journal": "article", "chapter": "incollection", "conference-paper": "inproceedings",
         "thesis": "thesis", "report": "report", "webpage": "online", "film": "movie", "tv": "video", "anime": "video", "game": "software"}
FIELDS = (("subtitle", "subtitle"), ("edition", "edition"), ("series", "series"), ("volume", "volume"), ("issue", "number"),
          ("pages", "pages"), ("publisher", "publisher"), ("place", "location"), ("isbn", "isbn"), ("issn", "issn"), ("doi", "doi"),
          ("url", "url"), ("accessed", "urldate"), ("institution", "institution"), ("degree", "type"), ("note", "note"))
_ESCAPE = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "~": r"\textasciitilde{}", "^": r"\^{}"}


def _tex(text: Any) -> str:
    return "".join(_ESCAPE.get(ch, ch) for ch in str(text or "").strip())


def _names(people: list[dict[str, Any]]) -> str:
    return " and ".join(_tex(", ".join(x for x in (p.get("family") or "", p.get("given") or "") if x)) for p in people if p.get("family") or p.get("given"))


def entry(handle: str, c: dict[str, Any]) -> str:
    kind = TYPES.get(c.get("type") or "", "misc")
    lines = [f"@{kind}{{{handle},"]
    if c.get("authors"):
        lines.append(f"  author = {{{_names(c['authors'])}}},")
    if c.get("editors"):
        lines.append(f"  editor = {{{_tex(c['editors'])}}},")
    lines.append(f"  title = {{{_tex(c.get('title'))}}},")
    container = c.get("container_title")
    if container:
        field = "journaltitle" if kind == "article" else "booktitle" if kind in ("incollection", "inproceedings") else "maintitle"
        lines.append(f"  {field} = {{{_tex(container)}}},")
    if c.get("year"):
        lines.append(f"  date = {{{_tex(c['year'])}}},")
    for key, name in FIELDS:
        if c.get(key):
            lines.append(f"  {name} = {{{_tex(c[key])}}},")
    lines.append("}")
    return "\n".join(lines)


def bib(conn: sqlite3.Connection, refs: list[str] | None = None) -> str:
    """Every cited source (or only these refs), by handle. A ref without a handle yet gets one now, as citing it would."""
    pairs = citation_handles.all_cited(conn) if refs is None else [(citation_handles.ensure(conn, r), r) for r in refs]
    out = []
    for handle, ref in pairs:
        uid, edition = citation_handles.split_ref(ref)
        c = db.with_edition(conn, db.get_citation(conn, uid), edition)
        if handle and c:
            out.append(entry(handle, c))
    return "\n\n".join(out) + ("\n" if out else "")
