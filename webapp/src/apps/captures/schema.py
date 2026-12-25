"""Captures' own database, `captures.sqlite` in its data folder: its numbered migrations after the kit's.

Every table has an `owner` (an account's id); an account's rows never share a key with another's, so the same picture kept by two
accounts is two items. The tables keep the names they had in the hub, which `split.py` copies them from.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3

from ... import stable_ids
from ..kit.store import Migration

TABLES = ("captures_items", "captures_uploads", "captures_albums", "captures_album_items", "captures_album_excluded", "captures_album_pins",
          "captures_looks", "captures_similar_kept", "captures_vectors", "captures_ai_done", "captures_people", "captures_faces", "captures_ai_prefs",
          "captures_album_members", "captures_partners", "captures_partner_shown", "captures_playable",
          "captures_ai_failed", "captures_imports", "captures_import_assets", "captures_import_people", "captures_import_albums", "captures_face_hints", "captures_sha1")


def _first(conn: sqlite3.Connection) -> None:
    for sql in (
        """CREATE TABLE captures_items (uid TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id), hash TEXT NOT NULL, path TEXT NOT NULL,
           kind TEXT NOT NULL, mime TEXT NOT NULL DEFAULT '', filesize INTEGER NOT NULL DEFAULT 0, width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
           duration REAL NOT NULL DEFAULT 0, taken_at TEXT NOT NULL, taken_day TEXT NOT NULL, added_at TEXT NOT NULL, camera TEXT NOT NULL DEFAULT '',
           lat REAL, lon REAL, place TEXT NOT NULL DEFAULT '', favourite INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0,
           deleted_at TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'upload', UNIQUE (owner, hash), UNIQUE (owner, path))""",
        """CREATE TABLE captures_uploads (id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id), name TEXT NOT NULL, size INTEGER NOT NULL,
           sha256 TEXT NOT NULL, received INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (owner, sha256, size))""",
        """CREATE TABLE captures_albums (uid TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id), name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
           kind TEXT NOT NULL DEFAULT 'manual', rules TEXT NOT NULL DEFAULT '{}', cover TEXT NOT NULL DEFAULT '', sort TEXT NOT NULL DEFAULT 'newest',
           position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE captures_album_items (owner INTEGER NOT NULL REFERENCES accounts(id), album TEXT NOT NULL, item TEXT NOT NULL, added_at TEXT NOT NULL,
           PRIMARY KEY (album, item))""",
        """CREATE TABLE captures_album_excluded (owner INTEGER NOT NULL REFERENCES accounts(id), album TEXT NOT NULL, item TEXT NOT NULL, PRIMARY KEY (album, item))""",
        """CREATE TABLE captures_album_pins (owner INTEGER NOT NULL REFERENCES accounts(id), album TEXT PRIMARY KEY, pinned_at TEXT NOT NULL)""",
        """CREATE TABLE captures_looks (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT PRIMARY KEY, look TEXT NOT NULL)""",
        """CREATE TABLE captures_similar_kept (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT PRIMARY KEY)""",
    ):
        conn.execute(sql)
    for sql in ("CREATE INDEX idx_captures_day ON captures_items(owner, taken_day)", "CREATE INDEX idx_captures_taken ON captures_items(owner, taken_at, uid)",
                "CREATE INDEX idx_captures_place ON captures_items(owner, place)", "CREATE INDEX idx_captures_album_item ON captures_album_items(item)",
                "CREATE INDEX idx_captures_albums_owner ON captures_albums(owner, position)"):
        conn.execute(sql)


def _ai(conn: sqlite3.Connection) -> None:
    """What the AI worker finds (ai/): each photo's look as a SigLIP2 vector, the faces in it and the people they are, per account.
    A person is never shared between accounts, also not through a shared album."""
    for sql in (
        """CREATE TABLE captures_vectors (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT PRIMARY KEY, model TEXT NOT NULL,
           vector BLOB NOT NULL, made_at TEXT NOT NULL)""",
        """CREATE TABLE captures_ai_done (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT NOT NULL, task TEXT NOT NULL, model TEXT NOT NULL,
           done_at TEXT NOT NULL, PRIMARY KEY (uid, task))""",
        """CREATE TABLE captures_people (id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id), name TEXT NOT NULL DEFAULT '',
           hidden INTEGER NOT NULL DEFAULT 0, cover INTEGER, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE captures_faces (id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT NOT NULL,
           x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL, score REAL NOT NULL, vector BLOB NOT NULL,
           person INTEGER REFERENCES captures_people(id) ON DELETE SET NULL, apart INTEGER NOT NULL DEFAULT 0, made_at TEXT NOT NULL)""",
    ):
        conn.execute(sql)
    for sql in ("CREATE INDEX idx_captures_vectors_owner ON captures_vectors(owner)", "CREATE INDEX idx_captures_faces_owner ON captures_faces(owner, person)",
                "CREATE INDEX idx_captures_faces_uid ON captures_faces(uid)", "CREATE INDEX idx_captures_people_owner ON captures_people(owner, hidden)"):
        conn.execute(sql)


def _ai_prefs(conn: sqlite3.Connection) -> None:
    """Each account's own AI choices: smart search and faces on or off, and look-alikes by the AI or by the same-day hash."""
    conn.execute("""CREATE TABLE captures_ai_prefs (owner INTEGER PRIMARY KEY REFERENCES accounts(id), search INTEGER NOT NULL DEFAULT 1,
                    faces INTEGER NOT NULL DEFAULT 1, alike TEXT NOT NULL DEFAULT 'ai')""")


