"""Writes the API's contract and its two clients from the server's own routes. Run it after changing a route or a model of /api/v1:

    PYTHONPATH=src ../.venv/bin/python scripts/build_api_clients.py           writes what changed
    PYTHONPATH=src ../.venv/bin/python scripts/build_api_clients.py --check   only says what would change; exit 1 when something would

api/openapi.json is the contract; static/api/curodav-api.js with its types beside it is the browser's client; the phones' is Kotlin
(build_api_kotlin.py) in the curodav-android repository, written when that folder is beside this one. canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import build_api_kotlin  # noqa: E402

STATIC = ROOT / "src" / "static" / "api"
ANDROID = ROOT.parents[1] / "curodav-android" / "core" / "sdk" / "src" / "main" / "kotlin" / "org" / "curodav" / "sdk"
METHODS = ("get", "post", "put", "patch", "delete")
NOTE = "Written by scripts/build_api_clients.py from api/openapi.json. Change the server's routes and models, not this file."


class Operation:
    """One call of the API, as both clients need it."""

    def __init__(self, path: str, method: str, spec: dict[str, Any]):
        self.id, self.path, self.method = spec["operationId"], path.removeprefix("/api/v1"), method.upper()
        self.about = " ".join((spec.get("description") or spec.get("summary") or "").split())
        self.params = [p for p in spec.get("parameters", []) if p["in"] in ("path", "query")]
        self.headers = [p for p in spec.get("parameters", []) if p["in"] == "header"]  # the browser's client sends them as options.headers
        content = (spec.get("requestBody") or {}).get("content") or {}
        self.sends = "form" if "multipart/form-data" in content else "json" if "application/json" in content else "bytes" if content else ""
        self.body = next(iter(content.values()), {}).get("schema") or {}
        good = next((v for k, v in sorted(spec["responses"].items()) if k.startswith("2")), {})
        kinds = good.get("content") or {}
        self.answer = (kinds.get("application/json") or {}).get("schema")
        self.gives = "json" if self.answer is not None else "file" if kinds else "none"


def operations(doc: dict[str, Any]) -> list[Operation]:
    return sorted((Operation(path, m, spec[m]) for path, spec in doc["paths"].items() for m in METHODS if m in spec), key=lambda o: o.id)


def _name(ref: str) -> str:
    return ref.rsplit("/", 1)[-1]


# ---------------------------------------------------------------- the browser

def _js(schema: dict[str, Any] | None, types: str = "") -> str:
    """A JSON schema as a type in JSDoc's words; `types` prefixes the models' names."""
    if not schema:
        return "any"
    if "$ref" in schema:
        return types + _name(schema["$ref"])
    if "const" in schema:
        return json.dumps(schema["const"])
    if "enum" in schema:
        return "(" + "|".join(json.dumps(v) for v in schema["enum"]) + ")"
    if "anyOf" in schema:
        return "(" + "|".join(dict.fromkeys(_js(s, types) for s in schema["anyOf"])) + ")"
    kind = schema.get("type")
    if kind == "array":
        if schema.get("prefixItems"):
            return "[" + ", ".join(_js(s, types) for s in schema["prefixItems"]) + "]"
        return f"Array<{_js(schema.get('items'), types)}>"
    if kind == "object":
        if schema.get("properties"):
            return "{" + ", ".join(f"{_key(k)}{'' if k in schema.get('required', []) else '?'}: {_js(s, types)}" for k, s in schema["properties"].items()) + "}"
        extra = schema.get("additionalProperties")
        return f"Record<string, {_js(extra, types) if isinstance(extra, dict) else 'any'}>"
    if schema.get("format") == "binary" or schema.get("contentMediaType"):
        return "Blob"
    return {"string": "string", "integer": "number", "number": "number", "boolean": "boolean", "null": "null"}.get(kind or "", "any")


def _key(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_$][\w$]*", name) else json.dumps(name)


def _comment(text: str) -> str:
    return text.replace("*/", "* /")


def javascript(doc: dict[str, Any]) -> str:
    ops = operations(doc)
    runtime = (ROOT / "scripts" / "api_client_runtime.js").read_text(encoding="utf-8")
    out = [f"/* The browser's client of Curodav's API: a method for every call of /api/v1, with a token of this page's own. {NOTE}",
           "   Types: curodav-api.types.js. canon: 23. Spheres and the ecosystem */", "", "/** operation: [method, path, what it sends, what it gives] */",
           "const OPERATIONS = {"]
    out += [f"  {o.id}: {json.dumps([o.method, o.path, o.sends, o.gives])}," for o in ops]
    out += ["};", "", runtime.rstrip(), "", "export class CurodavApi extends Client {"]
    for o in ops:
        args, doc_lines = [], []
        if o.params:
            args.append("params")
            fields = ", ".join(f"{_key(p['name'])}{'' if p.get('required') else '?'}: {_js(p['schema'])}" for p in o.params)
            doc_lines.append(f"@param {{{{{fields}}}}} {'params' if any(p.get('required') for p in o.params) else '[params]'}")
        if o.sends:
            args.append("body")
            shape = "BodyInit" if o.sends == "bytes" else _js(o.body, "import('./curodav-api.types.js').") + ("|FormData" if o.sends == "form" else "")
            doc_lines.append(f"@param {{{shape}}} body")
        gives = {"json": _js(o.answer, "import('./curodav-api.types.js')."), "file": "Blob", "none": "null"}[o.gives]
        doc_lines.append(f"@returns {{Promise<{gives}>}}")
        about = _comment(o.about + "".join(f" options.headers may name {p['name']}." for p in o.headers))
        out.append("  /** " + (about + " " if about else "") + " ".join(doc_lines) + " */")
        out.append(f"  {o.id}({', '.join([*args, 'options'])}) {{ return this.call(\"{o.id}\", {'params' if o.params else 'undefined'}, {'body' if o.sends else 'undefined'}, options); }}")
    out.append("}")
    return "\n".join(out) + "\n"


def javascript_types(doc: dict[str, Any]) -> str:
    out = [f"/* What the API answers, as types for an editor; no page loads this. {NOTE} */", ""]
    for name, schema in sorted(doc.get("components", {}).get("schemas", {}).items()):
        about = _comment(" ".join((schema.get("description") or "").split()))
        if schema.get("properties") is None:
            out.append(f"/** {about + ' ' if about else ''}@typedef {{{_js(schema)}}} {name} */")
            continue
        out.append(f"/**{' ' + about if about else ''}")
        out.append(f" * @typedef {{object}} {name}")
        for key, field in schema["properties"].items():
            shown = key if key in schema.get("required", []) else f"[{key}]"
            note = _comment(" ".join((field.get("description") or "").split()))
            out.append(f" * @property {{{_js(field)}}} {shown}{' ' + note if note else ''}")
        out.append(" */")
    return "\n".join(out) + "\n\nexport {};\n"


# ---------------------------------------------------------------- writing

def outputs() -> dict[Path, str]:
    from src import api_contract

    doc = api_contract.document()
    made = {ROOT / "api" / "openapi.json": api_contract.text(doc), STATIC / "curodav-api.js": javascript(doc), STATIC / "curodav-api.types.js": javascript_types(doc)}
    if ANDROID.is_dir():
        made |= {ANDROID / "api" / "ApiModels.kt": build_api_kotlin.models(doc, NOTE), ANDROID / "api" / "ApiCalls.kt": build_api_kotlin.calls(doc, operations(doc), NOTE)}
    return made


def stale() -> list[Path]:
    return [path for path, text in outputs().items() if not path.exists() or path.read_text(encoding="utf-8") != text]


def main() -> int:
    check = "--check" in sys.argv[1:]
    old = 0
    for path, text in outputs().items():
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        old += 1
        print(("out of date: " if check else "written: ") + str(path))
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    return 1 if check and old else 0


if __name__ == "__main__":
    raise SystemExit(main())
