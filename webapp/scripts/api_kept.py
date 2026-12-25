"""What the phone apps may rely on in /api/v1, kept in api/kept.json, so a later release can only add to the contract.

A server can run a year without updates while the phones keep updating from the F-Droid repository, and a server can be updated
while a phone is not. Both work only while the contract grows and never shrinks:
- every route (path and method) in kept.json is still served,
- every field an answer had is still in that answer's model,
- no body asks for a field it did not ask for before (an older phone would not send it).
tests/test_api_kept.py holds the live contract to kept.json. A route or field removed on purpose is listed under "removed" with
the reason, after the phones that used it are gone. After adding routes or fields, write the list again:

    uv run python scripts/api_kept.py --write
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

WEBAPP = Path(__file__).resolve().parents[1]
KEPT = WEBAPP / "api" / "kept.json"


def _ref_name(schema: Any) -> str | None:
    ref = schema.get("$ref") if isinstance(schema, dict) else None
    return ref.rsplit("/", 1)[-1] if ref else None


def _refs(schema: Any, out: set[str]) -> None:
    if isinstance(schema, dict):
        name = _ref_name(schema)
        if name:
            out.add(name)
        for value in schema.values():
            _refs(value, out)
    elif isinstance(schema, list):
        for value in schema:
            _refs(value, out)


def _closure(names: set[str], schemas: dict[str, Any]) -> set[str]:
    seen: set[str] = set()
    todo = list(names)
    while todo:
        name = todo.pop()
        if name in seen or name not in schemas:
            continue
        seen.add(name)
        found: set[str] = set()
        _refs(schemas[name], found)
        todo.extend(found - seen)
    return seen


def summary(document: dict[str, Any]) -> dict[str, Any]:
    """Routes, the field names each route's answer can carry (through every model it uses, so renaming a model changes nothing),
    and the fields each request body requires."""
    schemas = document.get("components", {}).get("schemas", {})
    routes: list[str] = []
    answer_fields: dict[str, list[str]] = {}
    bodies: set[str] = set()
    for path, methods in document.get("paths", {}).items():
        for method, op in methods.items():
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            route = f"{method.upper()} {path}"
            routes.append(route)
            answers: set[str] = set()
            for code, response in (op.get("responses") or {}).items():
                if str(code).startswith("2"):
                    _refs(response.get("content", {}), answers)
            fields = {f for name in _closure(answers, schemas) for f in (schemas[name].get("properties") or {})}
            if fields:
                answer_fields[route] = sorted(fields)
            _refs((op.get("requestBody") or {}).get("content", {}), bodies)
    return {
        "routes": sorted(routes),
        "answer_fields": dict(sorted(answer_fields.items())),
        "body_required": {name: sorted(schemas[name].get("required") or []) for name in sorted(_closure(bodies, schemas))},
    }


def lost(kept: dict[str, Any], now: dict[str, Any]) -> list[str]:
    """What the live contract took away from kept.json, minus what was removed on purpose ("removed" names a route, or a route
    and field as "GET /api/v1/x field")."""
    removed = set((kept.get("removed") or {}).keys())
    have_routes = set(now["routes"])
    problems = [f"route gone: {r}" for r in kept["routes"] if r not in have_routes and r not in removed]
    for route, fields in kept["answer_fields"].items():
        if route not in have_routes or route in removed:
            continue
        have = set(now["answer_fields"].get(route, []))
        problems += [f"answer field gone: {route} {f}" for f in fields if f not in have and f"{route} {f}" not in removed]
    for model, required in now["body_required"].items():
        before = kept["body_required"].get(model)
        if before is None:
            continue
        problems += [f"body field newly required: {model}.{f} (older phones do not send it)" for f in required if f not in before]
    return problems


def live() -> dict[str, Any]:
    sys.path.insert(0, str(WEBAPP))
    from src import api_contract

    return summary(api_contract.document())


def main() -> int:
    if "--write" not in sys.argv:
        print(__doc__)
        return 2
    removed = json.loads(KEPT.read_text(encoding="utf-8")).get("removed", {}) if KEPT.exists() else {}
    KEPT.write_text(json.dumps({**live(), "removed": removed}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {KEPT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
