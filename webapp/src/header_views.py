"""The views a page offers in the header bar's switch: one list per page family, with the active one marked."""

from __future__ import annotations

from urllib.parse import quote


def _suffix(label: str, sep: str = "?") -> str:
    return f"{sep}label={quote(label)}" if label else ""


def header_views(kind: str, active: str, label: str = "", day: str = "", agenda: bool = True) -> list[dict]:
    if kind == "calendar":
        items = [
            ("fourweek", "4 weeks", "/calendar/fourweek" + _suffix(label)),
            ("day", "Day", (f"/calendar/day/{day}" if day else "/calendar/day") + _suffix(label)),
            ("plan", "Plan", "/calendar/week" + _suffix(label)),
        ]
    elif kind == "tasks":
        items = [("list", "List", "/tasks"), ("board", "Board", "/tasks/board"), ("habits", "Habits", "/habits")]
    elif kind == "scope":
        base = label or "/"
        items = [("overview", "Overview", base)]
        if agenda:
            items.append(("agenda", "Agenda", f"{base}?view=agenda"))
        items.append(("board", "Board", f"{base}?view=board"))
    else:
        return []
    return [{"key": key, "label": text, "url": url, "active": key == active} for key, text, url in items]


SETTINGS_GROUPS = [
    {"name": "General", "icon": "user-check", "items": [("Profile", "/settings/your-profile"), ("Notifications", "/settings/notifications"), ("Preferences", "/settings/general"), ("Appearance", "/settings/appearance")]},
    {"name": "Core", "icon": "layout", "items": [("Calendar", "/settings/calendar"), ("Tasks", "/settings/tasks"), ("Tags", "/settings/labels"), ("Spaces", "/settings/groups"), ("Feeds", "/settings/feeds")]},
    {"name": "Modules", "icon": "puzzle", "items": [("Modules", "/settings/modules")]},
    {"name": "Connections", "icon": "link", "items": [("Connections", "/settings/connections")]},
    {"name": "Data", "icon": "database", "items": [("Data", "/settings/data-maintenance"), ("Published lists", "/published-lists"), ("Logs", "/settings/logs")]},
]


def current_settings_groups() -> list[dict]:
    """SETTINGS_GROUPS with the Settings page of each enabled module added under Apps."""
    from . import modules

    extra = modules.settings_items()
    groups = [{**g, "items": [*g["items"], *extra]} if g["name"] == "Modules" else g for g in SETTINGS_GROUPS]
    at = next(i for i, g in enumerate(groups) if g["name"] == "Modules") + 1
    if modules.is_enabled("texign") or modules.is_enabled("atlas"):  # its own page on the Settings home (István 2026-12-12)
        groups.insert(at, pdf_engine_group())
    if apps := web_apps_group():  # Sound, Plack, Pineart and Captures in one place (István 2026-12-13)
        groups.insert(at, apps)
    return groups


def web_apps_group() -> dict | None:
    """Settings > Web apps: the list, then one view for each app whose module is on; None while none is."""
    from . import web_apps

    keys = web_apps.shown_keys()
    if not keys:
        return None
    titles = {key: title for key, title, *_ in web_apps.APPS}
    return {"name": "Web apps", "icon": "app-window", "items": [("Apps", WEB_APPS), *[(titles[k], f"{WEB_APPS}/{k}") for k in keys]]}


WEB_APPS = "/settings/web-apps"


def pdf_engine_group() -> dict:
    """Settings > PDF engine in views (István 2026-12-12); each module's views only while it is on."""
    from . import modules

    docs, maps = modules.is_enabled("texign"), modules.is_enabled("atlas")
    items = [("Engines", "/settings/pdf-engine")]
    if docs:
        items += [("Documents", "/settings/pdf-engine/documents"), ("Themes", "/settings/pdf-engine/themes")]
    if maps:
        items += [("Maps", "/settings/pdf-engine/maps"), ("Place database", "/settings/pdf-engine/places")]
    items.append(("Builds", "/settings/pdf-engine/builds"))
    return {"name": "PDF engine", "icon": "file-cog", "items": items}


def settings_group(request) -> dict | None:
    """The settings group the request's page belongs to, with its views; None outside Settings."""
    try:
        path = request.scope.get("path", "")
    except AttributeError:
        return None
    for group in current_settings_groups():
        for _, url in group["items"]:
            if path == url or path.startswith(url + "/"):
                views = [{"key": url, "label": text, "url": url, "active": url == _owner(group, path)} for text, url in group["items"]]
                return {"title": group["name"], "views": views if len(views) > 1 else []}  # a page of its own shows no lone tab
    return None


def _owner(group: dict, path: str) -> str:
    return max((url for _, url in group["items"] if path == url or path.startswith(url + "/")), key=len)  # the closest view
