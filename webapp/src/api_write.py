"""The write side shared by the REST API and the MCP server: edits to a note's Markdown, never a whole-note rewrite.

Canon: curodav-notes/documentation/canon.md (API and MCP)

A note is Markdown with no ids, so an edit names the revision it read and a list of operations anchored on text or headings
of that Markdown (`note_edits`). The result is read back into blocks the way a hand edit of the note's file is, which escapes
any HTML and works citations out again. Pictures are only removed in the app. Every edit keeps the note as it was in
`note_versions` first, and all operations of one edit apply together or not at all.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from . import api_endnotes, db, note_versions, notebook_markdown, notebook_markdown_names
from .note_edits import MAX_MARKDOWN, EditError

_PICTURE = re.compile(r"/notebook/images/[0-9a-f]{64}")


def _resolve_citations(conn: sqlite3.Connection, blocks: list[dict[str, Any]]) -> None:
    try:
        api_endnotes.resolve(conn, blocks)
    except api_endnotes.CiteError as exc:
        raise EditError("invalid", str(exc)) from None


def _blocks_from(markdown: Any, names=None) -> list[dict[str, Any]]:
    if not isinstance(markdown, str) or not markdown.strip():
        raise EditError("invalid", "markdown must be non-empty text")
    if len(markdown) > MAX_MARKDOWN:
        raise EditError("invalid", "markdown is too long")
    return notebook_markdown.markdown_to_blocks(markdown, names, cite_notes=True)


def note_markdown(conn: sqlite3.Connection, content: dict[str, Any], names=None) -> str:
    """The note body as the Markdown that `get_note` shows and edits are anchored on."""
    return notebook_markdown.blocks_to_markdown((content or {}).get("blocks") or [], names or notebook_markdown_names.from_db(conn))


def _check_round_trip(conn: sqlite3.Connection, blocks: list[dict[str, Any]], markdown: str, names) -> None:
    """Refuses to edit a note whose Markdown would not hold all of it (an old block shape): editing it here would lose that part."""
    from . import notebook_markdown_check as check

    again = notebook_markdown.markdown_to_blocks(markdown, names, cite_notes=True)
    try:
        api_endnotes.resolve(conn, again)
    except api_endnotes.CiteError:
        return  # a citation that no longer resolves is reported by the edit itself
    expected = check.comparable(blocks)
    lost = [f"a {b[1]} block" for b in expected if b[0] == "unsupported"][:1] or check.differences(expected, check.comparable(again))
    if lost:
        raise EditError("invalid", "this note holds something its Markdown cannot keep yet (" + lost[0][:120] + "); open and save it in the app first")


def edit_note(conn: sqlite3.Connection, uid: str, revision: str, ops: Any, *, source: str, token_uid: str = "",
              summary: str = "") -> dict[str, Any]:
    """Applies `ops` to the note's Markdown when `revision` is still its current one; returns the new revision and the version kept."""
    from . import note_edits

    doc = db.get_notebook_document(conn, uid)
    if doc is None or doc.get("is_template"):
        raise EditError("not_found", f"No note with uid {uid}")
    if (revision or "") != (doc.get("updated_at") or ""):
        raise EditError("conflict", "The note changed since it was read; read it again.")
    content = db.get_notebook_document_content(conn, uid) or {"blocks": []}
    names = notebook_markdown_names.from_db(conn)
    before = note_markdown(conn, content, names)
    _check_round_trip(conn, content.get("blocks") or [], before, names)
    after = note_edits.apply(before, ops)
    if len(after) > MAX_MARKDOWN * 5:
        raise EditError("invalid", "the note would be too long")
    new_blocks = notebook_markdown.markdown_to_blocks(after, names, cite_notes=True)
    lost = set(_PICTURE.findall(json.dumps(content.get("blocks") or []))) - set(_PICTURE.findall(json.dumps(new_blocks)))
    if lost:
        raise EditError("invalid", "the edit would remove a picture; pictures are removed in the app")
    _resolve_citations(conn, new_blocks)
    version = note_versions.save(conn, uid, source=source, token_uid=token_uid, summary=summary)
    db.set_notebook_document_content(conn, uid, {**content, "blocks": new_blocks})
    updated = db.get_notebook_document(conn, uid)
    return {"uid": uid, "revision": updated.get("updated_at") or "", "version": version, "blocks": len(new_blocks)}


