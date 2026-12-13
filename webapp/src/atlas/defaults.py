"""Map defaults (István 2026-12-12): what a new map starts from, and what the map maker's changed dots and "Back to the defaults"
compare with. Saved in app_meta as one JSON object; Settings > PDF engine > Maps edits it."""

from __future__ import annotations

import json
import sqlite3

from .. import db

KEY = "atlas_map_defaults"
LEGENDS = ("", "side", "below")
PAGES = ("A4_landscape", "A4_portrait", "A3_landscape", "A3_portrait", "A5_landscape", "A5_portrait", "Letter_landscape", "Letter_portrait")
BUILT_IN = {"mapType": "mixed", "page": "A4_landscape", "legend": "", "uniform": False, "relief": True, "reliefStrength": 0.28,
            "lang": "", "style": "auto", "accent": "", "grey": False}
MAP_TYPES = ("mixed", "political", "physical", "blank")


def clean(data: dict) -> dict:
    """Only known keys with values of the right shape; the rest falls back to the built-in ones."""
    out = dict(BUILT_IN)
    if not isinstance(data, dict):
        return out
    if data.get("mapType") in MAP_TYPES:
        out["mapType"] = data["mapType"]
    if isinstance(data.get("page"), str) and data["page"].strip():
        out["page"] = data["page"].strip()[:40]
    if data.get("legend") in LEGENDS:
        out["legend"] = data["legend"]
    if data.get("lang") in ("", "en", "ro"):
        out["lang"] = data["lang"]
    if isinstance(data.get("style"), str) and data["style"].strip():
        out["style"] = data["style"].strip()[:60]
    accent = data.get("accent")
    if isinstance(accent, str) and (accent == "" or (len(accent) == 7 and accent.startswith("#"))):
        out["accent"] = accent.upper()
    for key in ("uniform", "relief", "grey"):
        if isinstance(data.get(key), bool):
            out[key] = data[key]
    try:
        strength = float(data.get("reliefStrength", out["reliefStrength"]))
        out["reliefStrength"] = round(min(0.8, max(0.05, strength)), 2)
    except (TypeError, ValueError):
        pass
    return out


def load(conn: sqlite3.Connection) -> dict:
    raw = db.get_app_meta(conn, KEY)
    try:
        return clean(json.loads(raw)) if raw else dict(BUILT_IN)
    except ValueError:
        return dict(BUILT_IN)


def save(conn: sqlite3.Connection, data: dict) -> dict:
    out = clean(data)
    db.set_app_meta(conn, KEY, json.dumps(out))
    return out