def _sharing(conn: sqlite3.Connection) -> None:
    """Sharing between accounts of this Captures (never with anyone without an account): an album's members, each a viewer or a
    contributor, with who put each item in an album (`added_by`, the item's owner); an account's photos shared with a partner from a
    day on (`owner` shares with `partner`); and whether a partner shows them in their own timeline (`owner` is the one who looks).
    Videos the browser cannot play get a playable copy (`captures_playable`), made only when the admin turns it on."""
    for sql in (
        "ALTER TABLE captures_album_items ADD COLUMN added_by INTEGER REFERENCES accounts(id)",
        "UPDATE captures_album_items SET added_by = owner",
        """CREATE TABLE captures_album_members (owner INTEGER NOT NULL REFERENCES accounts(id), album TEXT NOT NULL, member INTEGER NOT NULL REFERENCES accounts(id),
           role TEXT NOT NULL DEFAULT 'viewer', added_at TEXT NOT NULL, PRIMARY KEY (album, member))""",
        """CREATE TABLE captures_partners (owner INTEGER NOT NULL REFERENCES accounts(id), partner INTEGER NOT NULL REFERENCES accounts(id),
           since TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, PRIMARY KEY (owner, partner))""",
        """CREATE TABLE captures_partner_shown (owner INTEGER NOT NULL REFERENCES accounts(id), sharer INTEGER NOT NULL REFERENCES accounts(id),
           PRIMARY KEY (owner, sharer))""",
        """CREATE TABLE captures_playable (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT PRIMARY KEY, state TEXT NOT NULL,
           encoder TEXT NOT NULL DEFAULT '', made_at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '')""",
        "CREATE INDEX idx_captures_members ON captures_album_members(member)",
        "CREATE INDEX idx_captures_partners ON captures_partners(partner)",
    ):
        conn.execute(sql)


def _immich(conn: sqlite3.Connection) -> None:
    """Bringing an account's photos from Immich (immich.py), and a few tries before giving up on a picture.

    An import is one row per account (`captures_imports`, its API key encrypted and only while it runs) and one row per Immich
    asset it has looked at (`captures_import_assets`), so it carries on where it stopped; people and albums it made are mapped too.
    A face box Immich knew, with its named person, waits in `captures_face_hints` until the AI worker finds the face there.
    `captures_sha1` keeps each item's SHA-1, Immich's own checksum, to know a photo already kept before downloading it."""
    for sql in (
        "ALTER TABLE captures_items ADD COLUMN description TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE captures_playable ADD COLUMN tries INTEGER NOT NULL DEFAULT 1",
        """CREATE TABLE captures_ai_failed (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT NOT NULL, task TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 1,
           note TEXT NOT NULL DEFAULT '', PRIMARY KEY (uid, task))""",
        """CREATE TABLE captures_imports (owner INTEGER PRIMARY KEY REFERENCES accounts(id), state TEXT NOT NULL, url TEXT NOT NULL, secret BLOB,
           phase TEXT NOT NULL DEFAULT '', mark TEXT NOT NULL DEFAULT '', version TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
           summary TEXT NOT NULL DEFAULT '{}', started_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
        """CREATE TABLE captures_import_assets (owner INTEGER NOT NULL REFERENCES accounts(id), immich TEXT NOT NULL, uid TEXT NOT NULL DEFAULT '',
           state TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', PRIMARY KEY (owner, immich))""",
        """CREATE TABLE captures_import_people (owner INTEGER NOT NULL REFERENCES accounts(id), immich TEXT NOT NULL, person INTEGER NOT NULL,
           PRIMARY KEY (owner, immich))""",
        """CREATE TABLE captures_import_albums (owner INTEGER NOT NULL REFERENCES accounts(id), immich TEXT NOT NULL, album TEXT NOT NULL,
           done INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (owner, immich))""",
        """CREATE TABLE captures_face_hints (id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT NOT NULL,
           x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL, person INTEGER NOT NULL)""",
        "CREATE TABLE captures_sha1 (owner INTEGER NOT NULL REFERENCES accounts(id), uid TEXT PRIMARY KEY, sha1 TEXT NOT NULL)",
        "CREATE INDEX idx_captures_sha1 ON captures_sha1(owner, sha1)",
        "CREATE INDEX idx_captures_hints ON captures_face_hints(owner, uid)",
    ):
        conn.execute(sql)


def _stable_ids(conn: sqlite3.Connection) -> None:
    """People and faces are named by a uid outside this database. A face's own `uid` is its picture's, so its name is `face_uid`."""
    stable_ids.give(conn, "captures_people")
    conn.execute("ALTER TABLE captures_faces ADD COLUMN face_uid TEXT NOT NULL DEFAULT ''")
    stable_ids.fill(conn, "captures_faces", "face_uid")


def _hub_links(conn: sqlite3.Connection) -> None:
    """What was last sent to the hub's links registry (links.py), so a round sends only what changed."""
    conn.execute("CREATE TABLE captures_hub_links (kind TEXT NOT NULL, item TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY (kind, item))")


SERIES: list[Migration] = [("captures_001_owned", _first), ("captures_002_ai", _ai), ("captures_003_ai_prefs", _ai_prefs), ("captures_004_sharing", _sharing),
                           ("captures_005_immich", _immich), ("captures_006_stable_ids", _stable_ids),
                           ("captures_007_hub_links", _hub_links)]
