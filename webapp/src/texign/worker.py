"""The build worker, a process Curodav starts while the Texign module is on: one queued job at a time, until its parent goes."""

from __future__ import annotations

import os
import time

from .. import config, db, modules
from ..log import get_logger
from . import jobs

logger = get_logger(__name__)


def main(pause: float = 1.0) -> None:
    path = config.load_settings().db_path
    parent = os.getppid()
    with db.connect(path) as conn:
        jobs.fail_interrupted(conn)
    while os.getppid() == parent:
        try:
            with db.connect(path) as conn:
                modules.load_stored(conn)  # Files and Notebook switches change while this runs
                busy = jobs.run_next(conn)
        except Exception:
            logger.exception("Texign worker")
            busy = False
        if not busy:
            time.sleep(pause)


if __name__ == "__main__":
    main()
