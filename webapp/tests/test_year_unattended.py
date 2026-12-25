"""A server left a year without updates keeps working: background jobs that stop are seen, helper processes come back, the
database and the caches are looked after every night, failing outside services are told about, and the phones' contract only grows."""

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import api_contract, clock, db, heartbeat, main, maintenance, module_workers, outside, supervise

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _clean():
    heartbeat.reset()
    outside.reset()
    yield
    heartbeat.reset()
    outside.reset()
    clock.set_override(None)


# ---------------------------------------------------------------- heartbeats and /health

def test_a_job_counts_as_stopped_only_after_three_missed_passes_and_ten_minutes():
    heartbeat.beat("reminders", 60)
    start = time.monotonic()
    assert heartbeat.stopped(start + 599) == []
    assert heartbeat.stopped(start + 601) == ["reminders"]
    heartbeat.beat("feeds", 600)
    assert "feeds" not in heartbeat.stopped(time.monotonic() + 1700)
    assert "feeds" in heartbeat.stopped(time.monotonic() + 1900)


def test_a_job_ended_on_purpose_is_not_a_stopped_one():
    heartbeat.beat("syncthing", 60)
    heartbeat.forget("syncthing")
    assert heartbeat.stopped(time.monotonic() + 10_000) == []


def test_deep_health_lists_the_jobs_and_answers_503_while_one_has_stopped(tmp_path, monkeypatch):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "cache.sqlite"))
    with TestClient(main.create_app()) as client:
        assert client.get("/health").json()["status"] == "ok"
        heartbeat.reset()
        heartbeat.beat("backups", 60)
        ok = client.get("/health?deep=1")
        assert ok.status_code == 200 and ok.json()["jobs"]["backups"]["stopped"] is False
        with heartbeat._lock:
            heartbeat._beats["backups"] = (time.monotonic() - 3600, 60.0)
        late = client.get("/health?deep=1")
        assert late.status_code == 503 and late.json()["stopped"] == ["backups"]
        assert client.get("/health").status_code == 200  # the plain check (update's health check) is not changed by it


def test_every_background_loop_beats():
    src = ROOT / "src"
    for name, job in (("reminders.py", "reminders"), ("auto_backups.py", "backups"), ("files_tree.py", "files tree"),
                      ("syncthing_service.py", "syncthing"), ("feeds.py", "feeds"), ("maintenance.py", "nightly care")):
        assert f'heartbeat.beat("{job}"' in (src / name).read_text(encoding="utf-8"), name


def test_background_loops_do_not_set_the_schema_up_again_on_every_pass():
    """A full schema check takes a write lock; done every minute by every loop (and every second by the Texign worker) it made
    the jobs and requests of a busy moment fail with 'database is locked' (found by the time-travel soak)."""
    src = ROOT / "src"
    for name in ("reminders.py", "syncthing_service.py", "feeds.py", "perf.py", "music_fill.py", "texign/worker.py"):
        text = (src / name).read_text(encoding="utf-8")
        loop = text[text.index("while "):]
        assert "db.connect(db_path)" not in loop and "db.connect(Path(db_path))" not in loop, name
        assert "reuse_schema=True" in loop, name


# ---------------------------------------------------------------- restarts and logs

def test_backoff_waits_longer_after_each_failure_up_to_an_hour_and_resets_on_success():
    b = supervise.Backoff()
    assert b.ready(0)
    assert b.failed(0) == 1 and not b.ready(59) and b.ready(60)
    b.failed(60)
    assert not b.ready(60 + 119) and b.ready(60 + 120)
    for _ in range(20):
        b.failed(1000)
    assert b.ready(1000 + 3600)
    b.succeeded()
    assert b.ready(0) and b.failures == 0


def test_a_long_log_keeps_its_newest_half_in_a_second_file_and_starts_empty(tmp_path):
    log = tmp_path / "syncthing.log"
    log.write_bytes(b"".join(f"line {i}\n".encode() for i in range(5000)))
    assert supervise.cap_log(log, max_bytes=10_000)
    assert log.stat().st_size == 0
    kept = (tmp_path / "syncthing.log.1").read_bytes()
    assert kept.endswith(b"line 4999\n") and kept.startswith(b"line ") and len(kept) <= 5_000
    assert not supervise.cap_log(log, max_bytes=10_000)


