"""Organisations in Contacts: a contact of kind "org", the people linked to it, and what involves it.

A person's `org_uid` is the link; their `org` text is kept equal to the organisation's name because the phone apps, the
API and search read the text. Canon: 12. Calendar, tasks, habits and contacts.

Part of the db package; src/db/__init__.py re-exports every name.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from .core import ENTITY_SYNC_FIELDS, _row_columns

_SYNC_COLUMNS = sorted(ENTITY_SYNC_FIELDS["contact"])


def find_organisation(conn: sqlite3.Connection, name: str | None, prefer_uid: str | None = None) -> str | None:
    """The organisation named `name` (case and outer spaces ignored); `prefer_uid` wins when it carries that name."""
    name = (name or "").strip()
    if not name:
        return None
    rows = conn.execute(
        "SELECT uid FROM contacts WHERE kind = 'org' AND is_draft = 0 AND lower(trim(full_name)) = lower(?) ORDER BY created_at",
        (name,),
    ).fetchall()
    uids = [r["uid"] for r in rows]
    if prefer_uid and prefer_uid in uids:
        return prefer_uid
    return uids[0] if uids else None


def organisation_name(conn: sqlite3.Connection, uid: str | None) -> str | None:
    if not uid:
        return None
    row = conn.execute("SELECT full_name FROM contacts WHERE uid = ? AND kind = 'org'", (uid,)).fetchone()
    return row["full_name"] if row else None


def ensure_organisation(conn: sqlite3.Connection, name: str | None) -> str | None:
    """The organisation named `name`, made when there is none yet."""
    from .contacts import upsert_contact

    name = (name or "").strip()
    if not name:
        return None
    found = find_organisation(conn, name)
    if found:
        return found
    uid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    upsert_contact(conn, {"uid": uid, "kind": "org", "full_name": name, "created_at": now, "updated_at": now})
    return uid


def rename_organisation_people(conn: sqlite3.Connection, org_uid: str, name: str, now: str) -> None:
    """After an organisation is renamed, its people carry the new name (and the phones see the change)."""
    from .sync import record_server_sync_write

    for row in conn.execute("SELECT uid FROM contacts WHERE org_uid = ? AND kind = 'person'", (org_uid,)).fetchall():
        previous = _row_columns(conn, "contacts", row["uid"], _SYNC_COLUMNS)
        conn.execute("UPDATE contacts SET org = ?, updated_at = ? WHERE uid = ?", (name, now, row["uid"]))
        record_server_sync_write(conn, "contact", row["uid"], previous, _row_columns(conn, "contacts", row["uid"], _SYNC_COLUMNS))


def unlink_organisation(conn: sqlite3.Connection, org_uid: str) -> None:
    """An organisation is gone: its people keep the name as text."""
    conn.execute("UPDATE contacts SET org_uid = NULL WHERE org_uid = ?", (org_uid,))


def list_organisation_people(conn: sqlite3.Connection, org_uid: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT uid, full_name, role, photo_version, archived_at, (photo_b64 IS NOT NULL AND photo_b64 != '') AS has_photo "
        "FROM contacts WHERE org_uid = ? AND kind = 'person' AND is_draft = 0 ORDER BY archived_at IS NOT NULL, full_name COLLATE NOCASE",
        (org_uid,),
    ).fetchall()
    return [dict(r) for r in rows]


def unlinked_organisation_names(conn: sqlite3.Connection) -> list[str]:
    """Organisation names typed on people that are not linked to an organisation yet, one per name."""
    rows = conn.execute(
        "SELECT org FROM contacts WHERE kind = 'person' AND is_draft = 0 AND org_uid IS NULL AND trim(coalesce(org, '')) != '' "
        "ORDER BY created_at"
    ).fetchall()
    seen: dict[str, str] = {}
    for r in rows:
        name = r["org"].strip()
        seen.setdefault(name.lower(), name)
    return sorted(seen.values(), key=str.lower)


def make_organisations_from_names(conn: sqlite3.Connection) -> int:
    """Turns every unlinked organisation name into an organisation and links its people. Returns how many were made."""
    made = 0
    for name in unlinked_organisation_names(conn):
        existed = find_organisation(conn, name) is not None
        org_uid = ensure_organisation(conn, name)
        made += 0 if existed else 1
        conn.execute(
            "UPDATE contacts SET org_uid = ? WHERE kind = 'person' AND org_uid IS NULL AND lower(trim(org)) = lower(?)",
            (org_uid, name),
        )
    conn.commit()
    return made


def organisation_summaries(conn: sqlite3.Connection, now_iso: str) -> dict[str, dict[str, Any]]:
    """For each organisation: how many people, the next date and the last date of what involves it or its people."""
    out: dict[str, dict[str, Any]] = {
        r["uid"]: {"people": 0, "next": None, "last": None}
        for r in conn.execute("SELECT uid FROM contacts WHERE kind = 'org' AND is_draft = 0").fetchall()
    }
    if not out:
        return out
    for r in conn.execute(
        "SELECT org_uid, count(*) AS n FROM contacts WHERE kind = 'person' AND is_draft = 0 AND archived_at IS NULL "
        "AND org_uid IS NOT NULL GROUP BY org_uid"
    ).fetchall():
        if r["org_uid"] in out:
            out[r["org_uid"]]["people"] = r["n"]
    owner = "coalesce(CASE WHEN c.kind = 'org' THEN c.uid END, c.org_uid)"
    dated = (
        f"SELECT {owner} AS org, e.start_at AS at, NULL AS open FROM object_contacts oc JOIN contacts c ON c.uid = oc.contact_uid "
        "JOIN events e ON e.uid = oc.object_id WHERE oc.object_type = 'event' "
        f"UNION ALL SELECT {owner}, coalesce(CASE WHEN t.status IN ('done', 'archived') THEN t.completed_at END, t.due_at), "
        "t.status NOT IN ('done', 'archived') FROM object_contacts oc JOIN contacts c ON c.uid = oc.contact_uid "
        "JOIN tasks t ON t.uid = oc.object_id WHERE oc.object_type = 'task'"
    )
    for r in conn.execute(f"SELECT org, at, open FROM ({dated}) WHERE org IS NOT NULL AND at IS NOT NULL").fetchall():
        s = out.get(r["org"])
        if s is None:
            continue
        at = r["at"][:16]
        if r["open"] == 1 or (r["open"] is None and at[:10] >= now_iso[:10]):  # an event today is still Next, as in the window
            s["next"] = at if s["next"] is None or at < s["next"] else s["next"]
        else:
            s["last"] = at if s["last"] is None or at > s["last"] else s["last"]
    return out


def split_next_history(objects: dict[str, list[dict[str, Any]]], now_iso: str) -> dict[str, list[dict[str, Any]]]:
    """Puts what involves a contact into Next (open tasks, coming events) and History (done tasks, past events).

    Next runs soonest first (tasks without a date last); History runs newest first."""
    today = now_iso[:10]
    nxt: list[dict[str, Any]] = []
    history: list[dict[str, Any]] = []
    for t in objects.get("tasks", []):
        done = t.get("status") in ("done", "archived")
        item = {"kind": "task", **t, "at": (t.get("completed_at") if done else t.get("due_at")) or ""}
        (history if done else nxt).append(item)
    for e in objects.get("events", []):
        item = {"kind": "series" if e.get("series") else "event", **e, "at": e.get("start_at") or ""}
        past = e.get("is_past") if e.get("series") else (item["at"][:10] < today if item["at"] else False)
        (history if past else nxt).append(item)
    nxt.sort(key=lambda i: (not i["at"], i["at"], (i.get("title") or "").lower()))
    history.sort(key=lambda i: i["at"], reverse=True)
    return {"next": nxt, "history": history}
