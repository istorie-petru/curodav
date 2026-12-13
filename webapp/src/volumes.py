"""The explorer's volumes (features/files-explorer.md). The root of the explorer holds volumes, not folders: the first is Curodav's own,
the `Collections` folder of the file tree, managed throughout; the others are the Syncthing folders the user made volumes of
(Settings, Connections), the `Volumes/<name>` folders, where any file may go.

The first volume shows only its letter; the others show their letter and name. Settings, Appearance, Volume names picks the
lettering: from C: like Windows (the default), from A:, or Greek letters.

In the first volume every folder takes only its own kind of file (`accepted`): books in Books, articles in Articles, Markdown in Notes,
songs in Music, and so on. Folders the user makes inside one of them take the same kinds.
"""

from __future__ import annotations

import sqlite3
from pathlib import PurePosixPath
from typing import Any

from . import db

KEY = "volume_names"
STYLES = (("c", "From C:, like Windows"), ("a", "From A:"), ("greek", "Greek letters"))
DEFAULT = "c"
ROOT = "Collections"
GREEK = ("α", "β", "γ", "δ", "ε", "ζ", "η", "θ", "ι", "κ", "λ", "μ", "ν", "ξ", "ο", "π", "ρ", "σ", "τ", "υ", "φ", "χ", "ψ", "ω")

BOOKS = (".epub", ".pdf", ".mobi", ".azw3", ".fb2", ".cbz", ".cbr", ".cb7", ".djvu", ".txt", ".docx", ".odt", ".rtf")
NOTES = (".md",)
MUSIC = (".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".lrc")
VIDEOS = (".mp4", ".mkv", ".webm", ".mov", ".srt", ".vtt")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".svg")
PHOTOS = PICTURES + (".heic", ".heif", ".mp4", ".mov", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf")
MAPS = (".yaml", ".json", ".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bib")  # Atlas: a map maker's folder or a finished map
ARTICLES = (".pdf", ".epub", ".html", ".htm", ".docx", ".doc", ".odt", ".rtf", ".txt", ".djvu")
# folder of the first volume -> (what it holds, the extensions it takes)
KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "Books": ("books and comics for the Library", BOOKS),
    "Articles": ("articles for the Library", ARTICLES),
    "Notes": ("notes and lecture notes (Markdown)", NOTES),
    "Music": ("songs", MUSIC),
    "Videos": ("films and videos", VIDEOS),
    "Pictures": ("pictures", PICTURES),
    "Photos": ("photos and phone videos", PHOTOS),
    "Maps": ("maps (Atlas)", MAPS),
}


ICONS = {"Books": "book-open", "Articles": "file-text", "Notes": "notebook", "Templates": "copy", "Music": "music", "Videos": "film", "Pictures": "image",
         "Photos": "camera", "Library": "library", "Maps": "map"}


def style(conn: sqlite3.Connection) -> str:
    value = db.get_app_meta(conn, KEY) or DEFAULT
    return value if value in dict(STYLES) else DEFAULT


def set_style(conn: sqlite3.Connection, value: str) -> None:
    if value not in dict(STYLES):
        raise ValueError("Volume names are c, a or greek")
    db.set_app_meta(conn, KEY, "" if value == DEFAULT else value)


HIDE_KEY = "explorer_hide_app_folders"
# Folders of the first volume another app shows: Sound (Music), Photos, Pineart (Pictures), and Plack, which takes over the
# Library (Books, Articles, the Library's own folder, Videos). Notes and Maps stay: the Notebook and Atlas work on their files.
APP_OWNED = ("Music", "Photos", "Pictures", "Books", "Articles", "Library", "Videos")


def hide_app_folders(conn: sqlite3.Connection) -> bool:
    """Settings, Appearance, Explorer: the explorer leaves out the folders other apps show (APP_OWNED). Off by default."""
    return db.get_app_meta(conn, HIDE_KEY) == "1"


def set_hide_app_folders(conn: sqlite3.Connection, on: bool) -> None:
    db.set_app_meta(conn, HIDE_KEY, "1" if on else "")


def hidden(conn: sqlite3.Connection) -> frozenset[str]:
    """The paths the explorer leaves out of its lists, its tree and its search."""
    return frozenset(ROOT + "/" + name for name in APP_OWNED) if hide_app_folders(conn) else frozenset()


def letter(index: int, how: str) -> str:
    """The mark of the volume at `index` (0 is Curodav's own): C:, D: ... or A:, B: ... or α, β ..."""
    if how == "greek":
        return GREEK[index] if index < len(GREEK) else f"ω{index - len(GREEK) + 2}"
    start = ord("A") if how == "a" else ord("C")
    code = start + index
    return (chr(code) if code <= ord("Z") else f"Z{code - ord('Z') + 1}") + ":"


def listing(conn: sqlite3.Connection, custom: list[str]) -> list[dict[str, Any]]:
    """The volumes in order: Curodav's own, then the custom ones (`custom` holds their folder names under Volumes, in the order they
    were made)."""
    how = style(conn)
    out = [{"rel": ROOT, "letter": letter(0, how), "name": "", "label": letter(0, how), "managed": True}]
    for i, name in enumerate(custom, start=1):
        mark = letter(i, how)
        out.append({"rel": "Volumes/" + name, "letter": mark, "name": name, "label": f"{mark} {name}", "managed": False})
    return out


def label(conn: sqlite3.Connection, rel: str, custom: list[str]) -> str:
    """The name a path's volume shows (its first part in breadcrumbs), or "" when the path is not a volume."""
    rel = (rel or "").strip("/")
    for v in listing(conn, custom):
        if rel == v["rel"]:
            return v["label"]
    return ""


def kind_of(rel: str) -> str:
    """The managed folder of the first volume a path is in (Books, Music...), or ""."""
    parts = (rel or "").strip("/").split("/")
    return parts[1] if len(parts) >= 2 and parts[0] == ROOT and parts[1] in KINDS else ""


TEMPLATES = "Templates"  # shown inside the first volume, kept at the top of the tree; any file goes, as in 5.4.0


def managed(rel: str) -> bool:
    """Inside Curodav's own volume, where only the kinds of each folder go."""
    return (rel or "").strip("/").split("/")[0] == ROOT


def accepted(rel: str) -> tuple[str, ...] | None:
    """The extensions a folder takes: those of its managed folder in the first volume, () for the volume itself (nothing loose),
    None (anything) in a custom volume."""
    if not managed(rel):
        return None
    kind = kind_of(rel)
    return KINDS[kind][1] if kind else ()


def refusal(rel: str, filename: str) -> str:
    """Why a file cannot go in this folder and where it belongs, or "" when it can."""
    wanted = accepted(rel)
    ext = PurePosixPath(filename).suffix.lower()
    if wanted is None or ext in wanted:
        return ""
    home = next((name for name, (_, exts) in KINDS.items() if ext in exts), "")
    kind = kind_of(rel)
    here = f"{kind} takes only {KINDS[kind][0]}" if kind else "Files go in one of the folders of this volume"
    return f"{here}. {filename} belongs in {home}." if home else f"{here}. Files like {filename} go in a volume of your own (Settings, Connections, Syncthing)."
