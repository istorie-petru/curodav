"""Chunked, resumable uploads for the phone: a big video that is cut off by a lost connection carries on where it stopped.

A phone first asks which content hashes the server already has (`captures.known`), then starts an upload for each one it lacks. The
server keeps the received part under the same id as long as the hash and size match, so a retry sends only what is missing. The file
is checked against its hash before it is kept, and a picture already kept is never stored twice. An upload belongs to the account
that started it; another account cannot see, add to or finish it.
canon: 10. Captures (photos)
"""

from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ...log import get_logger
from . import store as captures
from .store import Owner

logger = get_logger(__name__)
MAX_BYTES = 4 * 1024 ** 3
MAX_CHUNK = 32 * 1024 * 1024


class OffsetMismatch(ValueError):
    """The chunk does not start where the server stopped; `received` says where to carry on."""

    def __init__(self, received: int) -> None:
        super().__init__(f"The upload is at {received} bytes")
        self.received = received


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _part(data: Path, upload_id: str) -> Path:
    return captures.parts(data) / f"{upload_id}.part"


def _row(conn: sqlite3.Connection, who: Owner, upload_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM captures_uploads WHERE id = ? AND owner = ?", (upload_id, who.id)).fetchone()
    if row is None:
        raise KeyError(upload_id)
    return row


def start(conn: sqlite3.Connection, who: Owner, name: str, size: int, sha256: str) -> dict[str, Any]:
    """Begins an upload, or finds the one for the same content: `{duplicate: uid}` when it is already kept, else `{id, received}`."""
    sha256 = (sha256 or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("The content hash must be a SHA-256 in hex")
    if not captures.kind_of(name):
        raise ValueError("Only pictures and videos can be kept here")
    if not isinstance(size, int) or not 0 < size <= MAX_BYTES:
        raise ValueError("The file is empty or too large")
    already = captures.known(conn, who, [sha256])
    if sha256 in already:
        return {"duplicate": already[sha256]}
    row = conn.execute("SELECT * FROM captures_uploads WHERE owner = ? AND sha256 = ? AND size = ?", (who.id, sha256, size)).fetchone()
    if row is not None:
        part = _part(who.data, row["id"])
        received = part.stat().st_size if part.exists() else 0
        if received != row["received"]:  # the file and the row disagree (a crash between them): trust the file
            conn.execute("UPDATE captures_uploads SET received = ?, updated_at = ? WHERE id = ?", (received, _now(), row["id"]))
            conn.commit()
        return {"id": row["id"], "received": received}
    captures.check_room(conn, who, size)
    upload_id = uuid.uuid4().hex
    _part(who.data, upload_id).write_bytes(b"")
    conn.execute("INSERT INTO captures_uploads (owner, id, name, size, sha256, received, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                 (who.id, upload_id, captures.clean_name(name), size, sha256, _now(), _now()))
    conn.commit()
    return {"id": upload_id, "received": 0}


def status(conn: sqlite3.Connection, who: Owner, upload_id: str) -> dict[str, Any]:
    row = _row(conn, who, upload_id)
    part = _part(who.data, upload_id)
    return {"id": upload_id, "size": row["size"], "received": part.stat().st_size if part.exists() else 0}


def append(conn: sqlite3.Connection, who: Owner, upload_id: str, offset: int, chunk: bytes) -> int:
    """Adds a chunk that starts exactly where the server stopped; returns how many bytes it now has."""
    row = _row(conn, who, upload_id)
    if len(chunk) > MAX_CHUNK:
        raise ValueError("A chunk may be at most 32 MB")
    part = _part(who.data, upload_id)
    have = part.stat().st_size if part.exists() else 0
    if offset != have:
        raise OffsetMismatch(have)
    if have + len(chunk) > row["size"]:
        raise ValueError("More data than the file's size")
    with part.open("ab") as handle:
        handle.write(chunk)
    received = have + len(chunk)
    conn.execute("UPDATE captures_uploads SET received = ?, updated_at = ? WHERE id = ?", (received, _now(), upload_id))
    conn.commit()
    return received


def finish(conn: sqlite3.Connection, who: Owner, upload_id: str, replaces: str = "") -> tuple[str, bool]:
    """Checks the whole file against its hash and keeps it: `(uid, new)`. With `replaces` (an item's uid) it is an edited version
    that takes that item's place (captures.replace); `new` is then False."""
    row = _row(conn, who, upload_id)
    part = _part(who.data, upload_id)
    if not part.exists() or part.stat().st_size != row["size"]:
        raise ValueError("The upload is not complete yet")
    if captures.sha256_of(part) != row["sha256"]:
        part.unlink()
        conn.execute("DELETE FROM captures_uploads WHERE id = ?", (upload_id,))
        conn.commit()
        logger.warning("An upload did not match its hash and was dropped")
        raise ValueError("The file does not match its hash; send it again")
    if replaces:
        captures.get(conn, who, replaces)  # KeyError before the upload is used up
        uid, new = captures.replace(conn, who, replaces, part, row["name"]), False
    else:
        uid, new = captures.add(conn, who, part, row["name"], move=True)
    conn.execute("DELETE FROM captures_uploads WHERE id = ?", (upload_id,))
    conn.commit()
    return uid, new


def discard_stale(conn: sqlite3.Connection, data: Path, days: int = 7) -> int:
    """Drops every account's unfinished uploads that nobody has touched for `days` days; returns how many."""
    cutoff = (datetime.now(timezone.utc).timestamp() - days * 86400)
    dropped = 0
    for row in conn.execute("SELECT id, updated_at FROM captures_uploads").fetchall():
        if datetime.fromisoformat(row["updated_at"]).timestamp() < cutoff:
            _part(data, row["id"]).unlink(missing_ok=True)
            conn.execute("DELETE FROM captures_uploads WHERE id = ?", (row["id"],))
            dropped += 1
    conn.commit()
    return dropped
