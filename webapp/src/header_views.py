"""The views a page offers in the header bar's switch: one list per page family, with the active one marked."""

from __future__ import annotations

from urllib.parse import quote


def _suffix(label: str, sep: str = "?") -> str:
    return f"{sep}label={quote(label)}" if label else ""


def header_views(kind: str, active: str, label: str = "", day: str = "", agenda: bool = True) -> list[dict]:
    if kind == "calendar":
        items = [
            ("fourweek", "4 weeks", "/calendar/fourweek" + _suffix(label)),
            ("plan", "Plan", "/calendar/plan" + _suffix(label)),  # three days (István 2026-12-22)
            ("week", "Week", "/calendar/week" + _suffix(label)),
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
    {"name": "Spaces and tags", "icon": "tag", "items": [("Spaces", "/settings/groups"), ("Tags", "/settings/labels")]},
    {"name": "Apps", "icon": "puzzle", "items": [("Apps", "/settings/modules"), ("Calendar", "/settings/calendar"), ("Tasks", "/settings/tasks"), ("Feeds", "/settings/feeds")]},
    {"name": "Connections", "icon": "link", "items": [("Connections", "/settings/connections")]},
    {"name": "Data", "icon": "database", "home": "/settings/data-maintenance", "items": [("Storage", "/settings/storage"), ("Backups", "/settings/backups"), ("Data", "/settings/data-maintenance"), ("Logs", "/settings/logs")]},
]

# Each app's settings page under the sidebar app it belongs to, so Settings > Apps lists them in the sidebar's order (ST-1).
APP_SETTINGS = {"/settings/calendar": "calendar", "/settings/tasks": "tasks", "/settings/notebook": "notebook", "/settings/web-apps/plack": "plack",
                "/settings/web-apps/sound": "music", "/settings/web-apps/pineart": "pictures", "/settings/web-apps/captures": "photos",
                "/settings/feeds": "feeds", "/settings/finance": "finance", "/settings/accounts": "accounts", "/settings/academic": "university",
                "/settings/teaching": "teaching"}


def current_settings_groups() -> list[dict]:
    """SETTINGS_GROUPS with every enabled app's settings page under Apps, in the sidebar's order, and the PDF engine after it."""
    from . import modules, sidebar_apps

    order = {app.key: i for i, app in enumerate(sidebar_apps.APPS)}
    groups = []
    for g in SETTINGS_GROUPS:
        if g["name"] == "Apps":
            pages = [*g["items"][1:], *modules.settings_items(), *web_app_items()]
            pages.sort(key=lambda item: order.get(APP_SETTINGS.get(item[1], ""), len(order)))
            if web_app_items():
                pages.append(("Web apps", WEB_APPS))  # their addresses
            g = {**g, "items": [g["items"][0], *pages]}
        groups.append(g)
    if modules.is_enabled("texign"):  # its own page on the Settings home (István 2026-12-12)
        groups.insert(next(i for i, g in enumerate(groups) if g["name"] == "Apps") + 1, pdf_engine_group())
    return groups


def web_app_items() -> list[tuple[str, str]]:
    """Sound, Plack, Pineart and Captures: one settings page each while its module is on."""
    from . import web_apps

    titles = {key: title for key, title, *_ in web_apps.APPS}
    return [(titles[k], f"{WEB_APPS}/{k}") for k in web_apps.shown_keys()]


WEB_APPS = "/settings/web-apps"


def pdf_engine_group() -> dict:
    """Settings > PDF engine in views (István 2026-12-12); the Documents views only while Texign is on."""
    from . import modules

    items = [("Engines", "/settings/pdf-engine")]
    if modules.is_enabled("texign"):
        items += [("Documents", "/settings/pdf-engine/documents"), ("Themes", "/settings/pdf-engine/themes")]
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
                if group["name"] == "Apps":  # too many apps for tabs: the Apps page is their list, each page names its app
                    return {"title": next(text for text, u in group["items"] if u == _owner(group, path)), "views": []}
                return {"title": group["name"], "views": views if len(views) > 1 else []}  # a page of its own shows no lone tab
    return None


def _owner(group: dict, path: str) -> str:
    return max((url for _, url in group["items"] if path == url or path.startswith(url + "/")), key=len)  # the closest view
