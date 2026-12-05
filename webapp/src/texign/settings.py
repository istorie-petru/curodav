"""The choices a document starts from, kept as one record in app_meta and shared by the app, the API and MCP."""

from __future__ import annotations

import json
import sqlite3

from .. import db, notebook_latex
from . import themes

KEY = "notebook_export_defaults"
DEFAULTS = {"format": "texign", "together": "1", "doc_class": "article", "lang": "ro", "notes": "foot", "citations": "chicago", "sides": "two",
            "bibliography": "1", "theme": themes.PLAIN}


def get(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        stored = json.loads(db.get_app_meta(conn, KEY) or "{}")
    except ValueError:
        stored = {}
    return {**DEFAULTS, **{k: str(v) for k, v in stored.items() if k in DEFAULTS}}


def allowed(conn: sqlite3.Connection) -> dict[str, list[str]]:
    return {"format": ["texign", "print", "tex", "markdown"], "together": ["1", "0"], "doc_class": list(notebook_latex.CLASSES), "lang": list(notebook_latex.LANGS),
            "notes": list(notebook_latex.NOTES), "citations": list(notebook_latex.CITATIONS), "sides": ["two", "one"], "bibliography": ["1", "0"],
            "theme": list(themes.names(conn))}


def update(conn: sqlite3.Connection, changes: dict) -> dict[str, str]:
    """Stores the valid choices among `changes`; raises ValueError naming the first one that is not."""
    options = allowed(conn)
    clean = {}
    for key, value in changes.items():
        value = {True: "1", False: "0"}.get(value, value) if isinstance(value, bool) else value
        if key not in options or str(value) not in options[key]:
            raise ValueError(f"{key} cannot be {value!r}")
        clean[key] = str(value)
    chosen = {**get(conn), **clean}
    db.set_app_meta(conn, KEY, json.dumps(chosen))
    return chosen
