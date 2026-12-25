"""The app links of the sidebar: which show and in what order, chosen in Settings, Appearance, Sidebar.

Every app in the sidebar (István 2026-12-24): the sidebar lists every app whose module is on, each with its own colour, then the
spaces; there is no "All apps" and no pinning. Settings, Appearance, Sidebar can hide an app or move it (`shown`). The separate web
apps (Plack's parts, Sound, Pineart, Captures) are never here: the profile menu opens them.

The choice is one app_meta value (KEY), a JSON list of {"key", "shown"}; an app it does not name (a new one) shows, after the ones it
names. The choice of the pinning days (OLD_KEY, 2026-12-11 to 2026-12-24) is not read: its "off" meant "not pinned", not "hidden".
"""

from __future__ import annotations
from . import i18n

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from . import db

KEY = "sidebar_apps"
OLD_KEY = "sidebar_layout"


@dataclass(frozen=True)
class App:
    key: str
    name: str
    icon: str
    href: str
    module: str = ""  # shown only while this module is on
    tabs: tuple[str, ...] = ()  # the pages' active_tab values that light this link


APPS: tuple[App, ...] = (
    App("dashboard", i18n.N_("Home"), "home", "/", tabs=("dashboard",)),
    App("calendar", "Calendar", "calendar", "/calendar/fourweek", tabs=("calendar", "calendar_week")),
    App("tasks", i18n.N_("Tasks"), "check-square", "/tasks/open", tabs=("tasks", "habits")),
    App("explorer", "Explorer", "folder", "/explorer", tabs=("explorer",)),
    App("notebook", i18n.N_("Notebook"), "notebook", "/notebook", "notebook", ("notebook", "documents")),  # Documents is its view
    # Plack's parts, each an app of its own in All apps (István 2026-12-23); the Library page moved into Plack Books in 5.9.0.
    App("plack", "Plack Books", "book-open", "/plack/books", "library", ("plack", "library")),
    App("plack_asiart", "Plack Asiart", "book-image", "/plack/asiart", "library", ("plack_asiart",)),
    App("plack_video", "Plack Video", "film", "/plack/video", "library", ("plack_video",)),
    App("plack_games", "Plack Games", "gamepad-2", "/plack/games", "library", ("plack_games",)),
    App("music", "Music", "music", "/sound", "library", ("music",)),
    App("pictures", "Pictures", "image", "/pineart", "pineart", ("pictures",)),
    App("photos", "Photos", "camera", "/captures", "captures", ("photos",)),
    App("contacts", "Contacts", "address-book", "/contacts", tabs=("contacts",)),
    App("finance", i18n.N_("Finance"), "dollar-sign", "/finance/transactions", "finance", ("finance",)),
    App("accounts", i18n.N_("Accounts"), "lock", "/accounts", "accounts", ("accounts",)),
    App("university", i18n.N_("Academic"), "graduation-cap", "/university", "academic", ("university",)),
    App("teaching", i18n.N_("Teaching"), "school", "/teaching", "teaching", ("teaching",)),
    App("spaces", "Spaces", "layers", ""),
)
BY_KEY = {a.key: a for a in APPS}
FIXED = ("dashboard",)  # Home always shows: the way back from anywhere
# The first order: the secretary first, then writing, then the rest (István 2026-12-24 mockup).
ORDER = ("dashboard", "calendar", "tasks", "notebook", "contacts", "finance", "accounts", "university", "teaching", "explorer", "spaces")
# The separate web apps (Plack's parts, Sound, Pineart, Captures) stay out of the sidebar and All apps: they are opened from the profile
# menu (István 2026-12-24, "they remain in the avatar menu"). Their entries stay in APPS for the pages' own tabs.
WEB_APPS = ("plack", "plack_asiart", "plack_video", "plack_games", "music", "pictures", "photos")
# Headings for a grouped list of the apps (GET /api/v1/apps, Captures); an app not named here goes under the last one.
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (i18n.N_("Plan"), ("dashboard", "calendar", "tasks")),
    (i18n.N_("Write"), ("notebook",)),
    (i18n.N_("Life and study"), ("contacts", "finance", "accounts", "university", "teaching", "explorer")),
)


def _stored(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    try:
        value = json.loads(db.get_app_meta(conn, KEY) or "[]")
    except ValueError:
        return []
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, dict) and v.get("key") in BY_KEY]


def layout(conn: sqlite3.Connection, enabled=lambda module: True) -> list[dict[str, Any]]:
    """Every app whose module is on, in the chosen order, each with `shown`."""
    seen: set[str] = set()
    out = []
    stored = _stored(conn)
    for row in stored + [{"key": key, "shown": True} for key in ORDER] + [{"key": a.key, "shown": True} for a in APPS]:
        app = BY_KEY[row["key"]]
        if app.key in seen or app.key in WEB_APPS or (app.module and not enabled(app.module)):
            continue
        seen.add(app.key)
        out.append({"key": app.key, "name": app.name, "icon": app.icon, "href": app.href, "tabs": app.tabs,
                    "shown": bool(row.get("shown", True)) or app.key in FIXED, "fixed": app.key in FIXED})
    return out


def save(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keeps the order and the on/off of the apps named; unknown keys are dropped, Home stays on."""
    clean, seen = [], set()
    for row in rows:
        key = str((row or {}).get("key", ""))
        if key in BY_KEY and key not in seen:
            seen.add(key)
            clean.append({"key": key, "shown": bool(row.get("shown", True)) or key in FIXED})
    if not clean:
        raise ValueError("Nothing to save")
    db.set_app_meta(conn, KEY, json.dumps(clean))
    return clean


def reset(conn: sqlite3.Connection) -> None:
    db.set_app_meta(conn, KEY, "")


def grouped(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The apps of `layout` (spaces left out) under the headings of "All apps"."""
    apps = [r for r in rows if r["key"] != "spaces"]
    out, placed = [], set()
    for i, (title, keys) in enumerate(GROUPS):
        last = i == len(GROUPS) - 1
        members = [r for r in apps if r["key"] in keys or (last and r["key"] not in placed and not any(r["key"] in k for _, k in GROUPS))]
        placed.update(r["key"] for r in members)
        if members:
            out.append({"title": title, "apps": sorted(members, key=lambda r: keys.index(r["key"]) if r["key"] in keys else len(keys))})
    return out
