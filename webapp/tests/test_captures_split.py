"""The split that moves a server's pictures out of the hub into Captures' own folder (src/apps/captures/split.py), on a throwaway hub
database and files folder: the dry run changes nothing, the real run moves, checks and switches, a failure half way puts everything
back, and --revert undoes a finished split."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from src import captures as hub_captures
from src.apps.captures import split
from tests.captures_helpers import Captures, jpeg_bytes

OLD_SCHEMA = (  # the hub's own tables as 5.6 made them (src/captures.py before the split)
    """CREATE TABLE captures_items (uid TEXT PRIMARY KEY, hash TEXT NOT NULL UNIQUE, path TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
       mime TEXT NOT NULL DEFAULT '', filesize INTEGER NOT NULL DEFAULT 0, width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
       duration REAL NOT NULL DEFAULT 0, taken_at TEXT NOT NULL, taken_day TEXT NOT NULL, added_at TEXT NOT NULL, camera TEXT NOT NULL DEFAULT '',
       lat REAL, lon REAL, place TEXT NOT NULL DEFAULT '', favourite INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
       deleted_at TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'upload')""",
    """CREATE TABLE captures_uploads (id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
       received INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE captures_albums (uid TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
       kind TEXT NOT NULL DEFAULT 'manual', rules TEXT NOT NULL DEFAULT '{}', cover TEXT NOT NULL DEFAULT '', sort TEXT NOT NULL DEFAULT 'newest',
       position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    "CREATE TABLE captures_album_items (album TEXT NOT NULL, item TEXT NOT NULL, added_at TEXT NOT NULL, PRIMARY KEY (album, item))",
    "CREATE TABLE captures_album_excluded (album TEXT NOT NULL, item TEXT NOT NULL, PRIMARY KEY (album, item))",
    "CREATE TABLE captures_album_pins (album TEXT PRIMARY KEY, pinned_at TEXT NOT NULL)",
    "CREATE TABLE captures_looks (uid TEXT PRIMARY KEY, look TEXT NOT NULL)",
    "CREATE TABLE captures_similar_kept (uid TEXT PRIMARY KEY)",
    "CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",  # the hub's own, where a Syncthing hold keeps its note
)


@pytest.fixture
def hub(tmp_path) -> Path:
    """A hub database with two pictures, an album, a pin, a look and an unfinished upload, and their files."""
    db_path = tmp_path / "data" / "cache.sqlite"
    photos = db_path.parent / "libraries" / "Photos"
    cache = db_path.parent / "libraries" / "PhotosCache"
    db_path.parent.mkdir(parents=True)
    conn = sqlite3.connect(db_path)
    for sql in OLD_SCHEMA:
        conn.execute(sql)
    for n, colour in enumerate(("red", "blue"), 1):
        data = jpeg_bytes(colour)
        rel = f"2026/05/IMG_{n}.jpg"
        (photos / rel).parent.mkdir(parents=True, exist_ok=True)
        (photos / rel).write_bytes(data)
        conn.execute("INSERT INTO captures_items (uid, hash, path, kind, mime, filesize, width, height, taken_at, taken_day, added_at, place) "
                     "VALUES (?, ?, ?, 'photo', 'image/jpeg', ?, 120, 80, ?, '2026-05-04', '2026-05-05T00:00:00', 'Bucharest, Romania')",
                     (f"item{n}", hashlib.sha256(data).hexdigest(), rel, len(data), f"2026-05-04T10:2{n}:00"))
        (cache / "480").mkdir(parents=True, exist_ok=True)
        (cache / "480" / f"item{n}.webp").write_bytes(b"small")
    (cache / "uploads").mkdir()
    (cache / "uploads" / "u1.part").write_bytes(b"half")
    conn.execute("INSERT INTO captures_uploads VALUES ('u1', 'x.jpg', 10, 'aa', 4, '2026-05-05', '2026-05-05')")
    conn.execute("INSERT INTO captures_albums (uid, name, created_at, updated_at) VALUES ('alb1', 'Trip', '2026-05-05', '2026-05-05')")
    conn.execute("INSERT INTO captures_album_items VALUES ('alb1', 'item1', '2026-05-05')")
    conn.execute("INSERT INTO captures_album_pins VALUES ('alb1', '2026-05-05')")
    conn.execute("INSERT INTO captures_looks VALUES ('item1', 'abcd')")
    conn.commit()
    conn.close()
    hub_captures.forget()
    return db_path


def _tree(root: Path, files_only: bool = False) -> dict[str, str]:
    """Every file under `root` with its SHA-256; `files_only` leaves out the hub's database (a Syncthing hold notes itself there)."""
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*"))
            if p.is_file() and not (files_only and p.name.startswith("cache.sqlite"))}


def test_the_dry_run_plans_and_checks_and_changes_nothing(hub):
    before = _tree(hub.parent)
    result = split.dry_run(hub, lambda _text: None)
    assert result["ok"], result["problems"]
    assert result["rows"] == result["copied"] and result["rows"]["captures_items"] == 2 and result["rows"]["captures_album_pins"] == 1
    assert result["files"] == 2 and result["missing"] == [] and result["changed"] == []
    targets = [Path(t).relative_to(hub.parent).as_posix() for _, t in result["moves"]]
    assert targets == ["apps/captures/files/admin", "apps/captures/thumbs/480"], "uploads stay behind"
    assert _tree(hub.parent) == before, "nothing on disk changed"
    assert hub_captures.state(hub) == "waiting"


def test_the_split_moves_checks_and_switches(hub, tmp_path):
    report = split.split(hub, tmp_path / "backups", lambda _text: None)
    paths = split.Paths(hub)
    assert report["state"] == "done" and report["rows"]["captures_items"] == 2
    assert not paths.photos.exists() and (paths.files / "2026/05/IMG_1.jpg").is_file()
    assert (paths.thumbs / "480" / "item1.webp").is_file() and (paths.cache / "uploads" / "u1.part").is_file()
    assert list((tmp_path / "backups" / "snapshots").glob("*-split.sqlite.gz")), "the hub's database was backed up first"
    assert json.loads(paths.marker.read_text())["state"] == "done"
    conn = sqlite3.connect(hub)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE captures_items SET favourite = 1")
    conn.close()
    hub_captures.forget()
    assert hub_captures.state(hub) == "app" and hub_captures.folder(hub) == paths.files
    cap = Captures(paths.app)
    browser = cap.signed_in(cap.admin())
    items = browser.get("/api/v1/captures").json()["items"]
    assert sorted(i["uid"] for i in items) == ["item1", "item2"], "the admin sees the moved pictures"
    assert browser.get("/api/v1/captures/item1/file").status_code == 200
    assert browser.get("/api/v1/captures/albums").json()["albums"][0]["name"] == "Trip"
    with pytest.raises(split.SplitError):
        split.split(hub, None, lambda _text: None)


def test_a_failure_half_way_puts_everything_back(hub, monkeypatch):
    before = _tree(hub.parent, files_only=True)
    real = split._rename
    calls = []

    def second_fails(source, target):
        calls.append(source)
        if len(calls) == 2:
            raise OSError("disk gone")
        real(source, target)

    monkeypatch.setattr(split, "_rename", second_fails)
    with pytest.raises(OSError):
        split.split(hub, None, lambda _text: None)
    paths = split.Paths(hub)
    assert (paths.photos / "2026/05/IMG_1.jpg").is_file() and not paths.new_db.exists() and not paths.marker.exists()
    assert {k: v for k, v in _tree(hub.parent, files_only=True).items() if not k.startswith("apps/")} == before
    hub_captures.forget()
    assert hub_captures.state(hub) == "waiting"


def test_revert_undoes_a_finished_split(hub):
    before = _tree(hub.parent, files_only=True)
    split.split(hub, None, lambda _text: None)
    report = split.revert(hub, None, lambda _text: None)
    paths = split.Paths(hub)
    assert report["state"] == "reverted" and (paths.photos / "2026/05/IMG_2.jpg").is_file() and not paths.files.exists()
    assert {k: v for k, v in _tree(hub.parent, files_only=True).items() if not k.startswith("apps/")} == before
    assert (paths.app / report["kept"]).is_file() and not paths.app_db.exists()
    conn = sqlite3.connect(hub)
    conn.execute("UPDATE captures_items SET favourite = 1")  # open again
    conn.close()
    hub_captures.forget()
    assert hub_captures.state(hub) == "waiting"


def test_a_target_that_holds_files_stops_the_split_before_anything_moves(hub):
    paths = split.Paths(hub)
    paths.files.mkdir(parents=True)
    (paths.files / "other.jpg").write_bytes(b"x")
    result = split.dry_run(hub, lambda _text: None)
    assert not result["ok"] and "already holds files" in result["problems"][0]
    with pytest.raises(split.SplitError):
        split.split(hub, None, lambda _text: None)
    assert (paths.photos / "2026/05/IMG_1.jpg").is_file()


def test_the_command_line_dry_run_prints_the_plan(hub, capsys):
    assert split.main(["--dry-run", "--db", str(hub)]) == 0
    out = capsys.readouterr().out
    assert '"captures_items": 2' in out and "apps/captures/files/admin" in out
