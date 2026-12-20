"""Migrations that move things into the file tree: notes become their own Markdown files."""

from __future__ import annotations

import sqlite3

from . import files_tree


def notes_become_files(conn: sqlite3.Connection) -> None:
    """The read-only copies sync wrote of each note go; each note is then written once as its own file in Collections/Notes."""
    from . import migrations

    root = files_tree.root_for(conn)
    if root is None or migrations.DRY_RUN:
        return
    files_tree._schema(conn)
    from . import modules, notes_files, syncthing_hold

    with syncthing_hold.hold(conn, [root / "Collections" / "Notes"], "Notes become Markdown files"):  # the copies go and come back as files
        for (rel,) in conn.execute("SELECT path FROM file_tree WHERE source = 'note'").fetchall():
            path = files_tree.safe_join(root, rel)
            if path is not None and (path.is_file() or path.is_symlink()):
                files_tree._remove(path)
                files_tree._prune(root, rel)
            conn.execute("DELETE FROM file_tree WHERE path = ?", (rel,))
        conn.execute("DELETE FROM app_meta WHERE key = 'file_tree_signature'")
        conn.commit()
        modules.load_stored(conn)  # migrations run before the app has read which modules are on
        notes_files.sync(conn)


CALIBRE_ONLY = ("metadata.db", "metadata.db-wal", "metadata.db-shm", "metadata_db_prefs_backup.json")


