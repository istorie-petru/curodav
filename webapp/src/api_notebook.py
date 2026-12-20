"""The Notebook for the phone Notes app: the whole index, note bodies, saving a note, its sources, and creating and
editing sources and entries.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

The phone keeps every note and writes while offline, so each write carries ids made on the phone and is safe to send
twice. What is typed on the phone wins; before it replaces text the app did not write itself, that text is kept in the
note's history. A note deleted on the web whose phone copy had unsent text comes back. A journal week started on both
sides keeps both texts.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import api_endnotes, api_library, api_service, api_write, clock, db, note_templates, note_versions, notebook_markdown, notebook_markdown_names, tags
from .api_write import EditError

MAX_BODIES = 100
MAX_BLOCKS = 20000
SOURCE = "api"


def index(conn: sqlite3.Connection) -> dict[str, Any]:
    """Every note and template without its text, and what the app needs to file and look them up."""
    note_templates.sync(conn)
    docs = [dict(r) for r in conn.execute("SELECT uid, title, note_type, is_template, journal_week, pinned, created_at, updated_at FROM notebook_documents")]
    db._attach_tags_bulk(conn, "notebook", docs)
    spaces = {r["object_id"]: r["space"] for r in conn.execute("SELECT object_id, space FROM object_spaces WHERE object_type = 'notebook'")}
    notes = [{"uid": d["uid"], "title": d["title"] or "", "note_type": d["note_type"] or "", "template": bool(d["is_template"]),
              "journal_week": d.get("journal_week") or "", "pinned": bool(d.get("pinned")), "tags": api_service._tag_names(d),
              "space": spaces.get(d["uid"]) or "", "created_at": d.get("created_at") or "", "updated_at": d.get("updated_at") or ""} for d in docs]
    organisation = api_service.list_organisation(conn)
    colors = {t["name"]: t.get("color") or "" for t in tags.list_tags(conn)}
    return {"notes": notes,
            "spaces": [{"name": s["name"], "tags": s["tags"], "color": next((g.get("color") or "" for g in db.list_groups(conn) if g["name"] == s["name"]), "")} for s in organisation["spaces"]],
            "tag_colors": colors,
            "note_types": list(db.list_notebook_note_types_in_use(conn)),
            "journal_template": db.get_journal_template(conn),
            "citation_style": db.get_citation_format(conn)}


def _body(conn: sqlite3.Connection, uid: str, names=None) -> dict[str, Any] | None:
    doc = db.get_notebook_document(conn, uid)
    if doc is None:
        return None
    content = db.get_notebook_document_content(conn, uid, names) or {"blocks": []}
    row = conn.execute("SELECT content_md FROM notebook_documents WHERE uid = ?", (uid,)).fetchone()
    markdown = (row["content_md"] if row else None) or db.content_markdown(conn, content)
    return {"uid": uid, "revision": doc.get("updated_at") or "", "blocks": content.get("blocks") or [], "markdown": markdown,
            "properties": {p["key"]: p["value"] for p in doc.get("properties") or [] if p.get("key")},
            "sources": [c["uid"] for c in db.list_notebook_citations(conn, uid)]}


def bodies(conn: sqlite3.Connection, uids: Any) -> dict[str, Any]:
    if not isinstance(uids, list) or len(uids) > MAX_BODIES:
        raise EditError("invalid", f"uids must be a list of at most {MAX_BODIES}")
    names = notebook_markdown_names.from_db(conn)
    return {"notes": [b for b in (_body(conn, str(u), names) for u in uids) if b]}


def _uid(value: str) -> str:
    if not value or len(value) > 64 or not all(c.isalnum() or c in "-_" for c in value):
        raise EditError("invalid", "uid may hold letters, digits, - and _")
    return value


def _keep_if_needed(conn: sqlite3.Connection, uid: str, base: str, current: str, token_uid: str) -> None:
    """Keeps the stored text before the phone replaces it, unless the app wrote it moments ago itself."""
    row = conn.execute("SELECT source, token_uid, created_at FROM note_versions WHERE note_uid = ? ORDER BY created_at DESC, rowid DESC LIMIT 1", (uid,)).fetchone()
    from datetime import datetime

    fresh = bool(row and row["source"] == SOURCE and row["token_uid"] == token_uid
                 and clock.now() - datetime.fromisoformat(row["created_at"]) < note_versions.WEB_EVERY)
    if base != current or not fresh:
        note_versions.save(conn, uid, source=SOURCE, token_uid=token_uid, summary="Saved from the Notes app")


def save_note(conn: sqlite3.Connection, uid: str, body: dict[str, Any], *, token_uid: str = "") -> dict[str, Any]:
    """Creates or changes a note. Fields left out stay as they are. Answers with the note as stored."""
    uid = _uid(uid)
    blocks = body.get("blocks")
    if body.get("markdown") is not None:
        # The phone writes Curodav Markdown; it is read into blocks here, with names and citations from this server.
        if blocks is not None or not isinstance(body["markdown"], str):
            raise EditError("invalid", "send either markdown text or blocks")
        blocks = notebook_markdown.markdown_to_blocks(body["markdown"], notebook_markdown_names.from_db(conn), cite_notes=True)
    if blocks is not None:
        if not isinstance(blocks, list) or len(blocks) > MAX_BLOCKS or not all(isinstance(b, dict) and isinstance(b.get("type"), str) for b in blocks):
            raise EditError("invalid", "blocks must be a list of blocks")
        blocks = [dict(b) for b in blocks]
        try:
            api_endnotes.resolve(conn, blocks)
        except api_endnotes.CiteError as exc:
            raise EditError("invalid", str(exc)) from None
        except (KeyError, TypeError, ValueError):
            raise EditError("invalid", "a citation note is not written the expected way") from None
    doc = db.get_notebook_document(conn, uid)
    week = str(body.get("journal_week") or "")
    if doc is None and week:
        other = db.journal_entry_for(conn, week)
        if other:
            # The week was started on both sides: the phone's text follows the server's, so both remain.
            existing = (db.get_notebook_document_content(conn, other) or {"blocks": []}).get("blocks") or []
            extra = [b for b in blocks or [] if b not in existing and any(b.get("data", {}).values())]
            if extra:
                note_versions.save(conn, other, source=SOURCE, token_uid=token_uid, summary="Joined with the phone's journal week")
                db.set_notebook_document_content(conn, other, {"blocks": existing + extra})
            return _body(conn, other) | {"merged_into": other}
    now = clock.now().isoformat()
    wanted_tags = body.get("tags")
    if wanted_tags is not None:
        if not isinstance(wanted_tags, list):
            raise EditError("invalid", "tags must be a list")
        wanted_tags = tags.labels_of(conn, [str(t) for t in wanted_tags])
    try:
        if doc is None:
            db.upsert_notebook_document(conn, {
                "uid": uid, "title": str(body.get("title") or "").strip() or "Untitled", "blocks": [], "document_type": "full",
                "note_type": str(body.get("note_type") or "").strip(), "is_template": 0, "created_at": now, "updated_at": now,
                "journal_week": week, "tags": wanted_tags or []})
        else:
            if blocks is not None and blocks != (db.get_notebook_document_content(conn, uid) or {}).get("blocks"):
                _keep_if_needed(conn, uid, str(body.get("base") or ""), doc.get("updated_at") or "", token_uid)
            changes = {}
            if "title" in body:
                changes["title"] = str(body["title"] or "").strip() or "Untitled"
            if "note_type" in body:
                changes["note_type"] = str(body["note_type"] or "").strip()
            if changes:
                conn.execute("UPDATE notebook_documents SET title = ?, note_type = ?, updated_at = ? WHERE uid = ?",
                             (changes.get("title", doc["title"]), changes.get("note_type", doc.get("note_type") or ""), now, uid))
                if changes.get("note_type"):
                    db.ensure_notebook_note_type_option(conn, changes["note_type"])
            if wanted_tags is not None:
                db.set_object_labels(conn, "notebook", uid, wanted_tags)
                conn.execute("UPDATE notebook_documents SET updated_at = ? WHERE uid = ?", (now, uid))
    except tags.SpaceConflict as exc:
        raise EditError("invalid", str(exc)) from None
    if blocks is not None:
        db.set_notebook_document_content(conn, uid, {"blocks": blocks})
    if "pinned" in body:
        db.set_notebook_pinned(conn, uid, bool(body["pinned"]))
    if "properties" in body:
        if not isinstance(body["properties"], dict):
            raise EditError("invalid", "properties must be names and values")
        db.set_notebook_properties(conn, uid, [{"key": str(k), "value": str(v)} for k, v in body["properties"].items() if str(v).strip()])
        conn.execute("UPDATE notebook_documents SET updated_at = ? WHERE uid = ?", (now, uid))
    conn.commit()
    return _body(conn, uid)


def set_sources(conn: sqlite3.Connection, uid: str, sources: Any) -> dict[str, Any]:
    """Replaces a note's list of attached sources; sources its endnotes cite are added again on its next save."""
    if db.get_notebook_document(conn, uid) is None:
        raise EditError("not_found", f"No note with uid {uid}")
    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        raise EditError("invalid", "sources must be a list of ids")
    db.set_notebook_citations(conn, uid, sources)
    return {"uid": uid, "sources": [c["uid"] for c in db.list_notebook_citations(conn, uid)]}


