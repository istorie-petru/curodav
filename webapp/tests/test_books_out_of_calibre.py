"""The books leave the Calibre library: their files move into plain Author/Title folders of Collections/Books, indexed by
Curodav under the same uuid, and everything that read Calibre (reader, OPDS, explorer, uploads, Syncthing) reads the store."""

import hashlib

import pytest

from src import book_convert, book_store, calibre_library as cl, db, files_tree, media_books, migrations_files, syncthing_hold, syncthing_service as st
from src.routers import opds

PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"


@pytest.fixture(params=["local", "production"])
def setup(tmp_path, monkeypatch, request):
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    monkeypatch.setenv("CC_DEPLOY_MODE", request.param)  # the tree links the books locally and copies them on a server
    with db.connect(tmp_path / "c.sqlite") as conn:
        media_books.set_library_path(conn, str(tmp_path / "calibre"))
        uid = db.upsert_citation(conn, {"title": "The Dispossessed", "type": "book", "authors": [{"family": "Le Guin", "given": "Ursula K."}]})
        media_books.push(conn, uid)
        edition = db.list_editions(conn, uid)[0]
        media_books.store_file(conn, edition["uid"], PDF, "book.pdf")
        media_books.store_file(conn, edition["uid"], b"PK\x03\x04", "book.epub")
        lib = media_books.library(conn)
        lib.set_cover(edition["calibre_uuid"], b"\xff\xd8\xff cover")
        lone = lib.add_book(cl.BookMeta(title="Only in Calibre", authors=["Ana Blandiana"]))
        lib.add_format(lone, b"PK", "epub")
        (tmp_path / "calibre" / "notes.txt").write_text("mine")
        files_tree.sync(conn)
        pdf = media_books.file_for(conn, edition["uid"], "PDF")[0]
        cache = book_convert.cache_dir(conn)
        cache.mkdir(exist_ok=True)
        stat = pdf.stat()
        (cache / ("ocr-" + hashlib.sha1(f"ocr|{pdf}|{stat.st_size}|{stat.st_mtime_ns}".encode()).hexdigest() + ".pdf")).write_bytes(b"ocr")
        yield conn, tmp_path, uid, edition


def test_the_books_move_into_plain_folders_and_keep_everything_attached(setup):
    conn, tmp_path, uid, edition = setup
    counts = migrations_files.books_leave_calibre(conn)
    assert (counts["books"], counts["files"], counts["covers"], counts["editions"], counts["not_linked"], counts["leftovers"]) == (2, 3, 1, 1, 1, 1)
    books = tmp_path / "files" / "Collections" / "Books"
    folder = books / "Ursula K. Le Guin" / "The Dispossessed"
    assert sorted(p.name for p in folder.iterdir()) == ["The Dispossessed.epub", "The Dispossessed.pdf", "cover.jpg"]
    path, _, mime = media_books.file_for(conn, edition["uid"], "PDF")
    assert path == folder / "The Dispossessed.pdf" and path.read_bytes() == PDF and mime == "application/pdf"
    assert book_convert.ocr_path(conn, path) is not None  # the OCR made for the old file is the new file's
    assert not (tmp_path / "calibre" / "metadata.db").exists() and (tmp_path / "calibre" / "notes.txt").read_text() == "mine"
    assert list((tmp_path / "files" / "System" / "Bin").glob("*/Calibre library/metadata.db"))
    assert not list((tmp_path / "files" / "System" / "Bin").glob("*/Calibre library/*/*/*.pdf"))
    assert not conn.execute("SELECT 1 FROM file_tree WHERE source = 'book-file'").fetchone()
    assert migrations_files.books_leave_calibre(conn)["books"] == 0  # a second run changes nothing
    files_tree.sync(conn)
    assert (folder / "The Dispossessed.centry").is_file() and files_tree.sync(conn)["written"] == 0


def test_without_a_calibre_library_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_FILES_DIR", str(tmp_path / "files"))
    with db.connect(tmp_path / "c.sqlite") as conn:
        assert migrations_files.books_leave_calibre(conn)["books"] == 0 and not book_store.in_use(conn)


def test_after_the_move_uploads_opds_and_the_explorer_use_the_store(setup):
    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    other = db.upsert_citation(conn, {"title": "Lathe of Heaven", "type": "book", "authors": [{"family": "Le Guin", "given": "Ursula K."}]})
    media_books.push(conn, other)
    assert not (tmp_path / "files" / "Collections" / "Books" / "Ursula K. Le Guin" / "Lathe of Heaven").exists()  # no folder without a file
    ed = db.save_edition(conn, other, {})
    assert media_books.store_file(conn, ed, PDF, "x.pdf") is None
    assert (tmp_path / "files" / "Collections" / "Books" / "Ursula K. Le Guin" / "Lathe of Heaven" / "Lathe of Heaven.pdf").read_bytes() == PDF
    assert "Lathe of Heaven" in opds.recent(conn=conn).body.decode()
    assert book_store.files_by_path(conn, "Collections/Books/Ursula K. Le Guin")["Collections/Books/Ursula K. Le Guin/Lathe of Heaven/Lathe of Heaven.pdf"] == other


def test_a_book_folder_moved_in_the_explorer_is_followed(setup):
    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    books = tmp_path / "files" / "Collections" / "Books"
    (books / "Classics").mkdir()
    (books / "Ursula K. Le Guin" / "The Dispossessed").rename(books / "Classics" / "The Dispossessed")
    files_tree.follow(conn, "Collections/Books/Ursula K. Le Guin/The Dispossessed", "Collections/Books/Classics/The Dispossessed")
    assert media_books.file_for(conn, edition["uid"], "PDF")[0] == books / "Classics" / "The Dispossessed" / "The Dispossessed.pdf"


