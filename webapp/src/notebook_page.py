"""The Notebook's own page (features/notebook.md): a list of views on the left (All, Pinned, Recent, Journal, Templates, Entries, then
every space with its tags) and the notes of the chosen view. A note opens over the page in the note window; its window links to the
note's full page. The rows come from the same lists the explorer used for the notes (explorer.py), so both agree.
"""

from __future__ import annotations
from . import i18n

import sqlite3
from typing import Any
from urllib.parse import urlencode

from . import clock, db, explorer, modules, tags
from .db import notebook as db_notebook

VIEWS = (("all", i18n.N_("All notes"), "notebook"), ("pinned", i18n.N_("Pinned"), "pin"), ("recent", i18n.N_("Recent"), "clock"), ("journal", i18n.N_("Journal"), "calendar"),
         ("templates", i18n.N_("Templates"), "copy"), ("terms", i18n.N_("Entries"), "tag"))
SORTS = (("updated", i18n.N_("Modified")), ("title", i18n.N_("Name")))
PINNED_CARDS = 6


def href(**values: str) -> str:
    pairs = {k: v for k, v in values.items() if v}
    return "/notebook" + ("?" + urlencode(pairs) if pairs else "")


def _open(item: dict[str, Any]) -> str:
    """Notes and templates open in the note window over the page; a glossary entry opens its own window."""
    return item["open_url"] + "/window" if item["type"] == "note" else item["open_url"]


# Documents is a view of the Notebook (István 2026-12-12): a tab after the notes' own, shown while its module is on.
APP_VIEWS = (("documents", i18n.N_("Documents"), "/documents", "texign"),)


def tabs(views: list[dict[str, Any]], active: str = "", space: str = "") -> list[dict[str, Any]]:
    """The Notebook's header tabs (István 2026-12-12: fewer views): Notes, Entries, Sources (István 2026-12-22), then Documents. `active` names the app
    view a Documents page is on; on the Notebook page Entries is lit on its own view and Notes on every other (All, Pinned,
    Recent, Journal, Templates and the spaces are in the folder tree at the right)."""
    on = next((v["key"] for v in views if v["on"]), "all")
    out = [{"url": href(), "label": i18n.N_("Notes"), "active": not active and on != "terms"},
           {"url": href(view="terms"), "label": i18n.N_("Entries"), "active": not active and on == "terms" and not space},
           {"url": "/notebook/sources", "label": i18n.N_("Sources"), "active": active == "sources"}]
    return out + [{"url": url, "label": name, "active": key == active} for key, name, url, module in APP_VIEWS if modules.is_enabled(module)]


def note_views(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """The note views with their counts, for the tabs of the Documents pages."""
    tree = explorer.tree(conn)
    counts = {"all": tree["notes"], **{s["key"]: s["count"] for s in tree["special"]}, **{n["key"]: n["count"] for n in tree["notebook"]}}
    return [{"key": k, "name": n, "count": counts.get(k, 0), "href": href(view="" if k == "all" else k), "on": False} for k, n, _ in VIEWS]


def app_tabs(conn: sqlite3.Connection, active: str) -> list[dict[str, Any]]:
    return tabs(note_views(conn), active)


def _entry_rows(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The Entries view (István 2026-12-13): sorted by type, then by name, each row showing its type (with the type's own icon and colour)
    and its space. An entry has no space of its own, so it is the space of the notes it is attached to (the most common one), else none."""
    looks = db.entry_kind_looks(conn)
    subjects = {s["name"]: s["color"] for s in db.list_entry_subjects(conn)}
    terms = {t["uid"]: t for t in db.list_glossary_terms(conn)}
    note_space = {n["uid"]: n["space"] or "" for n in db_notebook.notebook_rows(conn)}
    spaces: dict[str, dict[str, int]] = {}
    for r in conn.execute("SELECT term_uid, notebook_uid FROM notebook_glossary_terms"):
        name = note_space.get(r["notebook_uid"], "")
        if name:
            used = spaces.setdefault(r["term_uid"], {})
            used[name] = used.get(name, 0) + 1
    out = []
    for row in rows:
        kind = row.get("type_name") or db.ENTRY_KIND_DEFAULT
        look = looks.get(kind, {"icon": "tag", "color": "teal"})
        used = spaces.get(row["uid"], {})
        subject = (terms.get(row["uid"]) or {}).get("subject") or ""
        space = max(used, key=lambda k: (used[k], k)) if used else ""
        out.append({**row, "icon": look["icon"] or "tag", "color": look["color"] or "teal", "kind": kind,
                    "space": space, "space_look": tags.space_look(conn, space) if space else None,
                    "subject": subject, "subject_color": subjects.get(subject, "gray")})
    return sorted(out, key=lambda r: (r["kind"].casefold(), r["title"].casefold()))


def context(conn: sqlite3.Connection, view: str = "all", space: str = "", tag: str = "", q: str = "", sort: str = "updated") -> dict[str, Any]:
    tree = explorer.tree(conn)
    view = view if view in dict((k, n) for k, n, _ in VIEWS) else "all"
    sort = sort if sort in dict(SORTS) else "updated"
    if space:
        rows = explorer.special_items(conn, ("notebook:tag:" + space + "|" + tag) if tag else ("notebook:space:" + space), q, sort)
        title = tag or next((s["name"] for s in tree["spaces"] if s["key"] == space), space)
    elif view == "all":
        rows = explorer.special_items(conn, "notebook", q, sort)
        title = i18n.N_("All notes")
    else:
        rows = explorer.special_items(conn, view, q, sort)
        title = dict((k, n) for k, n, _ in VIEWS)[view]
    counts = {"all": tree["notes"], **{s["key"]: s["count"] for s in tree["special"]}, **{n["key"]: n["count"] for n in tree["notebook"]}}
    views = [{"key": k, "name": n, "icon": i, "count": counts.get(k, 0), "href": href(view="" if k == "all" else k),
              "on": not space and view == k} for k, n, i in VIEWS]
    spaces = [{"key": s["key"], "name": s["name"], "icon": s["icon"], "color": s["color"], "count": s["notes"], "href": href(space=s["key"]),
               "on": space == s["key"] and not tag, "open": space == s["key"],
               "tags": [{"name": t["name"], "count": t["count"], "href": href(space=s["key"], tag=t["name"]), "on": space == s["key"] and tag == t["name"]}
                        for t in s["tags"] if t["count"]]}
              for s in tree["spaces"] if s["notes"]]
    for row in rows:
        row["open"] = _open(row)
    if view == "terms" and not space:
        rows = _entry_rows(conn, rows)
    pinned = []
    if view == "all" and not space and not q:
        pinned = [{**r, "open": _open(r)} for r in explorer.special_items(conn, "pinned", "", "updated")[:PINNED_CARDS]]
    return {"views": views, "nb_tabs": tabs(views, "", space), "spaces": spaces, "rows": rows, "pinned": pinned, "title": title, "view": view, "space": space, "tag": tag, "q": q,
            "sort": sort, "sorts": [{"value": k, "name": n} for k, n in SORTS], "unfiled": explorer.UNFILED, "current_week": db.week_key(clock.today())}
