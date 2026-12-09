"""Map symbols from two open icon sets that suit the map style (small, flat, 15×15 grid):

  Maki 8.2.0 by Mapbox        CC0  https://github.com/mapbox/maki
  Temaki 5.13.0 by Bryan Housel and contributors   CC0  https://github.com/rapideditor/temaki

A place takes a symbol with `symbol: ruins` (instead of a dot). Icons are downloaded once into
data/packs/icons/ and drawn in the place's colour. A few are drawn by Cartobench itself (BUILTIN,
released as CC0 like the sets above), e.g. the crossed swords for battles.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import packs

MAKI = "https://unpkg.com/@mapbox/maki@8.2.0/icons/{}.svg"
TEMAKI = "https://unpkg.com/@rapideditor/temaki@5.13.0/icons/{}.svg"

# symbol id: (icon set, icon file, English legend text, Romanian legend text)
SYMBOLS = {
    "ruins":     ("temaki", "ruins", "Archaeological site", "Sit arheologic"),
    "temple":    ("maki", "place-of-worship", "Temple or sanctuary", "Templu sau sanctuar"),
    "monument":  ("maki", "monument", "Monument", "Monument"),
    "obelisk":   ("temaki", "obelisk", "Obelisk or stela", "Obelisc sau stelă"),
    "statue":    ("temaki", "statue", "Statue", "Statuie"),
    "fortress":  ("maki", "castle", "Fortress", "Cetate"),
    "tower":     ("temaki", "tower", "Tower", "Turn"),
    "gate":      ("temaki", "gate", "Gate", "Poartă"),
    "wall":      ("temaki", "wall", "Wall or rampart", "Zid de apărare"),
    "necropolis": ("maki", "cemetery", "Necropolis", "Necropolă"),
    "tumulus":   ("temaki", "cairn", "Tumulus or cairn", "Tumul"),
    "port":      ("maki", "harbor", "Port", "Port"),
    "ship":      ("temaki", "sailboat", "Anchorage", "Ancoraj"),
    "mine":      ("temaki", "mineshaft_profile", "Mine", "Mină"),
    "mountain":  ("maki", "mountain", "Mountain", "Munte"),
    "volcano":   ("maki", "volcano", "Volcano", "Vulcan"),
    "spring":    ("maki", "water", "Spring or oasis", "Izvor sau oază"),
    "battle":    ("builtin", "swords", "Battle", "Bătălie"),
    "siege":     ("maki", "castle", "Siege", "Asediu"),
    "palace":    ("maki", "town-hall", "Palace", "Palat"),
    "library":   ("maki", "library", "Library or archive", "Bibliotecă sau arhivă"),
    "milestone": ("temaki", "milestone", "Milestone", "Bornă"),
    "landmark":  ("maki", "landmark", "Landmark", "Reper"),
    "city":      ("maki", "city", "City", "Oraș"),
    "town":      ("maki", "town", "Town", "Localitate"),
}

DIR = packs.PACKS_DIR / "icons"

_SWORD = ('<path d="M7.5 0.8 L8.25 2.1 L8.25 9.9 L6.75 9.9 L6.75 2.1 Z"/>'
          '<rect x="5.1" y="9.9" width="4.8" height="1.2" rx="0.4"/>'
          '<rect x="6.95" y="11.1" width="1.1" height="2.1"/>'
          '<circle cx="7.5" cy="13.75" r="0.8"/>')
# icons drawn here, on the same 15×15 grid
BUILTIN = {
    "swords": (f'<g transform="rotate(42 7.5 7.5)">{_SWORD}</g>'
               f'<g transform="rotate(-42 7.5 7.5)">{_SWORD}</g>'),
}


def label(symbol: str, lang: str | None) -> str:
    s = SYMBOLS[symbol]
    return s[3] if lang == "ro" else s[2]


def path(symbol: str) -> Path:
    """Local SVG file for a symbol, downloaded on first use."""
    if symbol not in SYMBOLS:
        raise KeyError(f"symbol (one of {', '.join(SYMBOLS)}), not {symbol!r}")
    kind, name, _, _ = SYMBOLS[symbol]
    if kind == "builtin":
        p = DIR / "builtin" / f"{name}.svg"
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15" viewBox="0 0 15 15">'
                         f'{BUILTIN[name]}</svg>')
        return p
    p = DIR / kind / f"{name}.svg"
    if not p.exists():
        packs._download((MAKI if kind == "maki" else TEMAKI).format(name), p)
    return p


def shapes(symbol: str) -> str:
    """The icon's drawing (its <path>, <circle> … elements), on a 15×15 grid, without fills."""
    text = path(symbol).read_text()
    body = re.search(r"<svg[^>]*>(.*)</svg>", text, re.S).group(1)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r'\s(fill|style|id)="[^"]*"', "", body)
    if path(symbol).parent.name == "builtin":
        return re.sub(r"\s+", " ", body).strip()
    return re.sub(r"\s+", " ", body).strip()


def colored_file(symbol: str, color: str, out_dir: Path, halo: str | None = "#FFFFFF") -> Path:
    """A copy of the icon in one colour (with a thin pale outline), for renderers that load files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{symbol}-{color.lstrip('#')}.svg"
    if not p.exists():
        inner = shapes(symbol)
        outline = (f'<g fill="none" stroke="{halo}" stroke-width="2.4" stroke-linejoin="round">{inner}</g>'
                   if halo else "")
        p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1.5 -1.5 18 18" width="18" height="18">'
                     f'{outline}<g fill="{color}">{inner}</g></svg>')
    return p
