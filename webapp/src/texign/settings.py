"""The choices a document starts from, kept as one record in app_meta and shared by the app, the API and MCP."""

from __future__ import annotations

import json
import sqlite3

from .. import db, i18n, notebook_latex
from . import themes

KEY = "notebook_export_defaults"
DEFAULTS = {"format": "texign", "together": "1", "doc_class": "article", "lang": "ro", "notes": "foot", "citations": "chicago", "sides": "two",
            "bibliography": "1", "theme": themes.PLAIN, "cover": "none", "colophon": "0",
            "endnotes": "chapter", "notenumbers": "chapter"}
COVERS = {"none": "No cover", "plain": "Plain cover", "modern": "Modern cover", "photo": "Photo cover"}  # Photo: István 2026-12-20, "picture first, strong type"
FRONT_KEY = "texign_front"
COVER = ("author", "organization", "department", "role", "contact", "version", "status", "location", "copyright", "docid")  # cover and colophon details
# My details (István 2026-12-17): who makes the documents, typed once; letters, signatures, logos and titles take them when a part
# leaves them empty. Name, role, organisation and place are the cover's own.
ME = ("author", "role", "organization", "address", "location", "phone", "email", "logo", "signature")
FRONT = COVER + ("address", "phone", "email", "logo", "signature")


def get(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        stored = json.loads(db.get_app_meta(conn, KEY) or "{}")
    except ValueError:
        stored = {}
    chosen = {**DEFAULTS, **{k: str(v) for k, v in stored.items() if k in DEFAULTS}}
    chosen["lang"] = _language(conn, stored.get("lang"))
    return chosen


def _language(conn: sqlite3.Connection, stored: str | None) -> str:
    """A new document's language is the Language card's Documents choice; a language only Texign speaks (French) is kept
    here, and so is an older stored choice until the card's Documents row is first set."""
    card = db.get_app_meta(conn, "language_documents")
    if stored in notebook_latex.LANGS and (stored not in i18n.LANGS or card is None):
        return stored
    if card is None:  # never chosen on the card: Texign's own default, as before languages came
        return DEFAULTS["lang"]
    return i18n.output_language(conn, "documents")


def follow_language_card(conn: sqlite3.Connection) -> None:
    """Called when the Language card's Documents row changes: new documents follow it again."""
    try:
        stored = json.loads(db.get_app_meta(conn, KEY) or "{}")
    except ValueError:
        return
    if stored.pop("lang", None) is not None:
        db.set_app_meta(conn, KEY, json.dumps(stored))


def allowed(conn: sqlite3.Connection) -> dict[str, list[str]]:
    return {"format": ["texign", "print", "tex", "markdown"], "together": ["1", "0"], "doc_class": list(notebook_latex.CLASSES), "lang": list(notebook_latex.LANGS),
            "notes": list(notebook_latex.NOTES), "citations": list(notebook_latex.CITATIONS), "sides": ["two", "one"], "bibliography": ["1", "0"],
            "theme": list(themes.names(conn)), "cover": list(COVERS), "colophon": ["1", "0"],
            "endnotes": list(notebook_latex.ENDNOTES), "notenumbers": list(notebook_latex.NOTENUMBERS)}


def update(conn: sqlite3.Connection, changes: dict) -> dict[str, str]:
    """Stores the valid choices among `changes`; raises ValueError naming the first one that is not."""
    options = allowed(conn)
    clean = {}
    for key, value in changes.items():
        value = {True: "1", False: "0"}.get(value, value) if isinstance(value, bool) else value
        if key not in options or str(value) not in options[key]:
            raise ValueError(f"{key} cannot be {value!r}")
        clean[key] = str(value)
    chosen = {**get(conn), **clean}
    stored = dict(chosen)
    if chosen["lang"] in i18n.LANGS:  # English and Romanian are the Language card's Documents row; French stays here
        if "lang" in clean:
            db.set_app_meta(conn, "language_documents", clean["lang"])
        stored.pop("lang")
    db.set_app_meta(conn, KEY, json.dumps(stored))
    return chosen


def front(conn: sqlite3.Connection) -> dict[str, str]:
    """The details a cover and a colophon print: organization, department, role, contact, version and so on; empty ones are left out."""
    try:
        stored = json.loads(db.get_app_meta(conn, FRONT_KEY) or "{}")
    except ValueError:
        stored = {}
    return {k: str(stored.get(k) or "") for k in FRONT}


def _address(value) -> str:
    """An address keeps its lines (four at most)."""
    rows = [" ".join(r.split())[:200] for r in str(value or "").replace("\r", "").split("\n")]
    return "\n".join([r for r in rows if r][:4])


def update_front(conn: sqlite3.Connection, changes: dict) -> dict[str, str]:
    unknown = set(changes) - set(FRONT)
    if unknown:
        raise ValueError(f"Unknown cover detail {sorted(unknown)[0]}; the details are {', '.join(FRONT)}")
    chosen = {**front(conn), **{k: (_address(v) if k == "address" else " ".join(str(v or "").split())[:300]) for k, v in changes.items()}}
    db.set_app_meta(conn, FRONT_KEY, json.dumps(chosen))
    return chosen
