"""The document spec: what to build and how. The window, the API, MCP, recipes and the short text form all produce this one shape."""

from __future__ import annotations

import re

from .. import notebook_latex
from . import settings

OPTIONS = ("doc_class", "lang", "notes", "citations", "sides", "together", "bibliography", "theme", "cover", "colophon", "endnotes", "notenumbers")
_KINDS = ("note", "tag", "file", "space")


class SpecError(ValueError):
    """A spec that cannot be built, with a message for the user."""


def _item(value: str, kind: str = "") -> str:
    value = value.strip()
    if kind:
        return f"{kind}:{value}"
    if value.partition(":")[0] in _KINDS and ":" in value:
        return value
    return f"file:{value}" if value.lower().endswith((".md", ".markdown")) else f"note:{value}"


def parse_text(text: str) -> dict:
    """`--article a.md, notes2, --tag university --cite chicago` as a spec. A name ending in .md is a file, any other a note."""
    parts = re.split(r"(?:^|(?<=[\s,]))--([a-z]+)\b", (text or "").strip())
    if parts[0].strip(" ,"):
        raise SpecError("The text form starts with a --word, such as --article")
    out: dict = {"sources": []}
    names = {"cite": "citations", "citations": "citations", "lang": "lang", "notes": "notes", "theme": "theme", "sides": "sides", "title": "title"}
    for flag, raw in zip(parts[1::2], parts[2::2]):
        value = raw.strip(" ,\"'")
        listed = [v.strip(" \"'") for v in value.split(",") if v.strip(" \"'")]
        if flag in ("article", "book"):
            out["doc_class"] = flag
            out["sources"] += [_item(v) for v in listed]
        elif flag in _KINDS:
            out["sources"] += [_item(v, flag) for v in listed]
        elif flag in names and value:
            out[names[flag]] = value
        elif flag == "separate":
            out["together"] = "0"
        elif flag == "cover":
            out["cover"] = value or "plain"
        elif flag == "colophon":
            out["colophon"] = "1"
        elif flag == "nobibliography":
            out["bibliography"] = "0"
        else:
            raise SpecError(f"Unknown or empty --{flag}")
    return out


def normalize(conn, data: dict) -> dict:
    """A complete spec from a partial one: choices left out come from the defaults."""
    if not isinstance(data, dict):
        raise SpecError("A spec is an object")
    data = dict(data)
    if "text" in data:
        data = {**parse_text(str(data.pop("text"))), **data}
    if "class" in data:
        data["doc_class"] = data.pop("class")
    unknown = set(data) - {"sources", "title", *OPTIONS}
    if unknown:
        raise SpecError(f"Unknown field {sorted(unknown)[0]}")
    sources = []
    for source in data.get("sources") or []:
        if isinstance(source, dict) and len(source) == 1:
            kind, value = next(iter(source.items()))
            if kind not in _KINDS:
                raise SpecError(f"A source is a note, tag, file or space, not {kind}")
            sources.append(_item(str(value), kind))
        elif isinstance(source, str) and source.strip():
            sources.append(_item(source))
        else:
            raise SpecError("A source is text or one {note|tag|file|space: name}")
    if not sources:
        raise SpecError("Name at least one source")
    allowed, defaults = settings.allowed(conn), settings.get(conn)
    out = {"sources": sources[:500], "title": str(data.get("title") or "")[:200]}
    for key in OPTIONS:
        value = data.get(key, defaults[key])
        value = ("1" if value else "0") if isinstance(value, bool) else str(value)
        if value not in allowed[key]:
            raise SpecError(f"{key} can be {', '.join(allowed[key])}, not {value}")
        out[key] = value
    return out


def latex_options(spec: dict) -> notebook_latex.Options:
    return notebook_latex.Options(spec["doc_class"], spec["lang"], spec["notes"], spec["citations"], spec["sides"] == "one",
                                  spec["bibliography"] != "0", spec["theme"], spec.get("cover", "none"), spec.get("colophon") == "1",
                                  spec.get("endnotes", "chapter"), spec.get("notenumbers", "chapter"))
