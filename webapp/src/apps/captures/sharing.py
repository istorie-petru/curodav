"""Sharing between the accounts of this Captures: shared albums and a partner's photos. Never with anyone without an account.

Everything else in Captures works for one account and never reaches past it (canon 23). Sharing is the one door between two
accounts, and this module is it: `reach` answers whether an account may see one item of another's, `album_role` whether it may
open an album, and every check is made on each request, so taking a share away takes the access away at once.

- A shared album has members, each a viewer (sees and downloads) or a contributor (also adds their own photos, which stay theirs).
  Only the owner renames, deletes, shares or takes others' photos out of it; a member can always leave, and their photos leave
  with them. An auto album is only ever shared with viewers: it fills itself from its owner's photos.
- A partner share shows an account's photos (from a day on, when one is set) to another account, read only. The partner chooses
  whether they show in their own timeline. Nothing shared counts against the other's storage, goes into their People or their
  search, and faces are only ever shown to the photos' owner.
canon: 10. Captures (photos), 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..kit import accounts
from . import albums, timeline
from .store import Owner, owner_of

ROLES = ("viewer", "contributor")
SHOWN = timeline.SHOWN
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _account(conn: sqlite3.Connection, account_id: object, me: Owner) -> dict[str, Any]:
    """Another account that can be shared with: it exists, is not switched off and is not the one sharing."""
    try:
        found = accounts.get(conn, int(account_id))  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Choose an account to share with") from None
    if found["disabled"] or found["id"] == me.id:
        raise ValueError("Choose an account to share with")
    return found


def people(conn: sqlite3.Connection, me: Owner) -> list[dict[str, Any]]:
    """The accounts the share pickers offer: everyone else on this Captures who can sign in, by name."""
    return [{"id": a["id"], "name": a["name"], "username": a["username"]} for a in accounts.listing(conn) if a["id"] != me.id and not a["disabled"]]


def _name(conn: sqlite3.Connection, account_id: int) -> str:
    try:
        return accounts.get(conn, account_id)["name"]
    except KeyError:
        return ""


# ---------------------------------------------------------------- shared albums

def whole(row: sqlite3.Row) -> tuple[str, list[Any]]:
    """Everything an album shows, as a condition on captures_items that names the owners itself: a manual album's items, each with
    the account that put it in (contributors' photos stay theirs); an auto album's matches among its owner's photos."""
    if row["kind"] == "manual":
        return "(owner, uid) IN (SELECT COALESCE(added_by, owner), item FROM captures_album_items WHERE album = ?)", [row["uid"]]
    where, args = albums.rules_where(json.loads(row["rules"] or "{}"))
    return f"(owner = ? AND {where} AND uid NOT IN (SELECT item FROM captures_album_excluded WHERE album = ?))", [row["owner"], *args, row["uid"]]


def album_role(conn: sqlite3.Connection, me: Owner, uid: str) -> tuple[sqlite3.Row, str]:
    """The album and what `me` is to it: owner, contributor or viewer. KeyError when it is not theirs and not shared with them."""
    row = conn.execute("SELECT * FROM captures_albums WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    if row["owner"] == me.id:
        return row, "owner"
    member = conn.execute("SELECT role FROM captures_album_members WHERE album = ? AND member = ?", (uid, me.id)).fetchone()
    if member is None or not _active(conn, row["owner"]):
        raise KeyError(uid)
    return row, member["role"]


def _active(conn: sqlite3.Connection, account_id: int) -> bool:
    row = conn.execute("SELECT disabled FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return bool(row) and not row["disabled"]


def summary(conn: sqlite3.Connection, me: Owner, uid: str) -> dict[str, Any]:
    """An album as its owner or a member sees it: counts and cover over everything in it, and who shares it with whom."""
    row, role = album_role(conn, me, uid)
    where, args = whole(row)
    order = "ASC" if row["sort"] == "oldest" else "DESC"
    stats = conn.execute(f"SELECT COUNT(*) AS count, MIN(taken_day) AS first, MAX(taken_day) AS last FROM captures_items WHERE {SHOWN} AND {where}", args).fetchone()  # noqa: S608
    cover = ""
    if row["cover"] and conn.execute(f"SELECT 1 FROM captures_items WHERE {SHOWN} AND uid = ? AND {where}", [row["cover"], *args]).fetchone():  # noqa: S608
        cover = row["cover"]
    if not cover:
        found = conn.execute(f"SELECT uid FROM captures_items WHERE {SHOWN} AND {where} ORDER BY taken_at {order}, uid {order} LIMIT 1", args).fetchone()  # noqa: S608
        cover = found["uid"] if found else ""
    members = conn.execute("SELECT COUNT(*) FROM captures_album_members WHERE album = ?", (uid,)).fetchone()[0]
    about = {"uid": row["uid"], "name": row["name"], "description": row["description"], "kind": row["kind"], "sort": row["sort"],
             "cover": cover, "count": stats["count"], "first": stats["first"] or "", "last": stats["last"] or "", "created_at": row["created_at"],
             "role": role, "shared": bool(members), "owner_name": _name(conn, row["owner"]) if role != "owner" else ""}
    if role == "owner":
        about.update(albums.get(conn, me, uid), cover=cover, count=stats["count"], first=about["first"], last=about["last"])
    else:
        about.update(rules={}, cover_set=False, excluded=0, pinned=False)
    return about


def listing(conn: sqlite3.Connection, me: Owner) -> list[dict[str, Any]]:
    """The account's own albums, then the ones shared with it (newest share first)."""
    own = [summary(conn, me, r["uid"]) for r in conn.execute("SELECT uid FROM captures_albums WHERE owner = ? ORDER BY position, name COLLATE NOCASE, uid", (me.id,))]
    shared = []
    for r in conn.execute("SELECT m.album FROM captures_album_members m JOIN captures_albums a ON a.uid = m.album WHERE m.member = ? ORDER BY m.added_at DESC", (me.id,)):
        try:
            shared.append(summary(conn, me, r["album"]))
        except KeyError:
            continue  # its owner's account is switched off
    return own + shared


def page(conn: sqlite3.Connection, me: Owner, uid: str, cursor: str = "", limit: int = 60) -> dict[str, Any]:
    """A page of an album, everything in it, in the album's own order, each item saying whether it is the viewer's own."""
    row, _role = album_role(conn, me, uid)
    got = timeline.page(conn, me, cursor, limit, owners=whole(row), oldest_first=row["sort"] == "oldest")
    return {**got, "items": mark(conn, me, got["items"])}


def mark(conn: sqlite3.Connection, me: Owner, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Items from a wider page: the viewer's own ones as always; another's are `theirs`, by name, and never a favourite of theirs."""
    names: dict[int, str] = {}
    for item in items:
        owner = item.pop("owner", me.id)
        if owner != me.id:
            if owner not in names:
                names[owner] = _name(conn, owner)
            item.update(theirs=True, by=names[owner], favourite=False)
    return items


def members(conn: sqlite3.Connection, me: Owner, uid: str) -> list[dict[str, Any]]:
    """Who an album is shared with (its owner only asks)."""
    albums.get(conn, me, uid)
    rows = conn.execute("SELECT member, role FROM captures_album_members WHERE album = ? AND owner = ? ORDER BY added_at", (uid, me.id)).fetchall()
    return [{"id": r["member"], "name": _name(conn, r["member"]), "role": r["role"]} for r in rows]


def share(conn: sqlite3.Connection, me: Owner, uid: str, account_id: object, role: str) -> list[dict[str, Any]]:
    """Shares the owner's album with an account, or changes its role. An auto album has viewers only."""
    about = albums.get(conn, me, uid)
    if role not in ROLES:
        raise ValueError("Someone an album is shared with is a viewer or a contributor")
    if role == "contributor" and about["kind"] == "auto":
        raise ValueError("An auto album fills itself; it is shared with viewers only")
    other = _account(conn, account_id, me)
    was = conn.execute("SELECT role FROM captures_album_members WHERE album = ? AND member = ?", (uid, other["id"])).fetchone()
    conn.execute("INSERT INTO captures_album_members (owner, album, member, role, added_at) VALUES (?, ?, ?, ?, ?) "
                 "ON CONFLICT(album, member) DO UPDATE SET role = excluded.role", (me.id, uid, other["id"], role, _now()))
    if was and was["role"] == "contributor" and role == "viewer":
        _take_theirs_out(conn, uid, other["id"])  # a viewer adds nothing: what they added leaves with the role
    conn.commit()
    return members(conn, me, uid)


def _take_theirs_out(conn: sqlite3.Connection, uid: str, account_id: int) -> None:
    conn.execute("DELETE FROM captures_album_items WHERE album = ? AND added_by = ?", (uid, account_id))


def unshare(conn: sqlite3.Connection, me: Owner, uid: str, account_id: object) -> list[dict[str, Any]]:
    """The owner takes an account off the album; the photos that account put in leave with it (they were never the owner's)."""
    albums.get(conn, me, uid)
    try:
        member = int(account_id)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError("Choose who to take off") from None
    conn.execute("DELETE FROM captures_album_members WHERE album = ? AND owner = ? AND member = ?", (uid, me.id, member))
    _take_theirs_out(conn, uid, member)
    conn.commit()
    return members(conn, me, uid)


def leave(conn: sqlite3.Connection, me: Owner, uid: str) -> None:
    """A member leaves an album shared with them, with the photos they put in it."""
    row, role = album_role(conn, me, uid)
    if role == "owner":
        raise ValueError("You own this album; delete it instead")
    conn.execute("DELETE FROM captures_album_members WHERE album = ? AND member = ?", (row["uid"], me.id))
    _take_theirs_out(conn, row["uid"], me.id)
    conn.commit()


def change_items(conn: sqlite3.Connection, me: Owner, uid: str, add: list[str] | None, remove: list[str] | None) -> dict[str, int]:
    """Adding to or taking out of an album. The owner as ever (albums.change_items), and takes anyone's photos out (never deleting
    them); a contributor adds their own photos and takes out what they added; a viewer changes nothing."""
    row, role = album_role(conn, me, uid)
    add = [u for u in add or [] if isinstance(u, str)]
    remove = [u for u in remove or [] if isinstance(u, str)]
    if len(add) + len(remove) > 5000:
        raise ValueError("Send up to 5000 items at a time")
    if role == "owner":
        result = albums.change_items(conn, me, uid, add, [u for u in remove if u in albums.owned(conn, me, [u])])
        if row["kind"] == "manual":
            for item in remove:
                result["removed"] += conn.execute("DELETE FROM captures_album_items WHERE album = ? AND item = ? AND added_by != ?", (uid, item, me.id)).rowcount
            conn.commit()
        return result
    if role != "contributor" or row["kind"] != "manual":
        raise ValueError("Only the album's owner and its contributors add to it")
    mine = albums.owned(conn, me, add)
    added = removed = 0
    for item in add:
        if item in mine:
            added += conn.execute("INSERT OR IGNORE INTO captures_album_items (owner, album, item, added_at, added_by) VALUES (?, ?, ?, ?, ?)",
                                  (row["owner"], uid, item, _now(), me.id)).rowcount
    for item in remove:
        removed += conn.execute("DELETE FROM captures_album_items WHERE album = ? AND item = ? AND added_by = ?", (uid, item, me.id)).rowcount
    conn.commit()
    return {"added": added, "removed": removed}


def can_add_to(conn: sqlite3.Connection, me: Owner) -> list[dict[str, Any]]:
    """The manual albums Add to album offers: the account's own and the ones it contributes to."""
    rows = conn.execute("SELECT a.uid, a.name, a.kind FROM captures_albums a JOIN captures_album_members m ON m.album = a.uid "
                        "WHERE m.member = ? AND m.role = 'contributor' AND a.kind = 'manual' ORDER BY a.name COLLATE NOCASE", (me.id,)).fetchall()
    return [{"uid": r["uid"], "name": r["name"], "kind": r["kind"], "shared": True} for r in rows if _active(conn, conn.execute("SELECT owner FROM captures_albums WHERE uid = ?", (r["uid"],)).fetchone()[0])]


def albums_with(conn: sqlite3.Connection, me: Owner, item: str) -> list[str]:
    """The manual albums one of the account's items is in, its own albums and the ones it contributed it to."""
    return [r["album"] for r in conn.execute("SELECT album FROM captures_album_items WHERE item = ? AND COALESCE(added_by, owner) = ?", (item, me.id))]


# ---------------------------------------------------------------- partners

def partners(conn: sqlite3.Connection, me: Owner) -> dict[str, list[dict[str, Any]]]:
    """Who the account shares its photos with (`mine`), and who shares theirs with it (`theirs`, with whether they show)."""
    mine = [{"id": r["partner"], "name": _name(conn, r["partner"]), "since": r["since"]}
            for r in conn.execute("SELECT partner, since FROM captures_partners WHERE owner = ? ORDER BY created_at", (me.id,))]
    theirs = [{"id": r["owner"], "name": _name(conn, r["owner"]), "since": r["since"], "shown": bool(r["shown"])}
              for r in conn.execute("SELECT p.owner, p.since, EXISTS (SELECT 1 FROM captures_partner_shown s WHERE s.owner = ? AND s.sharer = p.owner) AS shown "
                                    "FROM captures_partners p WHERE p.partner = ? ORDER BY p.created_at", (me.id, me.id)) if _active(conn, r["owner"])]
    return {"mine": mine, "theirs": theirs}


def share_with(conn: sqlite3.Connection, me: Owner, account_id: object, since: str = "") -> None:
    """Shares the account's photos with a partner, all of them or from `since` (a day) on."""
    other = _account(conn, account_id, me)
    since = (since or "").strip()
    if since and not _DAY.match(since):
        raise ValueError("A date is written as YYYY-MM-DD")
    conn.execute("INSERT INTO captures_partners (owner, partner, since, created_at) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(owner, partner) DO UPDATE SET since = excluded.since", (me.id, other["id"], since, _now()))
    conn.commit()


def stop_sharing(conn: sqlite3.Connection, me: Owner, account_id: int) -> None:
    """Stops sharing the account's photos with a partner, at once (their timeline loses them too)."""
    conn.execute("DELETE FROM captures_partners WHERE owner = ? AND partner = ?", (me.id, account_id))
    conn.execute("DELETE FROM captures_partner_shown WHERE owner = ? AND sharer = ?", (account_id, me.id))
    conn.commit()


def show_in_timeline(conn: sqlite3.Connection, me: Owner, sharer: int, shown: bool) -> None:
    """The partner's own switch: a sharer's photos in their timeline or not. Only for an account that shares with them."""
    if not conn.execute("SELECT 1 FROM captures_partners WHERE owner = ? AND partner = ?", (sharer, me.id)).fetchone():
        raise KeyError(sharer)
    if shown:
        conn.execute("INSERT OR IGNORE INTO captures_partner_shown (owner, sharer) VALUES (?, ?)", (me.id, sharer))
    else:
        conn.execute("DELETE FROM captures_partner_shown WHERE owner = ? AND sharer = ?", (me.id, sharer))
    conn.commit()


def timeline_owners(conn: sqlite3.Connection, me: Owner) -> tuple[str, list[Any]] | None:
    """The main timeline's owners: the account's own, and each partner's photos it chose to show (from their day on). None when
    there are none, so the timeline is the account's own as ever."""
    rows = conn.execute("SELECT p.owner, p.since FROM captures_partners p JOIN captures_partner_shown s ON s.owner = p.partner AND s.sharer = p.owner "
                        "WHERE p.partner = ?", (me.id,)).fetchall()
    rows = [r for r in rows if _active(conn, r["owner"])]
    if not rows:
        return None
    parts, args = ["owner = ?"], [me.id]
    for r in rows:
        parts.append("(owner = ? AND taken_day >= ?)")
        args += [r["owner"], r["since"]]
    return "(" + " OR ".join(parts) + ")", args


# ---------------------------------------------------------------- one item

def reach(conn: sqlite3.Connection, data: Path, me: Owner, uid: str) -> Owner:
    """Whose an item is, when `me` may see it: their own (the bin and the archive too), or another's that is shown (not archived,
    not in the bin) and is in an album shared with `me` (or in `me`'s own album, put there by a contributor), or is shared with
    `me` by its owner as a partner. KeyError otherwise; asked again on every request, so a share taken away ends at once."""
    row = conn.execute(f"SELECT owner, taken_day, {SHOWN} AS shown FROM captures_items WHERE uid = ?", (uid,)).fetchone()  # noqa: S608
    if row is None:
        raise KeyError(uid)
    if row["owner"] == me.id:
        return me
    if not row["shown"] or not _active(conn, row["owner"]):
        raise KeyError(uid)
    owner = row["owner"]
    in_album = conn.execute(
        "SELECT 1 FROM captures_album_items i JOIN captures_albums a ON a.uid = i.album WHERE i.item = ? AND COALESCE(i.added_by, i.owner) = ? "
        "AND (a.owner = ? OR EXISTS (SELECT 1 FROM captures_album_members m WHERE m.album = a.uid AND m.member = ?))", (uid, owner, me.id, me.id)).fetchone()
    partner = conn.execute("SELECT 1 FROM captures_partners WHERE owner = ? AND partner = ? AND since <= ?", (owner, me.id, row["taken_day"])).fetchone()
    if not (in_album or partner or _in_shared_auto(conn, me, owner, uid)):
        raise KeyError(uid)
    return owner_of(data, accounts.get(conn, owner))


def _in_shared_auto(conn: sqlite3.Connection, me: Owner, owner: int, uid: str) -> bool:
    for row in conn.execute("SELECT a.* FROM captures_albums a JOIN captures_album_members m ON m.album = a.uid WHERE a.owner = ? AND a.kind = 'auto' AND m.member = ?",
                            (owner, me.id)).fetchall():
        where, args = whole(row)
        if conn.execute(f"SELECT 1 FROM captures_items WHERE uid = ? AND {where}", [uid, *args]).fetchone():  # noqa: S608
            return True
    return False