def books_leave_calibre(conn: sqlite3.Connection) -> dict[str, int]:
    """Every book's files move out of the Calibre library into a plain Author/Title folder of Collections/Books, indexed by
    Curodav under the same uuid, so editions, progress, highlights, OCR and conversions stay attached. Calibre's metadata.db and
    its .opf files go to the Bin; anything else left in the old folder stays there. The tree's links or copies of the files go.
    Without a Calibre library nothing changes."""
    import json
    import shutil
    from datetime import datetime, timezone

    from . import book_convert, book_store, calibre_library as cl, explorer_files, media_books, migrations, syncthing_hold

    counts = {"books": 0, "files": 0, "editions": 0, "covers": 0, "tree_copies_removed": 0, "leftovers": 0, "not_linked": 0}
    root = files_tree.root_for(conn)
    if root is None or migrations.DRY_RUN or book_store.in_use(conn):
        return counts
    source = media_books.library_path(conn)
    folder = root / "Collections" / "Books"
    if source is None or not cl.is_library(source) or source.resolve() == folder.resolve():
        return counts  # no Calibre library: books stay as they are kept now
    store = book_store.Store(conn, folder)
    moved: dict[str, list[int]] = {}  # calibre uuid -> sizes of the files it brought
    with syncthing_hold.hold(conn, [source, folder], "Books leave the Calibre library") as held:
        held.moved(source, folder)  # a Syncthing folder that synced the Calibre library syncs Collections/Books, so no device sees deletions
        lib = cl.Library(source)
        for b in lib.books():
            if b["uuid"] in store.uuids():
                continue
            rel = store.free_path(book_store.plain_path(b["title"], b["authors"]))
            dest = folder / rel
            dest.mkdir(parents=True, exist_ok=True)
            meta = cl.BookMeta(title=b["title"], authors=b["authors"], author_sorts=b["author_sorts"], pubdate=b["pubdate"], publisher=b["publisher"],
                               isbn=b["isbn"], doi=b["doi"], tags=b["tags"], series=b["series"], series_index=b["series_index"] or 1.0,
                               rating=b["rating"] or 0, comments=b["comments"], languages=b["languages"])
            store.add_book(meta, book_uuid=b["uuid"], path=rel)
            for f in b["formats"]:
                if not f["path"].is_file():
                    continue
                name = f"{cl.safe_name(b['title'], 80)}.{f['format'].lower()}"
                target = dest / name
                book_convert.carry_cache(conn, f["path"], target, lambda: shutil.move(str(f["path"]), str(target)))
                store.record_file(b["uuid"], f["format"], name, target.stat().st_size)
                moved.setdefault(b["uuid"], []).append(target.stat().st_size)
                counts["files"] += 1
            if b["cover"] and b["cover"].is_file():
                shutil.move(str(b["cover"]), str(dest / "cover.jpg"))
                conn.execute("UPDATE book_store SET has_cover = 1 WHERE uuid = ?", (b["uuid"],))
                counts["covers"] += 1
            book_dir = source / b["path"]
            for extra in sorted(book_dir.iterdir()) if book_dir.is_dir() else []:
                if extra.is_file() and extra.name != "metadata.opf" and not (dest / extra.name).exists():
                    shutil.move(str(extra), str(dest / extra.name))  # anything else the book's folder held stays with it
            counts["books"] += 1
        conn.commit()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-calibre"
        bin_dir = files_tree.migrate_bin(root) / stamp / "Calibre library"
        for path in sorted(source.rglob("*")):
            if path.is_file() and (path.name in CALIBRE_ONLY or path.suffix.lower() == ".opf"):
                target = bin_dir / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(target))
        if bin_dir.is_dir():
            (bin_dir.parent / explorer_files.ORIGIN).write_text("Home/Calibre library", encoding="utf-8")
        for path in sorted(source.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if path.is_dir():
                try:
                    path.rmdir()
                except OSError:
                    pass
        counts["leftovers"] = sum(1 for p in source.rglob("*") if p.is_file()) if source.is_dir() else 0
    files_tree._schema(conn)
    for rel, uid in conn.execute("SELECT path, uid FROM file_tree WHERE source = 'book-file'").fetchall():
        path = files_tree.safe_join(root, rel)
        sizes = [s for e in conn.execute("SELECT calibre_uuid FROM citation_editions WHERE citation_uid = ?", (uid,)) for s in moved.get(e[0], [])]
        if path is not None and (path.is_symlink() or (path.is_file() and path.stat().st_size in sizes)):
            path.unlink()
            files_tree._prune(root, rel)
            counts["tree_copies_removed"] += 1
        elif path is not None and path.exists():
            counts["leftovers"] += 1
            continue
        conn.execute("DELETE FROM file_tree WHERE path = ?", (rel,))
    for (rel,) in conn.execute("SELECT path FROM file_tree WHERE source = 'entry' AND path LIKE 'Collections/Books/%'").fetchall():
        path = files_tree.safe_join(root, rel)  # a book's card is written again beside its files, in its own folder
        if path is not None and path.is_file():
            files_tree._remove(path)
            files_tree._prune(root, rel)
        conn.execute("DELETE FROM file_tree WHERE path = ?", (rel,))
    counts["editions"] = conn.execute("SELECT COUNT(*) FROM citation_editions e JOIN book_store s ON s.uuid = e.calibre_uuid").fetchone()[0]
    counts["not_linked"] = conn.execute("SELECT COUNT(*) FROM book_store WHERE uuid NOT IN (SELECT calibre_uuid FROM citation_editions)").fetchone()[0]
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, 'own') ON CONFLICT(key) DO UPDATE SET value = excluded.value", (book_store.META_KEY,))
    conn.execute("INSERT INTO app_meta (key, value) VALUES ('books_store_moved', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (json.dumps(counts),))
    conn.execute("DELETE FROM app_meta WHERE key = 'file_tree_signature'")
    conn.commit()
    return counts


def book_formats_follow_files(conn: sqlite3.Connection) -> None:
    """Each edition's stored format list is read again from the files on the disk: lists written before the books left Calibre
    (or while a synced library's files were still on their way) named files that are not there and missed ones that are."""
    from . import book_store, migrations

    if migrations.DRY_RUN or not book_store.in_use(conn):
        return
    folder = book_store.folder_for(conn)
    if folder is None or not folder.is_dir():
        return
    books = {b["uuid"]: b for b in book_store.Store(conn, folder).books()}
    for uid, book_uuid, stored in conn.execute("SELECT uid, calibre_uuid, calibre_formats FROM citation_editions WHERE calibre_uuid != ''").fetchall():
        book = books.get(book_uuid)
        formats = ",".join(f["format"] for f in book["formats"] if f["path"].is_file()) if book else ""
        if book is not None and formats != (stored or ""):
            conn.execute("UPDATE citation_editions SET calibre_formats = ? WHERE uid = ?", (formats, uid))
    conn.commit()
