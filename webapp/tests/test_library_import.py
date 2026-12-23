"""Importing a large library: what arrives by sync is imported in the background, and missing details are looked up on request."""

import time

import pytest

from src import book_details, calibre_library as cl, db, media_books, media_calibre_audit as jobs, media_metadata, music
from src import syncthing_service as st


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.delenv("CC_LIBRARY_PATH", raising=False)
    monkeypatch.setattr(book_details, "PAUSE", 0)
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def test_a_synced_folder_gets_no_new_library_of_its_own(conn, tmp_path):
    folder = st.target(tmp_path / "c.sqlite", "calibre")
    folder.mkdir(parents=True)
    assert media_books.use_synced_library(conn, folder) is None
    assert media_books.library(conn) is None and not list(folder.iterdir())
    cl.create(folder)  # the user's database arrives
    assert media_books.library(conn).folder == folder


def test_a_library_with_books_is_not_replaced_by_the_synced_one(conn, tmp_path):
    assert media_books.set_library_path(conn, str(tmp_path / "mine")) is None
    media_books.library(conn).add_book(cl.BookMeta(title="Kept"))
    assert media_books.use_synced_library(conn, tmp_path / "libraries" / "Calibre") == tmp_path / "mine"
    assert media_books.library_path(conn) == tmp_path / "mine"


def test_a_cover_that_arrives_after_its_book_is_taken(conn, tmp_path):
    media_books.set_library_path(conn, str(tmp_path / "lib"))
    lib = media_books.library(conn)
    book = lib.add_book(cl.BookMeta(title="Late cover", authors=["Ana Pop"]))
    lib.set_cover(book, b"x")
    cover = lib.book(book)["cover"]
    cover.unlink()
    jobs.run_job(conn, "sync_books")
    (c,) = db.list_citations(conn)
    assert jobs.job_state(conn)["state"] == "done" and db.cover_path(conn, c["uid"]) is None
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (20, 30)).save(out, "JPEG")
    cover.write_bytes(out.getvalue())
    jobs.run_job(conn, "sync_books")
    assert db.cover_path(conn, c["uid"]) is not None


def test_missing_authors_come_only_from_a_sure_match_and_books_are_asked_once(conn, monkeypatch):
    sure = db.upsert_citation(conn, {"title": "Dune", "type": "book", "year": "1965"})
    unsure = db.upsert_citation(conn, {"title": "Emma", "type": "book"})
    asked = []

    def search(kind, q, key="", off=frozenset(), google_key=""):
        asked.append(q)
        title = "Dune" if "Dune" in q else "Emma"
        return [media_metadata._candidate(title=f"{title} Messiah", authors=[{"family": "Wrong", "given": ""}]),
                media_metadata._candidate(title=title, year="1965", authors=[{"family": "Herbert", "given": "Frank"}])]

    monkeypatch.setattr(media_metadata, "search", search)
    assert "1 authors added" in book_details.find_missing(conn)
    assert db.get_citation_raw(conn, sure)["authors"][0]["family"] == "Herbert"
    assert db.get_citation_raw(conn, unsure)["authors"] == []  # the same title alone waits for review
    count = len(asked)
    assert book_details.find_missing(conn) == "Nothing is missing" and len(asked) == count


def test_the_lookup_stops_when_the_source_is_down(conn, monkeypatch):
    for n in range(8):
        db.upsert_citation(conn, {"title": f"Book {n}", "type": "book"})

    def down(*a, **k):
        raise media_metadata.LookupError_("down")

    monkeypatch.setattr(media_metadata, "search", down)
    jobs.run_job(conn, "find_missing")
    assert jobs.job_state(conn)["state"] == "failed" and len(book_details.missing(conn)) == 8


def test_a_job_left_running_by_a_restart_can_be_started_again(conn):
    jobs._set_job(conn, "music_scan", "running")
    assert jobs.job_state(conn)["state"] == "failed"


def test_a_scan_that_finds_nothing_leaves_no_trace_in_the_bell(conn, monkeypatch):
    from src import notifications

    results = iter([jobs.QUIET, "2 added, 0 changed, 0 removed"])
    monkeypatch.setattr(jobs, "_run", lambda c, job: next(results))
    jobs.run_job(conn, "music_scan")
    assert notifications.processes(conn) == [] and notifications.summary(conn)["ended"] is None
    assert jobs.job_state(conn)["state"] == "done"
    jobs.run_job(conn, "music_scan")
    assert notifications.summary(conn)["ended"]["message"] == "2 added, 0 changed, 0 removed"


def test_an_unchanged_music_folder_scans_quietly(conn, tmp_path, monkeypatch):
    root = tmp_path / "Music"
    (root / "A").mkdir(parents=True)
    (root / "A" / "01 Song.mp3").write_bytes(b"x")
    monkeypatch.setattr(music, "folder", lambda: root)
    monkeypatch.setattr(music, "reader", lambda: (lambda p: {"title": "Song"}))
    assert jobs._run(conn, "music_scan") != jobs.QUIET
    assert jobs._run(conn, "music_scan") == jobs.QUIET


def test_jobs_asked_for_while_one_runs_follow_it(conn, monkeypatch):
    ran = []

    def run(c, job):
        time.sleep(0.2)
        ran.append(job)

    monkeypatch.setattr(jobs, "_run", lambda c, job: run(c, job) or "")
    assert jobs.start_job(conn, "music_scan")
    assert not jobs.start_job(conn, "check")
    assert jobs.start_job(conn, "sync_books", queue=True) and jobs.start_job(conn, "sync_books", queue=True)
    for _ in range(100):
        if not jobs._active:
            break
        time.sleep(0.05)
    assert ran == ["music_scan", "sync_books"]


@pytest.mark.parametrize("file, expected", [
    ("Queen/Jazz/03 - Mustapha.mp3", ("Queen", "Jazz", 3, "Mustapha")),
    ("Nena/99 Luftballons.mp3", ("Nena", "", 0, "99 Luftballons")),
    ("Air - La femme d'argent.mp3", ("Air", "", 0, "La femme d'argent")),
])
def test_a_file_without_tags_is_named_from_its_folders(conn, tmp_path, file, expected):
    root = tmp_path / "Music"
    (root / file).parent.mkdir(parents=True, exist_ok=True)
    (root / file).write_bytes(b"x")
    seen = []
    music._schema(conn)
    music.scan(conn, root, lambda p: {}, lambda n, total: seen.append((n, total)))
    row = conn.execute("SELECT artist, album, tracknumber, title FROM music_tracks").fetchone()
    assert tuple(row) == expected and seen == [(1, 1)]


def test_the_same_cover_given_twice_stays(conn):
    uid = db.upsert_citation(conn, {"type": "book", "title": "Dune"})
    db.set_cover(conn, uid, b"picture", "custom")
    db.set_cover(conn, uid, b"picture", "custom")
    assert db.cover_path(conn, uid).read_bytes() == b"picture"
