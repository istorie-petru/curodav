"""The module back end: each module's own migration series, search providers, module widgets, and the services Curodav runs beside it."""

import sys
import time

from src import db, module_workers, modules


def test_module_migrations_run_once_in_order(tmp_path, monkeypatch):
    calls = []
    with db.connect(tmp_path / "t.db") as conn:
        monkeypatch.setattr(modules, "MIGRATIONS", [])
        modules.migration("demo", "001-table", lambda conn: (calls.append("1"), conn.execute("CREATE TABLE demo_things (x TEXT)")))
        modules.migration("demo", "002-row", lambda conn: (calls.append("2"), conn.execute("INSERT INTO demo_things VALUES ('a')")))
        assert modules.run_migrations(conn) == ["demo:001-table", "demo:002-row"]
        assert modules.run_migrations(conn) == []
        assert calls == ["1", "2"]
        assert conn.execute("SELECT COUNT(*) FROM demo_things").fetchone()[0] == 1


def test_search_providers_answer_only_while_their_module_is_on(monkeypatch):
    monkeypatch.setattr(modules, "SEARCHES", {})
    monkeypatch.setitem(modules.MODULES, "demo", modules.Module("demo", "Demo", "/settings/demo"))
    modules.search_provider("demo", lambda conn, q, limit: [{"title": "Hit " + q, "url": "/demo/1"}])
    monkeypatch.setattr(modules, "_stored", set())
    monkeypatch.delenv("CC_MODULES", raising=False)
    assert modules.search(None, "x") == []
    monkeypatch.setenv("CC_MODULES", "demo")
    assert modules.search(None, "x") == [{"title": "Hit x", "url": "/demo/1", "module": "demo"}]


def test_services_defined_in_the_file_start_stop_and_log(tmp_path, monkeypatch):
    monkeypatch.delenv("CC_SERVICES_FILE", raising=False)
    (tmp_path / "services.toml").write_text(f"""
[sleeper]
title = "Sleeper"
command = ["{sys.executable}", "-c", "print('hello', flush=True); import time; time.sleep(60)"]
""")
    db_path = tmp_path / "t.db"
    try:
        assert list(module_workers.load_services(db_path)) == ["sleeper"]
        assert module_workers.start_service(db_path, "sleeper") and not module_workers.start_service(db_path, "sleeper")
        time.sleep(0.5)
        status = module_workers.services_status(db_path)[0]
        assert status["running"] and "hello" in status["log"]
        module_workers.stop_service("sleeper")
        assert not module_workers.services_status(db_path)[0]["running"]
        assert not module_workers.start_service(db_path, "unknown")
    finally:
        module_workers.stop_all_services()
