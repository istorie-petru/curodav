"""Stable ids: a `uid` for the tables whose rows were only known by an integer, so a row can be named across apps and databases.

The database fills it in itself for every new row, whoever inserts it. The API answers with both names and takes either; the integer
goes with 6.0. canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3


def give(conn: sqlite3.Connection, table: str) -> None:
    """Adds `uid` to a table with an integer `id`. Running it again changes nothing."""
    if "uid" not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN uid TEXT NOT NULL DEFAULT ''")
    fill(conn, table, "uid")


def fill(conn: sqlite3.Connection, table: str, column: str) -> None:
    """Every row of `table` has its own id in `column`, those that come later too."""
    conn.execute(f"UPDATE {table} SET {column} = lower(hex(randomblob(8))) WHERE {column} = ''")
    conn.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS idx_{table}_{column} ON {table}({column}) WHERE {column} != ''")
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_{column} AFTER INSERT ON {table} WHEN NEW.{column} = '' "
                 f"BEGIN UPDATE {table} SET {column} = lower(hex(randomblob(8))) WHERE id = NEW.id; END")


def named(conn: sqlite3.Connection, table: str, answer: object) -> object:
    """An answer whose rows of `table` hold `id` or `ids`, with `uid` or `uids` beside them."""
    known = dict(conn.execute(f"SELECT id, uid FROM {table}").fetchall())

    def walk(value: object) -> object:
        if isinstance(value, list):
            return [walk(v) for v in value]
        if not isinstance(value, dict):
            return value
        out = {key: walk(v) for key, v in value.items()}
        if "id" in out and (out["id"] is None or isinstance(out["id"], int)):
            out["uid"] = known.get(out["id"])
        if isinstance(out.get("ids"), list):
            out["uids"] = [known[i] for i in out["ids"] if i in known]
        return out

    return walk(answer)


def number(conn: sqlite3.Connection, table: str, ref: object, column: str = "uid") -> int:
    """The integer id behind a uid, or the integer itself (also as text, as an address holds it). KeyError when no row has it."""
    if isinstance(ref, bool) or not isinstance(ref, (int, str)):
        raise KeyError(ref)
    row = None
    if isinstance(ref, str) and len(ref) == 16:
        row = conn.execute(f"SELECT id FROM {table} WHERE {column} = ?", (ref,)).fetchone()
    elif str(ref).isascii() and str(ref).isdigit() and len(str(ref)) < 16:
        row = conn.execute(f"SELECT id FROM {table} WHERE id = ?", (int(ref),)).fetchone()
    if row is None:
        raise KeyError(ref)
    return row[0]