def test_a_book_moved_or_renamed_outside_curodav_is_found_again(setup):
    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    books = tmp_path / "files" / "Collections" / "Books"
    (books / "Shelf").mkdir()
    (books / "Ursula K. Le Guin" / "The Dispossessed").rename(books / "Shelf" / "Dispossessed")  # as Syncthing or a file manager would
    assert media_books.file_for(conn, edition["uid"], "PDF")[0] == books / "Shelf" / "Dispossessed" / "The Dispossessed.pdf"
    (books / "Shelf" / "Dispossessed" / "The Dispossessed.epub").rename(books / "Shelf" / "Dispossessed" / "Le Guin.epub")
    assert media_books.file_for(conn, edition["uid"], "EPUB")[0].name == "Le Guin.epub"


def test_syncthing_brings_the_books_folder_once_the_books_left_calibre(setup, monkeypatch):
    conn, tmp_path, uid, edition = setup
    db_path = tmp_path / "c.sqlite"
    assert st.target(db_path, "calibre") == tmp_path / "libraries" / "Calibre"
    migrations_files.books_leave_calibre(conn)
    assert st.target(db_path, "calibre") == tmp_path / "files" / "Collections" / "Books" and st.TARGETS["calibre"][0] == "Books"


def test_plack_sees_the_files_on_the_disk_not_a_stale_format_list(setup):
    """The phone's Read button follows the format list: a list naming a file that is gone made Read fail, and a list missing a
    file that is there hid Read. Both now follow the disk, and the stored list is written back."""
    from src import api_media

    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    conn.execute("UPDATE citation_editions SET calibre_formats = 'AZW3,MOBI' WHERE uid = ?", (edition["uid"],))  # as left by Calibre
    conn.commit()
    item = next(i for i in api_media.catalogue(conn)["items"] if i["uid"] == uid)
    assert sorted(f["format"] for f in item["files"]) == ["EPUB", "PDF"]
    assert db.get_edition(conn, edition["uid"])["calibre_formats"] == "EPUB,PDF"
    assert api_media.book_file(conn, uid, edition["uid"], "EPUB")[0].name == "The Dispossessed.epub"
    with pytest.raises(api_media.EditError):
        api_media.book_file(conn, uid, edition["uid"], "AZW3")


def test_a_book_moved_outside_curodav_keeps_its_read_button(setup):
    from src import api_media

    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    books = tmp_path / "files" / "Collections" / "Books"
    (books / "Ursula K. Le Guin" / "The Dispossessed").rename(books / "Dispossessed")
    item = next(i for i in api_media.catalogue(conn)["items"] if i["uid"] == uid)
    assert sorted(f["format"] for f in item["files"]) == ["EPUB", "PDF"]
    assert api_media.book_file(conn, uid, edition["uid"], "PDF")[0] == books / "Dispossessed" / "The Dispossessed.pdf"


def test_a_file_that_arrives_in_a_books_folder_joins_the_book(setup):
    from src import api_media

    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    folder = tmp_path / "files" / "Collections" / "Books" / "Ursula K. Le Guin" / "The Dispossessed"
    (folder / "From my computer.azw3").write_bytes(b"azw3")  # as Syncthing would bring it
    (folder / "notes.txt").write_text("not a book")
    item = next(i for i in api_media.catalogue(conn)["items"] if i["uid"] == uid)
    assert sorted(f["format"] for f in item["files"]) == ["AZW3", "EPUB", "PDF"]
    assert api_media.book_file(conn, uid, edition["uid"], "AZW3")[0].name == "From my computer.azw3"


def test_the_migration_writes_the_format_lists_again(setup):
    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    conn.execute("UPDATE citation_editions SET calibre_formats = '' WHERE uid = ?", (edition["uid"],))
    conn.commit()
    migrations_files.book_formats_follow_files(conn)
    assert db.get_edition(conn, edition["uid"])["calibre_formats"] == "EPUB,PDF"


def test_plack_delete_puts_the_book_folder_in_the_bin(setup):
    """Deleting in Plack (István 2026-12-17): the entry goes, its Author/Title folder goes to the bin, where it can be put back."""
    from src import explorer_files, plack_web

    conn, tmp_path, uid, edition = setup
    migrations_files.books_leave_calibre(conn)
    folder = media_books.file_for(conn, edition["uid"], "PDF")[0].parent
    assert folder.is_dir()
    assert plack_web.delete(conn, uid)["binned"] == 1
    assert db.get_citation_raw(conn, uid) is None and not folder.exists()
    binned = [p for p in explorer_files.bin_dir(conn).rglob("*.pdf")]
    assert [p.name for p in binned] == ["The Dispossessed.pdf"]


class Folders:
    """One Syncthing folder, seen the way syncthing_hold.py sees it."""
    def __init__(self, folders):
        self.name, self.config, self.live, self._folders, self.changes = "curodav", None, True, folders, []

    def folders(self):
        return [dict(f) for f in self._folders]

    def patch(self, folder_id, change):
        self.changes.append((folder_id, change))


def test_books_leaving_calibre_repoint_the_folder_that_synced_them(setup, monkeypatch):
    conn, tmp_path, uid, edition = setup
    media_books.file_for(conn, edition["uid"], "PDF")[0].write_bytes(PDF + b"%" * 100_000)  # a book weighs more than the note left behind
    fake = Folders([{"id": "calibre", "label": "Books", "path": str(tmp_path / "calibre")}])
    monkeypatch.setattr(syncthing_hold, "instances", lambda c: [fake])
    migrations_files.books_leave_calibre(conn)
    books = (tmp_path / "files" / "Collections" / "Books").resolve()
    assert fake.changes == [("calibre", {"paused": True}), ("calibre", {"path": str(books)}), ("calibre", {"paused": False})]
