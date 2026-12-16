"""Curodav's own book store: each book's files in a plain Author/Title folder of Collections/Books, indexed in Curodav's
database. It answers what calibre_library.Library answers (same methods, same book shape), so the reader, OPDS, Plack,
conversions and the Library work on it unchanged; books keep their uuid, so editions, progress and highlights stay attached.

Feature document: curodav-notes/documentation/features/books-out-of-calibre.md
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from . import uploads
from .calibre_library import FORMATS, BookMeta, CalibreError, _now, author_sort, safe_name

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS book_store (
    uuid TEXT PRIMARY KEY, path TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', authors TEXT NOT NULL DEFAULT '[]',
    author_sorts TEXT NOT NULL DEFAULT '[]', pubdate TEXT NOT NULL DEFAULT '', publisher TEXT NOT NULL DEFAULT '', isbn TEXT NOT NULL DEFAULT '',
    doi TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', series TEXT NOT NULL DEFAULT '', series_index REAL NOT NULL DEFAULT 1,
    rating INTEGER NOT NULL DEFAULT 0, comments TEXT NOT NULL DEFAULT '', languages TEXT NOT NULL DEFAULT '[]', has_cover INTEGER NOT NULL DEFAULT 0,
    last_modified TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS book_store_files (uuid TEXT NOT NULL, format TEXT NOT NULL, file TEXT NOT NULL, size INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (uuid, format));
"""
META_KEY = "books_store"  # "own" once the books left Calibre (migration 173)
MARKER = ".curodav-books"
READING = ("PDF", "EPUB", "MOBI", "AZW3", "AZW", "FB2", "DJVU", "CBZ", "CBR", "CB7")  # formats a reader opens, picked up when they appear
LISTS = ("authors", "author_sorts", "tags", "languages")
COLUMNS = ("title", "authors", "author_sorts", "pubdate", "publisher", "isbn", "doi", "tags", "series", "series_index", "rating", "comments",
           "languages", "last_modified")
INSERT = "INSERT INTO book_store (uuid, path, title, authors, author_sorts, pubdate, publisher, isbn, doi, tags, series, series_index, rating, " \
         "comments, languages, last_modified) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
UPDATE = "UPDATE book_store SET title = ?, authors = ?, author_sorts = ?, pubdate = ?, publisher = ?, isbn = ?, doi = ?, tags = ?, series = ?, " \
         "series_index = ?, rating = ?, comments = ?, languages = ?, last_modified = ? WHERE uuid = ?"


def schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)


def in_use(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (META_KEY,)).fetchone()
    return bool(row and row[0] == "own")


def folder_for(conn: sqlite3.Connection) -> Path | None:
    from . import files_tree

    root = files_tree.root_for(conn)
    return root / "Collections" / "Books" if root is not None else None


def _first(authors: list[str]) -> str:
    return next((a for a in authors if a.strip()), "Unknown")


def plain_path(title: str, authors: list[str]) -> str:
    return f"{safe_name(_first(authors), 80)}/{safe_name(title or 'Unknown', 80)}"