def _edition_details(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """For each entry, what its editions say, read as db.get_citation reads it (the first edition that has a value)."""
    out: dict[str, dict[str, str]] = {}
    for row in conn.execute("SELECT * FROM citation_editions ORDER BY year, created_at"):
        found = out.setdefault(row["citation_uid"], {})
        for name in (*api_library.EDITION_DETAILS, "year"):
            if row[name]:
                found.setdefault(name, row[name])
    return out


def library(conn: sqlite3.Connection) -> dict[str, Any]:
    """Every source and entry, whole, so the phone can browse, cite and edit offline."""
    style = db.get_citation_format(conn)
    sources = []
    editions = _edition_details(conn)
    for c in db.list_citations(conn):
        c = {**c, **editions.get(c["uid"], {}), "year": c.get("year") or editions.get(c["uid"], {}).get("year", "")}
        sources.append({k: c.get(k) or "" for k in api_library.TEXT_FIELDS} | {
            "uid": c["uid"], "type": c["type"], "authors": c["authors"], "keywords": c["keywords"], "updated_at": c.get("updated_at") or ""})
    entries = []
    sections: dict[str, list[dict[str, str]]] = {}
    for r in conn.execute("SELECT term_uid, title, body FROM glossary_term_sections ORDER BY position"):
        sections.setdefault(r["term_uid"], []).append({"title": r["title"], "text": r["body"]})
    for t in db.list_glossary_terms(conn):
        entries.append({"uid": t["uid"], "name": t["term"], "kind": t["kind"], "subject": t["subject"] or "", "aliases": t["aliases"],
                        "definition": t["definition"], "sections": sections.get(t["uid"], []), "updated_at": t.get("updated_at") or ""})
    return {"style": style, "sources": sources, "types": api_library.entry_types(conn), "entries": entries,
            "entry_kinds": [k["name"] for k in db.list_entry_kinds(conn)], "entry_subjects": [s["name"] for s in db.list_entry_subjects(conn)]}


def save_source(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Creates a source with the phone's id, or changes the fields sent. A likely duplicate is refused with its uid unless allowed."""
    uid = _uid(uid)
    entry = body.get("fields")
    if not isinstance(entry, dict):
        raise EditError("invalid", "fields must hold the source's fields")
    new = db.get_citation_raw(conn, uid) is None
    if new:
        if not str(entry.get("title") or "").strip():
            raise EditError("invalid", "a new source needs a title")
        row = {"title": str(entry["title"]), "type": str(entry.get("type") or "book"), "authors": api_library._authors(entry.get("authors"))}
        row |= {k: str(entry.get(k) or "") for k in ("year", "isbn", "doi")}
        if not body.get("allow_duplicate"):
            twin = db.find_duplicate(conn, row, uid)
            if twin:
                raise EditError("conflict", twin["uid"])
        db.upsert_citation(conn, {"uid": uid, "title": row["title"], "type": row["type"] if row["type"] in api_library.entry_types(conn) else "book"})
    api_library.save_entry(conn, entry=entry, uid=uid, allow_duplicate=True)
    return {"uid": uid, "new": new}


def save_entry(conn: sqlite3.Connection, uid: str, body: dict[str, Any], *, token_uid: str = "") -> dict[str, Any]:
    """Creates an entry with the phone's id, or changes the fields sent. Entries are never deleted here."""
    uid = _uid(uid)
    allowed = ("name", "kind", "subject", "aliases", "definition", "sections")
    fields = {k: body[k] for k in allowed if k in body}
    if db.get_glossary_term(conn, uid) is None:
        if not str(fields.get("name") or "").strip():
            raise EditError("invalid", "a new entry needs a name")
        db.upsert_glossary_term(conn, {"uid": uid, "term": str(fields["name"]).strip(), "definition": ""})
    api_write.save_entry(conn, uid=uid, source=SOURCE, token_uid=token_uid, **fields)
    return {"uid": uid}
