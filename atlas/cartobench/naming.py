"""Words and folders the map maker makes for you: the title, subtitle and description of a map from its
region, year and what it shows, and the map's folder name from its title.

    title("middle-east", -334, "ro")                    -> "Orientul Apropiat în 334 î.Hr."
    subtitle({"states": 6, "cities": 24, "battle": 2}, "ro") -> "State, orașe și bătălii"
    description("middle-east", -334, {...}, "ro")        -> "Orientul Apropiat în 334 î.Hr.: 6 state, 24 de orașe și 2 bătălii."
    slug("Orientul Apropiat în 334 î.Hr.")               -> "orientul-apropiat-in-334-i-hr"

Each stays automatic until you change it; map.yaml records that with `map: {title_auto: false}` (and
subtitle_auto, description_auto).
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from . import names, recipes

# builtin kinds: (one, many) per language; the library's types bring their own names
KIND_WORDS = {
    "states": {"en": ("state", "states"), "ro": ("stat", "state")},
    "cities": {"en": ("city", "cities"), "ro": ("oraș", "orașe")},
    "rivers": {"en": ("river", "rivers"), "ro": ("râu", "râuri")},
    "lakes": {"en": ("sea or lake", "seas and lakes"), "ro": ("mare sau lac", "mări și lacuri")},
    "mountains": {"en": ("mountain range", "mountains"), "ro": ("munte", "munți")},
    "deserts": {"en": ("desert or plain", "deserts and plains"), "ro": ("deșert sau câmpie", "deșerturi și câmpii")},
    "points": {"en": ("other place", "other places"), "ro": ("alt loc", "alte locuri")},
}
AND = {"en": "and", "ro": "și"}
# the subtitle names what the map is about first (states, cities, your data), then the background
SUBTITLE_FIRST = ["states", "cities"]
SHORT = {"lakes": {"en": "seas", "ro": "mări"}, "deserts": {"en": "deserts", "ro": "deșerturi"},
         "points": {"en": "sites", "ro": "locuri"}}


def region_name(region, lang: str = "en") -> str | None:
    """A region as a title names it; None for an area of its own (a bbox)."""
    if not isinstance(region, str) or "," in region:
        return None
    n = names.lookup("regions", region, None, lang)
    if n:
        return n
    reg = recipes.regions().get(region)
    return re.sub(r"\s*\(.*?\)", "", reg["label"]) if reg else region


def title(region, year: int, lang: str = "en") -> str:
    when = names.year_text(int(year), lang)
    where = region_name(region, lang)
    if where is None:
        return f"Lumea în {when}" if lang == "ro" else f"The world in {when}"
    return f"{where} în {when}" if lang == "ro" else f"{where} in {when}"


def _words(kind: str, lang: str, types: dict | None) -> tuple[str, str]:
    if kind in KIND_WORDS:
        return KIND_WORDS[kind].get(lang) or KIND_WORDS[kind]["en"]
    t = (types or {}).get(kind)
    if t:
        n = (t.get("names") or {}).get(lang) or t["names"]["en"]
        return n["one"].lower(), n["many"].lower()
    return kind, kind


def _join(parts: list[str], lang: str) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + f" {AND.get(lang, 'and')} " + parts[-1]


def _order(counts: dict, types: dict | None) -> list[str]:
    from .catalog import KINDS
    order = KINDS + list(types or {})
    return sorted((k for k, n in counts.items() if n), key=lambda k: order.index(k) if k in order else len(order))


def subtitle(counts: dict, lang: str = "en", types: dict | None = None, most: int = 4) -> str:
    """What the map shows: "States, cities, battles and campaigns". The subject first (states, cities,
    your data), then rivers, seas, mountains …, at most `most` kinds."""
    from .catalog import KINDS
    shown = _order(counts, types)
    subject = [k for k in shown if k in SUBTITLE_FIRST or k not in KINDS]
    kinds = (subject + [k for k in shown if k not in subject])[:most]
    words = [(SHORT.get(k) or {}).get(lang) or _words(k, lang, types)[1] for k in kinds]
    s = _join(words, lang)
    return s[:1].upper() + s[1:]


def count_words(n: int, one: str, many: str, lang: str) -> str:
    if n == 1:
        return f"one {one}" if lang == "en" else f"1 {one}"
    if lang == "ro" and (n % 100 >= 20 or (n % 100 == 0 and n > 0)):
        return f"{n} de {many}"  # Romanian: 20 de orașe, but 19 orașe
    return f"{n} {many}"


def description(region, year: int, counts: dict, lang: str = "en", types: dict | None = None) -> str:
    """One sentence for "About this map": where, when, and how many of each kind it shows."""
    head = title(region, year, lang)
    parts = []
    for k in _order(counts, types):
        one, many = _words(k, lang, types)
        parts.append(count_words(int(counts[k]), one, many, lang))
    if not parts:
        return f"{head}."
    return f"{head}: {_join(parts, lang)}."


# --------------------------------------------------------------------------- folders

def slug(text: str) -> str:
    """ASCII folder name: lowercase letters, digits and dashes, at most 60 characters."""
    s = unicodedata.normalize("NFKD", text or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:60].rstrip("-") or "map"


def unique(base: str, maps_dir: Path, keep: str | None = None) -> str:
    """`base`, or base-2, base-3 … whichever is free in maps_dir (`keep`: a name that counts as free,
    the map's own folder)."""
    name, n = base, 2
    while (maps_dir / name).exists() and name != keep:
        suffix = f"-{n}"
        name, n = base[:60 - len(suffix)] + suffix, n + 1
    return name


MOVABLE = {"map.yaml", "overrides.yaml", "resolved.yaml", "needs-you.yaml", "build", "my-data"}


def movable(folder: Path) -> bool:
    """A folder the map maker may rename: only what it writes itself (an empty my-data/ included)."""
    for p in folder.iterdir():
        if p.name not in MOVABLE:
            return False
        if p.name == "my-data" and any(p.iterdir()):
            return False
    return True
