"""Published Lists: a named boolean filter over labels for one entity type
(task/event/contact). Settings lets the user define one; when it is public,
routers/public_lists.py serves the matching rows as a read-only .ics/.vcf
feed built on request.

`evaluate_label_filter` is pure, read-only SQL over `object_labels`. Takes
the small structured filter dict (`{"all": [...], "any": [...], "none": [...]}`,
not a query language -- see the `published_lists` table comment) and returns
the current set of matching object ids.

Until 5.4.1 each List was also pushed into its own Radicale collection; that
went with Radicale.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import db


_ALL_OBJECT_IDS = {
    "task": lambda conn: db.list_tasks(conn, include_habit_tasks=True),
    "event": lambda conn: db.list_events(conn),
    "contact": lambda conn: db.list_contacts(conn),
}


def evaluate_label_filter(
    conn: sqlite3.Connection, entity_type: str, filter_dict: dict[str, Any] | None
) -> list[str]:
    """Boolean label expression, structured not a query language (§5 of
        the plan doc): AND of everything in `all`, OR (at least one) of
        `any` if non-empty, then NOT any of `none` subtracted at the end.
        `all`/`any` are combined with AND between the two groups when both
        are given (e.g. `all=["University"], any=["Homework","Exam"]` means
        University AND (Homework OR Exam)).
    """
    filter_dict = filter_dict or {}
    all_names = [n for n in (filter_dict.get("all") or []) if n]
    any_names = [n for n in (filter_dict.get("any") or []) if n]
    none_names = [n for n in (filter_dict.get("none") or []) if n]

    if not all_names and not any_names:
        getter = _ALL_OBJECT_IDS.get(entity_type)
        result: set[str] = {r["uid"] for r in getter(conn)} if getter else set()
    else:
        candidate_ids: set[str] | None = None

        if all_names:
            for name in all_names:
                ids = set(db.list_object_ids_for_label(conn, entity_type, name))
                candidate_ids = ids if candidate_ids is None else candidate_ids & ids

        if any_names:
            any_ids: set[str] = set()
            for name in any_names:
                any_ids |= set(db.list_object_ids_for_label(conn, entity_type, name))
            candidate_ids = any_ids if candidate_ids is None else candidate_ids & any_ids

        result = candidate_ids or set()

    if none_names:
        exclude_ids: set[str] = set()
        for name in none_names:
            exclude_ids |= set(db.list_object_ids_for_label(conn, entity_type, name))
        result -= exclude_ids

    if entity_type == "contact":
        visible_uids = {c["uid"] for c in db.list_contacts(conn)}
        result &= visible_uids

    return sorted(result)


_GETTERS = {
    "task": db.get_task,
    "event": db.get_event,
    "contact": db.get_contact,
}
_LIST_ROWS = {
    "task": lambda bridge, path: bridge.list_task_rows(path),
    "event": lambda bridge, path: bridge.list_event_rows(path),
    "contact": lambda bridge, path: bridge.list_contact_rows(path),
}
_SAVE_ROW = {
    "task": lambda bridge, row, exists: bridge.save_task_row(row, known_exists=exists),
    "event": lambda bridge, row, exists: bridge.save_event_row(row, known_exists=exists),
    "contact": lambda bridge, row, exists: bridge.save_contact_row(row),
}
_DELETE = {
    "task": lambda bridge, uid, path: bridge.delete_task(uid, path),
    "event": lambda bridge, uid, path: bridge.delete_event(uid, path),
    "contact": lambda bridge, uid, path: bridge.delete_contact(uid, path),
}
_PATH_FIELD = {
    "task": "list_path",
    "event": "calendar_path",
    "contact": "addressbook_path",
}


# (collection path, uid) -> digest of the last row pushed. Unchanged members are not
# re-PUT every tick; a restart empties it, so the first tick re-pushes once.
_PUSHED: dict[tuple[str, str], str] = {}


def new_public_token() -> str:
    """A random, unguessable token for a List's standalone public link
    (routers/public_lists.py); the List's `published-{slug}` is guessable,
    the token is not. 32 bytes of entropy, the same `secrets.token_urlsafe` this
    app already uses for the session-signing secret (src/auth.py)."""
    import secrets

    return secrets.token_urlsafe(32)
