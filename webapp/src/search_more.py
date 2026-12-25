"""The search kinds beyond the full-text index: files, songs, articles, saved links, transactions, pictures and Captures' photos. Each reads its own
module's lists, so a hit is what that app would show for the same words; api_service.search mixes them with the indexed kinds.

Feature document: curodav-notes/documentation/features/api-and-mcp.md
"""

from __future__ import annotations

import sqlite3
from urllib.parse import quote
from collections.abc import Callable
from typing import Any

from . import modules
from .api_write import EditError

SCOPES = {"file": "read:files", "song": "read:media", "article": "read:feeds", "link": "read:feeds", "transaction": "read:finance",
          "picture": "read:images", "photo": "read:images"}


def _hit(kind: str, uid: str, title: str, snippet: str = "", date: str | None = None, url: str = "", status: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "uid": uid, "title": title, "snippet": snippet, "date": date, "status": status, "url": url, "score": 0.0, "updated_at": date}


def _files(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    from . import api_files

    try:
        found = api_files.search(conn, query)["items"]
    except EditError:  # fewer than two letters, or no file tree
        return []
    return [_hit("file", f["path"], f["name"], f["path"], f.get("modified"), "/explorer?folder=" + quote("files:" + (f["path"].rpartition("/")[0] if f["type"] != "folder" else f["path"])), f["type"]) for f in found[:limit]]


def _songs(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    if not modules.is_enabled("library"):
        return []
    where, args = [], []
    for word in query.lower().split():
        where.append("(LOWER(title) LIKE ? OR LOWER(artist) LIKE ? OR LOWER(album) LIKE ?)")
        args += [f"%{word}%"] * 3
    if not where:
        return []
    rows = conn.execute("SELECT uid, title, artist, album, date FROM music_tracks WHERE " + " AND ".join(where)  # noqa: S608 (fixed clauses)
                        + " ORDER BY artist, album, discnumber, tracknumber LIMIT ?", (*args, limit)).fetchall()
    return [_hit("song", r["uid"], r["title"], " · ".join(x for x in (r["artist"], r["album"]) if x), r["date"] or None, "/sound/#/search?q=" + quote(r["title"]))
            for r in rows]


def _articles(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    from . import feeds

    return [_hit("article", a["uid"], a["title"], a["source_title"], a["published"], a["link"] or "/pineart#/articles/all", "read" if a["read"] else "unread")
            for a in feeds.list_items(conn, q=query, limit=limit)["items"]]


def _links(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    from . import feeds

    return [_hit("link", k["uid"], k["title"] or k["url"], k["note"] or k["url"], k["created_at"], k["url"]) for k in feeds.list_links(conn, q=query, sensitive=False)[:limit]]


def _transactions(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    if not modules.is_enabled("finance"):
        return []
    from . import finance

    rows = finance.list_transactions(conn, {"q": query, "sort": "date", "dir": "desc"}, limit=limit)
    return [_hit("transaction", t["uid"], t.get("description") or "Transaction", f"{t.get('type', '')} {t.get('amount', 0) / 100:.2f}".strip(),
                 t.get("date"), f"/finance/transactions/{t['uid']}/edit", t.get("type")) for t in rows]


def _pictures(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    from . import art_images

    return [_hit("picture", p["uid"], p["title"] or "Picture", ", ".join(p["tags"]), p["added_at"], "/api/v1/images/" + p["uid"])
            for p in art_images.page(conn, q=query, limit=limit)["items"]]


def _photos(conn: sqlite3.Connection, query: str, limit: int) -> list[dict[str, Any]]:
    """Captures: places, albums, folders, dates, file names and cameras that match, each a link into the Captures timeline."""
    if not modules.is_enabled("captures"):
        return []
    from . import captures

    hits = captures.search(conn, query, limit)
    if hits is None:  # the worker does not answer: what it last told the hub's links registry (SP-6)
        from . import hub_links

        return [_hit("photo", f"{x['kind']}:{x['item']}", x["title"], "", x["day"] or None, x["url"]) for x in hub_links.search(conn, query, app="captures", limit=limit)]
    return [_hit("photo", h.get("uid") or h["url"], h["title"], h.get("subtitle", ""), None, h["url"]) for h in hits][:limit]


FINDERS: dict[str, Callable[[sqlite3.Connection, str, int], list[dict[str, Any]]]] = {
    "file": _files, "song": _songs, "article": _articles, "link": _links, "transaction": _transactions, "picture": _pictures, "photo": _photos}


def search(conn: sqlite3.Connection, kind: str, query: str, limit: int) -> list[dict[str, Any]]:
    """One kind's hits; a module that is off, or a table that is not there yet, finds nothing."""
    try:
        return FINDERS[kind](conn, query, limit)
    except sqlite3.OperationalError:
        return []
