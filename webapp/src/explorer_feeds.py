"""The Feeds application of the explorer: followed sites as `.rss` files and saved addresses as `.link` files (features/rss-reader.md).

Folder keys: `feeds`, `feeds:sources`, `feeds:links`. The files are windows onto rows (feeds.py); the web only manages them, articles are
read in the Android app. Importance is high, medium or low; limit is how many articles of a site are kept.
"""

from __future__ import annotations

import sqlite3
from typing import Any
from urllib.parse import urlencode

from . import art_edit, feeds, i18n
from .log import get_logger

logger = get_logger(__name__)

FOLDER = "feeds"
TOP = (("feeds:sources", i18n.N_("Sources"), "rss"), ("feeds:links", i18n.N_("Links"), "bookmark"))
_COLOR = {"high": "red", "medium": "orange", "low": "gray"}


def tree(conn: sqlite3.Connection) -> dict[str, Any]:
    sources = conn.execute("SELECT COUNT(*) FROM feed_sources WHERE deleted_at = ''").fetchone()[0]
    links = conn.execute("SELECT COUNT(*) FROM feed_links WHERE deleted_at = ''").fetchone()[0]
    counts = {"feeds:sources": sources, "feeds:links": links}
    return {"key": FOLDER, "name": "Feeds", "icon": "rss", "count": sources + links, "children": [{"key": k, "name": n, "icon": i, "count": counts[k]} for k, n, i in TOP]}


def _source(s: dict[str, Any]) -> dict[str, Any]:
    name = (s["title"] or s["url"]).replace("/", "-")
    note = f"Not answering: {s['last_error']}" if s["failures"] > 2 else f"{s['importance'].capitalize()} importance"
    return {"type": "feed", "uid": s["uid"], "title": name + ".rss", "sub": ", ".join(x for x in (s["keyword"], note) if x), "icon": "rss", "color": _COLOR[s["importance"]],
            "tags": [s["keyword"]] if s["keyword"] else [], "space": "", "updated": s["last_fetch"][:10], "open_url": "/explorer/feeds/view/feed/" + s["uid"], "cover": "",
            "progress": f"{s['unread']} unread" if s["unread"] else ""}


def _link(link: dict[str, Any]) -> dict[str, Any]:
    name = (link["title"] or link["url"]).replace("/", "-")
    return {"type": "link", "uid": link["uid"], "title": name + ".link", "sub": ", ".join(link["keywords"]) or link["url"], "icon": "bookmark", "color": "blue",
            "tags": link["keywords"], "space": "", "updated": link["updated_at"][:10], "open_url": "/explorer/feeds/view/link/" + link["uid"],
            "cover": f"/explorer/feeds/link/{link['uid']}/cover?size=480" if link["cover"] else "", "progress": ""}


def items(conn: sqlite3.Connection, folder: str) -> list[dict[str, Any]]:
    if folder == "feeds:sources":
        return [_source(s) for s in feeds.list_sources(conn)]
    if folder == "feeds:links":
        return [_link(link) for link in feeds.list_links(conn)]
    return []  # the top folder holds the two folders


def _href(folder: str) -> str:
    return "/explorer?" + urlencode({"folder": folder})


def info(conn: sqlite3.Connection, type_: str, uid: str) -> dict[str, Any] | None:
    """The rows of one source or link, editable in place; `rows` is [(field, label, icon, value)]."""
    try:
        if type_ == "feed":
            s = feeds.get_source(conn, uid)
            item = _source(s)
            rows = [("title", i18n.N_("Name"), "type", s["title"]), ("keyword", "Keyword", "tag", s["keyword"]), ("importance", "Importance", "bell", s["importance"]),
                    ("keep_limit", "Keep at most", "list", str(s["keep_limit"]))]
            facts = [("Address", s["url"]), ("Last fetched", s["last_fetch"].replace("T", " ") or "Not yet"), ("Unread", str(s["unread"]))] + ([("Problem", s["last_error"])] if s["last_error"] else [])
            return {**item, "app": False, "rows": rows, "facts": facts, "importance_options": [(i, i.capitalize()) for i in feeds.IMPORTANCE], "importance": s["importance"]}
        if type_ == "link":
            link = next((x for x in feeds.list_links(conn) if x["uid"] == uid), None)
            if link is None:
                return None
            item = _link(link)
            rows = [("title", "Title", "type", link["title"]), ("keywords", "Keywords", "tag", ", ".join(link["keywords"])), ("note", "Note", "align-left", link["note"]),
                    ("url", "Address", "link", link["url"])]
            facts = [("Saved", link["created_at"].replace("T", " "))] + ([("First lines", link["summary"])] if link["summary"] else [])
            return {**item, "app": False, "rows": rows, "facts": facts, "link": link["url"]}
    except feeds.FeedsError:
        return None
    return None


def update_field(conn: sqlite3.Connection, type_: str, uid: str, field: str, value: Any) -> None:
    if type_ == "feed":
        if field == "keep_limit":
            try:
                value = int(str(value).strip())
            except ValueError:
                raise ValueError("Keep at most is a whole number from 10 to 5000") from None
        if field not in ("title", "keyword", "importance", "keep_limit"):
            raise ValueError(f"{field} cannot be edited here")
        try:
            feeds.change_source(conn, uid, {field: value})
        except feeds.FeedsError as exc:
            raise (KeyError(uid) if exc.code == "not_found" else ValueError(str(exc))) from None
        return
    if field not in ("title", "keywords", "note", "url"):
        raise ValueError(f"{field} cannot be edited here")
    if field == "keywords" and isinstance(value, str):
        value = value.split(",")
    try:
        saved = feeds.save_link(conn, uid=uid, fields={field: value})
    except feeds.FeedsError as exc:
        raise (KeyError(uid) if exc.code == "not_found" else ValueError(str(exc))) from None
    if field == "url" and not saved["cover"]:
        add_cover(conn, saved["uid"])


def add_cover(conn: sqlite3.Connection, uid: str) -> None:
    """A link with a new address gets the preview picture of its page; failing to get one never fails the save."""
    try:
        art_edit.fetch_link_cover(conn, uid)
    except Exception:  # noqa: BLE001 (a picture is optional)
        logger.exception("No preview picture for the link %s", uid)


def delete(conn: sqlite3.Connection, type_: str, uid: str) -> bool:
    try:
        feeds.delete_source(conn, uid) if type_ == "feed" else feeds.delete_link(conn, uid)
    except feeds.FeedsError:
        return False
    return True
