"""What Texign keeps in Files: the built documents and the saved recipes (`name.texign.json`, a spec under a name)."""

from __future__ import annotations

import io
import json
import sqlite3

from .. import explorer_files, volumes
from . import jobs, spec as specs

SUFFIX = ".texign.json"


def _folder(conn: sqlite3.Connection) -> str:
    parent, name = jobs.FOLDER
    rel = f"{parent}/{name}"
    home = explorer_files.resolve(conn, parent)
    if home is None:
        raise PermissionError("Files is not set up on this server")
    home.mkdir(parents=True, exist_ok=True)
    explorer_files.resolve(conn, rel).mkdir(exist_ok=True)
    return rel


def keep(conn: sqlite3.Connection, name: str, stream, conflict: str = "keep_both") -> str:
    return explorer_files.save_upload(conn, _folder(conn), name, stream, conflict)


def write_recipe(conn: sqlite3.Connection, name: str, spec: dict) -> str:
    return keep(conn, name + SUFFIX, io.BytesIO(json.dumps(spec, ensure_ascii=False, indent=2).encode()), "replace")


def recipes(conn: sqlite3.Connection) -> list[dict]:
    root = explorer_files.resolve(conn, volumes.ROOT)
    out = []
    if root is None or not root.is_dir():
        return out
    for path in sorted(root.rglob("*" + SUFFIX)):
        if any(p.startswith(".") for p in path.relative_to(root).parts) or path.stat().st_size > 100_000:
            continue
        try:
            spec = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        out.append({"name": path.name[: -len(SUFFIX)], "path": volumes.ROOT + "/" + path.relative_to(root).as_posix(), "spec": spec})
    return out[:200]


def recipe(conn: sqlite3.Connection, name: str) -> dict:
    found = next((r for r in recipes(conn) if name in (r["name"], r["path"])), None)
    if found is None:
        raise specs.SpecError(f"There is no recipe {name}")
    return found


def save_recipe(conn: sqlite3.Connection, name: str, data: dict) -> dict:
    name = (name or "").strip()
    if not name or any(c in name for c in '/\\:*?"<>|') or name.startswith("."):
        raise specs.SpecError("A recipe needs a plain name")
    path = write_recipe(conn, name, specs.normalize(conn, data))
    return recipe(conn, path)


def delete_recipe(conn: sqlite3.Connection, name: str) -> str:
    """Moves a recipe to the Files bin."""
    path = recipe(conn, name)["path"]
    if not explorer_files.to_bin(conn, path):
        raise specs.SpecError("That recipe cannot be deleted")
    return path
