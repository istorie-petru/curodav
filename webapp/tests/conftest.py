"""Shared pytest setup: orders core tests first and provides the clock fixture."""

import shutil
import sqlite3
from datetime import date, datetime, time, timezone

import pytest

from src import api_contract, clock, db


def _folders(here: str) -> set[str]:
    import os

    return {os.path.relpath(os.path.join(root, d), here) for root, dirs, _files in os.walk(here) for d in dirs}


@pytest.fixture(autouse=True, scope="session")
def _template_database(tmp_path_factory):
    """A new database is made once per test process and copied after that: running every migration took about a tenth of a
    second for each of the thousands of tests that start from an empty database (the whole suite ran a third longer). The
    folders the migrations make beside a new database are made again beside each copy. An existing database, a legacy one a test
    builds by hand, and any test that replaces the migrations still go through the real ones."""
    import os

    from src import migrations, modules
    from src.db import core

    real = core.init_schema
    place = tmp_path_factory.mktemp("template")
    template = place / "new.sqlite"
    folders: list[str] = []  # made beside the template by its migrations, relative to it
    as_shipped = (migrations.pending, migrations.run, list(migrations.MIGRATIONS), list(modules.MIGRATIONS))

    def untouched() -> bool:
        return (migrations.pending, migrations.run, list(migrations.MIGRATIONS), list(modules.MIGRATIONS)) == as_shipped

    def make() -> None:
        """The template, made in a folder of its own so that what its migrations make beside it is known."""
        from src import perf

        made = sqlite3.connect(template, check_same_thread=False, factory=perf.TimedConnection)  # as db.connect opens one
        made.row_factory = sqlite3.Row
        made.execute("PRAGMA foreign_keys = ON")
        made.execute("PRAGMA journal_mode = WAL")
        try:
            real(made)
            made.commit()
        finally:
            made.close()
        folders.extend(sorted(_folders(str(place))))

    def init_schema(conn: sqlite3.Connection) -> None:
        empty = conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None
        path = conn.execute("PRAGMA database_list").fetchone()[2]
        if not (empty and path and untouched()):
            real(conn)
            return
        with sqlite3.connect(template) as made:
            made.backup(conn)
        from src import files_tree

        tree = str(files_tree.root_for(conn))  # CC_FILES_DIR when a test sets it, else files/ beside the database
        for folder in folders:
            inside = folder == "files" or folder.startswith("files" + os.sep)
            os.makedirs(os.path.join(tree, folder[len("files") + 1:]) if inside else os.path.join(os.path.dirname(path), folder), exist_ok=True)

    # Made before any test runs, with the settings every test starts from, so no test's own changes end up in it.
    held = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith(("CC_", "CURODAV_"))}
    os.environ.update({"CC_MODULES": "notebook,library,finance,pineart", "CC_RESTIC_BIN": "", "CC_MACHINE_SYNCTHING": "off"})
    try:
        make()
    finally:
        for k in [k for k in os.environ if k.startswith(("CC_", "CURODAV_"))]:
            del os.environ[k]
        os.environ.update(held)
    core.init_schema = init_schema
    yield
    core.init_schema = real


@pytest.fixture(autouse=True)
def _core_apps_on(monkeypatch):
    """Notebook, Library and Finance are modules that a new database starts without; the tests use them, so they are forced on.
    A test that sets CC_MODULES itself replaces this."""
    monkeypatch.setenv("CC_MODULES", "notebook,library,finance,pineart")


@pytest.fixture(autouse=True)
def _api_answers_checked(monkeypatch):
    """Every /api/v1 answer in the tests must be exactly what its route promises (src/api_contract.py)."""
    monkeypatch.setenv(api_contract.STRICT, "1")


@pytest.fixture(autouse=True)
def _no_restic(monkeypatch):
    """The app starts differences-only backups by itself where restic is installed; only their own tests want that."""
    monkeypatch.setenv("CC_RESTIC_BIN", "")


def pytest_collection_modifyitems(items):
    """Core tests (the rules) run before everything else."""
    items.sort(key=lambda item: 0 if item.get_closest_marker("core") else 1)


@pytest.fixture(autouse=True)
def _clock_back():
    """A test that pins src.clock without a fixture never leaves the next tests in its day."""
    yield
    clock.set_override(None)


@pytest.fixture
def frozen_today():
    """Pin src.clock to a given date for one test: `frozen_today(date(2026, 10, 9))`."""

    def freeze(day: date) -> None:
        clock.set_override(datetime.combine(day, time(12, 0), tzinfo=timezone.utc))

    yield freeze
    clock.set_override(None)


@pytest.fixture
def local_today():
    """Pin src.clock to the machine's own calendar day, for tests that seed data with date.today()."""
    clock.set_override(datetime.combine(date.today(), time(12, 0), tzinfo=timezone.utc))
    yield
    clock.set_override(None)


def pytest_sessionfinish(session, exitstatus):
    """A green run leaves nothing in the temp folder (each test's database is megabytes); a red one keeps the failed tests' folders."""
    if exitstatus == 0:
        base = session.config._tmp_path_factory.getbasetemp() if hasattr(session.config, "_tmp_path_factory") else None
        if base is not None:
            shutil.rmtree(base, ignore_errors=True)


@pytest.fixture(autouse=True)
def _no_machine_syncthing(monkeypatch):
    """Moves in tests never ask the developer's own desktop Syncthing about its folders (syncthing_hold.py)."""
    monkeypatch.setenv("CC_MACHINE_SYNCTHING", "off")


@pytest.fixture(autouse=True)
def _no_texign_worker(monkeypatch):
    """An app started with every module on must not spawn the real build worker; jobs are run by the test itself."""
    from src import modules

    monkeypatch.delitem(modules.WORKERS, "texign", raising=False)
    monkeypatch.delitem(modules.WORKERS, "captures", raising=False)  # Captures' own worker: its tests run it in-process (tests/captures_helpers.py)


@pytest.fixture(autouse=True)
def _no_timing_flusher(monkeypatch):
    """The timing-stats thread flushes once more after an app stops, which could land on a test folder already being
    removed and make a later test fail at random. Tests flush by hand (test_perf.py)."""
    import threading

    from src import perf

    monkeypatch.setattr(perf, "start_flusher", lambda _db_path: threading.Event())


@pytest.fixture(autouse=True)
def _no_music_fill_thread(monkeypatch):
    """Sound fills in country, language and Latin letters in a background thread that asks MusicBrainz; tests run it by hand."""
    from src import music_fill

    monkeypatch.setattr(music_fill, "AUTO", False)