def get_version(conn: sqlite3.Connection, version_uid: str) -> dict[str, Any]:
    """One kept version with its title and body as Markdown, to look at before restoring it."""
    v = note_versions.get_version(conn, version_uid)
    if v is None:
        raise EditError("not_found", f"No version {version_uid}")
    try:
        content = json.loads(v["content_json"])
    except (json.JSONDecodeError, TypeError):
        raise EditError("invalid", "That version cannot be read") from None
    keep = ("uid", "note_uid", "title", "revision", "source", "summary", "created_at")
    return {k: v.get(k) for k in keep} | {"markdown": note_markdown(conn, content)}


def restore_version(conn: sqlite3.Connection, version_uid: str, *, source: str, token_uid: str = "") -> dict[str, Any]:
    """Puts a kept version back, title included, keeping the current note as a version of its own first."""
    v = note_versions.get_version(conn, version_uid)
    if v is None:
        raise EditError("not_found", f"No version {version_uid}")
    try:
        content = json.loads(v["content_json"])
    except (json.JSONDecodeError, TypeError):
        raise EditError("invalid", "That version cannot be read") from None
    kept = note_versions.save(conn, v["note_uid"], source=source, token_uid=token_uid, summary="Before restoring a version")
    if kept is None:
        raise EditError("not_found", f"No note with uid {v['note_uid']}")
    doc = db.get_notebook_document(conn, v["note_uid"])
    if (v.get("title") or "").strip() and v["title"] != doc["title"]:
        conn.execute("UPDATE notebook_documents SET title = ? WHERE uid = ?", (v["title"], v["note_uid"]))
    db.set_notebook_document_content(conn, v["note_uid"], content)
    updated = db.get_notebook_document(conn, v["note_uid"])
    return {"uid": v["note_uid"], "revision": updated.get("updated_at") or "", "version": kept}


# ---- One note's title, tag and properties, and new notes ----

def _note_for_edit(conn: sqlite3.Connection, uid: str, revision: str) -> dict[str, Any]:
    doc = db.get_notebook_document(conn, uid)
    if doc is None or doc.get("is_template"):
        raise EditError("not_found", f"No note with uid {uid}")
    if (revision or "") != (doc.get("updated_at") or ""):
        raise EditError("conflict", "The note changed since it was read; read it again.")
    return doc


def _tag_labels(conn: sqlite3.Connection, tag: str) -> list[str]:
    from . import tags

    if not tag:
        return []
    if tags.get_tag(conn, tag) is None:
        raise EditError("invalid", f"No tag named {tag}; tags are made in Settings, not here")
    return tags.labels_of(conn, [tag])


def _save_note(conn: sqlite3.Connection, doc: dict[str, Any], *, source: str, token_uid: str, summary: str,
               tag: str | None = None) -> dict[str, Any]:
    from . import clock, tags

    version = note_versions.save(conn, doc["uid"], source=source, token_uid=token_uid, summary=summary)
    doc["updated_at"] = clock.now().isoformat()
    db.upsert_notebook_document(conn, doc)
    if tag is not None:
        tags.record(conn, "notebook", doc["uid"], [tag] if tag else [])
    return {"uid": doc["uid"], "revision": doc["updated_at"], "version": version}


def create_note(conn: sqlite3.Connection, *, title: str, note_type: str = "", tag: str = "", markdown: str = "",
                template_uid: str = "", source: str, token_uid: str = "") -> dict[str, Any]:
    """A new note: blank, from Markdown, or from a template's body and type."""
    import uuid

    from . import clock, tags

    from . import note_templates

    if template_uid:
        note_templates.sync(conn)
    template = db.get_notebook_document(conn, template_uid) if template_uid else None
    if template_uid and (template is None or not template.get("is_template")):
        raise EditError("not_found", f"No template with uid {template_uid}")
    if markdown and template:
        raise EditError("invalid", "give markdown or a template, not both")
    new_blocks = _blocks_from(markdown) if markdown else []
    _resolve_citations(conn, new_blocks)
    content = template["content_json"] if template else json.dumps({"blocks": new_blocks})
    labels = _tag_labels(conn, tag)
    uid, now = str(uuid.uuid4()), clock.now().isoformat()
    db.upsert_notebook_document(conn, {
        "uid": uid, "title": (title or "").strip() or "Untitled", "content_json": content, "document_type": "full",
        "note_type": (note_type or "").strip() or (template["note_type"] if template else ""), "created_at": now, "updated_at": now,
        "tags": labels})
    if tag:
        tags.record(conn, "notebook", uid, [tag])
    if new_blocks and not template:
        db._rebuild_notebook_bibliography_from_footnotes(conn, uid, {"blocks": new_blocks})
        conn.commit()
    return {"uid": uid, "revision": now}


