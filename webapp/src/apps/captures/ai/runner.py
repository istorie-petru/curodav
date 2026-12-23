"""Captures' AI worker: `python -m src.apps.captures.ai.runner`, started by the Captures worker (client.py) with the same data
folder and a key of its own for this run, at a low priority and with few threads.

Two jobs, one model in memory at a time (engine.py):
- it looks at pictures in batches while the schedule allows (work.py), and rests a minute when there is nothing to do;
- it answers the Captures worker's question "what vector do these words make?" for smart search, on a socket in the data folder
  that only a caller with the key it was started with can use.
After IDLE seconds without either, the model is let go, so a quiet server keeps only a small Python process for this.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from multiprocessing import AuthenticationError
from multiprocessing.connection import Listener
from pathlib import Path

from ....log import get_logger
from ...kit import store as kit_store
from . import models, work

logger = get_logger(__name__)
REST = 60  # seconds between looks when there is nothing to do


def socket_path(data: Path) -> Path:
    return Path(data) / "ai.sock"


def answer(engine, listener: Listener) -> None:
    """Serves text questions until the process ends: {"text": "..."} gets {"vector": [...]} or {"error": "..."}."""
    while True:
        try:
            conn = listener.accept()
        except (AuthenticationError, EOFError, ValueError) as exc:  # a caller without the key, or one that went away
            logger.info("A search question was refused: %s", type(exc).__name__)
            continue
        except OSError:  # the socket was closed: the process is ending
            return
        try:
            question = conn.recv()
            text = str(question.get("text", ""))[:300] if isinstance(question, dict) else ""
            conn.send({"vector": engine.text_vector(text)} if text else {"error": "no text"})
        except Exception as exc:
            logger.exception("A search question failed")
            try:
                conn.send({"error": type(exc).__name__})
            except OSError:
                pass
        finally:
            conn.close()


def run(data: Path, db_path: Path, engine, stop: threading.Event | None = None) -> None:
    """The looking loop; `stop` ends it (tests)."""
    stop = stop or threading.Event()
    while not stop.is_set():
        did = 0
        try:
            conn = kit_store.connect(db_path)
            try:
                chosen = work.settings(conn)
                if chosen["on"] and work.allowed(chosen["when"]):
                    did = work.round_(conn, data, engine, models.ready(data, "clip"), models.ready(data, "faces"),
                                      work.INTENSITY[chosen["intensity"]]["batch"])
            finally:
                conn.close()
        except sqlite3.Error:
            logger.exception("The AI round could not use the database")
        except Exception:
            logger.exception("The AI round failed")
        engine.tidy()
        if not did:
            stop.wait(REST)


def main() -> None:
    from ...kit import worker
    from .engine import Engine

    data, _port, _secret, _hub = worker.environment()
    key = os.environ.pop("CURODAV_AI_KEY", "")
    if not key:
        raise SystemExit("CURODAV_AI_KEY is not set: the AI worker is started by Captures")
    level = work.INTENSITY.get(os.environ.get("CURODAV_AI_INTENSITY", ""), work.INTENSITY["normal"])
    try:
        os.nice(level["nice"])
    except OSError:
        pass
    engine = Engine(data, threads=level["threads"])
    place = socket_path(data)
    place.unlink(missing_ok=True)
    listener = Listener(str(place), family="AF_UNIX", authkey=key.encode())
    os.chmod(place, 0o600)
    threading.Thread(target=answer, args=(engine, listener), daemon=True).start()
    parent = os.getppid()
    threading.Thread(target=_follow, args=(parent,), daemon=True).start()
    logger.info("Captures' AI worker is ready")
    run(data, data / "captures.sqlite", engine)


def _follow(parent: int) -> None:
    while os.getppid() == parent:
        time.sleep(2)
    os._exit(0)


if __name__ == "__main__":
    main()
