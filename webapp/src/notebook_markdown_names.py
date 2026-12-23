"""The names a note's Markdown uses for what it points at: note titles, glossary terms, contacts, tasks, events and citation
handles. Writing turns the ids stored in a note into these names; reading turns them back. Dialect: curodav-notes/documentation/
plan-next-2026-11-26/curodav-markdown/1-principles.md, "Names instead of ids".
"""

from __future__ import annotations

import copy
import json
import re
import sqlite3
from typing import Any


def _fold(text: str) -> str:
    return " ".join((text or "").split()).casefold()


class Names:
    """Lookups both ways. Each map goes from an id to its name (events: to `(title, date)`); empty maps mean every reference is
    written from the text stored with it and read back without an id."""

    def __init__(self, notes: dict[str, dict] | None = None, entries: dict[str, str] | None = None, contacts: dict[str, str] | None = None,
                 tasks: dict[str, str] | None = None, events: dict[str, tuple[str, str]] | None = None, handles: dict[str, str] | None = None):
        self.notes = notes or {}
        self.entries = entries or {}
        self.contacts = contacts or {}
        self.tasks = tasks or {}
        self.events = events or {}
        self.handles = handles or {}
        self._back: dict[str, dict[str, str]] = {}
        self.pinned: dict[tuple[str, str], str] = {}  # (kind, folded name) -> id: what a name pointed at when the note was saved
        self.used: list[tuple[str, str, str]] | None = None  # set to a list to record (kind, name, id) for every name written

    def with_pins(self, refs) -> "Names":
        """These names, with the note's own references first: a name that pointed at something when the note was saved keeps
        pointing at it after that thing is renamed, or when another one takes the name. The maps are shared, not copied."""
        pinned = copy.copy(self)
        pinned.pinned = {(kind, _fold(name)): uid for kind, name, uid in refs}
        pinned.used = None
        return pinned

    def _pin(self, kind: str, name: str, table: dict) -> str:
        uid = self.pinned.get((kind, _fold(name)), "")
        return uid if uid and uid in table else ""

    def _used(self, kind: str, name: str, uid: str) -> str:
        if self.used is not None and uid:
            self.used.append((kind, name, uid))
        return name

    def _reverse(self, kind: str) -> dict[str, str]:
        if kind not in self._back:
            source = {"notes": {u: n["title"] for u, n in self.notes.items()}, "entries": self.entries, "contacts": self.contacts,
                      "tasks": self.tasks, "events": {u: f"{t}, {d}" if d else t for u, (t, d) in self.events.items()},
                      "handles": self.handles}[kind]
            back: dict[str, str] = {}
            for uid, name in source.items():
                back.setdefault(_fold(name), uid)
            self._back[kind] = back
        return self._back[kind]

    def note_title(self, uid: str, fallback: str) -> str:
        return self._used("note", (self.notes.get(uid) or {}).get("title") or fallback, uid)

    def entry_term(self, uid: str, fallback: str) -> str:
        return self._used("entry", self.entries.get(uid) or fallback, uid)

    def link_target(self, title: str) -> tuple[str, str, dict]:
        """("doc", uid, info) for a note title, ("entry", uid, {}) for a glossary term, ("doc", "", {}) when nothing has it."""
        uid = self._pin("note", title, self.notes)
        if uid:
            return "doc", uid, self.notes[uid]
        uid = self._pin("entry", title, self.entries)
        if uid:
            return "entry", uid, {}
        uid = self._reverse("notes").get(_fold(title))
        if uid:
            return "doc", uid, self.notes[uid]
        uid = self._reverse("entries").get(_fold(title))
        if uid:
            return "entry", uid, {}
        return "doc", "", {}

    def label(self, kind: str, uid: str, fallback: str) -> str:
        if kind == "contact":
            return self._used(kind, self.contacts.get(uid) or fallback, uid)
        if kind == "task":
            return self._used(kind, self.tasks.get(uid) or fallback, uid)
        if kind == "event":
            title, date = self.events.get(uid) or (fallback, "")
            return self._used(kind, f"{title}, {date}" if date else title, uid)
        if kind == "entry":
            return self._used(kind, self.entries.get(uid) or fallback, uid)
        return fallback

    def find(self, kind: str, label: str) -> str:
        table = {"contact": "contacts", "task": "tasks", "event": "events", "entry": "entries"}.get(kind)
        if not table:
            return ""
        return self._pin(kind, label, getattr(self, table)) or self._reverse(table).get(_fold(label), "")

    def handle(self, ref: str) -> str:
        return self._used("handle", self.handles.get(ref) or ref, ref)

    def ref(self, handle: str) -> str:
        return self._pin("handle", handle, self.handles) or self._reverse("handles").get(_fold(handle), handle)


