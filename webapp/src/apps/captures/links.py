"""Captures keeps the hub's links registry in step with the admin's photos and albums (SP-6), so the hub's days, search and notes can
name them without reading this database.

Only the admin's own items go to the hub, which is single-user and the admin's: the photos of everyone else never leave Captures.
A photo in the bin, or archived, is not linked. A photo's link opens its day; an album's opens the album. What was sent is kept in
`captures_hub_links` with a digest of what was said, so each round sends only what is new, changed or gone, in batches of BATCH.
When the hub does not answer, nothing is marked as sent and the next round tries again.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

from ...log import get_logger
from ..kit.hub import Hub, HubDown

logger = get_logger(__name__)
NAME = "captures"
BATCH = 500


def wanted(conn: sqlite3.Connection) -> dict[tuple[str, str], dict[str, Any]]:
    """Every link the hub should hold, by (kind, item): the admin's photos and videos that are kept, and the admin's albums."""
    row = conn.execute("SELECT id FROM accounts WHERE role = 'admin'").fetchone()
    if row is None:
        return {}
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for item in conn.execute("SELECT uid, kind, path, description, taken_day FROM captures_items "
                             "WHERE owner = ? AND deleted_at = '' AND archived = 0", (row["id"],)):
        kind = "video" if item["kind"] == "video" else "photo"
        day = item["taken_day"] or ""
        title = (item["description"] or "").strip().splitlines()[0][:200] if (item["description"] or "").strip() else PurePosixPath(item["path"]).name
        url = f"/captures#/?from={day}&to={day}" if day else "/captures"
        out[(kind, item["uid"])] = {"kind": kind, "item": item["uid"], "title": title or item["uid"], "url": url, "day": day}
    for album in conn.execute("SELECT uid, name FROM captures_albums WHERE owner = ?", (row["id"],)):
        out[("album", album["uid"])] = {"kind": "album", "item": album["uid"], "title": album["name"] or "Album", "url": f"/captures#/album/{quote(album['uid'])}",
                                        "day": ""}
    return out


def _digest(link: dict[str, Any]) -> str:
    return hashlib.sha256(f"{link['title']}\0{link['url']}\0{link['day']}".encode()).hexdigest()[:16]


def sync(conn: sqlite3.Connection, hub: Hub) -> dict[str, int]:
    """One round: sends what changed since the last one. `{sent, gone, refused}`; nothing changes here when the hub is down."""
    if not hub.app_token:
        return {"sent": 0, "gone": 0, "refused": 0}
    want = wanted(conn)
    sent = {(r["kind"], r["item"]): r["digest"] for r in conn.execute("SELECT kind, item, digest FROM captures_hub_links")}
    new = [link for key, link in want.items() if sent.get(key) != _digest(link)]
    gone = [{"kind": k, "item": i} for (k, i) in sent if (k, i) not in want]
    totals = {"sent": 0, "gone": 0, "refused": 0}
    while new or gone:
        items, new = new[:BATCH], new[BATCH:]
        away, gone = gone[:BATCH], gone[BATCH:]
        try:
            answer = hub.keep_links(NAME, items, away)
        except HubDown as exc:
            logger.info("Captures' links wait for the hub: %s", exc)
            break
        refused = {(r["kind"], r["item"]) for r in answer.get("refused", [])}
        conn.executemany("INSERT INTO captures_hub_links (kind, item, digest) VALUES (?, ?, ?) ON CONFLICT(kind, item) DO UPDATE SET digest = excluded.digest",
                         [(x["kind"], x["item"], _digest(x)) for x in items if (x["kind"], x["item"]) not in refused])
        conn.executemany("DELETE FROM captures_hub_links WHERE kind = ? AND item = ?", [(x["kind"], x["item"]) for x in away])
        conn.commit()
        totals["sent"] += len(items) - len(refused)
        totals["gone"] += len(away)
        totals["refused"] += len(refused)
        for r in answer.get("refused", [])[:3]:
            logger.warning("The hub refused Captures' link %s/%s: %s", r["kind"], r["item"], r["message"])
    return totals