def test_a_service_that_died_by_itself_is_started_again_and_the_bell_says_so_after_three_failures(tmp_path, monkeypatch):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path):
        pass
    (tmp_path / "services.toml").write_text('[nap]\ntitle = "Nap"\ncommand = ["sleep", "30"]\n', encoding="utf-8")
    monkeypatch.setattr(supervise, "FIRST_WAIT", 0.0)
    module_workers._backoffs.clear()
    try:
        assert module_workers.start_service(db_path, "nap")
        module_workers._services["nap"].kill()
        module_workers._services["nap"].wait()
        module_workers.supervise_all(db_path)
        assert module_workers.service_running("nap")
        # a command that cannot start: three failed tries, then one problem in the bell
        (tmp_path / "services.toml").write_text('[nap]\ntitle = "Nap"\ncommand = ["/nonexistent/nap"]\n', encoding="utf-8")
        module_workers._services["nap"].kill()
        module_workers._services["nap"].wait()
        module_workers._backoffs["service:nap"] = supervise.Backoff(first=0.0)
        for _ in range(4):
            module_workers.supervise_all(db_path)
        with db.connect(db_path) as conn:
            titles = [r["title"] for r in conn.execute("SELECT title FROM notifications WHERE kind = 'problem'")]
        assert titles == ["Nap stopped and does not start again"]
    finally:
        module_workers.stop_all_services()
        module_workers._backoffs.clear()


def test_a_service_stopped_on_purpose_is_left_alone(tmp_path):
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path):
        pass
    (tmp_path / "services.toml").write_text('[nap]\ncommand = ["sleep", "30"]\n', encoding="utf-8")
    assert module_workers.start_service(db_path, "nap")
    module_workers.stop_service("nap")
    module_workers.supervise_all(db_path)
    assert not module_workers.service_running("nap")


def test_syncthing_that_should_run_but_stopped_is_started_again(tmp_path, monkeypatch):
    from src import syncthing_service

    db_path = tmp_path / "cache.sqlite"
    started = []
    monkeypatch.setattr(syncthing_service, "binary", lambda: "/usr/bin/syncthing")
    monkeypatch.setattr(syncthing_service, "start", lambda conn, path: started.append(path))
    monkeypatch.setattr(syncthing_service, "_restarts", supervise.Backoff())
    with db.connect(db_path) as conn:
        syncthing_service._bring_back(conn, db_path)
        assert started == []  # not wanted: switched off by the user
        db.set_app_meta(conn, syncthing_service.ON_META, "1")
        syncthing_service._bring_back(conn, db_path)
    assert started == [db_path]


# ---------------------------------------------------------------- nightly care

def test_the_nightly_care_is_due_once_a_day_from_four_and_at_once_after_a_missed_night():
    today = date(2027, 12, 31)
    assert not maintenance.due("2027-12-30", today, 3)
    assert maintenance.due("2027-12-30", today, 4)
    assert not maintenance.due("2027-12-31", today, 23)
    assert maintenance.due("2027-12-20", today, 1)  # a server switched off at night still gets it
    assert maintenance.due("", today, 0)


def test_the_database_is_optimized_and_compacted_when_a_fifth_of_it_is_empty(tmp_path, monkeypatch):
    path = tmp_path / "x.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t (v BLOB)")
    conn.executemany("INSERT INTO t VALUES (?)", [(os.urandom(4000),) for _ in range(6000)])
    conn.commit()
    conn.execute("DELETE FROM t WHERE rowid % 2 = 0")
    conn.commit()
    before = path.stat().st_size
    assert "vacuum" not in maintenance.care_database(conn, path, vacuum_due=False)
    done = maintenance.care_database(conn, path, vacuum_due=True)
    assert done["vacuum"] and path.stat().st_size < before * 0.7
    assert (tmp_path / "x.sqlite-wal").stat().st_size == 0
    conn.close()


def test_the_night_tops_up_recurring_events_and_remembers_it_ran(tmp_path, monkeypatch):
    db_path = tmp_path / "cache.sqlite"
    calls = []
    from src import event_series

    monkeypatch.setattr(event_series, "ensure_horizon", lambda conn, today=None: calls.append(today) or 0)
    with db.connect(db_path):
        pass
    maintenance.night(db_path, date(2027, 6, 1))
    assert calls == [date(2027, 6, 1)]
    with db.connect(db_path) as conn:
        assert db.get_app_meta(conn, maintenance.LAST_NIGHT_KEY) == "2027-06-01"
        assert db.get_app_meta(conn, maintenance.LAST_VACUUM_KEY) == "2027-06-01"


def test_a_failing_step_does_not_stop_the_others(tmp_path, monkeypatch):
    db_path = tmp_path / "cache.sqlite"
    from src import event_series

    def broken(conn, today=None):
        raise RuntimeError("a series that cannot be read")

    monkeypatch.setattr(event_series, "ensure_horizon", broken)
    with db.connect(db_path):
        pass
    maintenance.night(db_path, date(2027, 6, 1))
    with db.connect(db_path) as conn:
        assert db.get_app_meta(conn, maintenance.LAST_NIGHT_KEY) == "2027-06-01"


def test_upload_leftovers_older_than_a_day_go(tmp_path):
    old, new = tmp_path / "tmpabc", tmp_path / "x.part"
    old.write_bytes(b"x")
    new.write_bytes(b"y")
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    assert maintenance.sweep_uploads(tmp_path) == 1
    assert not old.exists() and new.exists()


