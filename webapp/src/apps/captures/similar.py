"""Similar pictures in Captures, offered for review: photos from the same day whose small copies look alike (a burst, the same
shot taken twice, a copy saved again by another app). Nothing is ever removed here; the review page lets the user bin the ones
they choose (the bin keeps the file) or keep a whole group, which is then not offered again.

Each photo's look is a 64-bit difference hash of its 160 px copy, made once and kept in `captures_looks`; a kept group's items go
in `captures_similar_kept`. Videos are left out. Only items taken on the same day are compared, which keeps it cheap on a weak CPU.
Each account's pictures are compared only with its own.

With the AI models installed (ai/), the look vectors replace the hash: every photo is compared with every other, across all days
(a copy saved years later is found too), and pictures at least ALIKE similar form a group. Until the AI worker has looked at the
account's photos, the review keeps using the hash, so it never goes empty while the vectors are made.
canon: 10. Captures (photos)
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from PIL import Image

from . import index as captures_index, timeline as captures_timeline
from .ai import vectors, work as ai_work
from ...log import get_logger
from .store import Owner

logger = get_logger(__name__)
SHOWN = captures_timeline.SHOWN
NEAR = 6  # bits out of 64 that may differ for two pictures to count as alike
ALIKE = 0.95  # look-vector similarity from which two photos are offered as the same picture
BATCH = 150  # looks worked out per request, so the page answers quickly and fills in over a few visits


def _look(path: Path) -> str:
    """The difference hash: a 9×8 grey copy, one bit per pixel saying whether it is brighter than its right neighbour."""
    with Image.open(path) as img:
        small = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = bits << 1 | (pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return f"{bits:016x}"


def by_vectors(conn: sqlite3.Connection, who: Owner) -> bool:
    """Whether the review uses the AI's look vectors: the model is installed and nearly all the account's photos have one (new
    ones join the next round), so the review does not switch back and forth while a few uploads wait."""
    if not ai_work.offered(conn, who)["alike"]:
        return False
    made = conn.execute("SELECT COUNT(*) FROM captures_vectors WHERE owner = ?", (who.id,)).fetchone()[0]
    return made > 0 and ai_work.waiting(conn, who, "clip") * 10 <= made


def fill(conn: sqlite3.Connection, who: Owner, limit: int = BATCH) -> int:
    """Works out the look of up to `limit` photos that have none yet; answers how many are still waiting after that. With the
    AI models, the AI worker does that work and this answers how many photos it has still to look at."""
    if ai_work.offered(conn, who)["alike"]:
        left = ai_work.waiting(conn, who, "clip")
        if left == 0 or by_vectors(conn, who):
            return left
    waiting = f"SELECT uid FROM captures_items WHERE owner = ? AND {SHOWN} AND kind = 'photo' AND uid NOT IN (SELECT uid FROM captures_looks WHERE owner = ?)"  # noqa: S608
    for row in conn.execute(waiting + " ORDER BY taken_at DESC LIMIT ?", (who.id, who.id, limit)).fetchall():
        try:
            look = _look(captures_index.rendition(conn, who, row["uid"], 160))
        except (KeyError, OSError, ValueError):
            look = ""  # a file that cannot be read is not compared, and not tried again on every visit
            logger.info("No look for %s: its file could not be read", row["uid"])
        conn.execute("INSERT OR REPLACE INTO captures_looks (owner, uid, look) VALUES (?, ?, ?)", (who.id, row["uid"], look))
    conn.commit()
    return conn.execute(f"SELECT COUNT(*) FROM ({waiting})", (who.id, who.id)).fetchone()[0]  # noqa: S608


def _apart(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _vector_groups(conn: sqlite3.Connection, who: Owner, limit: int) -> list[dict[str, Any]]:
    fields = ", ".join("i." + f.strip() for f in captures_timeline.FIELDS.split(","))
    rows = conn.execute(f"SELECT {fields}, v.vector, k.uid AS kept FROM captures_items i JOIN captures_vectors v ON v.uid = i.uid AND v.owner = i.owner "  # noqa: S608
                        f"LEFT JOIN captures_similar_kept k ON k.uid = i.uid AND k.owner = i.owner "
                        f"WHERE i.owner = ? AND i.deleted_at = '' AND i.archived = 0 AND i.kind = 'photo'", (who.id,)).fetchall()
    by_uid = {r["uid"]: r for r in rows}
    parent = {uid: uid for uid in by_uid}

    def root(uid: str) -> str:
        while parent[uid] != uid:
            parent[uid] = parent[parent[uid]]
            uid = parent[uid]
        return uid

    for a, b, _ in vectors.pairs([(r["uid"], r["vector"]) for r in rows], ALIKE):
        parent[root(a)] = root(b)
    gathered: dict[str, list[sqlite3.Row]] = {}
    for uid in by_uid:
        gathered.setdefault(root(uid), []).append(by_uid[uid])
    found = []
    for members in gathered.values():
        if len(members) > 1 and any(not m["kept"] for m in members):
            members.sort(key=lambda m: m["taken_at"])
            found.append({"day": members[-1]["taken_day"], "items": [captures_timeline.item_of(m) for m in members]})
    found.sort(key=lambda g: g["day"], reverse=True)
    return found[:limit]


def groups(conn: sqlite3.Connection, who: Owner, limit: int = 100) -> list[dict[str, Any]]:
    """Groups of alike photos, newest day first: `{day, items}`. A group shows while at least one of its items was not kept."""
    if by_vectors(conn, who):
        return _vector_groups(conn, who, limit)
    rows = conn.execute(f"SELECT {', '.join('i.' + f.strip() for f in captures_timeline.FIELDS.split(','))}, l.look, k.uid AS kept "  # noqa: S608
                        f"FROM captures_items i JOIN captures_looks l ON l.uid = i.uid AND l.owner = i.owner LEFT JOIN captures_similar_kept k ON k.uid = i.uid AND k.owner = i.owner "
                        f"WHERE i.owner = ? AND i.deleted_at = '' AND i.archived = 0 AND l.look != '' ORDER BY i.taken_day DESC, i.taken_at", (who.id,)).fetchall()
    found: list[dict[str, Any]] = []
    day_rows: list[sqlite3.Row] = []

    def close_day() -> None:
        taken: set[int] = set()
        for i, row in enumerate(day_rows):
            if i in taken:
                continue
            members = [i] + [j for j in range(i + 1, len(day_rows)) if j not in taken and _apart(row["look"], day_rows[j]["look"]) <= NEAR]
            if len(members) > 1 and any(not day_rows[j]["kept"] for j in members):
                taken.update(members)
                found.append({"day": row["taken_day"], "items": [captures_timeline.item_of(day_rows[j]) for j in members]})

    for row in rows:
        if day_rows and row["taken_day"] != day_rows[0]["taken_day"]:
            close_day()
            day_rows = []
            if len(found) >= limit:
                break
        day_rows.append(row)
    if day_rows and len(found) < limit:
        close_day()
    return found[:limit]


def keep(conn: sqlite3.Connection, who: Owner, uids: object) -> int:
    """Keeps these items as they are: a group made only of kept items is not offered again."""
    if not isinstance(uids, list) or not uids or len(uids) > 5000:
        raise ValueError("Choose up to 5000 items")
    from .albums import owned

    chosen = [u for u in dict.fromkeys(uids) if isinstance(u, str) and u]
    mine = owned(conn, who, chosen)
    chosen = [u for u in chosen if u in mine]
    conn.executemany("INSERT OR IGNORE INTO captures_similar_kept (owner, uid) VALUES (?, ?)", [(who.id, u) for u in chosen])
    conn.commit()
    return len(chosen)
