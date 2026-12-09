"""What the settings pages of the apps that came in December 2026 show: Documents, Atlas and Captures under Modules, Feeds under Core.

Each page is a section heading and a card of rows (rules/frontend-conventions.md); this module only gathers the values, so the router
(routers/settings_apps.py) runs no SQL.
"""

from __future__ import annotations
from . import i18n

import importlib.util
import shutil
import sqlite3
from pathlib import Path
from typing import Any

YES_NO = [{"uid": "1", "name": "Yes"}, {"uid": "0", "name": "No"}]
TEXIGN_INSTALL = "sudo curodav-ctl texign install"
ATLAS_INSTALL = "sudo curodav-ctl atlas install"


def _items(pairs) -> list[dict[str, str]]:
    return [{"uid": str(k), "name": str(v)} for k, v in pairs]


def documents(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Modules > Documents: whether TeX Live is there, every choice a new document starts from, and the Documents pages."""
    from . import notebook_export, notebook_latex
    from .texign import library, settings, themes

    ready = notebook_export.texign_ready(conn)
    chosen = settings.get(conn)
    formats = [(k, v) for k, v in notebook_export.FORMATS.items() if k != "texign" or ready]
    if chosen["format"] not in dict(formats):
        chosen["format"] = formats[0][0]
    rows = [("format", "Format", "", formats, "file-down"),
            ("together", i18n.N_("Several notes"), "", [("1", "One document"), ("0", "One file per note")], "files"),
            ("doc_class", "Document", "", notebook_latex.CLASSES.items(), "file-text"),
            ("lang", i18n.N_("Language"), "Hyphenation, quotes and the words Texign prints", notebook_latex.LANGS.items(), "languages"),
            ("notes", i18n.N_("Notes placed as"), "", notebook_latex.NOTES.items(), "list"),
            ("citations", i18n.N_("Citations"), "", notebook_latex.CITATIONS.items(), "quote"),
            ("bibliography", "Bibliography", "A list of the works cited at the end", [("1", "Yes"), ("0", "No")], "library"),
            ("sides", i18n.N_("Pages"), "Books only", [("two", "Two-sided"), ("one", "One-sided")], "book-open"),
            ("theme", "Theme", "", themes.names(conn).items(), "palette"),
            ("cover", i18n.N_("Cover"), "", settings.COVERS.items(), "book-image"),
            ("colophon", "Colophon", "A last page with the cover details", [("1", "Yes"), ("0", "No")], "info")]
    filled = sum(1 for v in settings.front(conn).values() if v)
    return {
        "ready": ready, "install": TEXIGN_INSTALL,
        "rows": [{"key": k, "label": label, "hint": hint, "items": _items(items), "value": chosen.get(k, ""), "icon": icon} for k, label, hint, items, icon in rows],
        "themes": len(themes.listing(conn)), "recipes": len(library.recipes(conn)), "front_filled": filled, "front_total": len(settings.FRONT),
    }


def atlas(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Modules > Atlas: the engine, where the maps are and how the builds went."""
    from .atlas import engine, jobs, maps

    listing = maps.listing(conn)
    recent = jobs.recent(conn, 50)
    return {"ready": engine.ready(), "install": ATLAS_INSTALL, "data": str(engine.data_dir()),
            "maps": len(listing), "made": sum(1 for m in listing if m["made"] == "maker"),
            "builds": len(recent), "failed": sum(1 for j in recent if j["state"] == "failed"),
            "waiting": sum(1 for j in recent if j["state"] in ("queued", "running"))}


def captures(conn: sqlite3.Connection, db_path: Path | str) -> dict[str, Any]:
    """Settings > Modules > Captures: what is kept, which kinds of file the server can show, and where else the pictures come from."""
    from . import captures as store, captures_heic, captures_timeline

    kept = captures_timeline.kept(conn)
    return {**kept, "folder": str(store.folder(db_path)), "heic": captures_heic.AVAILABLE, "rawpy": importlib.util.find_spec("rawpy") is not None,
            "ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe"))}


def feeds(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Core > Feeds: how many feeds are followed and what a new one starts with."""
    from . import feeds as store

    chosen = store.new_defaults(conn)
    return {"sources": len(store.list_sources(conn)),
            "keep_items": _items((n, f"{n} articles") for n in store.KEEP_CHOICES), "keep": str(chosen["keep_limit"]),
            "importance_items": _items((k, k.capitalize()) for k in store.IMPORTANCE), "importance": chosen["importance"]}