def test_the_conversions_cache_keeps_the_newest_files_under_its_limit(tmp_path):
    for i in range(5):
        f = tmp_path / f"{i}.epub"
        f.write_bytes(b"x" * 1000)
        os.utime(f, (1_000_000 + i, 1_000_000 + i))
    assert maintenance.trim_cache(tmp_path, most=2500) == 3000
    assert sorted(p.name for p in tmp_path.iterdir()) == ["3.epub", "4.epub"]


def test_an_app_workers_database_gets_the_same_care(tmp_path, monkeypatch):
    from src.apps.kit import store

    path = tmp_path / "captures.sqlite"
    conn = store.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(maintenance, "TICK_SECONDS", 0.01)
    clock.set_override(datetime(2027, 6, 2, 5, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(maintenance.clock, "local_hour", lambda: 5)
    stop = maintenance.start_database_care(path, store.connect)
    try:
        clock.set_override(datetime(2027, 6, 3, 5, 0, tzinfo=timezone.utc))
        for _ in range(100):
            time.sleep(0.05)
            c = store.connect(path)
            row = c.execute("SELECT value FROM app_meta WHERE key = ?", (maintenance.LAST_NIGHT_KEY,)).fetchone()
            c.close()
            if row:
                break
        assert row and row[0] == clock.today().isoformat()
    finally:
        stop.set()


# ---------------------------------------------------------------- outside services

def test_a_service_failing_for_a_week_is_told_about_once(tmp_path):
    outside.bind(tmp_path)
    clock.set_override(datetime(2027, 3, 1, tzinfo=timezone.utc))
    outside.record("https://api.themoviedb.org/3/search/movie?q=x", True)
    clock.set_override(datetime(2027, 3, 2, tzinfo=timezone.utc))
    outside.record("https://api.themoviedb.org/3/search/movie?q=x", False, "HTTP Error 401: Unauthorized")
    assert outside.down(datetime(2027, 3, 8, tzinfo=timezone.utc)) == []
    clock.set_override(datetime(2027, 3, 10, tzinfo=timezone.utc))
    db_path = tmp_path / "cache.sqlite"
    with db.connect(db_path) as conn:
        assert outside.tell(conn) == 1
        assert outside.tell(conn) == 0
        title = conn.execute("SELECT title FROM notifications WHERE kind = 'problem'").fetchone()["title"]
    assert title == "api.themoviedb.org has not answered for 7 days"
    assert json.loads((tmp_path / "outside.json").read_text())["api.themoviedb.org"]["told"] is True
    outside.record("https://api.themoviedb.org/3/x", True)
    assert outside.down(datetime(2027, 4, 1, tzinfo=timezone.utc)) == []


def test_a_missing_item_or_slow_down_is_not_a_service_down():
    assert not outside.counts_as_down(404) and not outside.counts_as_down(429)
    assert outside.counts_as_down(None) and outside.counts_as_down(503) and outside.counts_as_down(401)


def test_nothing_is_written_before_the_app_says_where(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    outside.record("https://openlibrary.org/search.json", False, "timed out")
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- the phones' contract only grows

def _kept_module():
    spec = importlib.util.spec_from_file_location("api_kept", ROOT / "scripts" / "api_kept.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.core
def test_the_api_keeps_every_route_and_answer_field_the_phones_may_use():
    kept_module = _kept_module()
    kept = json.loads((ROOT / "api" / "kept.json").read_text(encoding="utf-8"))
    lost = kept_module.lost(kept, kept_module.summary(api_contract.document()))
    assert not lost, "the API may only grow (scripts/api_kept.py says how to remove on purpose):\n" + "\n".join(lost[:30])


def test_the_kept_list_catches_a_removed_route_a_removed_field_and_a_new_required_body_field():
    m = _kept_module()
    kept = {"routes": ["GET /a", "GET /b"], "answer_fields": {"GET /a": ["x", "y"]}, "body_required": {"Body": ["n"]},
            "removed": {"GET /b": "gone with Plack 1"}}
    now = {"routes": ["GET /a"], "answer_fields": {"GET /a": ["x"]}, "body_required": {"Body": ["n", "m"]}}
    assert m.lost(kept, now) == ["answer field gone: GET /a y", "body field newly required: Body.m (older phones do not send it)"]


# ---------------------------------------------------------------- small memory that must not grow for a year

def test_failed_login_addresses_are_not_kept_once_their_window_has_passed():
    from src import auth

    auth.reset_rate_limits()
    auth._login_attempts["203.0.113.9"] = [time.time() - auth.RATE_LIMIT_WINDOW_SECONDS - 5]
    assert not auth.login_rate_limited("203.0.113.9")
    assert "203.0.113.9" not in auth._login_attempts
    auth.reset_rate_limits()