class Store:
    """Books under `folder` (Collections/Books), indexed in `conn`'s database. Paths are relative to the folder."""

    def __init__(self, conn: sqlite3.Connection, folder: Path):
        self.conn, self.folder = conn, Path(folder)
        schema(conn)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db_path = self.folder / MARKER  # never changes: nothing outside Curodav writes this store, so there is nothing to read back
        if not self.db_path.exists():
            self.db_path.write_text("Curodav's book store: the books' index is in Curodav's database.\n", encoding="utf-8")

    # Reading

    def _row_book(self, r: sqlite3.Row, rowid: int, files: list[sqlite3.Row] | None = None) -> dict[str, Any]:
        d = dict(r)
        for key in LISTS:
            d[key] = json.loads(d[key] or "[]")
        if files is None:
            files = self.conn.execute("SELECT format, file, size FROM book_store_files WHERE uuid = ? ORDER BY format", (d["uuid"],)).fetchall()
        return {"id": rowid, "uuid": d["uuid"], "title": d["title"], "pubdate": d["pubdate"], "authors": d["authors"], "author_sorts": d["author_sorts"],
                "publisher": d["publisher"], "tags": d["tags"], "series": d["series"], "series_index": d["series_index"], "rating": d["rating"],
                "comments": d["comments"], "isbn": d["isbn"], "doi": d["doi"],
                "identifiers": {k: v for k, v in (("isbn", d["isbn"]), ("doi", d["doi"])) if v}, "languages": d["languages"],
                "formats": [{"format": f["format"], "name": Path(f["file"]).stem, "size": f["size"], "path": self.folder / d["path"] / f["file"]} for f in files],
                "cover": (self.folder / d["path"] / "cover.jpg") if d["has_cover"] else None, "path": d["path"], "last_modified": d["last_modified"]}

    def _all_files(self) -> tuple[dict[str, list[sqlite3.Row]], dict[str, set[str]]]:
        """Every book's files (by uuid, in format order) and the file names each folder's books hold, in two queries."""
        files: dict[str, list[sqlite3.Row]] = {}
        for f in self.conn.execute("SELECT uuid, format, file, size FROM book_store_files ORDER BY uuid, format"):
            files.setdefault(f["uuid"], []).append(f)
        named: dict[str, set[str]] = {}
        for path, name in self.conn.execute("SELECT s.path, f.file FROM book_store_files f JOIN book_store s ON s.uuid = f.uuid"):
            named.setdefault(path, set()).add(name)
        return files, named

    def books(self) -> list[dict[str, Any]]:
        """Every book. Each book's folder is read once (one listing serves the lost-file and the new-file checks) and the files come in
        one query, so a big library costs a folder listing per book, not three queries and a look per file."""
        rows = self.conn.execute("SELECT rowid, * FROM book_store ORDER BY rowid").fetchall()
        files, named = self._all_files()
        moved = False
        for r in rows:  # every book, not up to the first: a list naming lost files hides them
            if self._find_moved(r["uuid"], r["path"], files.get(r["uuid"], []), named):
                moved = True
                files, named = self._all_files()  # a moved file renames what later books in the same folder see
        if moved:
            rows = self.conn.execute("SELECT rowid, * FROM book_store ORDER BY rowid").fetchall()
        return [self._row_book(r, r["rowid"], files.get(r["uuid"], [])) for r in rows]

    def uuids(self) -> set[str]:
        return {r[0] for r in self.conn.execute("SELECT uuid FROM book_store")}

    def book(self, book_uuid: str) -> dict[str, Any] | None:
        r = self.conn.execute("SELECT rowid, * FROM book_store WHERE uuid = ?", (book_uuid,)).fetchone()
        if r and self._find_moved(r["uuid"], r["path"]):
            r = self.conn.execute("SELECT rowid, * FROM book_store WHERE uuid = ?", (book_uuid,)).fetchone()
        return self._row_book(r, r["rowid"]) if r else None

    def _listing(self, path: str) -> dict[str, os.DirEntry]:
        """The entries of a book's folder by name; empty when the folder is gone."""
        try:
            with os.scandir(self.folder / path) as entries:
                return {e.name: e for e in entries}
        except OSError:
            return {}

    def _find_moved(self, book_uuid: str, path: str, files: list[sqlite3.Row] | None = None, named: dict[str, set[str]] | None = None) -> bool:
        """A book's files moved or renamed outside Curodav (by Syncthing or a file manager): finds each again by its name and
        size anywhere in the folder, or by its size and kind inside its own folder, and the index follows. True when it moved."""
        if files is None:
            files = self.conn.execute("SELECT format, file, size FROM book_store_files WHERE uuid = ?", (book_uuid,)).fetchall()
        listing = self._listing(path)

        def there(name: str) -> bool:
            if "/" in name or "\\" in name:
                return (self.folder / path / name).is_file()
            entry = listing.get(name)
            return entry is not None and entry.is_file()

        lost = [f for f in files if not there(f["file"])]
        if not lost:
            return self._take_new(book_uuid, path, files, listing, None if named is None else named.get(path, set()))
        here, moved = self.folder / path, False
        for f in lost:
            alike = [c for c in self.folder.rglob(f["file"]) if c.is_file() and c.stat().st_size == f["size"]]
            if not alike and here.is_dir():
                alike = [c for c in here.iterdir() if c.is_file() and c.suffix.lower() == Path(f["file"]).suffix.lower() and c.stat().st_size == f["size"]]
            if len(alike) != 1:
                continue
            found = alike[0]
            folder = found.parent.relative_to(self.folder).as_posix()
            if folder != path:
                self.conn.execute("UPDATE book_store SET path = ? WHERE uuid = ?", (folder, book_uuid))
                path, here = folder, found.parent
            self.conn.execute("UPDATE book_store_files SET file = ? WHERE uuid = ? AND format = ?", (found.name, book_uuid, f["format"]))
            moved = True
        if moved:
            self.conn.commit()
        return moved

    def _take_new(self, book_uuid: str, path: str, files: list[sqlite3.Row], listing: dict[str, os.DirEntry], named: set[str] | None = None) -> bool:
        """A reading file that arrived in the book's own folder (by Syncthing or the explorer) in a format the book lacks joins
        the book, when it is the only one of its format there. True when one did."""
        if not path or not listing:
            return False
        known = {f["format"] for f in files}
        if named is None:
            named = {r[0] for r in self.conn.execute("SELECT f.file FROM book_store_files f JOIN book_store s ON s.uuid = f.uuid WHERE s.path = ?", (path,))}
        found: dict[str, list[os.DirEntry]] = {}
        for c in listing.values():
            fmt = FORMATS.get(Path(c.name).suffix.lower().lstrip("."), "")
            if fmt in READING and fmt not in known and c.name not in named and c.is_file():
                found.setdefault(fmt, []).append(c)
        taken = False
        for fmt, entries in found.items():
            if len(entries) == 1:
                self.conn.execute("INSERT OR IGNORE INTO book_store_files (uuid, format, file, size) VALUES (?, ?, ?, ?)",
                                  (book_uuid, fmt, entries[0].name, entries[0].stat().st_size))
                taken = True
        if taken:
            self.conn.commit()
        return taken

    def _path(self, book_uuid: str) -> str:
        row = self.conn.execute("SELECT path FROM book_store WHERE uuid = ?", (book_uuid,)).fetchone()
        if row is None:
            raise CalibreError("That book is not in the library any more")
        return row[0]

    def free_path(self, wanted: str, mine: str = "") -> str:
        path, n = wanted, 1
        taken = {r[0] for r in self.conn.execute("SELECT path FROM book_store")} - {mine}
        while path != mine and (path in taken or (self.folder / path).exists()):
            n += 1
            path = f"{wanted} ({n})"
        return path

    # Writing

    def _meta(self, meta: BookMeta) -> dict[str, Any]:
        authors = [a.strip() for a in meta.authors if a.strip()] or ["Unknown"]
        sorts = [(meta.author_sorts[i] if i < len(meta.author_sorts) and meta.author_sorts[i] else author_sort(a)) for i, a in enumerate(authors)]
        return {"title": meta.title or "Unknown", "authors": json.dumps(authors), "author_sorts": json.dumps(sorts), "pubdate": (meta.pubdate or "")[:10],
                "publisher": meta.publisher.strip(), "isbn": meta.isbn.replace("-", "").strip(), "doi": meta.doi.strip(),
                "tags": json.dumps(list(dict.fromkeys(t.strip() for t in meta.tags if t.strip()))), "series": meta.series.strip(),
                "series_index": meta.series_index or 1.0, "rating": meta.rating if 0 < meta.rating <= 10 else 0, "comments": meta.comments.strip(),
                "languages": json.dumps(list(dict.fromkeys(meta.languages))), "last_modified": _now()}

    def add_book(self, meta: BookMeta, book_uuid: str = "", path: str = "") -> str:
        values = self._meta(meta)
        book_uuid = book_uuid or str(uuid.uuid4())
        path = path or self.free_path(plain_path(values["title"], json.loads(values["authors"])))
        self.conn.execute(INSERT, (book_uuid, path, *(values[k] for k in COLUMNS)))
        self.conn.commit()
        (self.folder / path).mkdir(parents=True, exist_ok=True)
        return book_uuid

    def update_book(self, book_uuid: str, meta: BookMeta) -> None:
        """Changes the metadata; a book still in the folder its old title and author gave moves to the new one (one the user moved stays)."""
        old = self.book(book_uuid)
        if old is None:
            raise CalibreError("That book is not in the library any more")
        values = self._meta(meta)
        self.conn.execute(UPDATE, (*(values[k] for k in COLUMNS), book_uuid))
        new = plain_path(values["title"], json.loads(values["authors"]))
        if old["path"] in (plain_path(old["title"], old["authors"]),) or old["path"].startswith(plain_path(old["title"], old["authors"]) + " ("):
            if not old["path"].startswith(new):
                target = self.free_path(new, old["path"])
                if (self.folder / old["path"]).is_dir():
                    (self.folder / target).parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(self.folder / old["path"]), str(self.folder / target))
                    _prune(self.folder, (self.folder / old["path"]).parent)
                self.conn.execute("UPDATE book_store SET path = ? WHERE uuid = ?", (target, book_uuid))
        self.conn.commit()

    def delete_book(self, book_uuid: str) -> None:
        path = self._path(book_uuid)
        self.conn.execute("DELETE FROM book_store_files WHERE uuid = ?", (book_uuid,))
        self.conn.execute("DELETE FROM book_store WHERE uuid = ?", (book_uuid,))
        self.conn.commit()
        target = self.folder / path
        if path and target.is_dir():
            shutil.rmtree(target)
            _prune(self.folder, target.parent)

    def add_format(self, book_uuid: str, data: bytes | BinaryIO, ext: str) -> str:
        fmt = FORMATS.get(ext.lower().lstrip("."))
        if fmt is None:
            raise CalibreError(f"Books are not kept as .{ext} files")
        b = self.book(book_uuid)
        if b is None:
            raise CalibreError("That book is not in the library any more")
        folder = self.folder / b["path"]
        folder.mkdir(parents=True, exist_ok=True)
        for f in b["formats"]:
            if f["format"] == fmt:
                f["path"].unlink(missing_ok=True)
        name = f"{safe_name(b['title'], 80)}.{fmt.lower()}"
        size = uploads.save(data, folder / name)
        self.record_file(book_uuid, fmt, name, size)
        return fmt

    def record_file(self, book_uuid: str, fmt: str, name: str, size: int) -> None:
        self.conn.execute("INSERT INTO book_store_files (uuid, format, file, size) VALUES (?, ?, ?, ?) ON CONFLICT(uuid, format) DO UPDATE SET "
                          "file = excluded.file, size = excluded.size", (book_uuid, fmt, name, size))
        self.conn.execute("UPDATE book_store SET last_modified = ? WHERE uuid = ?", (_now(), book_uuid))
        self.conn.commit()

    def remove_format(self, book_uuid: str, fmt: str) -> None:
        b = self.book(book_uuid)
        for f in (b or {}).get("formats", []):
            if f["format"] == fmt.upper():
                f["path"].unlink(missing_ok=True)
        self.conn.execute("DELETE FROM book_store_files WHERE uuid = ? AND format = ?", (book_uuid, fmt.upper()))
        self.conn.commit()

    def set_cover(self, book_uuid: str, jpeg: bytes | None) -> None:
        path = self.folder / self._path(book_uuid) / "cover.jpg"
        if jpeg:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(jpeg)
        else:
            path.unlink(missing_ok=True)
        self.conn.execute("UPDATE book_store SET has_cover = ?, last_modified = ? WHERE uuid = ?", (1 if jpeg else 0, _now(), book_uuid))
        self.conn.commit()

    def write_opf(self, book_uuid: str) -> None:
        """No metadata.opf: the index is Curodav's own."""


