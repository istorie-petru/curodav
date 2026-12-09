"""The Atlas worker, a process Curodav starts while the Atlas module is on: it keeps the map maker running on 127.0.0.1 (when the engine
is installed) and runs queued builds one at a time, until its parent goes."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

from .. import config, db, i18n, modules
from ..log import get_logger
from . import engine, jobs

logger = get_logger(__name__)


class Maker:
    """The engine's map maker (`carto web`), started again when it stops; never more than once a minute after a failure."""

    def __init__(self):
        self.process: subprocess.Popen | None = None
        self.next_try = 0.0
        self.language = ""

    def keep(self, conn) -> None:
        language = i18n.output_language(conn, "atlas")
        if self.process is not None and self.process.poll() is None:
            if language == self.language:
                return
            self.stop()  # the map maker prints the map's words in the language it was started with
            self.next_try = 0.0
        if not engine.ready() or time.monotonic() < self.next_try:
            return
        root = engine.maps_dir(conn)
        if root is None:
            return
        self.next_try = time.monotonic() + 60
        engine.data_dir().mkdir(parents=True, exist_ok=True)
        try:
            self.process = subprocess.Popen(engine.command("web", "--port", str(engine.port()), "--no-open"), cwd=str(engine.CODE),
                                            env={**os.environ, **engine.env(root, language)}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL)
        except OSError:
            logger.exception("The Atlas map maker did not start")
            self.process = None
            return
        self.language = language

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()


def main(pause: float = 1.0) -> None:
    path = config.load_settings().db_path
    parent = os.getppid()
    maker = Maker()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so that the map maker stops with the worker
    with db.connect(path) as conn:
        jobs.fail_interrupted(conn)
    try:
        while os.getppid() == parent:
            try:
                with db.connect(path) as conn:
                    modules.load_stored(conn)
                    maker.keep(conn)
                    busy = jobs.run_next(conn)
            except Exception:
                logger.exception("Atlas worker")
                busy = False
            if not busy:
                time.sleep(pause)
    finally:
        maker.stop()


if __name__ == "__main__":
    main()
