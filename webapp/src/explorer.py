"""The explorer: the Notebook and the Library as one folder tree and one list (features/explorer.md).

Folders are spaces, then the tags of a space (which hold notes) and a Library group of entry kinds (which hold entries). Nothing is
stored for the explorer itself: every list is read from notes and entries, and a quick edit goes through the same functions as their own pages.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import db, library_query, media, modules, tags
from .db import notebook as db_notebook

UNFILED = "~"  # the folder token for items with no space
PAGE = 60


def _notes_on() -> bool:
    return modules.is_enabled("notebook")


def _entries_on() -> bool:
    return modules.is_enabled("library")


def _entry_kinds(conn: sqlite3.Connection, entries: list[dict[str, Any]]) -> dict[str, media.Kind]:
    return {t: db.kind_of(conn, t) for t in {e["type"] for e in entries}}


def tree(conn: sqlite3.Connection) -> dict[str, Any]:
    """The folder tree: a node per space (and Unfiled), with its tag folders and its entry kinds, and the totals."""
    notes = db_notebook.notebook_rows(conn) if _notes_on() else []
    entries = db.list_citations(conn) if _entries_on() else []
    kinds = _entry_kinds(conn, entries)
    spaces: dict[str, dict[str, Any]] = {}
    names = [r["name"] for r in conn.execute("SELECT name FROM label_groups ORDER BY name COLLATE NOCASE")]

    def node(space: str) -> dict[str, Any]:
        key = space or UNFILED
        if key not in spaces:
            look = tags.space_look(conn, space) if space else {"name": "Unfiled", "color": "gray", "icon": "inbox"}
            spaces[key] = {"key": key, "name": look["name"], "color": look["color"], "icon": look["icon"], "notes": 0, "tags": {}, "kinds": {}, "entries": 0}
        return spaces[key]

    for name in names:
        node(name)
    for t in tags.list_tags(conn):
        if t["space"]:
            node(t["space"])["tags"].setdefault(t["name"], {"name": t["name"], "color": t["color"], "icon": t["icon"], "count": 0})
    for n in notes:
        s = node(n["space"] or "")
        s["notes"] += 1
        for t in n.get("tag_items") or []:
            if not t.get("is_space"):
                e = s["tags"].setdefault(t["name"], {"name": t["name"], "color": t["color"], "icon": t["icon"], "count": 0})
                e["count"] += 1
    for c in entries:
        s = node(c.get("space") or "")
        s["entries"] += 1
        kind = kinds[c["type"]]
        k = s["kinds"].setdefault(c["type"], {"key": c["type"], "name": kind.name, "icon": kind.icon, "count": 0})
        k["count"] += 1
    ordered = sorted(spaces.values(), key=lambda s: (s["key"] == UNFILED, s["name"].lower()))
    for s in ordered:
        s["tags"] = sorted(s["tags"].values(), key=lambda t: t["name"].lower())
        s["kinds"] = sorted(s["kinds"].values(), key=lambda k: k["name"].lower())
    years = db.list_journal_years(conn) if _notes_on() else []
    terms = db.list_glossary_terms(conn) if _notes_on() else []
    special = [
        {"key": "recent", "name": "Recent", "icon": "clock", "count": min(RECENT, len(notes))},
        {"key": "pinned", "name": "Pinned", "icon": "pin", "count": sum(1 for n in notes if n.get("pinned"))},
    ] if _notes_on() else []
    notebook = [
        {"key": "journal", "name": "Journal", "icon": "calendar", "color": "amber", "count": sum(y["count"] for y in years),
         "children": [{"key": "journal:" + y["name"], "name": y["name"], "icon": "calendar", "count": y["count"]} for y in years]},
        {"key": "terms", "name": "Entries", "icon": "tag", "color": "teal", "count": len(terms), "children": _term_groups(terms)},
        {"key": "templates", "name": "Templates", "icon": "copy", "color": "sand", "count": len(db.list_notebook_documents(conn, scope="templates")), "children": []},
    ] if _notes_on() else []
    library = []
    if _entries_on():
        by_status = {}
        for c in entries:
            by_status[c.get("status") or ""] = by_status.get(c.get("status") or "", 0) + 1
        library = [{"key": "lib:" + k, "name": label, "icon": icon, "count": by_status.get(k, 0), "children": []} for k, label, icon in LIBRARY_FOLDERS]
    shown = [s for s in ordered if s["key"] != UNFILED or s["notes"] or s["entries"]]
    apps = []
    if _notes_on():
        # The Notebook application, laid out as the Notebook home of the released version: the journal, entries and templates,
        # then one folder per space holding its notes (and that space's tag folders), then Unfiled.
        apps.append({"key": "notebook", "name": "Notebook", "icon": "notebook", "count": len(notes),
                     "children": [{"key": f["key"], "name": f["name"], "icon": f["icon"], "count": f["count"]} for f in notebook]
                     + [{"key": "notebook:space:" + s["key"], "name": s["name"], "icon": s["icon"], "count": s["notes"]} for s in shown if s["notes"]]})
    if _entries_on():
        # The Library application: one folder per kind of entry, across spaces, then the reading and watching states.
        by_kind: dict[str, dict] = {}
        for s in shown:
            for k in s["kinds"]:
                row = by_kind.setdefault(k["key"], {"key": "library:type:" + k["key"], "name": k["name"], "icon": k["icon"], "count": 0})
                row["count"] += k["count"]
        from . import explorer_music, explorer_pictures

        music = explorer_music.tree(conn)  # music is part of the Library: its folder sits beside the kinds
        apps.append({"key": "library", "name": "Library", "icon": "library", "count": len(entries),
                     "children": sorted(by_kind.values(), key=lambda r: r["name"].lower())
                     + ([{"key": "music", "name": "Music", "icon": "music", "count": music["count"]}] if music else [])
                     + [{"key": "pictures", "name": "Pictures", "icon": "image", "count": explorer_pictures.count(conn)}]
                     + [{k: v for k, v in f.items() if k != "children"} for f in library]})
    return {"spaces": shown, "notes": len(notes), "entries": len(entries), "special": special, "notebook": notebook, "library": library, "apps": apps}


LIBRARY_FOLDERS = (("current", "In progress", "play"), ("planned", "Planned", "bookmark"), ("paused", "On hold", "pause"), ("finished", "Finished", "check"))


RECENT = 20


def _term_groups(terms: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The Entries folder's sub-folders: one per kind, then one per subject, with their counts."""
    kinds: dict[str, int] = {}
    subjects: dict[str, int] = {}
    for t in terms:
        kinds[t.get("kind") or "Entry"] = kinds.get(t.get("kind") or "Entry", 0) + 1
        if t.get("subject"):
            subjects[t["subject"]] = subjects.get(t["subject"], 0) + 1
    return ([{"key": "terms:kind:" + k, "name": k, "icon": "tag", "count": n} for k, n in sorted(kinds.items(), key=lambda x: x[0].lower())]
            + [{"key": "terms:subject:" + s, "name": s, "icon": "bookmark", "count": n} for s, n in sorted(subjects.items(), key=lambda x: x[0].lower())])


