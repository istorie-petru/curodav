"""Document colour themes: Texign's own and the user's. The app's colour theme never reaches a document.

A theme is eight colours named as Texign names them, printed on white paper.
"""

from __future__ import annotations

import json
import re
import sqlite3

from .. import db, readability

PLAIN = "texign"
STORE = "texign_themes"
BORDO = {"ink": "#1f2328", "muted": "#6a737d", "rule": "#d0d4d9", "accent": "#963a45", "example": "#4f7149", "remark": "#647080",
         "warning": "#b0781f", "source": "#74624f"}  # Texign's own colours, what a new theme starts from
TOKENS = tuple(BORDO)
FLOORS = {"ink": 7.0, "accent": 6.9, "muted": 4.5, "example": 4.5, "remark": 4.5, "source": 4.5, "warning": 3.0}  # on white; Texign's accent is 6.96
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
PAPER = "#ffffff"


class ThemeError(ValueError):
    """A theme that cannot be used, with a message for the user."""


def custom(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    try:
        return json.loads(db.get_app_meta(conn, STORE) or "{}")
    except ValueError:
        return {}


def names(conn: sqlite3.Connection) -> dict[str, str]:
    return {PLAIN: "Texign Bordo", **{k: k for k in sorted(custom(conn))}}


def palette(conn: sqlite3.Connection, key: str) -> dict[str, str] | None:
    """The colours of a theme; None for Texign's own, which needs no change to the document."""
    if key in ("", PLAIN):
        return None
    found = custom(conn).get(key)
    if found is None:
        raise ThemeError(f"There is no theme {key}")
    return found


def listing(conn: sqlite3.Connection) -> list[dict]:
    return [{"key": k, "name": n, "built_in": k == PLAIN, "colors": palette(conn, k) or BORDO} for k, n in names(conn).items()]


def save(conn: sqlite3.Connection, name: str, colors: dict, base: str = PLAIN) -> dict[str, str]:
    """Adds or changes a theme of the user's. Colours left out come from the theme itself, or from `base` for a new one."""
    if not NAME.match(name or ""):
        raise ThemeError("A theme name has lowercase letters, digits and hyphens, at most 32")
    if name == PLAIN:
        raise ThemeError("Texign's own theme cannot be changed; save a copy under another name")
    stored = custom(conn)
    start = stored.get(name) or palette(conn, base) or BORDO
    unknown = set(colors) - set(TOKENS)
    if unknown:
        raise ThemeError(f"Unknown colour {sorted(unknown)[0]}; the colours are {', '.join(TOKENS)}")
    result = {}
    for token in TOKENS:
        value = "#" + str(colors.get(token) or start[token]).lstrip("#").lower()
        if not re.match(r"^#[0-9a-f]{6}$", value):
            raise ThemeError(f"{token} must be a colour such as #963a45")
        if token in FLOORS and token in colors and readability.contrast(value, PAPER) < FLOORS[token]:
            raise ThemeError(f"{token} is too light to read on white; it needs a contrast of {FLOORS[token]}:1")
        result[token] = value
    stored[name] = result
    db.set_app_meta(conn, STORE, json.dumps(stored))
    return result


def delete(conn: sqlite3.Connection, name: str) -> None:
    stored = custom(conn)
    if name not in stored:
        raise ThemeError(f"There is no theme of yours called {name}")
    del stored[name]
    db.set_app_meta(conn, STORE, json.dumps(stored))
