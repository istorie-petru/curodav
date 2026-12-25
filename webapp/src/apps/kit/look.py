"""How an app's pages look for the signed-in account: the theme, the accent and the picture in the header's corner (canon 2.2).

The admin is the hub's owner, so their pages wear the hub's look: when they sign in with Curodav, the theme, the accent, the
profile picture and the banner are copied from the hub (GET /api/v1/profile and /api/v1/profile/<kind>) into the app's own data,
with the hub's "All apps" (GET /api/v1/apps) for the panel at the sidebar's foot, and the next sign-in copies them again. Everyone else has the default look (Fidelity, green) and their initial in the corner.
A copy that fails never stops a sign-in. The pictures are served only to the admin (`picture`). No hub call outside the sign-in.
canon: 2.2 Header bar, 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from ...log import get_logger
from ...readability import text_for
from . import store

logger = get_logger(__name__)
KEY = "admin_look"
KINDS = ("avatar", "banner")
DEFAULT = {"theme": "fidelity", "accent": "#1b8849"}  # deps.DEFAULT_THEME and its default accent (green)
THEMES = ("fidelity", "redpine", "nord", "gruvbox", "black", "white")
TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")


def _folder(data: Path) -> Path:
    return data / "look"


def keep_admin(conn: sqlite3.Connection, data: Path, hub: Any, access: str, profile: dict[str, Any]) -> None:
    """Copies the hub's look for the admin while the sign-in's token still works. Logs and gives up on any failure."""
    try:
        accent = str(profile.get("accent") or "")
        look = {"theme": str(profile.get("theme") or "") if profile.get("theme") in THEMES else DEFAULT["theme"],
                "accent": accent if len(accent) == 7 and accent.startswith("#") else DEFAULT["accent"], "avatar": "", "banner": ""}
        folder = _folder(data)
        folder.mkdir(parents=True, exist_ok=True)
        for kind in KINDS:
            version = str(profile.get(kind) or "")
            got = hub.picture(access, kind) if version else None
            if got and got[1] in TYPES:
                (folder / kind).write_bytes(got[0])
                (folder / f"{kind}.type").write_text(got[1], encoding="utf-8")
                look[kind] = version
            else:
                (folder / kind).unlink(missing_ok=True)
        try:
            look["apps"] = _apps(hub.apps(access))
        except Exception:  # an older hub has no /api/v1/apps: the look stays, without All apps
            logger.warning("Could not copy the hub's apps for the admin", exc_info=True)
        store.set_meta(conn, KEY, json.dumps(look))
    except Exception:  # the look is a nicety; the sign-in goes on without it
        logger.warning("Could not copy the hub's look for the admin", exc_info=True)


def _apps(groups: list[Any]) -> list[dict[str, Any]]:
    """Only well-formed links to paths on the hub: a group title and apps with a key, a name, an icon and a path starting with one /."""
    def text(value: Any) -> str:
        return value if isinstance(value, str) else ""

    out = []
    for group in groups[:20]:
        if not isinstance(group, dict) or not isinstance(group.get("apps"), list):
            continue
        apps = [{"key": text(a.get("key")), "name": text(a.get("name")), "icon": text(a.get("icon")), "href": text(a.get("href"))}
                for a in group["apps"][:40] if isinstance(a, dict)]
        apps = [a for a in apps if a["name"] and a["href"].startswith("/") and not a["href"].startswith("//")]
        if apps:
            out.append({"title": text(group.get("title")), "apps": apps})
    return out


def of(conn: sqlite3.Connection, account: dict[str, Any], base: str) -> dict[str, Any]:
    """What the page needs to look right for `account`: theme, accent and its ink, the corner picture and the banner (urls or "")."""
    look = dict(DEFAULT, avatar="", banner="", apps=[])
    if account.get("admin"):
        try:
            look.update(json.loads(store.get_meta(conn, KEY, "") or "{}"))
        except ValueError:
            pass
    return {"theme": look["theme"], "accent": look["accent"], "ink": text_for(look["accent"]), "name": account.get("name") or account.get("username") or "",
            "avatar": f"{base}/look/avatar?v={look['avatar']}" if look["avatar"] else "",
            "banner": f"{base}/look/banner?v={look['banner']}" if look["banner"] else "",
            "apps": look.get("apps") or []}


def picture(data: Path, kind: str) -> tuple[bytes, str] | None:
    """The kept copy of the admin's `kind` picture and its type, or None."""
    folder = _folder(data)
    if kind not in KINDS or not (folder / kind).is_file():
        return None
    kept = (folder / f"{kind}.type").read_text(encoding="utf-8") if (folder / f"{kind}.type").is_file() else "image/jpeg"
    return (folder / kind).read_bytes(), kept if kept in TYPES else "image/jpeg"
