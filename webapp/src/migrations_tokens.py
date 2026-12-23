"""Schema and data changes of the API's tokens (canon: 23. Spheres and the ecosystem)."""

from __future__ import annotations

import sqlite3


def mini_reads_university(conn: sqlite3.Connection) -> None:
    """Phones already paired with Mini may read University too, for its Academic card, without pairing again. Only tokens made for Mini
    (its name, a personal token, its own scopes) change, and only by this one read scope."""
    for uid, scopes in conn.execute("SELECT uid, scopes FROM api_tokens WHERE kind = 'personal' AND name = 'Curodav Mini'").fetchall():
        held = (scopes or "").split()
        if {"read:calendar", "read:files", "read:contacts"} <= set(held) and "read:university" not in held:
            conn.execute("UPDATE api_tokens SET scopes = ? WHERE uid = ?", (" ".join([*held, "read:university"]), uid))
    conn.commit()