def special_items(conn: sqlite3.Connection, folder: str, query: str = "", sort: str = "updated") -> list[dict[str, Any]]:
    """The items of a folder that is not a space: Recent, Pinned, the Journal (or one year of it), the glossary Entries and the Templates."""
    if folder == "notebook" or folder.startswith("notebook:"):
        if not _notes_on():
            return []
        looks = db.notebook_note_type_looks(conn)
        rows = db_notebook.notebook_rows(conn)
        if folder == "notebook":
            picked = sorted(rows, key=lambda n: n["updated_at"] or "", reverse=True)[:RECENT]
        elif folder.startswith("notebook:tag:"):
            space_key, _, tag_name = folder[len("notebook:tag:"):].partition("|")
            want = "" if space_key == UNFILED else space_key
            picked = [n for n in rows if (n["space"] or "").lower() == want.lower() and tag_name in {t["name"] for t in n.get("tag_items") or []}]
        else:
            space_key = folder[len("notebook:space:"):]
            want = "" if space_key == UNFILED else space_key
            picked = [n for n in rows if not n["journal_week"] and (n["space"] or "").lower() == want.lower()]
        out = [_note_item(n, looks) for n in picked]
        return _page(out, query, sort, 0, 100000)[0] if folder != "notebook" else out
    if folder == "library" or folder.startswith("library:type:"):
        if not _entries_on() or folder == "library":
            return []
        kind = folder[len("library:type:"):]
        entries = [c for c in db.list_citations(conn) if c["type"] == kind]
        kinds = _entry_kinds(conn, entries)
        out = [_entry_item(c, kinds[c["type"]], media.status_label(c["status"], kinds[c["type"]].verb) if c.get("status") in media.STATUS_KEYS else "") for c in entries]
        return _page(out, query, sort, 0, 100000)[0]
    if folder.startswith("lib:"):
        if not _entries_on():
            return []
        status = folder[4:]
        entries = [c for c in db.list_citations(conn) if (c.get("status") or "") == status]
        kinds = _entry_kinds(conn, entries)
        out = [_entry_item(c, kinds[c["type"]], media.status_label(status, kinds[c["type"]].verb)) for c in entries]
        return _page(out, query, sort, 0, 100000)[0]
    if not _notes_on():
        return []
    looks = db.notebook_note_type_looks(conn)
    notes = db_notebook.notebook_rows(conn)
    if folder == "recent":
        out = [_note_item(n, looks) for n in sorted(notes, key=lambda n: n["updated_at"] or "", reverse=True)[:RECENT]]
    elif folder == "pinned":
        out = [_note_item(n, looks) for n in notes if n.get("pinned")]
    elif folder == "journal" or folder.startswith("journal:"):
        year = folder.partition(":")[2]
        out = [{**_note_item(n, looks), "sub": "Week " + (n["journal_week"] or "")} for n in notes
               if n["journal_week"] and (not year or n["journal_week"].startswith(year))]
    elif folder == "terms" or folder.startswith("terms:"):
        _, by, value = (folder.split(":", 2) + ["", ""])[:3]
        out = [{"type": "term", "uid": t["uid"], "title": t["term"] or "Untitled", "sub": " · ".join(x for x in (t.get("kind"), t.get("subject")) if x),
                "icon": "tag", "color": "teal", "tags": [], "space": "", "updated": t.get("updated_at") or "", "open_url": f"/notebook/glossary/{t['uid']}",
                "cover": "", "progress": "", "type_name": t.get("kind") or ""} for t in db.list_glossary_terms(conn)
               if not by or (by == "kind" and (t.get("kind") or "") == value) or (by == "subject" and (t.get("subject") or "").casefold() == value.casefold())]
    elif folder == "templates":
        out = [{**_note_item({**d, "tag_items": [], "space": ""}, looks), "sub": "Template"} for d in db.list_notebook_documents(conn, scope="templates")]
    else:
        out = []
    if query:
        needle = query.lower()
        out = [i for i in out if needle in i["title"].lower() or needle in i["sub"].lower()]
    if folder != "recent":
        out.sort(key=(lambda i: i["title"].lower()) if sort == "title" else (lambda i: i["updated"]), reverse=sort != "title")
    return out


