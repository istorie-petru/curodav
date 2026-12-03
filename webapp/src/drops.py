"""What dropping a file into a folder that Curodav fills does: the app that owns the folder takes it in.

Notes, Books, Contacts and Pictures are filled from the Notebook, the Library, Contacts and the picture library. A file put in one of
them is imported there instead of being refused (ux-audit-folders-2026-12-02.md); anything the app cannot take says where to add it.
"""

from __future__ import annotations

import re
from pathlib import PurePath

from . import files_tree, uploads

BOOKS = (".epub", ".pdf", ".mobi", ".azw3", ".fb2", ".cbz", ".cbr", ".cb7", ".djvu", ".txt", ".docx", ".odt", ".rtf")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp")

# folder -> (what it is, the app that fills it, what to do instead, what it accepts)
OWNERS = {
    "Collections/Notes": ("Notes", "the Notebook", "Add a note in the Notebook, or drop a Markdown (.md) file here", (".md", ".markdown")),
    "Collections/Books": ("Books", "the Library", "Drop a book file here, or use Add books in the Library", BOOKS),
    "Collections/Contacts": ("Contacts", "Contacts", "Add a contact in Contacts, or drop a vCard (.vcf) file here", (".vcf",)),
    "Collections/Library": ("Library", "the Library", "Add an entry in the Library", ()),
    "Collections/Finance": ("Finance", "Finance", "Add a transaction in Finance", ()),
    "Collections/Pictures": ("Pictures", "the picture library", "Drop a picture here, or use the Pictures application", PICTURES),
    "Applications": ("Applications", "Curodav", "Open an application from the sidebar", ()),
    "System": ("System", "Curodav", "Backups, logs and the vault are managed in Settings", ()),
}


class Imported(str):
    """What an upload became (instead of a path), for the answer to the browser or the phone."""


def owner(rel: str) -> tuple[str, str, str, tuple[str, ...]] | None:
    rel = (rel or "").strip("/")
    for folder, info in OWNERS.items():
        if rel == folder or rel.startswith(folder + "/"):
            return info
    return None


def accepts(rel: str) -> bool:
    """The folder itself takes drops (one level: a book goes into Books, not into a folder inside it)."""
    rel = (rel or "").strip("/")
    return rel in OWNERS and bool(OWNERS[rel][3])


def reason(rel: str, what: str = "change") -> str:
    """Why a file or folder in a filled folder cannot be changed here, and where to do it."""
    info = owner(rel)
    if info is None:
        return "Only your own files and folders can be changed"
    return f"{info[0]} is filled from {info[1]}, so it cannot be {what}d here. {info[2]}."


def _guess(filename: str):
    from . import media_metadata

    stem = PurePath(filename).stem.replace("_", " ").strip()
    if " - " in stem:
        author, _, title = stem.partition(" - ")
        return title.strip() or stem, [media_metadata.split_name(author)]
    m = re.match(r"^(.*?)\s*\(([^()]+)\)$", stem)
    if m and m.group(1):
        return m.group(1).strip(), [media_metadata.split_name(m.group(2))]
    return stem, []


def add_book(conn, stream, filename: str) -> tuple[str, str]:
    """Adds one book or comic file to the Library. Returns (uid, "") or ("", why not)."""
    from . import book_convert, comic_info, db, media_books, media_metadata

    if uploads.size_of(stream) > uploads.max_bytes():
        return "", uploads.too_large()
    title, authors = _guess(filename)
    inside = book_convert.read_metadata(stream, filename)
    if inside.get("title") and inside["title"].lower() not in ("unknown", filename.lower()):
        title = inside["title"]
        if inside.get("authors"):
            authors = [media_metadata.split_name(a) for a in inside["authors"].split(" & ")]
    manga = PurePath(filename).suffix.lower() in comic_info.COMICS
    comic = comic_info.details(stream, filename)
    extra = {k: comic[k] for k in ("series", "volume", "year") if comic.get(k)}
    if comic.get("series"):
        title = f"{comic['series']} Vol. {comic['volume']}" if comic.get("volume") else comic["series"]
        # A comic's file name is the series and number, never "Author - Title".
        authors = []
    if comic.get("writers"):
        authors = [media_metadata.split_name(a) for a in comic["writers"].split(" & ")]
    uid = db.upsert_citation(conn, {"title": title, "type": "manga" if manga else "book", "authors": authors, **extra})
    edition = db.save_edition(conn, uid, {"publisher": comic.get("publisher", "")})
    error = media_books.store_file(conn, edition, stream, filename)
    if error:
        media_books.delete_work(conn, uid)
        db.delete_citation(conn, uid)
        return "", error
    if comic.get("language"):
        db.set_edition_language(conn, edition, comic["language"])
    media_books.push(conn, uid)
    return uid, ""


def handle(conn, rel: str, name: str, stream) -> Imported:
    """Takes a dropped file into the app that owns the folder; raises PermissionError with the reason when it cannot."""
    info = owner(rel)
    ext = PurePath(name).suffix.lower()
    if info is None or not info[3] or ext not in info[3] or (rel or "").strip("/") not in OWNERS:
        raise PermissionError(reason(rel, "added to") if info and not info[3] else f"{info[0] if info else 'This folder'} takes only {', '.join(info[3][:4]) if info and info[3] else 'nothing'} files. {info[2] if info else ''}.")
    folder = (rel or "").strip("/")
    if folder == "Collections/Books":
        uid, error = add_book(conn, stream, name)
        if error:
            raise ValueError(f'"{name}": {error}')
        return Imported(f"Added to the Library: {name}")
    if folder == "Collections/Notes":
        from . import data_exchange

        data_exchange.import_note(conn, stream.read().decode("utf-8", "replace"), name, skip_existing=False)
        return Imported(f"Added to the Notebook: {PurePath(name).stem}")
    if folder == "Collections/Contacts":
        from .routers import export

        added = export._import_vcf_text(conn, stream.read().decode("utf-8", "replace"))
        return Imported(f"Added {added} contact(s) to Contacts")
    if folder == "Collections/Pictures":
        from . import art

        _, new = art.add(conn, stream.read(art.MAX_BYTES + 1), title=PurePath(name).stem.replace("_", " "))
        conn.commit()
        return Imported(("Added to the pictures: " if new else "Already in the pictures: ") + name)
    raise PermissionError(reason(rel, "added to"))
