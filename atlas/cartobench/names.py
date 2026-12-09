"""Names on the map for a year and a language, from config/names.yaml (see the comment there)."""

from __future__ import annotations

import re
from functools import lru_cache

import yaml

from . import packs


@lru_cache(maxsize=1)
def table() -> dict:
    return yaml.safe_load((packs.ROOT / "config" / "names.yaml").read_text(encoding="utf-8")) or {}


def lookup(kind: str, key: str, year: int | None, lang: str = "en") -> str | None:
    """The name of `key` (a name in the data) in `lang` in `year`, or None when the table has none."""
    t = table().get(kind) or {}
    v = t.get(key)
    if v is None:
        v = _folded(kind).get((key or "").casefold())
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return v.get(lang) or v.get("en")
    for e in v:  # names that changed: the first whose years include `year`
        if year is None or ((e.get("from") is None or year >= e["from"]) and (e.get("to") is None or year <= e["to"])):
            return e.get(lang) or e.get("en")
    return None


@lru_cache(maxsize=None)
def _folded(kind: str) -> dict:
    return {k.casefold(): v for k, v in (table().get(kind) or {}).items()}


def display(kind: str, key: str, year: int | None, lang: str = "en") -> str:
    return lookup(kind, key, year, lang) or key


_ABBR = [(r"\bMts\s*\.?$", "Mountains"), (r"\bMts\b\.?", "Mountains"), (r"\bRa\.$", "Range"), (r"\bRa\.", "Range"),
         (r"\bPen\.$", "Peninsula"), (r"\bIs\.$", "Islands"), (r"\bMt\.", "Mount")]


def clean_ne(name: str) -> str:
    """Natural Earth physical names ('ZAGROS MOUNTAINS', 'Lebanon Mts.') -> 'Zagros Mountains'."""
    n = " ".join((name or "").split())
    if n.isupper():
        n = " ".join(w.capitalize() if not w.startswith("’") else w for w in n.lower().split())
        n = re.sub(r"(?<=[’'])([a-z])", lambda m: m.group(1).lower(), n)
    for pat, rep in _ABBR:
        n = re.sub(pat, rep, n)
    return n.replace(" .", "").replace("’", "'").strip()


def year_text(year: int, lang: str = "en") -> str:
    """334 BC / AD 100 in English; 334 î.Hr. / 100 d.Hr. in Romanian."""
    y = int(year)
    if lang == "ro":
        return f"{-y} î.Hr." if y < 0 else (f"{y} d.Hr." if y < 1000 else str(y))
    return f"{-y} BC" if y < 0 else (f"AD {y}" if y < 1000 else str(y))
