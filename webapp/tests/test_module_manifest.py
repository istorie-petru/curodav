"""The module manifest: routers mount behind the module guard, file types follow the switch, and workers run only while their module is on."""

from __future__ import annotations

import sys

from fastapi import APIRouter, FastAPI
from starlette.testclient import TestClient

from src import module_apps, module_workers, modules  # noqa: F401


def test_core_apps_declare_file_types():
    assert {"note", "pdf", "audio", "image"} <= set(modules.FILE_TYPES)
    assert {t.viewer for t in modules.FILE_TYPES.values()} >= {"editor", "pdf", "reader", "image", "audio", "video"}


def test_file_types_follow_the_module_switch(monkeypatch):
    monkeypatch.setattr(modules, "_stored", set())
    monkeypatch.delenv("CC_MODULES", raising=False)
    assert "pdf" not in modules.file_types()
    monkeypatch.setenv("CC_MODULES", "notebook")
    assert "pdf" in modules.file_types() and "audio" not in modules.file_types()


def test_a_declared_router_is_guarded_by_its_module(monkeypatch):
    monkeypatch.setattr(modules, "ROUTES", [])
    monkeypatch.setitem(modules.MODULES, "demo", modules.Module("demo", "Demo", "/settings/demo"))
    router = APIRouter()
    router.get("/demo-page")(lambda: {"ok": True})
    modules.route("demo", lambda: router)
    app = FastAPI()
    modules.mount(app)
    client = TestClient(app)
    monkeypatch.delenv("CC_MODULES", raising=False)
    monkeypatch.setattr(modules, "_stored", set())
    assert client.get("/demo-page").status_code == 404
    monkeypatch.setenv("CC_MODULES", "demo")
    assert client.get("/demo-page").json() == {"ok": True}


def test_worker_runs_only_while_its_module_is_on(monkeypatch):
    monkeypatch.setitem(modules.MODULES, "demo", modules.Module("demo", "Demo", "/settings/demo"))
    monkeypatch.setitem(modules.WORKERS, "demo", modules.Worker("demo", (sys.executable, "-c", "import time; time.sleep(60)")))
    monkeypatch.setattr(modules, "_stored", set())
    monkeypatch.delenv("CC_MODULES", raising=False)
    assert not module_workers.start("demo")
    monkeypatch.setenv("CC_MODULES", "demo")
    try:
        assert module_workers.start("demo") and module_workers.is_running("demo")
        assert not module_workers.start("demo")
        monkeypatch.delenv("CC_MODULES")
        module_workers.sync("demo")
        assert not module_workers.is_running("demo")
    finally:
        module_workers.stop_all()


def test_run_limited_cuts_output_and_kills_slow_commands(tmp_path):
    code, text = module_workers.run_limited([sys.executable, "-c", "print('x' * 500)"], max_output=100, log_path=tmp_path / "log" / "out.txt")
    assert code == 0 and len(text) == 100 and (tmp_path / "log" / "out.txt").read_text() == text
    code, text = module_workers.run_limited([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)
    assert code == -1 and "timed out" in text
