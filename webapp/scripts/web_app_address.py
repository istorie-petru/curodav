"""The address of a separate web app (Sound, Pineart, Plack, Captures), as Settings > Web apps keeps it. Used by `curodav-ctl apps`.

    python scripts/web_app_address.py KEY              prints the address, empty when none is set
    python scripts/web_app_address.py KEY ADDRESS      sets it and switches the app on ("" clears it)

Run with the app's environment (CC_DB_PATH), as the app user. The running app reads the change after a restart.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config, db, web_apps  # noqa: E402


def main(argv: list[str]) -> int:
    keys = [key for key, *_ in web_apps.APPS]
    if len(argv) not in (1, 2) or argv[0] not in keys:
        print(f"usage: web_app_address.py {{{'|'.join(keys)}}} [ADDRESS]", file=sys.stderr)
        return 2
    key = argv[0]
    db_path = config.load_settings().db_path
    with db.connect(db_path) as conn:
        kept = web_apps.read(conn)["apps"].get(key) or {}
        if len(argv) == 1:
            print(kept.get("address", ""))
            return 0
        try:
            web_apps.save(conn, db_path, key, argv[1], bool(kept.get("menu", True)))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
        web_apps.set_on(conn, db_path, key, True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