def rename_note(conn: sqlite3.Connection, uid: str, revision: str, title: str, *, source: str, token_uid: str = "") -> dict[str, Any]:
    doc = _note_for_edit(conn, uid, revision)
    if not (title or "").strip():
        raise EditError("invalid", "a note needs a title")
    old = doc["title"]
    doc["title"] = title.strip()
    return _save_note(conn, doc, source=source, token_uid=token_uid, summary=f"Renamed from {old}")


def set_note_tag(conn: sqlite3.Connection, uid: str, revision: str, tag: str, *, source: str, token_uid: str = "") -> dict[str, Any]:
    """The note's one tag; an empty tag takes it off."""
    doc = _note_for_edit(conn, uid, revision)
    doc["tags"] = _tag_labels(conn, (tag or "").strip())
    return _save_note(conn, doc, source=source, token_uid=token_uid, summary=f"Tag set to {tag or 'none'}", tag=(tag or "").strip())


def set_note_properties(conn: sqlite3.Connection, uid: str, revision: str, properties: dict[str, Any], *, note_type: str | None = None,
                        source: str, token_uid: str = "") -> dict[str, Any]:
    """Sets front matter fields by name (an empty value removes one) with the same checks as the properties window; the
    other fields stay."""
    from . import notebook_fields

    doc = _note_for_edit(conn, uid, revision)
    if not isinstance(properties, dict):
        raise EditError("invalid", "properties must be an object of name to value")
    wanted = {str(k).strip(): v for k, v in properties.items() if str(k).strip()}
    lowered = {k.lower() for k in wanted}
    free = [{"key": p["key"], "value": p["value"]} for p in doc.get("properties") or [] if p["key"].lower() not in lowered]
    for key, value in wanted.items():
        text = json.dumps(value) if isinstance(value, list) else ("" if value is None else str(value))
        if text:
            free.append({"key": key, "value": text})
    fields = db.list_notebook_field_config(conn)
    typed = {notebook_fields.input_name(f): next((r["value"] for r in free if r["key"].lower() == f["key"].lower()), "")
             for f in notebook_fields.schema_fields(fields)}
    schema_keys = {f["key"].lower() for f in notebook_fields.schema_fields(fields)}
    items, errors = notebook_fields.build_properties(fields, typed, [r for r in free if r["key"].lower() not in schema_keys])
    if errors:
        raise EditError("invalid", "; ".join(f"{name.removeprefix('field__')}: {msg}" for name, msg in errors.items()))
    doc["properties"] = items
    if note_type is not None:
        doc["note_type"] = note_type.strip()
    return _save_note(conn, doc, source=source, token_uid=token_uid, summary="Properties changed")


MAX_SECTIONS = 50


def save_entry(conn: sqlite3.Connection, *, uid: str = "", name: str = "", kind: str | None = None, subject: str | None = None, aliases: Any = None,
               definition: str | None = None, sections: Any = None, source: str = "", token_uid: str = "") -> dict[str, Any]:
    """Adds a notebook entry, or changes the one with `uid`; a field left out keeps its value. Entries are never deleted here."""
    existing = db.get_glossary_term(conn, uid) if uid else None
    if uid and existing is None:
        raise EditError("not_found", f"No entry with uid {uid}")
    name = (name or "").strip()
    if not existing and not name:
        raise EditError("invalid", "a new entry needs a name")
    if aliases is not None and (not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases)):
        raise EditError("invalid", "aliases must be a list of names")
    if sections is not None:
        if not isinstance(sections, list) or len(sections) > MAX_SECTIONS or not all(isinstance(x, dict) for x in sections):
            raise EditError("invalid", f"sections must be a list of at most {MAX_SECTIONS} objects with title and text")
    if kind is not None and not isinstance(kind, str):
        raise EditError("invalid", "kind must be text")
    if subject is not None and not isinstance(subject, str):
        raise EditError("invalid", "subject must be text")
    if definition is not None and len(definition) > MAX_MARKDOWN:
        raise EditError("invalid", "definition is too long")
    row: dict[str, Any] = {"term": name or existing["term"], "definition": existing["definition"] if existing and definition is None else (definition or "").strip()}
    if existing:
        row["uid"] = uid
    if kind is not None:
        row["kind"] = kind.strip()
    if subject is not None:
        row["subject"] = subject.strip()
    if aliases is not None:
        row["aliases"] = aliases
    saved = db.upsert_glossary_term(conn, row)
    if sections is not None:
        db.set_glossary_sections(conn, saved, [(str(x.get("title") or ""), str(x.get("text") or x.get("body") or "")) for x in sections])
    return {"uid": saved}