def _note_item(n: dict[str, Any], looks: dict[str, dict[str, str]]) -> dict[str, Any]:
    look = looks.get(n.get("note_type") or "", db.NOTEBOOK_TYPE_LOOK_FALLBACK)
    return {"type": "note", "uid": n["uid"], "title": n["title"] or "Untitled", "sub": n.get("note_type") or "Note", "icon": look["icon"], "color": look["color"],
            "tags": [t["name"] for t in n.get("tag_items") or [] if not t.get("is_space")], "space": n["space"] or "", "updated": n["updated_at"] or "",
            "open_url": f"/notebook/{n['uid']}", "cover": "", "progress": "", "pinned": bool(n.get("pinned"))}


def _entry_item(c: dict[str, Any], kind: media.Kind, verb_status: str) -> dict[str, Any]:
    authors = ", ".join(a if isinstance(a, str) else a.get("name", "") for a in (c.get("authors") or []))
    return {"type": "entry", "uid": c["uid"], "title": c["title"] or "Untitled", "sub": " · ".join(x for x in (kind.name, authors, c.get("year") or "") if x),
            "icon": kind.icon, "color": "teal", "tags": [], "space": c.get("space") or "", "updated": c.get("updated_at") or "", "kind": c["type"],
            "open_url": f"/library/{c['uid']}", "cover": db.cover_url(c), "progress": verb_status, "author": authors, "year": c.get("year") or "",
            "status_key": c.get("status") or "", "type_name": kind.name}


