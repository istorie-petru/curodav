"""The app links of the sidebar: which show and in what order, chosen in Settings, Appearance, Sidebar.

Pinned apps and "All apps" (layout audit 2026-12-11, option B): the sidebar holds Home, the pinned apps and the spaces; "All apps"
at its foot opens every app that is switched on, grouped; pinning is done in Settings, Appearance, Sidebar. `shown` is the pin. With nothing chosen yet a few
everyday apps are pinned (DEFAULT_PINNED); an app the stored choice does not name (a new one) is pinned, after the ones it names.

Each app has its own page outside the explorer (features/sidebar.md). Plack opens Plack, Music opens Sound, Pictures opens Pineart and Photos opens Captures, the media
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
    App("notebook", i18n.N_("Notebook"), "notebook", "/notebook", "notebook", ("notebook", "documents")),  # Documents is its view
    App("plack", "Plack", "book-open", "/plack", "library", ("plack", "library")),  # the Library page moved into Plack in 5.9.0
    App("music", "Music", "music", "/sound", "library", ("music",)),
    App("pictures", "Pictures", "image", "/pineart", "library", ("pictures",)),
    App("photos", "Photos", "camera", "/captures", "captures", ("photos",)),
    App("feeds", "Feeds", "rss", "/feeds", tabs=("feeds",)),
    App("contacts", "Contacts", "address-book", "/contacts", tabs=("contacts",)),
    App("finance", i18n.N_("Finance"), "dollar-sign", "/finance/transactions", "finance", ("finance",)),
    App("accounts", i18n.N_("Accounts"), "lock", "/accounts", "accounts", ("accounts",)),
    App("university", i18n.N_("University"), "graduation-cap", "/university", "academic", ("university",)),
    App("teaching", i18n.N_("Teaching"), "school", "/teaching", "teaching", ("teaching",)),
    App("spaces", "Spaces", "layers", ""),
)
BY_KEY = {a.key: a for a in APPS}
FIXED = ("dashboard",)  # Home always shows: the way back from anywhere
DEFAULT_PINNED = ("dashboard", "calendar", "tasks", "notebook", "plack", "explorer", "spaces")
# The headings of "All apps", in order; an app not named here goes under the last one.
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (i18n.N_("Plan"), ("dashboard", "calendar", "tasks")),
    (i18n.N_("Write"), ("notebook",)),
    (i18n.N_("Collect"), ("plack", "music", "pictures", "photos", "feeds")),
    (i18n.N_("Life and study"), ("contacts", "finance", "accounts", "university", "teaching", "explorer")),
)


def _stored(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    try:
        value = json.loads(db.get_app_meta(conn, KEY) or "[]")
    except ValueError:
        return []
    if not isinstance(value, list):
        return []
    rows = [v for v in value if isinstance(v, dict)]
    keys = {v.get("key") for v in rows}
    library = next((v for v in rows if v.get("key") == "library"), None)
    if library is not None:  # the Library link became Plack in 5.9.0: Plack takes its place when it was pinned or not named
        if library.get("shown") or "plack" not in keys:
            rows = [dict(v, key="plack") if v is library else v for v in rows if v.get("key") != "plack"]
    return [v for v in rows if v.get("key") in BY_KEY]


def layout(conn: sqlite3.Connection, enabled=lambda module: True) -> list[dict[str, Any]]:
    """Every app whose module is on, in the chosen order, each with `shown`."""
    seen: set[str] = set()
    out = []
    stored = _stored(conn)
    for row in stored + [{"key": a.key, "shown": bool(stored) or a.key in DEFAULT_PINNED} for a in APPS]:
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
