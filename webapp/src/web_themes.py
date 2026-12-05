"""The colour themes a separate web app can offer: Curodav's own, each with the accent the account chose for it."""

from __future__ import annotations

from fastapi import Request

from .deps import THEMES, _cached_app_meta, accent_meta_key, theme_accent
from .readability import text_for

NAMES = {"fidelity": "Curodav"}


def choices(request: Request) -> list[dict[str, str]]:
    out = []
    for theme in THEMES:
        key = theme["key"]
        accent = theme_accent(key, _cached_app_meta(request, accent_meta_key(key), ""))["hex"]
        out.append({"key": key, "name": NAMES.get(key, theme["name"]), "accent": accent, "ink": text_for(accent)})
    return out