def items(conn: sqlite3.Connection, space: str = "", tag: str = "", kind: str = "", sub: bool = True, query: str = "", sort: str = "updated",
          offset: int = 0, limit: int = PAGE, types: list[str] | None = None, statuses: list[str] | None = None, authors: list[str] | None = None,
          sources: list[str] | None = None) -> tuple[list[dict[str, Any]], int]:
    """The list for a folder. `space` is empty for everything, UNFILED for items with no space. `sub` includes the sub-folders. `types`
    ("note" or an entry type) and `statuses` are the view bar's filters; the search box also takes the Library terms (type:, status:, year:)."""
    want = None if not space else ("" if space == UNFILED else space)
    types, statuses = list(types or []), list(statuses or [])
    terms = library_query.parse(query, dict(db.type_options(conn, db.CITATION_TYPES))) if query else {"text": "", "types": [], "statuses": [], "year_lo": None, "year_hi": None}
    query = terms["text"]
    entry_types = [t for t in types if t != "note"] + terms["types"]
    all_statuses = statuses + terms["statuses"]
    by_entry_terms = bool(terms["types"] or terms["statuses"] or terms["year_lo"] is not None or terms["year_hi"] is not None)
    authors, sources = list(authors or []), list(sources or [])
    show_notes = not kind and not all_statuses and not by_entry_terms and not authors and not sources and (not types or "note" in types)
    show_entries = not tag and (sub or kind or want is None) and (not types or bool(entry_types))
    out: list[dict[str, Any]] = []
    if _notes_on() and show_notes:
        looks = db.notebook_note_type_looks(conn)
        for n in db_notebook.notebook_rows(conn):
            if want is not None and (n["space"] or "").lower() != want.lower():
                continue
            names = {t["name"] for t in n.get("tag_items") or [] if not t.get("is_space")}
            if tag and tag not in names:
                continue
            if want is not None and not tag and not sub and names:
                continue
            out.append(_note_item(n, looks))
    if want and not tag and not kind and sub and not types and not all_statuses and not by_entry_terms:
        from . import explorer_apps

        out += explorer_apps.in_space(conn, want)
    if _entries_on() and show_entries:
        wanted = {**terms, "types": entry_types, "statuses": all_statuses}
        entries = db.list_citations(conn)
        kinds = _entry_kinds(conn, entries)
        held = _sources(conn, entries) if sources else {}
        for c in entries:
            if want is not None and (c.get("space") or "").lower() != want.lower():
                continue
            if kind and c["type"] != kind:
                continue
            if not _matches(c, wanted):
                continue
            if authors and not set(authors) & set(_author_names(c)):
                continue
            if sources and held.get(c["uid"]) not in sources:
                continue
            k = kinds[c["type"]]
            out.append(_entry_item(c, k, media.status_label(c["status"], k.verb) if c.get("status") in media.STATUS_KEYS else ""))
    return _page(out, query, sort, offset, limit)


SORTS = (("updated", "Modified"), ("title", "Name"), ("tag", "Tag"), ("type", "Type"), ("year", "Year"), ("author", "Author"), ("status", "Status"))
_STATUS_ORDER = {"current": 0, "paused": 1, "planned": 2, "finished": 3, "dropped": 4, "": 5}


def _page(out: list[dict[str, Any]], query: str, sort: str, offset: int, limit: int) -> tuple[list[dict[str, Any]], int]:
    """Searches by title, then sorts: Modified newest first, the other keys ascending with the name as the second key."""
    if query:
        needle = query.lower()
        out = [i for i in out if needle in i["title"].lower() or needle in i["sub"].lower()]
    if sort == "updated" or sort not in dict(SORTS):
        out.sort(key=lambda i: i["updated"], reverse=True)
    else:
        first = {
            "title": lambda i: "",
            "type": lambda i: (i.get("type_name") or i["sub"]).lower(),
            "year": lambda i: -int(i["year"][:4]) if (i.get("year") or "")[:4].isdigit() else 1,
            "author": lambda i: (i.get("author") or "~").lower(),
            "status": lambda i: _STATUS_ORDER.get(i.get("status_key") or "", 6),
            "tag": lambda i: ((i.get("tags") or ["~"])[0] or "~").lower(),
        }[sort]
        out.sort(key=lambda i: (first(i), i["title"].lower()))
    return out[offset: offset + limit], len(out)


def _author_names(c: dict[str, Any]) -> list[str]:
    return [a if isinstance(a, str) else a.get("name", "") for a in (c.get("authors") or []) if a]


def _sources(conn: sqlite3.Connection, entries: list[dict[str, Any]]) -> dict[str, str]:
    """Per entry: "file" when it holds a file, else "url" when it has a link, else "none"."""
    found = db.sources_for(conn, entries)
    return {u: "file" if s["files"] else "url" if s["url"] else "none" for u, s in found.items()}


