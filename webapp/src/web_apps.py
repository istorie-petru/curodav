"""The separate web apps (Sound, Pineart, Plack, Captures): the address each can have of its own, whether the profile menu links to it
and whether it is switched on. Kept in app_meta and cached, since every request reads it.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlsplit

from . import db, modules

KEY = "web_apps"
# (key, title, icon, what it does, the module it follows)
APPS = (("sound", "Sound", "music", "Music", "library"), ("plack", "Plack", "book-open", "Read, watch and track your library", "library"),
        ("pineart", "Pineart", "image", "Pictures and boards, your feeds and bookmarks", "pineart"),
        ("captures", "Captures", "camera", "The pictures and videos you took", "captures"))
_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$|^[0-9a-f:]*:[0-9a-f:]+$")
_cache: dict[str, dict[str, Any]] = {}


def read(conn) -> dict[str, Any]:
    try:
        kept = json.loads(db.get_app_meta(conn, KEY) or "{}")
    except ValueError:
        kept = {}
    return {"apps": kept.get("apps") or {}}


def config(db_path) -> dict[str, Any]:
    key = str(db_path)
    if key not in _cache:
        with db.connect(db_path, reuse_schema=True) as conn:
            _cache[key] = read(conn)
    return _cache[key]


def hostname(address: str) -> str:
    """The host name in an address or a Host header, without scheme, port or path."""
    address = address.strip().lower()
    if address.count(":") > 1 and "/" not in address and "[" not in address:
        return address  # a bare IPv6 address
    return urlsplit(address if "//" in address else "//" + address).hostname or ""


def _address(value: str) -> str:
    """An app's address as typed, cut to "host[:port]" with its scheme when one was given."""
    value = value.strip().lower()
    if not value:
        return ""
    parts = urlsplit(value if "//" in value else "//" + value)
    if parts.scheme not in ("", "http", "https") or not parts.hostname or not _NAME.match(parts.hostname):
        raise ValueError(f"{value} is not a web address")
    return (parts.scheme + "://" if parts.scheme else "") + parts.netloc


def _store(conn, db_path, key: str, **changes: Any) -> None:
    if key not in {k for k, *_ in APPS}:
        raise KeyError(key)
    apps = read(conn)["apps"]
    apps[key] = {**(apps.get(key) or {}), **changes}
    db.set_app_meta(conn, KEY, json.dumps({"apps": apps}))
    _cache.pop(str(db_path), None)


def save(conn, db_path, key: str, address: str, menu: bool) -> None:
    _store(conn, db_path, key, address=_address(address), menu=menu)


def set_address(conn, db_path, key: str, address: str) -> None:
    _store(conn, db_path, key, address=_address(address))


def set_menu(conn, db_path, key: str, on: bool) -> None:
    _store(conn, db_path, key, menu=on)


def set_on(conn, db_path, key: str, on: bool) -> None:
    _store(conn, db_path, key, off=not on)


def is_on(db_path, key: str) -> bool:
    return not (config(db_path)["apps"].get(key) or {}).get("off")


def at_root(db_path, host: str) -> str | None:
    """The app a host name opens at its root: one given that address, else a name starting with the app's key and a dot ("plack.")."""
    kept = config(db_path)["apps"]
    first = host.split(".")[0] if "." in host else ""
    for key, *_, module in APPS:
        address = (kept.get(key) or {}).get("address", "")
        if modules.is_enabled(module) and is_on(db_path, key) and (host == hostname(address) if address else first == key):
            return key
    return None


def url(db_path, key: str, scheme: str) -> str:
    address = (config(db_path)["apps"].get(key) or {}).get("address", "")
    if not address:
        return f"/{key}"
    return (address if "://" in address else f"{scheme}://{address}") + f"/{key}"


def shown_keys() -> list[str]:
    """The apps whose module is on, in their order: the views of Settings > Web apps."""
    return [key for key, *_, module in APPS if modules.is_enabled(module)]


def listed(db_path, scheme: str) -> list[dict[str, Any]]:
    """The apps whose module is on, with their address and link. A deactivated app has no profile menu link."""
    kept = config(db_path)["apps"]
    return [{"key": key, "title": title, "icon": icon, "description": what, "url": url(db_path, key, scheme),
             "address": (kept.get(key) or {}).get("address", ""), "menu": bool((kept.get(key) or {}).get("menu", True)) and is_on(db_path, key),
             "linked": bool((kept.get(key) or {}).get("menu", True)), "on": is_on(db_path, key)}
            for key, title, icon, what, module in APPS if modules.is_enabled(module)]
