"""The promise: while Curodav moves files, Syncthing is paused, and it is resumed afterwards, also when the move fails. A folder that
lost its files stays paused. Without this a move looks like deletions to every other device (the books lost on 2026-12-08)."""

from __future__ import annotations

import shutil
import urllib.error

import pytest

from src import files_tree, migrations_files, syncthing_hold as sh, syncthing_service


class Syncthing:
    """A Syncthing on this machine: its folders, and whether each is paused at any moment."""

    name, config, live = sh.OWN, None, True

    def __init__(self, **folders) -> None:
        self.rows = [{"id": k, "label": k.title(), "path": str(v), "paused": False} for k, v in folders.items()]
        self.refuses: set[str] = set()

    def folders(self):
        return [dict(f) for f in self.rows]

    def patch(self, folder_id, change):
        if folder_id in self.refuses:
            raise urllib.error.URLError("Syncthing does not answer")
        next(f for f in self.rows if f["id"] == folder_id).update(change)

    def paused(self) -> dict[str, bool]:
        return {f["id"]: f["paused"] for f in self.rows}


@pytest.fixture
def conn(data):
    with data.conn() as c:
        yield c


@pytest.fixture
def shares(data, monkeypatch):
    """Books and Notes are shared with other devices; three books are in the folder."""
    books = data.files / "Collections" / "Books"
    books.mkdir(parents=True, exist_ok=True)
    for n in range(3):
        (books / f"book{n}.pdf").write_bytes(b"x" * 1000)
    made = Syncthing(books=books, notes=data.notes)
    made.books = books
    monkeypatch.setattr(sh, "instances", lambda _conn: [made])
    return made


def _problems(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT title FROM notifications WHERE kind = 'problem'")]


def test_a_shared_folder_is_paused_while_files_move_and_resumed_after(conn, shares):
    with sh.hold(conn, [shares.books], "Books move"):
        assert shares.paused() == {"books": True, "notes": False}
        (shares.books / "book0.pdf").rename(shares.books / "renamed.pdf")
    assert shares.paused() == {"books": False, "notes": False}
    assert sh.held_folders(conn) == {} and _problems(conn) == []


def test_a_move_that_fails_before_anything_moved_resumes_the_folder(conn, shares):
    with pytest.raises(OSError, match="disk full"):
        with sh.hold(conn, [shares.books], "Books move"):
            assert shares.paused()["books"]
            raise OSError("disk full")
    assert shares.paused() == {"books": False, "notes": False} and sh.held_folders(conn) == {}


def test_a_move_that_fails_half_way_keeps_the_folder_paused_and_tells_the_user(conn, shares, tmp_path):
    with pytest.raises(OSError, match="disk full"):
        with sh.hold(conn, [shares.books], "Books move"):
            shutil.move(str(shares.books / "book0.pdf"), str(tmp_path / "book0.pdf"))
            raise OSError("disk full")
    assert shares.paused()["books"], "syncing now would delete the book on every other device"
    assert sh.held_folders(conn)["books"]["kept"] and _problems(conn) == ["Syncing paused: Books"]


def test_when_one_folder_cannot_be_paused_nothing_moves_and_the_others_are_resumed(conn, shares, data):
    shares.refuses = {"notes"}
    moved = []
    with pytest.raises(urllib.error.URLError):
        with sh.hold(conn, [data.files], "Everything moves"):
            moved.append("files")
    assert moved == [], "files never move beside a folder that still syncs"
    assert shares.paused() == {"books": False, "notes": False}
    assert list(sh.held_folders(conn)) == ["notes"] and _problems(conn) == ["Syncing paused: Notes"], "the one that did not answer is the user's to check"


def test_notes_becoming_files_are_written_while_their_folder_is_paused(conn, shares, monkeypatch):
    from src import notes_files

    seen = []
    real = notes_files.sync
    monkeypatch.setattr(notes_files, "sync", lambda *a, **k: seen.append(shares.paused()["notes"]) or real(*a, **k))
    migrations_files.notes_become_files(conn)
    assert seen and all(seen) and shares.paused() == {"books": False, "notes": False}


def test_homes_files_move_into_the_notes_folder_while_it_is_paused(conn, shares, data, monkeypatch):
    monkeypatch.setattr(syncthing_service, "home_folder", lambda _conn: None)
    (data.files / "Home").mkdir()
    (data.files / "Home" / "a.txt").write_text("a", encoding="utf-8")
    seen = []
    real = files_tree._merge
    monkeypatch.setattr(files_tree, "_merge", lambda *a, **k: seen.append(shares.paused()["notes"]) or real(*a, **k))
    files_tree.migrate_home(conn, data.files)
    assert (data.notes / "a.txt").read_text(encoding="utf-8") == "a"
    assert seen and all(seen) and shares.paused() == {"books": False, "notes": False}
