"""The note page's line of properties under the title: what it shows and the one-field saves it makes in place.

Feature document: curodav-notes/documentation/features/note-editor-3.md
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import clock, db, library_edit, notebook_fields, notes_files, tags

VIEW_KEY = "notebook_view"  # "live" (the default) or "markdown": where a note opens, the last view chosen with Ctrl+E
LINE_NUMBERS_KEY = "notebook_line_numbers"  # "1" shows line numbers in the Markdown view


def kind_options(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """One Kind for what used to be Type and Kind: a plain note, each type of note, or a template."""
    types = {o: o for o in db.notebook_note_type_looks(conn)}
    for t in db.list_notebook_note_types_in_use(conn):
        types.setdefault(t, t)
    return [("", "Note")] + sorted(types.items(), key=lambda kv: kv[0].lower()) + [("template", "Template")]


def kind_of(doc: dict[str, Any]) -> str:
    return "template" if doc["is_template"] else (doc.get("note_type") or "")


def _schema(conn: sqlite3.Connection) -> dict[str, dict]:
    return {f["key"].lower(): f for f in notebook_fields.schema_fields(db.list_notebook_field_config(conn))}


def _shown(field: dict | None, value: str) -> str:
    if field and field["type"] == "multi-select":
        return ", ".join(notebook_fields.stored_list(value))
    if field and field["type"] == "boolean":
        return {"true": "Yes", "false": "No"}.get(value, value)
    return value


def context(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    doc = db.get_notebook_document(conn, uid)
    if doc is None:
        return None
    schema = _schema(conn)
    space = "" if doc["is_template"] else (tags.item_space(conn, "notebook", uid) or "")
    styles = tags.tag_styles(conn)
    on = tags.tags_for_object(conn, "notebook", uid)  # tags are labels from any space; the space follows them (István 2026-12-17)
    given = bool(tags.spaces_of(conn, on))
    props = []
    for p in doc["properties"]:
        field = schema.get(p["key"].lower())
        props.append({
            "key": p["key"], "label": (field or {}).get("label") or p["key"], "value": p["value"], "shown": _shown(field, p["value"]),
            "type": field["type"] if field else "text",
            "options": [(o["value"], o["value"]) for o in field.get("options", [])] if field and field["type"] in ("select", "multi-select")
            else [("true", "Yes"), ("false", "No")] if field and field["type"] == "boolean" else [],
            "values": notebook_fields.stored_list(p["value"]) if field and field["type"] == "multi-select" else [],
        })
    have = {p["key"].lower() for p in doc["properties"]}
    addable = [f["label"] or f["key"] for f in schema.values() if f["key"].lower() not in have]
    addable += [k for k in db.list_notebook_property_keys_in_use(conn) if k.lower() not in have and k.lower() not in schema]
    kinds = kind_options(conn)
    kind = kind_of(doc)
    return {
        "doc": doc, "space": space, "spaces": [("", "No space")] + [(s, s) for s in library_edit.space_names(conn)],
        "space_look": tags.space_look(conn, space) if space else None,
        "tags": [{"name": t, "color": styles.get(t, {}).get("color", "gray")} for t in on],
        "space_given": given,
        "tag_options": [{"name": t["name"], "color": t["color"] or "gray", "space": t.get("space") or ""} for t in tags.list_tags(conn)],
        "kinds": kinds, "kind": kind, "kind_label": next((label for k, label in kinds if k == kind), kind or "Note"),
        "edited": doc.get("updated_at") or doc.get("created_at") or "",
        "props": props, "addable": [{"name": k} for k in sorted(dict.fromkeys(addable), key=str.lower)],
    }


def _touch(conn: sqlite3.Connection, uid: str) -> None:
    conn.execute("UPDATE notebook_documents SET updated_at = ? WHERE uid = ?", (clock.now().isoformat(), uid))
    conn.commit()


def set_field(conn: sqlite3.Connection, uid: str, field: str, value: Any) -> None:
    """One edit from the page. Raises KeyError for a missing note, ValueError (with a message to show) for a value that is refused."""
    doc = db.get_notebook_document(conn, uid)
    if doc is None:
        raise KeyError(uid)
    text = value.strip() if isinstance(value, str) else ""
    if field == "title":
        if not text:
            raise ValueError("The title cannot be empty")
        db.set_notebook_title(conn, uid, text[:300])
    elif field == "kind":
        row = dict(doc)
        row["is_template"] = 1 if text == "template" else 0
        if text != "template":
            row["note_type"] = text
            row["tags"] = None if not doc["is_template"] else []
        else:
            row["tags"] = []
        row["properties"] = None
        row["updated_at"] = clock.now().isoformat()
        db.upsert_notebook_document(conn, row)
        if row["is_template"]:
            tags.set_item_space(conn, "notebook", uid, None)
    elif field == "space":
        if doc["is_template"]:
            raise ValueError("A template has no space")
        if text and text not in library_edit.space_names(conn):
            raise ValueError("No space of that name")
        if tags.spaces_of(conn, tags.tags_for_object(conn, "notebook", uid)):
            raise ValueError("The note's tags give it its space")
        tags.set_item_space(conn, "notebook", uid, text or None)
        _touch(conn, uid)
    elif field == "tags":
        names = [v for v in value if isinstance(v, str)] if isinstance(value, list) else []
        allowed = {t["name"] for t in tags.list_tags(conn)}
        if any(n not in allowed for n in names):
            raise ValueError("No tag of that name")
        try:
            tags.check_space(conn, names)
        except tags.SpaceConflict:
            raise ValueError("Those tags are in different spaces") from None
        tags.set_object_tags(conn, "notebook", uid, names)
        tags.sync_space(conn, "notebook", uid)
        conn.commit()
        _touch(conn, uid)
    elif field.startswith("prop:"):
        key = field[5:].strip()
        if not key or key.lower() in notebook_fields.RESERVED_KEYS:
            raise ValueError("That property cannot be set here")
        schema = _schema(conn)
        spec = schema.get(key.lower())
        raw = value if isinstance(value, list) else text
        if spec:
            stored, error = notebook_fields.coerce(spec, raw)
            if error:
                raise ValueError(error)
            key = spec["key"]
        else:
            stored = text
        rest = [p for p in doc["properties"] if p["key"].lower() != key.lower()]
        place = next((i for i, p in enumerate(doc["properties"]) if p["key"].lower() == key.lower()), len(rest))
        if stored:
            rest.insert(min(place, len(rest)), {"key": key, "value": stored})
        db.set_notebook_properties(conn, uid, rest)
        _touch(conn, uid)
    else:
        raise ValueError(f"{field} cannot be edited here")
    notes_files.kick(conn)