def _handles(conn: sqlite3.Connection) -> str:
    """Where handles are: Notebook Sources since migration 186; the migrations before it (98, 172, 182) find them in citation_handles."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sources'").fetchone():
        return "SELECT uid, edition, handle FROM sources"
    return "SELECT * FROM (SELECT citation_uid AS uid, edition_uid AS edition, handle FROM citation_handles)"


def _rows(conn: sqlite3.Connection, sql: str) -> list[sqlite3.Row]:
    try:
        return conn.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []


def from_db(conn: sqlite3.Connection) -> Names:
    """Every name in the library, read once. Contacts that share a name are told apart by their organisation."""
    notes: dict[str, dict[str, Any]] = {r[0]: {"title": r[1], "note_type": r[2] or ""} for r in _rows(conn, "SELECT uid, title, note_type FROM notebook_documents")}
    entries = {r[0]: r[1] for r in _rows(conn, "SELECT uid, term FROM glossary_terms")}
    contacts_rows = _rows(conn, "SELECT uid, full_name, org FROM contacts WHERE deleted_at IS NULL")
    seen: dict[str, int] = {}
    for r in contacts_rows:
        seen[_fold(r[1])] = seen.get(_fold(r[1]), 0) + 1
    contacts = {r[0]: (f"{r[1]}, {r[2]}" if seen[_fold(r[1])] > 1 and r[2] else r[1]) for r in contacts_rows}
    tasks = {r[0]: r[1] for r in _rows(conn, "SELECT uid, title FROM tasks")}
    events = {r[0]: (r[1], (r[2] or "")[:10]) for r in _rows(conn, "SELECT uid, title, start_at FROM events")}
    handles = {}
    for r in _rows(conn, _handles(conn)):
        handles[f"{r[0]}@{r[1]}" if r[1] else r[0]] = r[2]
    return Names(notes=notes, entries=entries, contacts=contacts, tasks=tasks, events=events, handles=handles)


def _in(conn: sqlite3.Connection, sql: str, ids: list[str]) -> list[sqlite3.Row]:
    if not ids:
        return []
    return _rows_args(conn, sql.replace("(?)", "(" + ", ".join("?" for _ in ids) + ")"), ids)


def _rows_args(conn: sqlite3.Connection, sql: str, args: list[str]) -> list[sqlite3.Row]:
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError:
        return []


def for_content(conn: sqlite3.Connection, content: dict) -> Names:
    """Only the names one note's blocks point at, for writing that note as Markdown when it is saved."""
    from .db.notebook import _extract_footnote_citation_uids

    text = json.dumps(content)
    targets = sorted(set(re.findall(r'data-target-uid=\\"([^"\\]+)\\"', text)))
    mentions: dict[str, set[str]] = {}
    for kind, uid in re.findall(r'value=\\"(contact|task|event|entry):([^"\\]+)\\"', text):
        mentions.setdefault(kind, set()).add(uid)
    notes = {r[0]: {"title": r[1], "note_type": r[2] or ""} for r in _in(conn, "SELECT uid, title, note_type FROM notebook_documents WHERE uid IN (?)", targets)}
    entries = {r[0]: r[1] for r in _in(conn, "SELECT uid, term FROM glossary_terms WHERE uid IN (?)", sorted(mentions.get("entry", ())))}
    contacts = {r[0]: r[1] for r in _in(conn, "SELECT uid, full_name FROM contacts WHERE uid IN (?)", sorted(mentions.get("contact", ())))}
    tasks = {r[0]: r[1] for r in _in(conn, "SELECT uid, title FROM tasks WHERE uid IN (?)", sorted(mentions.get("task", ())))}
    events = {r[0]: (r[1], (r[2] or "")[:10]) for r in _in(conn, "SELECT uid, title, start_at FROM events WHERE uid IN (?)", sorted(mentions.get("event", ())))}
    handles = {}
    for ref in _extract_footnote_citation_uids(content):
        uid, _, edition = ref.partition("@")
        row = [(r[2],) for r in _rows_args(conn, f"SELECT * FROM ({_handles(conn)}) WHERE uid = ? AND edition = ?", [uid, edition])]
        if row:
            handles[ref] = row[0][0]
    return Names(notes=notes, entries=entries, contacts=contacts, tasks=tasks, events=events, handles=handles)
