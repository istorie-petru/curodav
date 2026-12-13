"""Cover details that are worked out instead of typed (István 2026-12-10): a value that starts with "=" names a rule, filled in
when the document is shown or printed. A document keeps how often and when it was printed, and its number, in `printed`.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from .. import db, i18n, user_profile

COUNTER_KEY = "documents_id_counter"

# field: [(rule, label)]
RULES = {
    "author": [("=profile", i18n.N_("Your profile name"))],
    "version": [("=prints", i18n.N_("Goes up each time you print"))],
    "copyright": [("=year", i18n.N_("The year of the date")), ("=years", i18n.N_("From the first print to this year"))],
    "docid": [("=id", i18n.N_("Year and number, given at the first print"))],
    "date": [("=today", i18n.N_("Today")), ("=created", i18n.N_("The day it was made")), ("=printed", i18n.N_("The day it was last printed"))],
}
PRESETS = {
    "role": [i18n.N_("Student"), i18n.N_("Teacher"), i18n.N_("Researcher"), i18n.N_("Author"), i18n.N_("Editor")],
    "status": [i18n.N_("Draft"), i18n.N_("In review"), i18n.N_("Final")],
}
KNOWN = {rule for rules in RULES.values() for rule, _ in rules}


def options(conn: sqlite3.Connection) -> dict:
    """What each field's dropdown offers besides typing: {"rules": {field: [{uid, name}]}, "presets": {field: [text]}}."""
    presets = {k: [i18n.gettext(v) for v in values] for k, values in PRESETS.items()}
    presets["contact"] = [link["url"] for link in user_profile.links(conn) if link["url"]][:10]
    return {"rules": {k: [{"uid": r, "name": i18n.gettext(label)} for r, label in rules] for k, rules in RULES.items()}, "presets": presets}


def clean_printed(value) -> dict:
    p = value if isinstance(value, dict) else {}
    out = {"count": int(p["count"]) if str(p.get("count", "")).isdigit() else 0}
    for key in ("first", "last"):
        if isinstance(p.get(key), str) and len(p[key]) == 10:
            out[key] = p[key]
    if str(p.get("number", "")).isdigit():
        out["number"] = int(p["number"])
    return out


def mark_printed(conn: sqlite3.Connection, doc: dict) -> dict:
    """One more print: the count goes up, the dates move, and the first print takes the next document number."""
    p = clean_printed(doc.get("printed"))
    today = date.today().isoformat()
    p["count"] += 1
    p.setdefault("first", today)
    p["last"] = today
    if "number" not in p:
        n = int(db.get_app_meta(conn, COUNTER_KEY) or 0) + 1
        db.set_app_meta(conn, COUNTER_KEY, str(n))
        p["number"] = n
    return {**doc, "printed": p}


def _value(conn: sqlite3.Connection, rule: str, doc: dict, day: str) -> str:
    p = doc.get("printed") or {}
    this_year = str(date.today().year)
    if rule == "=profile":
        return user_profile.get(conn)["name"]
    if rule == "=prints":
        return str(p.get("count") or 1)
    if rule == "=year":
        return day[:4] or this_year
    if rule == "=years":
        first = (p.get("first") or day or this_year)[:4]
        return first if first == this_year else f"{first}–{this_year}"
    if rule == "=id":
        return f"{(p.get('first') or date.today().isoformat())[:4]}-{int(p.get('number') or 0):03d}" if p.get("number") else ""
    if rule == "=today":
        return date.today().isoformat()
    if rule == "=created":
        return doc.get("created") or date.today().isoformat()
    if rule == "=printed":
        return p.get("last") or date.today().isoformat()
    return ""


def resolve(conn: sqlite3.Connection, doc: dict, front: dict) -> tuple[dict, dict]:
    """The document and its cover details with every rule worked out; the date first, since the copyright year reads it."""
    day = _value(conn, doc["date"], doc, "") if doc["date"] in KNOWN else doc["date"]
    out = {**doc, "date": day}
    if out["author"] in KNOWN:
        out["author"] = _value(conn, out["author"], doc, day)
    details = {k: (_value(conn, v, doc, day) if v in KNOWN else v) for k, v in front.items()}
    if not out["author"]:
        out["author"] = details.get("author") or user_profile.get(conn)["name"]
    return out, {k: v for k, v in details.items() if v}