def filter_options(conn: sqlite3.Connection) -> dict[str, list[dict[str, str]]]:
    """The choices of the Type and Status filters: notes and every entry kind in use, and the neutral statuses."""
    kinds = []
    if _entries_on():
        used = {r[0] for r in conn.execute("SELECT DISTINCT type FROM citations")}
        kinds = sorted(({"value": t, "name": db.kind_of(conn, t).name} for t in used), key=lambda k: k["name"].lower())
    names: set[str] = set()
    if _entries_on():
        for c in db.list_citations(conn):
            names.update(n for n in _author_names(c) if n)
    return {"types": ([{"value": "note", "name": "Notes"}] if _notes_on() else []) + kinds,
            "authors": [{"value": n, "name": n} for n in sorted(names, key=str.lower)],
            "sources": [{"value": "file", "name": "Has a file"}, {"value": "url", "name": "Has a link"}, {"value": "none", "name": "Neither"}] if _entries_on() else [],
            "sorts": [{"value": k, "name": v} for k, v in SORTS],
            "statuses": [{"value": k, "name": label} for k, label in media.NEUTRAL_STATUSES] if _entries_on() else []}


def _matches(c: dict[str, Any], terms: dict[str, Any]) -> bool:
    """Whether an entry passes the Library search terms (type:, status:, year:) typed in the explorer's search box."""
    if terms["types"] and c["type"] not in terms["types"]:
        return False
    if terms["statuses"] and (c.get("status") or "none") not in terms["statuses"]:
        return False
    year = int(c["year"][:4]) if (c.get("year") or "")[:4].isdigit() else None
    if terms["year_lo"] is not None and (year is None or year < terms["year_lo"]):
        return False
    if terms["year_hi"] is not None and (year is None or year > terms["year_hi"]):
        return False
    return True


def info(conn: sqlite3.Connection, type_: str, uid: str) -> dict[str, Any] | None:
    """What the information pane shows for one item: its look, its rows and the choices its inline editors offer."""
    if type_ == "term":
        t = db.get_glossary_term(conn, uid)
        if t is None:
            return None
        return {"type": "term", "uid": uid, "title": t["term"] or "Untitled", "icon": "tag", "color": "teal", "cover": "", "open_url": f"/notebook/glossary/{uid}",
                "kind_name": t.get("kind") or "Entry", "subject": t.get("subject") or "", "definition": (t.get("definition") or "")[:400],
                "edited": (t.get("updated_at") or "")[:10]}
    if type_ == "note":
        row = next((n for n in db_notebook.notebook_rows(conn) if n["uid"] == uid), None)
        if row is None:
            doc = db.get_notebook_document(conn, uid)
            if doc is None or not doc["is_template"]:
                return None
            row = {**doc, "tag_items": [], "space": "", "note_type": doc.get("note_type")}
        item = _note_item(row, db.notebook_note_type_looks(conn))
        space = row["space"] or ""
        item["tag_items"] = [t for t in row.get("tag_items") or [] if not t.get("is_space")]
        item["tag_options"] = [{"name": t["name"], "color": t["color"] or "gray"} for t in tags.list_tags(conn, space)] if space else []
        item.update(space=space, created=(row["created_at"] or "")[:10], edited=(row["updated_at"] or "")[:10])
        return item
    citation = db.get_citation(conn, uid) if type_ == "entry" else None
    if not citation:
        return None
    k = db.kind_of(conn, citation["type"])
    item = _entry_item(citation, k, "")
    from . import library_edit
    status = citation.get("status") or ""
    item.update(kind_name=k.name, year=citation.get("year") or "", status=status, space=citation.get("space") or "",
                authors=", ".join(a if isinstance(a, str) else a.get("name", "") for a in (citation.get("authors") or [])),
                status_label=media.status_label(status, k.verb) if status in media.STATUS_KEYS else "",
                statuses=[(key, label, STATUS_COLORS.get(key, "gray")) for key, label in media.status_options(k.verb)],
                progress_text=f"{citation.get('progress') or 0} of {citation.get('progress_total') or '?'} {k.unit}" if k.unit != "none" and citation.get("progress") else "",
                edited=(citation.get("updated_at") or "")[:10])
    item["status_color"] = STATUS_COLORS.get(status, "gray")
    from . import citation_handles

    item["row"] = library_edit.row_of(conn, uid)
    item["title"] = item["row"]["title"] or "Untitled"
    item["types"] = db.type_options(conn, db.CITATION_TYPES)
    item["spaces"] = library_edit.space_names(conn)
    item["uploads"] = k.uploads

    item["handles"] = [h["handle"] for h in citation_handles.handles_of(conn, uid)]
    return item


