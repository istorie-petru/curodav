"""The Captures worker's side of the AI worker: starting it when there is a model to use and the admin has it on, stopping it
otherwise, and asking it what vector a search's words make.

The AI worker is a child process with a key made for this run (passed in its environment, never written down); the question goes
over a socket in the data folder, so nothing listens on the network. A missing worker, a slow answer or no models all mean the
same to the search: no smart matches, and everything else works.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import threading
from collections import OrderedDict
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client
from pathlib import Path

from ....log import get_logger
from ...kit import store as kit_store
from . import models, work
from .runner import socket_path

logger = get_logger(__name__)
WAIT = 20.0  # seconds a search waits for words to become a vector (loading the model the first time takes a few)
ROOT = Path(__file__).resolve().parents[4]  # webapp/, where `python -m src...` runs
_lock = threading.Lock()
_process: subprocess.Popen | None = None
_key = ""
_intensity = ""  # the intensity the running worker was started with (its threads and niceness are set at start)
_cache: OrderedDict[str, list[float]] = OrderedDict()


def wanted(data: Path, db_path: Path) -> str:
    """The intensity to run the AI worker at, or "" when it should not run: no model of a feature that is on, or switched off."""
    conn = kit_store.connect(db_path)
    try:
        chosen = work.settings(conn)
    finally:
        conn.close()
    usable = (chosen["search"] and models.ready(data, "clip")) or (chosen["faces"] and models.ready(data, "faces"))
    return chosen["intensity"] if chosen["on"] and usable else ""


def running() -> bool:
    return _process is not None and _process.poll() is None


def ensure(data: Path, db_path: Path) -> bool:
    """Starts or stops the AI worker to match the models and the admin's switch; answers whether it runs."""
    global _process, _key, _intensity
    with _lock:
        want = wanted(data, db_path)
        if want and running() and want != _intensity:
            stop()  # a new intensity: started again with its threads and niceness
        if want and not running():
            _key, _intensity = secrets.token_urlsafe(32), want
            threads = str(work.INTENSITY[want]["threads"])
            env = {**os.environ, "CURODAV_AI_KEY": _key, "CURODAV_APP_DATA": str(data), "CURODAV_AI_INTENSITY": want, "OMP_NUM_THREADS": threads}
            _process = subprocess.Popen([sys.executable, "-m", "src.apps.captures.ai.runner"], cwd=ROOT, env=env)  # noqa: S603  our own module
            logger.info("Started Captures' AI worker (pid %s)", _process.pid)
        elif not want and running():
            stop()
        return running()


def stop() -> None:
    global _process
    if _process is not None and _process.poll() is None:
        _process.terminate()
        try:
            _process.wait(10)
        except subprocess.TimeoutExpired:
            _process.kill()
        logger.info("Stopped Captures' AI worker")
    _process = None
    _cache.clear()


def text_vector(data: Path, text: str) -> list[float] | None:
    """The vector of `text`, or None when the AI worker is not there or does not answer in time."""
    text = " ".join(text.lower().split())[:300]
    if not text or not running() or not models.ready(data, "clip"):
        return None
    if text in _cache:
        _cache.move_to_end(text)
        return _cache[text]
    try:
        with Client(str(socket_path(data)), family="AF_UNIX", authkey=_key.encode()) as conn:
            conn.send({"text": text})
            if not conn.poll(WAIT):
                logger.info("The AI worker did not answer a search in %s s", WAIT)
                return None
            answer = conn.recv()
    except (AuthenticationError, OSError, EOFError) as exc:
        logger.info("The AI worker could not be asked: %s", exc)
        return None
    vector = answer.get("vector") if isinstance(answer, dict) else None
    if vector:
        _cache[text] = vector
        while len(_cache) > 200:
            _cache.popitem(last=False)
    return vector
