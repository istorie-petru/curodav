"""Schema changes of Contacts (canon: 12. Calendar, tasks, habits and contacts)."""

from __future__ import annotations

import sqlite3


def organisations(conn: sqlite3.Connection) -> None:
    """A contact is a person or an organisation; a person links to the organisation they work at."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(contacts)")}
    if "kind" not in columns:
        conn.execute("ALTER TABLE contacts ADD COLUMN kind TEXT NOT NULL DEFAULT 'person'")
    if "org_uid" not in columns:
        conn.execute("ALTER TABLE contacts ADD COLUMN org_uid TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS contacts_org_uid ON contacts (org_uid)")
    conn.commit()
