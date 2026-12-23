"""Smart search: the words typed in Captures' search box, in any language, matched against each photo's look vector.

The AI worker turns the words into a vector (client.py); the account's own vectors are compared here (numpy when it is there),
and the best matches become one more search filter, `look`. Without the models, or while the AI worker is away, the filter
finds nothing and the box offers no "Looks like" line.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import sqlite3

from .. import timeline as captures_timeline
from ..store import Owner
from . import client, vectors, work

LIMIT = 150  # pictures a search by words shows at most
LEAST = 0.07  # SigLIP2's sentence-to-picture similarity below which a picture is not a match (measured 2026-12-20: right
# matches 0.076-0.145, wrong ones up to 0.066)
SPREAD = 0.06  # and matches more than this below the best one are left out


def available(conn: sqlite3.Connection, who: Owner) -> bool:
    """Search by words is offered: the AI worker runs, and the admin and the account have smart search on."""
    if not client.running() or not work.offered(conn, who)["search"]:
        return False
    return conn.execute("SELECT 1 FROM captures_vectors WHERE owner = ? LIMIT 1", (who.id,)).fetchone() is not None


def matches(conn: sqlite3.Connection, who: Owner, text: str) -> list[tuple[str, float]]:
    """The account's shown photos that the words describe, best first."""
    query = client.text_vector(who.data, text)
    if not query:
        return []
    shown = " AND ".join(f"i.{p.strip()}" for p in captures_timeline.SHOWN.split(" AND "))
    blobs = [(r["uid"], r["vector"]) for r in conn.execute(
        f"SELECT v.uid, v.vector FROM captures_vectors v JOIN captures_items i ON i.uid = v.uid AND i.owner = v.owner WHERE v.owner = ? AND {shown}",  # noqa: S608
        (who.id,))]
    found = vectors.top(query, blobs, LEAST, LIMIT)
    if not found:
        return []
    best = found[0][1]
    return [(uid, score) for uid, score in found if score >= best - SPREAD]


def scope(conn: sqlite3.Connection, who: Owner, text: str) -> tuple[str, list]:
    uids = [uid for uid, _ in matches(conn, who, text)] if work.offered(conn, who)["search"] else []
    if not uids:
        return "0", []
    return f"uid IN ({', '.join('?' * len(uids))})", uids
