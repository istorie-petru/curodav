"""The log helper keeps lines at four levels for the live view and never shows a secret."""

import sys
import threading
from pathlib import Path

from src import log, module_workers, modules

WEBAPP = Path(__file__).resolve().parents[1]


def test_the_log_view_filters_by_level():
    logger = log.get_logger("tests.levels")
    start = log.entries("all")[-1]["id"] if log.entries("all") else 0
    logger.debug("quiet detail")
    logger.info("something happened")
    logger.warning("careful")
    logger.error("it broke")
    messages = lambda level: [e["message"] for e in log.entries(level, after=start)]
    assert messages("all") == ["quiet detail", "something happened", "careful", "it broke"]
    assert messages("important") == ["something happened"]
    assert messages("warnings") == ["careful"]
    assert messages("errors") == ["it broke"]


def test_a_secret_in_a_log_line_is_hidden():
    logger = log.get_logger("tests.secrets")
    start = log.entries("all")[-1]["id"]
    logger.info("login with password=hunter2 and token: abc123")
    shown = log.entries("all", after=start)[0]["message"]
    assert "hunter2" not in shown and "abc123" not in shown


def test_entries_report_only_what_is_new():
    logger = log.get_logger("tests.after")
    logger.info("first")
    seen = log.entries("all")[-1]["id"]
    logger.info("second")
    assert [e["message"] for e in log.entries("all", after=seen)] == ["second"]


def test_a_workers_lines_reach_curodavs_own_log(monkeypatch):
    """A worker writes JSON lines to stderr; anything else it prints only shows in the full log."""
    monkeypatch.setitem(modules.MODULES, "demo", modules.Module("demo", "Demo", "/settings/demo"))
    code = "import sys; from src import log; log.get_logger('demo.api').warning('no answer, token=abc'); print('a stray line', file=sys.stderr)"
    monkeypatch.setitem(modules.WORKERS, "demo", modules.Worker("demo", (sys.executable, "-c", code), cwd=str(WEBAPP)))
    monkeypatch.setenv("CC_MODULES", "demo")
    start = log.get_logger("tests.worker").info("now") or log.entries("all")[-1]["id"]
    assert module_workers.start("demo")
    try:
        module_workers._running["demo"].wait(timeout=20)
        for thread in threading.enumerate():
            if thread.name == "log-demo":
                thread.join(timeout=5)
    finally:
        module_workers.stop_all()
    shown = [(e["level"], e["component"], e["message"]) for e in log.entries("all", after=start) if e["component"].startswith(("demo", "worker."))]
    assert shown == [("warning", "demo.api", "no answer, token=[hidden]"), ("debug", "worker.demo", "a stray line")]
