"""What dropping a file into a folder that Curodav fills does: the app that owns the folder takes it in.

Books, Articles and Pictures are filled from the Library and the picture library (Notes are files of their own, notes_files.py). A file put in one of them (in Books and
Pictures, in any folder inside them) is imported there instead of being refused, and its kept file is written in that folder;
anything the app cannot take says where to add it.
"""

from __future__ import annotations

import re
from pathlib import PurePath

from . import files_tree, uploads

BOOKS = (".epub", ".pdf", ".mobi", ".azw3", ".fb2", ".cbz", ".cbr", ".cb7", ".djvu", ".txt", ".docx", ".odt", ".rtf")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif", ".bmp")
ARTICLES = (".pdf", ".epub", ".html", ".htm", ".docx", ".doc", ".odt", ".rtf", ".txt", ".djvu")

# folder -> (what it is, the app that fills it, what to do instead, what it accepts)
OWNERS = {
    "Collections/Books": ("Books", "the Library", "Drop a book file here, or use Add to the library", BOOKS),
    "Collections/Articles": ("Articles", "the Library", "Drop an article file here, or add the article in the Library", ARTICLES),
    "Collections/Library": ("Library", "the Library", "Add an entry in the Library", ()),
    "Collections/Pictures": ("Pictures", "the picture library", "Drop a picture here, or use the Pictures application", PICTURES),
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


def _home(rel: str) -> str:
    """The filled folder that takes a drop here: the folder itself, or Books or Pictures for any folder inside them."""
    rel = (rel or "").strip("/")
    if rel in OWNERS:
        return rel
    top = "/".join(rel.split("/")[:2])
    return top if top in OWNERS and top.split("/")[-1] in files_tree.MOVABLE else ""


def accepts(rel: str) -> bool:
    home = _home(rel)
    return bool(home) and bool(OWNERS[home][3])


def reason(rel: str, what: str = "change") -> str:
    """Why a file or folder in a filled folder cannot be changed here, and where to do it."""
    info = owner(rel)
    if info is None:
        return "Only your own files and folders can be changed"
    return f"{info[0]} is filled from {info[1]}, so it cannot be {what}d here. {info[2]}."


_PARTICLES = {"de", "da", "di", "du", "del", "der", "van", "von", "la", "le", "y", "bin", "ibn"}
_TITLE_WORDS = {"the", "a", "an", "of", "and", "in", "on", "to", "for", "with", "at", "from", "my", "your", "how", "why", "what"}


def _name_like(text: str) -> bool:
    """A person's name: one to five capitalised words, initials or particles ("Ursula K. Le Guin"), none of a title's small words."""
    words = text.split()
    if not 1 <= len(words) <= 5 or any(ch.isdigit() for ch in text):
        return False
    for w in words:
        if w.lower() in _TITLE_WORDS:
            return False
        if w.lower() not in _PARTICLES and not w[:1].isupper():
            return False
    return True


def _guess(filename: str):
    from . import media_metadata

    stem = PurePath(filename).stem.replace("_", " ").strip()
    if " - " in stem:
        author, _, title = (x.strip() for x in stem.partition(" - "))
        if title and len(title.split()) >= 2 and _name_like(title) and not _name_like(author):
            # "The Little Prince - Antoine de Saint-Exupery": the title came first. Otherwise "Author - Title" holds, as Calibre
            # names files ("Orwell - Animal Farm"); a one-word title before a name ("Dune - Frank Herbert") stays unsure, so it too.
            author, title = title, author
        return title or stem, [media_metadata.split_name(author)]
    m = re.match(r"^(.*?)\s*\(([^()]+)\)$", stem)
    if m and m.group(1):
        return m.group(1).strip(), [media_metadata.split_name(m.group(2))]
    return stem, []


def add_book(conn, stream, filename: str, space: str = "", own_store: bool = False) -> tuple[str, str]:
    """Adds one book or comic file to the Library. Returns (uid, "") or ("", why not). With `own_store`, a server with no book
    library keeps the file in Curodav's own store, as an entry's attached file."""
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
    uid = db.upsert_citation(conn, {"title": title, "type": "manga" if manga else "book", "authors": authors, "space": space, **extra})
    edition = db.save_edition(conn, uid, {"publisher": comic.get("publisher", "")})
    error = db.set_edition_file(conn, edition, stream, filename) if own_store and not media_books.library(conn) else media_books.store_file(conn, edition, stream, filename)
    if error:
        media_books.delete_work(conn, uid)
        db.delete_citation(conn, uid)
        return "", error
    if comic.get("language"):
        db.set_edition_language(conn, edition, comic["language"])
    media_books.push(conn, uid)
    return uid, ""


def add_article(conn, stream, filename: str, space: str = "") -> tuple[str, str]:
    """Adds one article file to the Library: an article entry with the file attached in Curodav's own store, shown in
    Collections/Articles. Returns (uid, "") or ("", why not)."""
    from . import db

    if uploads.size_of(stream) > uploads.max_bytes():
        return "", uploads.too_large()
    title, authors = _guess(filename)
    uid = db.upsert_citation(conn, {"title": title, "type": "article-journal", "authors": authors, "space": space})
    edition = db.save_edition(conn, uid, {})
    error = db.set_edition_file(conn, edition, stream, filename)
    if error:
        db.delete_citation(conn, uid)
        return "", error
    return uid, ""


def handle(conn, rel: str, name: str, stream) -> Imported:
    """Takes a dropped file into the app that owns the folder; raises PermissionError with the reason when it cannot."""
    info = owner(rel)
    ext = PurePath(name).suffix.lower()
    if info is None or not info[3] or ext not in info[3] or not _home(rel):
        raise PermissionError(reason(rel, "added to") if info and not info[3] else f"{info[0] if info else 'This folder'} takes only {', '.join(info[3][:4]) if info and info[3] else 'nothing'} files. {info[2] if info else ''}.")
    folder = _home(rel)
    if folder == "Collections/Books":
        uid, error = add_book(conn, stream, name)
        if error:
            raise ValueError(f'"{name}": {error}')
        files_tree.place(conn, "entry", uid, rel)
        return Imported(f"Added to the Library: {name}")
    if folder == "Collections/Articles":
        uid, error = add_article(conn, stream, name)
        if error:
            raise ValueError(f'"{name}": {error}')
        files_tree.place(conn, "entry", uid, rel)
        return Imported(f"Added to the Library as an article: {name}")
    if folder == "Collections/Pictures":
        from . import art

        uid, new = art.add(conn, stream.read(art.MAX_BYTES + 1), title=PurePath(name).stem.replace("_", " "))
        conn.commit()
        if new:
            files_tree.place(conn, "art", uid, rel)
        return Imported(("Added to the pictures: " if new else "Already in the pictures: ") + name)
    raise PermissionError(reason(rel, "added to"))
