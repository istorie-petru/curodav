"""Settings, read from environment variables so the same code runs locally
and in a real deployment without editing source. No secrets committed here.

Radicale went in 5.4.1: the CC_RADICALE_* variables an old curodav.env may
still hold are simply not read any more."""

from __future__ import annotations

import os
import time
import zoneinfo
from dataclasses import dataclass
from pathlib import Path

from .log import get_logger

LEGACY_DATA_DIR = Path.home() / ".command_center_web"
DEFAULT_DATA_DIR = Path.home() / ".curodav"


def apply_curodav_aliases() -> None:
    """CURODAV_X settings win over the older CC_X names, which are still read; every reader below keeps asking for CC_X."""
    for name, value in list(os.environ.items()):
        if name.startswith("CURODAV_"):
            os.environ["CC_" + name[len("CURODAV_"):]] = value


def default_db_path() -> Path:
    """~/.curodav/curodav.sqlite, or the legacy folder while that is where the data still sits (scripts/move_data_folder.py moves it); when both exist the legacy one wins, with a warning."""
    legacy, new = LEGACY_DATA_DIR / "cache.sqlite", DEFAULT_DATA_DIR / "curodav.sqlite"
    if legacy.exists() and new.exists():
        get_logger(__name__).warning("Two databases exist, %s and %s; using the first. Rename or move the one you do not use, or set CURODAV_DB_PATH.", legacy, new)
        return legacy
    return legacy if legacy.exists() else new


apply_curodav_aliases()

@dataclass(frozen=True)
class Settings:
    db_path: Path
    backup_dir: Path
    photo_cache_dir: Path
    auth_username: str | None = None
    auth_password: str | None = None
    auth_session_secret: str | None = None
    deploy_mode: str = "local"
    # Dev-only switch (`./run.sh skipauth`, CC_SKIP_AUTH=1): login is waived for
    # requests that both arrive on and come from loopback in a local-mode run.
    skip_auth: bool = False
    env_file_path: str | None = None


def load_settings() -> Settings:
    apply_curodav_aliases()
    db_path = Path(os.environ.get("CC_DB_PATH", str(default_db_path())))
    return Settings(
        db_path=db_path,
        # Data health (1.8 precondition): server-side, actively-verified
        # backups, separate from the on-demand data.json *download* export
        # (routers/export.py) -- these live next to the DB by default so a
        # single-machine deployment's backups travel with it, but are
        # relocatable (e.g. onto a different disk/mount) via CC_BACKUP_DIR.
        backup_dir=Path(
            os.environ.get("CC_BACKUP_DIR", str(db_path.parent / "backups"))
        ),
        photo_cache_dir=Path(
            os.environ.get("CC_PHOTO_CACHE_DIR", str(db_path.parent / "photo_cache"))
        ),
        auth_username=os.environ.get("CC_AUTH_USERNAME") or None,
        auth_password=os.environ.get("CC_AUTH_PASSWORD") or None,
        auth_session_secret=os.environ.get("CC_AUTH_SECRET") or None,
        deploy_mode=os.environ.get("CC_DEPLOY_MODE", "local"),
        skip_auth=os.environ.get("CC_SKIP_AUTH") == "1",
        env_file_path=os.environ.get("CC_ENV_FILE") or None,
    )


TIMEZONE_KEY = "app_timezone"

# The offered dropdown choices (routers/settings.py's settings_general),
# computed once at import time since the host's own tzdata doesn't change
# while this process is running. Only `Region/City`-style IANA names plus
# `UTC` itself -- zoneinfo.available_timezones() also yields legacy
# top-level aliases (`GMT`, `PRC`, `Navajo`, ...) and sign-inverted `Etc/
# GMT+N` entries that would only confuse a picker meant to answer "which
# city/region am I in".
TIMEZONE_CHOICES: tuple[str, ...] = tuple(
    sorted(
        {
            z
            for z in zoneinfo.available_timezones()
            if "/" in z and not z.startswith(("Etc/", "posix/", "right/", "SystemV/"))
        }
        | {"UTC"}
    )
)


def apply_persisted_timezone(conn) -> None:
    """Applies the Timezone setting (TIMEZONE_KEY, above) to this
    process's own clock. Empty/unset ("System default", the value every
    existing install has -- nothing has ever written this key before)
    leaves `os.environ["TZ"]` untouched, so an upgrade changes nothing
    until the setting is actually used, same as every other preference
    here. An unrecognized value (tampered request, or a zone this host's
    own tzdata build doesn't ship) is likewise ignored rather than handed
    to `time.tzset()`, which would otherwise leave the process on
    whatever partial/garbage TZ state that call produces.

    Called once at startup (main.py's lifespan, before the background
    reminder threads start so their very first tick already sees the
    right clock) and again immediately after a save (routers/settings.py's
    set_timezone) so a change takes effect without a restart --
    `time.tzset()` re-reads `os.environ["TZ"]` and updates every thread in
    this process immediately, there's no per-thread state to also update.

    `time.tzset()` doesn't exist on Windows; guarded the same way this
    app already assumes a Linux/Docker host everywhere else (see
    deploy/docker, deploy/nginx, scripts/curodav-ctl).

    Local import of `db` keeps config.py's import graph acyclic."""
    from . import db

    value = db.get_app_meta(conn, TIMEZONE_KEY)
    if not value or value not in TIMEZONE_CHOICES or not hasattr(time, "tzset"):
        return
    os.environ["TZ"] = value
    time.tzset()
