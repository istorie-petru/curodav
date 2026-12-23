"""Settings, Logs, Copy all: every kept line as plain text, debug lines and tracebacks included, secrets hidden."""

from __future__ import annotations

from starlette.testclient import TestClient

from src import log, main, perf, release


def test_copy_all_gives_every_line_with_its_traceback(monkeypatch, tmp_path):
    monkeypatch.setenv("CC_DB_PATH", str(tmp_path / "c.sqlite"))
    monkeypatch.setenv("CC_BACKUP_DIR", str(tmp_path / "bk"))
    monkeypatch.setenv("CC_SKIP_AUTH", "1")
    with TestClient(main.create_app()) as client:
        perf.record("request", "GET /copy-all-test", 40)
        logger = log.get_logger("copy_all_test")
        logger.debug("a quiet detail")
        try:
            raise ValueError("boom")
        except ValueError:
            logger.exception("Something failed, token=abc123")
        page = client.get("/settings/logs")
        resp = client.get("/settings/logs/text")
    assert 'id="log-copy-all"' in page.text
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/plain")
    text = resp.text
    assert text.startswith(f"Curodav {release.VERSION}, log copied ")
    assert "DEBUG  copy_all_test\na quiet detail" in text
    assert "ERROR  copy_all_test\nSomething failed, token=[hidden]" in text
    assert "Traceback (most recent call last)" in text and "ValueError: boom" in text
    assert "abc123" not in text
    assert "\n\nTimings, last 7 days (worst first)\n" in text
    assert "GET /copy-all-test  |  request  |  1 calls  |  average 40 ms  |  new  |  slowest 40 ms  |  0 slow" in text