def _prune(top: Path, folder: Path) -> None:
    while folder != top and top in folder.parents and folder.is_dir():
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def follow(conn: sqlite3.Connection, old: str, new: str) -> None:
    """A book's folder (or a folder holding books) moved or renamed in the explorer: the index follows it. Paths are tree paths."""
    prefix = "Collections/Books/"
    old, new = old.strip("/"), new.strip("/")
    if not (old.startswith(prefix) and new.startswith(prefix)) or not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'book_store'").fetchone():
        return
    a, b = old[len(prefix):], new[len(prefix):]
    for (book_uuid, path) in conn.execute("SELECT uuid, path FROM book_store").fetchall():
        if path == a or path.startswith(a + "/"):
            conn.execute("UPDATE book_store SET path = ? WHERE uuid = ?", (b + path[len(a):], book_uuid))
        else:  # a single file of a book renamed or moved within its folder
            for (fmt, name) in conn.execute("SELECT format, file FROM book_store_files WHERE uuid = ?", (book_uuid,)).fetchall():
                if f"{path}/{name}" == a and b.rsplit("/", 1)[0] == path:
                    conn.execute("UPDATE book_store_files SET file = ? WHERE uuid = ? AND format = ?", (b.rsplit("/", 1)[1], book_uuid, fmt))
    conn.commit()


def files_by_path(conn: sqlite3.Connection, folder: str) -> dict[str, str]:
    """The stored book files under a tree folder, by tree path, with the entry each belongs to (so the explorer opens the reader)."""
    if not in_use(conn):
        return {}
    prefix = (folder.strip("/") + "/")
    rows = conn.execute("SELECT s.path, f.file, e.citation_uid FROM book_store s JOIN book_store_files f ON f.uuid = s.uuid "
                        "JOIN citation_editions e ON e.calibre_uuid = s.uuid").fetchall()
    out = {}
    for path, name, citation in rows:
        full = f"Collections/Books/{path}/{name}"
        if full.startswith(prefix):
            out[full] = citation
    return out
