"""Shared pytest setup: orders core tests first and provides the clock fixture."""

import shutil
from datetime import date, datetime, time, timezone

import pytest

from src import clock, db


@pytest.fixture(autouse=True)
def _core_apps_on(monkeypatch):
    """Notebook, Library and Finance are modules that a new database starts without; the tests use them, so they are forced on.
    A test that sets CC_MODULES itself replaces this."""
    monkeypatch.setenv("CC_MODULES", "notebook,library,finance")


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
