"""Map figures left behind by Atlas, which moved to Cphy on 2026-12-20 (AT-22, canon.md 17).

A note, a document or a worksheet may still hold a picture whose source is `/atlas/maps/<name>` (a step's page ends in `?step=<n>`).
Map figures are a removed feature: such a picture shows one quiet line, "Map (Atlas moved to Cphy)", linked to the map's built file
in C: > Maps (`Collections/Maps/<name>`, shown inside α) while that file is there, and prints as the same line. The notes, documents
and files themselves are never rewritten.
"""

from __future__ import annotations

import re
import sqlite3
from urllib.parse import quote

from . import files_tree, i18n

SRC = re.compile(r"^/atlas/maps/([a-z0-9][a-z0-9-]{0,59}(?:/[a-z0-9][a-z0-9-]{0,59})?)/?(?:\?step=(\d{1,3}))?$")
LINE = i18n.N_("Map (Atlas moved to Cphy)")
FOLDER = "Collections/Maps"
_OUTPUTS = ("build/svg", "build", "")  # where Atlas left a map's files, the newest place first
_KINDS = (".pdf", ".png", ".svg", ".jpg", ".jpeg", ".webp")


def is_old(src: str) -> bool:
    return bool(SRC.match(src or ""))


def built_file(conn: sqlite3.Connection, src: str) -> str:
    """The built file of the map a figure pointed at, as a path in the file tree (a step's own page first), or ""."""
    m = SRC.match(src or "")
    root = files_tree.root_for(conn) if m else None
    if root is None:
        return ""
    name, step = m.group(1), m.group(2)
    folder = root / FOLDER / name
    if not folder.is_dir():
        return ""
    candidates = []
    if step:
        candidates += [f"{sub}/steps/step-{int(step)}{ext}" if sub else f"steps/step-{int(step)}{ext}" for sub in _OUTPUTS[:2] for ext in (".pdf", ".svg")]
    candidates += [f"{sub}/map{ext}" if sub else f"map{ext}" for sub in _OUTPUTS for ext in _KINDS]
    found = next((c for c in candidates if (folder / c).is_file()), "")
    if not found:  # an uploaded map kept under a name of its own: its first picture or PDF
        found = next((p.name for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in _KINDS), "")
    return f"{FOLDER}/{name}/{found}" if found else ""


def link(conn: sqlite3.Connection, src: str) -> str:
    """Where the quiet line links to: the built file in the explorer's frame, or "" when it is gone."""
    rel = built_file(conn, src)
    return "/explorer/open/" + quote(rel) if rel else ""  # explorer_frame.url
