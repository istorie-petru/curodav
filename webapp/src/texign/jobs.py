"""The module's registration, its queue of builds (`texign_jobs`) and what one build does: make the PDF and keep it in Files
beside the spec that made it, under α/Documents/Exports."""

from __future__ import annotations

import io
import json
import re
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .. import i18n, modules
from ..log import get_logger

logger = get_logger(__name__)

MODULE = "texign"
FOLDER = ("Collections/Notes/Documents", "Exports")  # in α (volumes.ROOT), where Home/Documents went in 2026-12
KEPT = 100

modules.register(modules.Module(MODULE, "Documents", "/settings/pdf-engine/documents", icon="file-text",
                                description="Print-ready PDFs from notes and Markdown files: articles, books, covers, themes and checks, built in the background"))


def _schema(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS texign_jobs (id TEXT PRIMARY KEY, spec TEXT NOT NULL, state TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', "
                 "file TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'app', created_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT '')")


def _checks_column(conn) -> None:
    if "checks" not in {r[1] for r in conn.execute("PRAGMA table_info(texign_jobs)")}:
        conn.execute("ALTER TABLE texign_jobs ADD COLUMN checks TEXT NOT NULL DEFAULT ''")


def _stage_column(conn) -> None:
    """The step a running build is on ("pass:1", "biber", "glossary", "index", "pass:3"; "exams:pass:2" in an exam's zip), for the Export window."""
    if "stage" not in {r[1] for r in conn.execute("PRAGMA table_info(texign_jobs)")}:
        conn.execute("ALTER TABLE texign_jobs ADD COLUMN stage TEXT NOT NULL DEFAULT ''")


modules.migration(MODULE, "001_jobs", _schema)
modules.migration(MODULE, "002_checks", _checks_column)
modules.migration(MODULE, "003_stage", _stage_column)
modules.register_worker(modules.Worker(MODULE, (sys.executable, "-m", f"{__package__}.worker"), cwd=str(Path(__file__).resolve().parents[2])))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _job(row) -> dict:
    out = dict(row)
    out["spec"] = json.loads(out["spec"])
    try:
        out["checks"] = json.loads(out.get("checks") or "null")
    except ValueError:
        out["checks"] = None
    return out


def get(conn: sqlite3.Connection, job_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM texign_jobs WHERE id = ?", (job_id,)).fetchone()
    return _job(row) if row else None


def recent(conn: sqlite3.Connection, limit: int = 20) -> list[dict]:
    return [_job(r) for r in conn.execute("SELECT * FROM texign_jobs ORDER BY created_at DESC LIMIT ?", (limit,))]


def add(conn: sqlite3.Connection, spec: dict, source: str = "app") -> dict:
    """Queues a build of a normalized spec and makes sure the worker is there to take it."""
    from .. import module_workers
    from . import checks

    job_id = uuid.uuid4().hex[:12]
    found = checks.run(conn, spec) if "document" not in spec else None
    conn.execute("INSERT INTO texign_jobs (id, spec, state, source, created_at, checks) VALUES (?, ?, 'queued', ?, ?, ?)",
                 (job_id, json.dumps(spec), source, _now(), json.dumps(found)))
    conn.execute("DELETE FROM texign_jobs WHERE state IN ('done', 'failed') AND id NOT IN (SELECT id FROM texign_jobs ORDER BY created_at DESC LIMIT ?)", (KEPT,))
    conn.commit()
    module_workers.start(MODULE)
    return get(conn, job_id)


def fail_interrupted(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE texign_jobs SET state = 'failed', error = 'Interrupted by a restart', finished_at = ? WHERE state = 'running'", (_now(),))
    conn.commit()


def _claim(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute("SELECT id FROM texign_jobs WHERE state = 'queued' ORDER BY created_at LIMIT 1").fetchone()
    if row is None:
        return None
    taken = conn.execute("UPDATE texign_jobs SET state = 'running' WHERE id = ? AND state = 'queued'", (row[0],)).rowcount
    conn.commit()
    return get(conn, row[0]) if taken else None


def set_stage(conn: sqlite3.Connection, job_id: str, stage: str) -> None:
    conn.execute("UPDATE texign_jobs SET stage = ? WHERE id = ?", (stage, job_id))
    conn.commit()


def ahead(conn: sqlite3.Connection, job: dict) -> int:
    """How many builds go before a queued one (a running build counts too)."""
    if job["state"] != "queued":
        return 0
    return conn.execute("SELECT COUNT(*) FROM texign_jobs WHERE state = 'running' OR (state = 'queued' AND created_at < ?)", (job["created_at"],)).fetchone()[0]


def _finish(conn: sqlite3.Connection, job_id: str, state: str, file: str = "", error: str = "") -> None:
    conn.execute("UPDATE texign_jobs SET state = ?, file = ?, error = ?, finished_at = ? WHERE id = ?", (state, file, error, _now(), job_id))
    conn.commit()


def run_next(conn: sqlite3.Connection) -> bool:
    """Builds the oldest queued job; False when there is none."""
    job = _claim(conn)
    if job is None:
        return False
    from .. import notebook_export
    from . import library, spec as specs

    try:
        spec = job["spec"]
        if spec.get("document"):  # a document of the designer (designer.py): its own file, printed as it is now
            from . import designer

            doc = designer.load(conn, spec["document"])
            stage = lambda step: set_stage(conn, job["id"], step)  # the Export window shows each step
            if spec.get("exam"):  # every variant of an exam from the bank, and their answers, in a zip
                data = designer.exam_zip(conn, doc, on_stage=stage)
                stage("keep")
                saved = library.keep(conn, designer.file_name(doc) + ".zip", io.BytesIO(data))
            elif spec.get("variant") == "answers":
                data = designer.pdf(conn, doc, "answers", on_stage=stage)
                stage("keep")
                saved = library.keep(conn, designer.file_name(doc) + " - " + i18n.gettext("answer sheet") + ".pdf", io.BytesIO(data))
            else:
                data = designer.pdf(conn, doc, on_stage=stage)
                stage("keep")
                saved = library.keep(conn, designer.file_name(doc) + ".pdf", io.BytesIO(data))
            _finish(conn, job["id"], "done", file=saved)
            return True
        data, name, _ = notebook_export.export(conn, spec["sources"], "texign", spec["together"] != "0", specs.latex_options(spec), spec["title"])
        saved = library.keep(conn, name, io.BytesIO(data))
        stem = re.sub(r"\.(pdf|zip)$", "", saved.rsplit("/", 1)[-1])
        library.write_recipe(conn, stem, spec)
        _finish(conn, job["id"], "done", file=saved)
    except (notebook_export.ExportError, ValueError, PermissionError, OSError) as exc:
        _finish(conn, job["id"], "failed", error=str(exc)[:600])
    except Exception:
        logger.exception("Texign job %s failed", job["id"])
        _finish(conn, job["id"], "failed", error="The build stopped unexpectedly; see the log")
    return True