STATUS_COLORS = {"": "gray", "none": "gray", "planned": "gray", "current": "blue", "paused": "amber", "finished": "green", "dropped": "coral"}


def update_field(conn: sqlite3.Connection, type_: str, uid: str, field: str, value: Any) -> None:
    """One inline edit from the information pane. Raises KeyError for a missing item, ValueError for a field or value that is not allowed."""
    if type_ == "note":
        if db.get_notebook_document(conn, uid) is None:
            raise KeyError(uid)
        if field == "title":
            if not isinstance(value, str) or not value.strip():
                raise ValueError("The title cannot be empty")
            db.set_notebook_title(conn, uid, value)
        elif field == "tags":
            tags.set_object_tags(conn, "notebook", uid, [v for v in value if isinstance(v, str)] if isinstance(value, list) else [])
        else:
            raise ValueError(f"{field} cannot be edited here")
    elif type_ == "entry":
        if db.get_citation(conn, uid) is None:
            raise KeyError(uid)
        text = value.strip()[:200] if isinstance(value, str) else ""
        if field == "title":
            if not text:
                raise ValueError("The title cannot be empty")
            db.set_citation_title(conn, uid, text)
        elif field == "status":
            db.set_tracking(conn, uid, {"status": media.normal_status(text)})
        elif field == "year":
            db.set_citation_year(conn, uid, text)
        else:
            raise ValueError(f"{field} cannot be edited here")
    else:
        raise KeyError(uid)


def delete_items(conn: sqlite3.Connection, picked: list[dict[str, str]]) -> int:
    """Deletes the picked notes, library entries and glossary entries the way their own pages do. Returns how many were deleted."""
    from . import art_edit, media_books

    done = 0
    for p in picked:
        uid = p.get("uid") or ""
        if p.get("type") == "note" and db.get_notebook_document(conn, uid):
            db.delete_notebook_document(conn, uid)
        elif p.get("type") == "entry" and db.get_citation(conn, uid):
            media_books.delete_work(conn, uid)
            db.delete_citation(conn, uid)
        elif p.get("type") == "term" and db.get_glossary_term(conn, uid):
            db.delete_glossary_term(conn, uid)
        elif p.get("type") == "picture" and conn.execute("SELECT 1 FROM art_items WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone():
            art_edit.trash(conn, uid)
        else:
            continue
        done += 1
    return done


def move_items(conn: sqlite3.Connection, picked: list[dict[str, str]], space: str, tag: str = "", keep: bool = False) -> int:
    """Moves items into a folder, the way a file manager does. A note dropped on a tag folder ends up with that tag only (with `keep`,
    as when Ctrl is held, it also keeps its other tags of that space); dropped on a space it keeps only that space's tags and takes the
    space. An entry takes the space. Returns how many moved."""
    space = "" if space == UNFILED else space
    if tag:
        found = tags.get_tag(conn, tag)
        if found is None:
            raise ValueError(f"There is no tag {tag}")
        space = _tag_space(found)
    done = 0
    for p in picked:
        uid = p.get("uid") or ""
        if p.get("type") == "note" and db.get_notebook_document(conn, uid):
            current = tags.tags_for_object(conn, "notebook", uid)
            same = {t["name"] for t in tags.list_tags(conn, space)} if space else set()
            kept = [t for t in current if t in same and (keep or not tag)]
            tags.set_object_tags(conn, "notebook", uid, kept + ([tag] if tag and tag not in kept else []))
            tags.set_item_space(conn, "notebook", uid, space or None)
        elif p.get("type") == "entry" and db.get_citation(conn, uid) and not tag:
            db.set_citation_space(conn, uid, space)
        else:
            continue
        done += 1
    return done


def _tag_space(t: dict[str, Any]) -> str:
    return (t.get("label_group") or t.get("space") or "").strip()


def folder_summary(conn: sqlite3.Connection, title: str, icon: str, listing_total: int, space: str = "", kind: str = "", folder: str = "") -> dict[str, Any]:
    """What the information pane shows while nothing is selected: the folder, its count, and for a Library folder this year's reading."""
    from . import book_stats, clock

    out: dict[str, Any] = {"title": title, "icon": icon, "count": listing_total, "stats": None}
    if _entries_on() and (kind or folder.startswith("lib:")):
        start, end = book_stats.period("year", clock.today())
        s = book_stats.stats(conn, start, end, clock.today())
        out["stats"] = {"finished": s["finished"]["total"], "days": s["days_read"], "hours": round(s["seconds"] / 3600, 1), "books": s["books_read"]}
    return out
