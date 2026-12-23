"""What the API and MCP call: plain functions over a connection returning JSON-ready dicts, failing with `EditError`."""

from __future__ import annotations

import sqlite3

from .. import modules
from ..api_write import EditError
from . import checks as document_checks, jobs, library, settings, spec as specs, themes


def _guard(run, *args):
    if not modules.is_enabled(jobs.MODULE):
        raise EditError("not_found", "The Texign module is off; turn it on in Settings, Modules")
    try:
        return run(*args)
    except (specs.SpecError, themes.ThemeError, ValueError, PermissionError) as exc:
        raise EditError("invalid", str(exc)) from exc


def public(job: dict) -> dict:
    return {k: job.get(k) for k in ("id", "state", "error", "file", "source", "created_at", "finished_at", "spec", "checks")}


def build(conn: sqlite3.Connection, data: dict | None = None, recipe: str = "", source: str = "api") -> dict:
    def run():
        base = library.recipe(conn, recipe)["spec"] if recipe else {}
        extra = dict(data or {})
        if "text" in extra:
            extra = {**specs.parse_text(str(extra.pop("text"))), **extra}
            if not extra.get("sources"):
                extra.pop("sources", None)
        return public(jobs.add(conn, specs.normalize(conn, {**base, **extra}), source))

    return _guard(run)


def check(conn: sqlite3.Connection, data: dict | None = None, recipe: str = "") -> dict:
    """What to fix before building, and the length, without building."""
    def run():
        base = library.recipe(conn, recipe)["spec"] if recipe else {}
        return document_checks.run(conn, specs.normalize(conn, {**base, **dict(data or {})}))

    return _guard(run)


def front(conn: sqlite3.Connection) -> dict:
    return {"front": _guard(settings.front, conn)}


def change_front(conn: sqlite3.Connection, changes: dict) -> dict:
    return {"front": _guard(settings.update_front, conn, dict(changes or {}))}


def job(conn: sqlite3.Connection, job_id: str) -> dict:
    found = _guard(jobs.get, conn, job_id)
    if found is None:
        raise EditError("not_found", "No such build")
    return public(found)


def builds(conn: sqlite3.Connection) -> dict:
    return {"builds": [public(j) for j in _guard(jobs.recent, conn)]}


def options(conn: sqlite3.Connection) -> dict:
    return _guard(lambda: {"options": settings.allowed(conn), "defaults": settings.get(conn), "themes": themes.listing(conn),
                           "front": settings.front(conn),
                           "source_forms": ["note:<uid or title>", "tag:<name>", "space:<name>", "file:<path in Files>"],
                           "text_form": "--article a.md, Some note --tag university --cite chicago"})


def change_settings(conn: sqlite3.Connection, changes: dict) -> dict:
    return {"defaults": _guard(settings.update, conn, dict(changes or {}))}


def save_theme(conn: sqlite3.Connection, name: str, colors: dict, base: str = themes.PLAIN) -> dict:
    return {"name": name, "colors": _guard(themes.save, conn, name, dict(colors or {}), base)}


def delete_theme(conn: sqlite3.Connection, name: str) -> dict:
    _guard(themes.delete, conn, name)
    if settings.get(conn)["theme"] == name:  # new documents go back to the built-in look
        _guard(settings.update, conn, {"theme": themes.PLAIN})
    return {"deleted": name}


def recipes(conn: sqlite3.Connection) -> dict:
    return {"recipes": _guard(library.recipes, conn)}


def save_recipe(conn: sqlite3.Connection, name: str, data: dict) -> dict:
    return _guard(library.save_recipe, conn, name, data)


def delete_recipe(conn: sqlite3.Connection, name: str) -> dict:
    return {"deleted": _guard(library.delete_recipe, conn, name)}
