"""The API's contract as pages a person can read (Settings, Connections, REST API): the calls by area, each with what it takes and what
it answers. Drawn from the same document the clients are written from, so it cannot fall behind. canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from . import api_contract

WORDS = {"string": "text", "integer": "whole number", "number": "number", "boolean": "true or false", "null": "null"}
NAMES = {"citations": "Citations", "media": "Library (Plack)", "media/music": "Music (Sound)", "media/art": "Art (Pineart)", "media/videos": "Videos",
         "documents": "Documents", "captures": "Captures", "finance": "Finance (Purse)", "notebook": "Notebook, for the phone",
         "token": "The token in use", "openapi.json": "This document", "problems": "Problems of an app"}


@lru_cache(maxsize=1)
def document() -> dict[str, Any]:
    return api_contract.document()


def shape(schema: dict[str, Any] | None, indent: int = 0, inside: tuple[str, ...] = ()) -> str:
    """A schema as an answer looks, with the kind of each value in its place; a `?` marks a field that may be left out."""
    if not schema:
        return "anything"
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return f"{name} (as above)" if name in inside else shape(document()["components"]["schemas"][name], indent, (*inside, name))
    if "const" in schema or "enum" in schema:
        return " | ".join(f'"{v}"' if isinstance(v, str) else str(v) for v in schema.get("enum", [schema.get("const")]))
    if "anyOf" in schema:
        return " or ".join(dict.fromkeys(shape(s, indent, inside) for s in schema["anyOf"]))
    kind = schema.get("type")
    if kind == "array":
        return f"[ {shape(schema.get('items'), indent, inside)}, ... ]" if not schema.get("prefixItems") else "[ " + ", ".join(shape(s, indent, inside) for s in schema["prefixItems"]) + " ]"
    if schema.get("properties"):
        pad, needed = "  " * (indent + 1), schema.get("required", [])
        rows = [f"{pad}{key}{'' if key in needed else '?'}: {shape(field, indent + 1, inside)}" for key, field in schema["properties"].items()]
        return "{\n" + "\n".join(rows) + "\n" + "  " * indent + "}"
    if kind == "object":
        extra = schema.get("additionalProperties")
        return f"{{ any name: {shape(extra, indent, inside)} }}" if isinstance(extra, dict) and extra else "{ ... }"
    if schema.get("format") == "binary" or schema.get("contentMediaType"):
        return "a file"
    return WORDS.get(kind or "", "anything")


def _area(path: str) -> str:
    parts = path.split("/")
    return "/".join(parts[:2]) if parts[0] == "media" and "/".join(parts[:2]) in NAMES else parts[0]


def _call(path: str, method: str, spec: dict[str, Any]) -> dict[str, Any]:
    status, good = next((s, r) for s, r in sorted(spec["responses"].items()) if s.startswith("2"))
    content = good.get("content", {})
    answer = "Nothing (204)" if status == "204" else shape(content["application/json"].get("schema")) if "application/json" in content else "A file: " + ", ".join(content)
    sends = next(iter(spec.get("requestBody", {}).get("content", {}).items()), None)
    return {"method": method.upper(), "path": f"/{path}", "id": spec["operationId"], "about": " ".join((spec.get("description") or "").split()),
            "params": [{"name": p["name"], "where": "in the address" if p["in"] == "path" else "after the ?", "needed": bool(p.get("required")),
                        "kind": shape(p["schema"])} for p in spec.get("parameters", []) if p["in"] in ("path", "query")],
            "sends": shape(sends[1].get("schema")) if sends else "", "answer": answer}


@lru_cache(maxsize=1)
def areas() -> dict[str, dict[str, Any]]:
    """{area: {name, calls}} in the order of their names."""
    found: dict[str, list[dict[str, Any]]] = {}
    for path, ways in sorted(document()["paths"].items()):
        short = path.removeprefix(api_contract.PREFIX + "/")
        for method in ("get", "post", "put", "patch", "delete"):
            if method in ways:
                found.setdefault(_area(short), []).append(_call(short, method, ways[method]))
    named = {key: {"key": key.replace("/", "-"), "name": NAMES.get(key, key.replace("-", " ").capitalize()), "calls": calls} for key, calls in found.items()}
    return {a["key"]: a for a in sorted(named.values(), key=lambda a: a["name"].lower())}
