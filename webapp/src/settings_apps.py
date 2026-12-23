"""What the settings pages of the apps that came in December 2026 show: Documents and Captures under Modules, Feeds under Core.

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


def _items(pairs) -> list[dict[str, str]]:
    return [{"uid": str(k), "name": str(v)} for k, v in pairs]


def documents(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Modules > PDF engine, its Texign half: whether TeX Live is there, every choice a new document starts from, and the Documents pages."""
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
            ("notenumbers", i18n.N_("Note numbers"), "Books only", notebook_latex.NOTENUMBERS.items(), "list-ordered"),
            ("endnotes", i18n.N_("Endnotes at"), "Books with endnotes", notebook_latex.ENDNOTES.items(), "list-end"),
            ("theme", i18n.N_("Colours"), "", themes.names(conn).items(), "palette"),
            ("cover", i18n.N_("Cover"), "", settings.COVERS.items(), "book-image"),
            ("colophon", "Colophon", "A last page with the cover details", [("1", "Yes"), ("0", "No")], "info")]
    stored = settings.front(conn)
    filled = sum(1 for k in settings.COVER if stored[k])
    me_filled = sum(1 for k in settings.ME if stored[k])
    from .texign import designer

    kinds = []
    for key, name in ((k, designer.KINDS[k]) for k in designer.NEW_KINDS):  # what each kind New offers starts from: its theme and style (the rest is saved from a document's panel)
        look = designer.default_look(conn, key)
        kinds.append({"key": key, "name": name, "theme": look["style"], "density": look["density"],
                      "saved": designer.saved_default(conn, f"{designer.LOOK_KEY}_{key}") is not None,
                      "themes": _items([(k, v["name"]) for k, v in designer.STYLES.items() if not v.get("print")]),
                      "densities": _items([(k, v["name"]) for k, v in designer.DENSITY.items()])})
    return {
        "kinds": kinds,
        "ready": ready, "install": TEXIGN_INSTALL,
        "rows": [{"key": k, "label": label, "hint": hint, "items": _items(items), "value": chosen.get(k, ""), "icon": icon} for k, label, hint, items, icon in rows],
        "themes": len(themes.listing(conn)), "recipes": len(library.recipes(conn)), "front_filled": filled, "front_total": len(settings.COVER),
        "me_filled": me_filled, "me_total": len(settings.ME),
    }


def pdf_engine(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Modules > PDF engine (István 2026-12-12): Texign (documents, notes exported as PDF), shown while its module is on."""
    from . import modules

    return {"documents": documents(conn) if modules.is_enabled("texign") else None}


def captures(conn: sqlite3.Connection, db_path: Path | str) -> dict[str, Any]:
    """Settings > Modules > Captures: what is kept, which kinds of file the server can show, and where else the pictures come from."""
    from . import captures as store

    tools = {"ffmpeg": bool(shutil.which("ffmpeg")), "ffprobe": bool(shutil.which("ffprobe"))}
    if store.state(db_path) == "waiting":
        return {"waiting": store.WAIT_NOTE, "folder": str(store.folder(db_path)), "shown": 0, "archived": 0, "binned": 0, "bytes": 0,
                "heic": False, "rawpy": importlib.util.find_spec("rawpy") is not None, **tools}
    counts = store.stats() or {"shown": 0, "archived": 0, "binned": 0, "bytes": 0, "heic": False, "rawpy": False, "unreachable": True}
    return {**counts, "folder": str(store.folder(db_path)), **tools}


def feeds(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Core > Feeds: how many feeds are followed and what a new one starts with."""
    from . import feeds as store

    chosen = store.new_defaults(conn)
    return {"sources": len(store.list_sources(conn)),
            "keep_items": _items((n, f"{n} articles") for n in store.KEEP_CHOICES), "keep": str(chosen["keep_limit"]),
            "importance_items": _items((k, k.capitalize()) for k in store.IMPORTANCE), "importance": chosen["importance"]}


def phone_app(conn: sqlite3.Connection, key: str) -> dict[str, Any]:
    """The phone app of a web app (Settings > Web apps): whether a token was made for it, and when it was last used."""
    from . import access_tokens

    if key not in access_tokens.APPS:
        return {}
    tokens = [t for t in access_tokens.list_tokens(conn) if access_tokens.app_of(t) == key]
    used = max((t["last_used_at"] or "" for t in tokens), default="")
    return {"key": key, "name": access_tokens.APPS[key]["name"], "connected": bool(tokens), "last_used_at": used}


def sound(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Web apps > Sound: the music folder, lyrics from the internet, and songs recognised by their sound."""
    from . import db, music, music_acoustid, music_lyrics

    return {"music_folder": music.folder(), "music_counts": music.counts(conn), "music_reader": music.reader() is not None,
            "lyrics_online": music_lyrics.online(conn), "acoustid_off": "acoustid" in db.sources_off(conn), "acoustid_key": bool(db.acoustid_key(conn)),
            "fpcalc": music_acoustid.available()}


def pineart(conn: sqlite3.Connection) -> dict[str, Any]:
    """Settings > Web apps > Pineart: how many pictures and tags it holds, and what is in its bin."""
    def count(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    return {"pictures": count("SELECT COUNT(*) FROM art_items WHERE deleted_at = '' AND version_of = '' AND crop_target = ''"),
            "tags": count("SELECT COUNT(*) FROM art_tags"),
            "unused": count("SELECT COUNT(*) FROM art_tags t WHERE NOT EXISTS (SELECT 1 FROM art_item_tags it WHERE it.tag = t.name)"),
            "binned": count("SELECT COUNT(*) FROM art_items WHERE deleted_at != '' AND version_of = '' AND crop_target = ''")}
