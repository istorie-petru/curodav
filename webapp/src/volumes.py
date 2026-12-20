"""The explorer's volumes (canon.md, Explorer). The root of the explorer holds volumes, not folders: the first is α, Curodav's own,
always there, never deleted or renamed and fully writable: the user's notes and their own files in folders of their own (on disk
`Collections/Notes`, where the notes always were; István 2026-12-17). The others are the Syncthing folders the user made volumes of
(Settings, Connections), the `Volumes/<name>` folders. Templates shows inside α.

Books, articles, songs, films, pictures and photos are not in the explorer: they open in Plack, Sound, Pineart and Photos, and stay
on disk where they are (Collections/Books, Music...). Maps (Collections/Maps, built by Atlas before it left Curodav) show inside α as
ordinary files. A file of that kind put in α is an ordinary file until
"Add to ..." sends it to its app (`send_targets`).

The first volume shows only its letter; the others show their letter and name. Settings, Appearance, Volume names picks the
lettering: Greek letters (the default), from C: like Windows, or from A:.
"""

from __future__ import annotations

import sqlite3
from pathlib import PurePosixPath
from typing import Any

from . import db

KEY = "volume_names"
STYLES = (("greek", "Greek letters"), ("c", "From C:, like Windows"), ("a", "From A:"))
DEFAULT = "greek"
ROOT = "Collections/Notes"  # α on disk
APPS_ROOT = "Collections"  # where the apps keep their files: not shown in the explorer
GREEK = ("α", "β", "γ", "δ", "ε", "ζ", "η", "θ", "ι", "κ", "λ", "μ", "ν", "ξ", "ο", "π", "ρ", "σ", "τ", "υ", "φ", "χ", "ψ", "ω")

BOOKS = (".epub", ".pdf", ".mobi", ".azw3", ".fb2", ".cbz", ".cbr", ".cb7", ".djvu", ".txt", ".docx", ".odt", ".rtf")
NOTES = (".md",)
MUSIC = (".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".lrc")
VIDEOS = (".mp4", ".mkv", ".webm", ".mov", ".srt", ".vtt")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp", ".svg")
PHOTOS = PICTURES + (".heic", ".heif", ".mp4", ".mov", ".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf")
MAPS = (".yaml", ".json", ".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bib")  # a map's folder as Atlas left it, or a finished map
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
    "Maps": ("maps (PDF, PNG, SVG)", MAPS),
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


def hidden(conn: sqlite3.Connection) -> frozenset[str]:
    """The paths the explorer leaves out of its lists, its tree and its search: none since α holds only the user's own files."""
    return frozenset()


def letter(index: int, how: str) -> str:
    """The mark of the volume at `index` (0 is Curodav's own): α, β ... or C:, D: ... or A:, B: ..."""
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
    """The app folder (Books, Music...) a path is in, or "": these are kept by their apps, not by the explorer."""
    parts = (rel or "").strip("/").split("/")
    return parts[1] if len(parts) >= 2 and parts[0] == APPS_ROOT and parts[1] in KINDS and parts[1] != "Notes" else ""


TEMPLATES = "Templates"  # shown inside α, kept at the top of the tree on disk; any file goes


def in_alpha(rel: str) -> bool:
    rel = (rel or "").strip("/")
    return rel == ROOT or rel.startswith(ROOT + "/")


def managed(rel: str) -> bool:
    """Kept by an app (Books, Music... under Collections), where the explorer puts nothing."""
    return (rel or "").strip("/").split("/")[0] == APPS_ROOT and not in_alpha(rel)


def accepted(rel: str) -> tuple[str, ...] | None:
    """The extensions a folder takes: anything (None) in α, a volume or Templates; in an app's folder only its own kind."""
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
    home = next((name for name, (_, exts) in KINDS.items() if ext in exts and name != "Notes"), "")
    kind = kind_of(rel)
    here = f"{kind} takes only {KINDS[kind][0]}" if kind else "Files go in α or a volume of your own"
    return f"{here}. {filename} belongs in {home}." if home else f"{here}. Put {filename} in α."


# A file in α that an app keeps: right click, Add to ... moves it there (explorer_files.send_to_app). Kind -> (app, folder).
SEND = (("Plack", "Books", BOOKS), ("Sound", "Music", MUSIC), ("Photos", "Photos", PHOTOS), ("Plack", "Videos", VIDEOS))


def send_targets(filename: str) -> list[tuple[str, str]]:
    """The apps a file of this kind can be added to, as (app, folder under Collections); the first match per app."""
    ext = PurePosixPath(filename).suffix.lower()
    out: list[tuple[str, str]] = []
    for app, folder, exts in SEND:
        if ext in exts and all(a != app for a, _ in out):
            out.append((app, folder))
    return out
