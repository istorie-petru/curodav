"""The app links of the sidebar: which show and in what order, chosen in Settings, Appearance, Sidebar.

Each app has its own page outside the explorer (features/sidebar.md). Music opens Sound, Pictures opens Pineart and Photos opens Captures, the media
apps with their own layout. "spaces" is the Spaces section under the links. The choice is one app_meta value, a JSON list of
{"key", "shown"}; an app it does not name (a new one) shows, after the ones it names.
"""

from __future__ import annotations
from . import i18n

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from . import db

KEY = "sidebar_layout"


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
    App("notebook", i18n.N_("Notebook"), "notebook", "/notebook", "notebook", ("notebook",)),
    App("library", i18n.N_("Library"), "library", "/library", "library", ("library",)),
    App("music", "Music", "music", "/sound", "library", ("music",)),
    App("pictures", "Pictures", "image", "/pineart", "library", ("pictures",)),
    App("photos", "Photos", "camera", "/captures", "captures", ("photos",)),
    App("feeds", "Feeds", "rss", "/feeds", tabs=("feeds",)),
    App("documents", i18n.N_("Documents"), "file-text", "/documents", "texign", ("documents",)),
    App("atlas", "Atlas", "map", "/atlas", "atlas", ("atlas",)),
    App("contacts", "Contacts", "address-book", "/contacts", tabs=("contacts",)),
    App("finance", i18n.N_("Finance"), "dollar-sign", "/finance/transactions", "finance", ("finance",)),
    App("accounts", i18n.N_("Accounts"), "lock", "/accounts", "accounts", ("accounts",)),
    App("university", i18n.N_("University"), "graduation-cap", "/university", "academic", ("university",)),
    App("teaching", i18n.N_("Teaching"), "school", "/teaching", "teaching", ("teaching",)),
    App("spaces", "Spaces", "layers", ""),
)
BY_KEY = {a.key: a for a in APPS}
FIXED = ("dashboard",)  # Home always shows: the way back from anywhere


def _stored(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    try:
        value = json.loads(db.get_app_meta(conn, KEY) or "[]")
    except ValueError:
        return []
    return [v for v in value if isinstance(v, dict) and v.get("key") in BY_KEY] if isinstance(value, list) else []


def layout(conn: sqlite3.Connection, enabled=lambda module: True) -> list[dict[str, Any]]:
    """Every app whose module is on, in the chosen order, each with `shown`."""
    seen: set[str] = set()
    out = []
    for row in _stored(conn) + [{"key": a.key, "shown": True} for a in APPS]:
        app = BY_KEY[row["key"]]
        if app.key in seen or (app.module and not enabled(app.module)):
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
