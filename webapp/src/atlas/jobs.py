"""The module's registration and its queue (`atlas_jobs`): building a map (SVG, PDF, PNG, sources) or its blank map for worksheets
(`quiz`), one at a time in the Atlas worker, with the engine's own environment."""

from __future__ import annotations

import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .. import i18n, modules
from ..log import get_logger
from . import engine, maps

logger = get_logger(__name__)

MODULE = "atlas"
KINDS = {"build": "Build", "quiz": "Blank map"}
KEPT = 100
TIMEOUT = 1200  # a large map with relief takes a few minutes the first time; its stages are cached after

modules.register(modules.Module(MODULE, "Atlas", "/settings/pdf-engine/maps", icon="map",
                                description="Historical maps made from a region and a year, finished maps kept in C: > Maps, maps in notes and blank maps for worksheets"))


def _schema(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS atlas_jobs (id TEXT PRIMARY KEY, map TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL, "
                 "error TEXT NOT NULL DEFAULT '', log TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, finished_at TEXT NOT NULL DEFAULT '')")


modules.migration(MODULE, "001_jobs", _schema)
modules.register_worker(modules.Worker(MODULE, (sys.executable, "-m", f"{__package__}.worker"), cwd=str(Path(__file__).resolve().parents[2])))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get(conn: sqlite3.Connection, job_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM atlas_jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(row) if row else None


def recent(conn: sqlite3.Connection, limit: int = 30) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM atlas_jobs ORDER BY created_at DESC LIMIT ?", (limit,))]


def latest(conn: sqlite3.Connection) -> dict[str, dict]:
    """The newest job of each map, by map name."""
    out: dict[str, dict] = {}
    for row in conn.execute("SELECT * FROM atlas_jobs ORDER BY created_at DESC LIMIT 400"):
        out.setdefault(row["map"], dict(row))
    return out


def add(conn: sqlite3.Connection, name: str, kind: str = "build") -> dict:
    """Queues a build of a map maker's map and makes sure the worker is there to take it."""
    from .. import module_workers

    if kind not in KINDS:
        raise maps.MapError("Unknown kind of build")
    info = maps.get(conn, name)
    if info is None:
        raise maps.MapError("No such map")
    if info["made"] != "maker":
        raise maps.MapError("Only maps made in the map maker are built; an uploaded map is used as it is")
    if not engine.ready():
        raise maps.MapError("Atlas's engine is not installed on the server. On the server run: sudo curodav-ctl atlas install")
    waiting = conn.execute("SELECT id FROM atlas_jobs WHERE map = ? AND kind = ? AND state IN ('queued', 'running')", (name, kind)).fetchone()
    if waiting:
        return get(conn, waiting[0])
    job_id = uuid.uuid4().hex[:12]
    conn.execute("INSERT INTO atlas_jobs (id, map, kind, state, created_at) VALUES (?, ?, ?, 'queued', ?)", (job_id, name, kind, _now()))
    conn.execute("DELETE FROM atlas_jobs WHERE state IN ('done', 'failed') AND id NOT IN (SELECT id FROM atlas_jobs ORDER BY created_at DESC LIMIT ?)", (KEPT,))
    conn.commit()
    module_workers.start(MODULE)
    return get(conn, job_id)


def fail_interrupted(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE atlas_jobs SET state = 'failed', error = 'Interrupted by a restart', finished_at = ? WHERE state = 'running'", (_now(),))
    conn.commit()


def _claim(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute("SELECT id FROM atlas_jobs WHERE state = 'queued' ORDER BY created_at LIMIT 1").fetchone()
    if row is None:
        return None
    taken = conn.execute("UPDATE atlas_jobs SET state = 'running' WHERE id = ? AND state = 'queued'", (row[0],)).rowcount
    conn.commit()
    return get(conn, row[0]) if taken else None


def _finish(conn: sqlite3.Connection, job_id: str, state: str, error: str = "", log: str = "") -> None:
    conn.execute("UPDATE atlas_jobs SET state = ?, error = ?, log = ?, finished_at = ? WHERE id = ?", (state, error, log[-20000:], _now(), job_id))
    conn.commit()


def _error(output: str) -> str:
    """The engine's own message: the line with ✗, else the last line it printed."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    marked = [line for line in lines if line.startswith("✗")]
    return (marked[-1].lstrip("✗ ") if marked else lines[-1] if lines else "The engine stopped without a message")[:600]


def run_next(conn: sqlite3.Connection) -> bool:
    """Runs the oldest queued job; False when there is none."""
    from .. import module_workers

    job = _claim(conn)
    if job is None:
        return False
    root = engine.maps_dir(conn)
    if root is None or maps.get(conn, job["map"]) is None:
        _finish(conn, job["id"], "failed", error="The map's folder is gone")
        return True
    args = ("build", str(root / job["map"]), "--renderer", "svg") if job["kind"] == "build" else ("quiz", str(root / job["map"]))
    try:
        code, output = module_workers.run_limited(engine.command(*args), cwd=str(engine.CODE), timeout=TIMEOUT, env=engine.env(root, i18n.output_language(conn, "atlas")))
    except OSError as exc:
        _finish(conn, job["id"], "failed", error=f"The engine could not start: {exc}")
        return True
    if code == 0:
        _finish(conn, job["id"], "done", log=output)
    else:
        _finish(conn, job["id"], "failed", error="Took longer than 20 minutes" if code == -1 else _error(output), log=output)
    return True
