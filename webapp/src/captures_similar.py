"""Similar pictures in Captures, offered for review: photos from the same day whose small copies look alike (a burst, the same
shot taken twice, a copy saved again by another app). Nothing is ever removed here; the review page lets the user bin the ones
they choose (the bin keeps the file) or keep a whole group, which is then not offered again.

Each photo's look is a 64-bit difference hash of its 160 px copy, made once and kept in `captures_looks`; a kept group's items go
in `captures_similar_kept`. Videos are left out. Only items taken on the same day are compared, which keeps it cheap on a weak CPU.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from PIL import Image

from . import captures_index, captures_timeline
from .log import get_logger

logger = get_logger(__name__)
SHOWN = captures_timeline.SHOWN
NEAR = 6  # bits out of 64 that may differ for two pictures to count as alike
BATCH = 150  # looks worked out per request, so the page answers quickly and fills in over a few visits


def _look(path: Path) -> str:
    """The difference hash: a 9×8 grey copy, one bit per pixel saying whether it is brighter than its right neighbour."""
    with Image.open(path) as img:
        small = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(small.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = bits << 1 | (pixels[row * 9 + col] > pixels[row * 9 + col + 1])
    return f"{bits:016x}"


def fill(conn: sqlite3.Connection, db_path: Path | str, limit: int = BATCH) -> int:
    """Works out the look of up to `limit` photos that have none yet; answers how many are still waiting after that."""
    waiting = f"SELECT uid FROM captures_items WHERE {SHOWN} AND kind = 'photo' AND uid NOT IN (SELECT uid FROM captures_looks)"  # noqa: S608
    for row in conn.execute(waiting + " ORDER BY taken_at DESC LIMIT ?", (limit,)).fetchall():
        try:
            look = _look(captures_index.rendition(conn, db_path, row["uid"], 160))
        except (KeyError, OSError, ValueError):
            look = ""  # a file that cannot be read is not compared, and not tried again on every visit
            logger.info("No look for %s: its file could not be read", row["uid"])
        conn.execute("INSERT OR REPLACE INTO captures_looks (uid, look) VALUES (?, ?)", (row["uid"], look))
    conn.commit()
    return conn.execute(f"SELECT COUNT(*) FROM ({waiting})").fetchone()[0]  # noqa: S608


def _apart(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def groups(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    """Groups of alike photos, newest day first: `{day, items}`. A group shows while at least one of its items was not kept."""
    rows = conn.execute(f"SELECT {', '.join('i.' + f.strip() for f in captures_timeline.FIELDS.split(','))}, l.look, k.uid AS kept "  # noqa: S608
                        f"FROM captures_items i JOIN captures_looks l ON l.uid = i.uid LEFT JOIN captures_similar_kept k ON k.uid = i.uid "
                        f"WHERE i.deleted_at = '' AND i.archived = 0 AND l.look != '' ORDER BY i.taken_day DESC, i.taken_at").fetchall()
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


def keep(conn: sqlite3.Connection, uids: object) -> int:
    """Keeps these items as they are: a group made only of kept items is not offered again."""
    if not isinstance(uids, list) or not uids or len(uids) > 5000:
        raise ValueError("Choose up to 5000 items")
    chosen = [u for u in dict.fromkeys(uids) if isinstance(u, str) and u]
    conn.executemany("INSERT OR IGNORE INTO captures_similar_kept (uid) VALUES (?)", [(u,) for u in chosen])
    conn.commit()
    return len(chosen)
