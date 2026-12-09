"""Text measurement so labels can be placed before the SVG exists."""

from __future__ import annotations

import subprocess
from functools import lru_cache

from PIL import ImageFont

PT = 0.352778  # mm per point
_REF_PX = 200


@lru_cache(maxsize=None)
def font_file(family: str, weight: str) -> str:
    pattern = {"regular": f"{family}:regular", "semibold": f"{family}:semibold",
               "italic": f"{family}:italic"}[weight]
    return subprocess.run(["fc-match", "-f", "%{file}", pattern],
                          capture_output=True, text=True, check=True).stdout.strip()


@lru_cache(maxsize=None)
def _font(family: str, weight: str):
    return ImageFont.truetype(font_file(family, weight), _REF_PX)


def width_mm(text: str, size_pt: float, family: str, weight: str, letter_spacing: float = 0.0) -> float:
    w = _font(family, weight).getlength(text) / _REF_PX * size_pt * PT
    # spacing follows every character, the last one included (as QGIS and browsers do)
    return w + letter_spacing * len(text)


def wrap(text: str, max_mm: float, size_pt: float, family: str, weight: str) -> list[str]:
    lines, cur = [], ""
    for word in text.split(' '):
        trial = f"{cur} {word}".strip()
        if cur and width_mm(trial, size_pt, family, weight) > max_mm:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines
