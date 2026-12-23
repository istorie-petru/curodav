"""The timeline: an account's pictures and videos newest first, with how many there are on each day, month and place. Read only.

Every query is limited to the account it is asked for (`who.id`, the rows' owner).
canon: 10. Captures (photos)
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .store import Owner

RAW = ("dng", "cr2", "cr3", "nef", "arw", "orf", "rw2", "raf")  # raw.EXTENSIONS, named here so this module stays read-only
MAX_PAGE = 200
MAX_JUMP = 5000
SHOWN = "deleted_at = '' AND archived = 0"
FIELDS = "uid, kind, mime, width, height, duration, taken_at, taken_day, camera, place, favourite, archived, filesize, path"
STATES = {"": SHOWN, "archive": "deleted_at = '' AND archived = 1", "bin": "deleted_at != ''"}


def item_of(row: sqlite3.Row) -> dict[str, Any]:
    """A row with FIELDS (and maybe more) as the item the pages and the phone get."""
    item = {k: row[k] for k in (f.strip() for f in FIELDS.split(","))}
    return _item(item)


def _item(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    path = item.pop("path")
    name = path.rsplit("/", 1)[-1]
    return {**item, "name": name, "raw": name.rsplit(".", 1)[-1].lower() in RAW, "favourite": bool(item["favourite"]), "archived": bool(item["archived"])}


def one(conn: sqlite3.Connection, who: Owner, uid: str, binned: bool = True) -> dict[str, Any]:
    """One item with the timeline's fields; KeyError when there is none (or it is in the bin and `binned` is False)."""
    row = conn.execute(f"SELECT {FIELDS}, deleted_at FROM captures_items WHERE uid = ? AND owner = ?", (uid, who.id)).fetchone()  # noqa: S608
    if row is None or (row["deleted_at"] and not binned):
        raise KeyError(uid)
    item = _item(row)
    item["binned"] = bool(item.pop("deleted_at"))
    return item


def days(conn: sqlite3.Connection, who: Owner, before: str = "", limit: int = 60, kind: str = "") -> list[dict[str, Any]]:
    """The days that have something, newest first, each with its counts. `before` (a day) continues an earlier page."""
    limit = max(1, min(int(limit), 366))
    where, args = ["owner = ?", SHOWN], [who.id]
    if before:
        where.append("taken_day < ?")
        args.append(before)
    if kind in ("photo", "video"):
        where.append("kind = ?")
        args.append(kind)
    rows = conn.execute("SELECT taken_day AS day, COUNT(*) AS count, SUM(kind = 'photo') AS photos, SUM(kind = 'video') AS videos FROM captures_items "
                        f"WHERE {' AND '.join(where)} GROUP BY taken_day ORDER BY taken_day DESC LIMIT ?", [*args, limit]).fetchall()  # noqa: S608
    return [{"day": r["day"], "count": r["count"], "photos": r["photos"] or 0, "videos": r["videos"] or 0} for r in rows]


def months(conn: sqlite3.Connection, who: Owner, scope: tuple[str, list[Any]] | None = None, owners: tuple[str, list[Any]] | None = None) -> list[dict[str, Any]]:
    """The scrubber: every month that has something (within `scope`, a search's condition), newest first, with its count.
    `owners` widens whose items count (sharing.py: a partner's shown photos); it is the account's own by default."""
    mine = owners or ("owner = ?", [who.id])
    where, args = (f"{mine[0]} AND {SHOWN} AND {scope[0]}", [*mine[1], *scope[1]]) if scope else (f"{mine[0]} AND {SHOWN}", list(mine[1]))
    rows = conn.execute(f"SELECT substr(taken_day, 1, 7) AS month, COUNT(*) AS count FROM captures_items WHERE {where} GROUP BY month ORDER BY month DESC", args).fetchall()  # noqa: S608
    return [{"month": r["month"], "count": r["count"]} for r in rows]


def totals(conn: sqlite3.Connection, who: Owner) -> dict[str, int]:
    row = conn.execute(f"SELECT COUNT(*) AS total, COALESCE(SUM(kind = 'photo'), 0) AS photos, COALESCE(SUM(kind = 'video'), 0) AS videos FROM captures_items WHERE owner = ? AND {SHOWN}", (who.id,)).fetchone()  # noqa: S608
    return {"total": row["total"], "photos": row["photos"], "videos": row["videos"]}


def kept(conn: sqlite3.Connection, who: Owner) -> dict[str, int]:
    """Everything an account keeps: shown, archived and in the bin, and the bytes of all of them."""
    row = conn.execute("SELECT COALESCE(SUM(deleted_at = '' AND archived = 0), 0) AS shown, COALESCE(SUM(deleted_at = '' AND archived = 1), 0) AS archived, "
                       "COALESCE(SUM(deleted_at != ''), 0) AS binned, COALESCE(SUM(filesize), 0) AS bytes FROM captures_items WHERE owner = ?", (who.id,)).fetchone()
    return {k: row[k] for k in ("shown", "archived", "binned", "bytes")}


def page(conn: sqlite3.Connection, who: Owner, cursor: str = "", limit: int = 60, day: str = "", place: str = "", kind: str = "", favourites: bool = False,
         state: str = "", scope: tuple[str, list[Any]] | None = None, oldest_first: bool = False, until: str = "",
         owners: tuple[str, list[Any]] | None = None) -> dict[str, Any]:
    """A page of items, newest first unless `oldest_first`. `cursor` is the `next` of the page before; `day`, `place` or a `scope`
    (an album's, a folder's or a search's condition) narrow it. `until` (a day) makes the page reach back to that day, however long,
    so the scrubber can jump to a month far down. `owners` (sharing.py) replaces "the account's own" with a wider condition that
    already names every owner it allows (a shared album, a partner's photos); its items then carry their `owner`."""
    limit = MAX_JUMP if until else max(1, min(int(limit), MAX_PAGE))
    mine = owners or ("owner = ?", [who.id])
    where, args = [mine[0], STATES.get(state, SHOWN)], list(mine[1])
    if scope:
        where.append(scope[0])
        args += scope[1]
    if day:
        where.append("taken_day = ?")
        args.append(day)
    if place:
        where.append("place = ?")
        args.append(place)
    if kind in ("photo", "video"):
        where.append("kind = ?")
        args.append(kind)
    if favourites:
        where.append("favourite = 1")
    if until and not oldest_first:
        where.append("taken_day >= ?")
        args.append(until)
    if cursor:
        taken, _, uid = cursor.partition("|")
        where.append("(taken_at > ? OR (taken_at = ? AND uid > ?))" if oldest_first else "(taken_at < ? OR (taken_at = ? AND uid < ?))")
        args += [taken, taken, uid]
    order = "ASC" if oldest_first else "DESC"
    fields = f"{FIELDS}, owner" if owners else FIELDS
    rows = conn.execute(f"SELECT {fields} FROM captures_items WHERE {' AND '.join(where)} ORDER BY taken_at {order}, uid {order} LIMIT ?", [*args, limit + 1]).fetchall()  # noqa: S608
    more = len(rows) > limit
    rows = rows[:limit]
    return {"items": [_item(r) for r in rows], "next": f"{rows[-1]['taken_at']}|{rows[-1]['uid']}" if rows and (more or until) else ""}


def places(conn: sqlite3.Connection, who: Owner) -> list[dict[str, Any]]:
    """Where the pictures were taken, as a list of names with counts (no map), most pictures first."""
    rows = conn.execute(f"SELECT place, COUNT(*) AS count, MAX(taken_day) AS latest FROM captures_items WHERE owner = ? AND {SHOWN} AND place != '' GROUP BY place ORDER BY count DESC, place", (who.id,)).fetchall()  # noqa: S608
    return [{"place": r["place"], "count": r["count"], "latest": r["latest"]} for r in rows]
