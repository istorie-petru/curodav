"""The links registry (SP-6): an app beside the hub tells it about its items, and the hub keeps one row per item, never the file.

A link is the app, a kind of item (photo, song, album, board, work ...), the app's own id for it, a title, the address it opens at
under the app's path, and the day it belongs to, when it has one. A link carries tags and a space like any item of the hub, through
tags.py (`object_labels` and `object_spaces` spell it "link"), so a photo, a song and a note share the same tags. Search, Home,
notes and the day view will read links; the apps write them through /api/v1/app-links.
canon: 3. Spaces and tags, 23. Spheres and the ecosystem
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from typing import Any

from . import clock, tags

TABLE = """
CREATE TABLE IF NOT EXISTS app_links (
    uid TEXT PRIMARY KEY,
    app TEXT NOT NULL,
    kind TEXT NOT NULL,
    item TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    day TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (app, kind, item)
);
CREATE INDEX IF NOT EXISTS idx_app_links_day ON app_links(day) WHERE day != '';
"""
KIND = "link"  # how object_labels and object_spaces spell a link
# The apps that keep links, with the area of the hub's token scopes their data is in: reading a link takes read:<area>, keeping
# one write:<area>. Classroom joins once it has an area of its own.
APPS = {"captures": "images", "sound": "media", "plack": "media", "pineart": "media"}
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_TITLE = 300
MAX_ITEM = 128
MAX_PAGE = 500


class LinkError(ValueError):
    """A link that cannot be kept: `error` is the API's short code, the text says why."""

    def __init__(self, error: str, message: str):
        self.error = error
        super().__init__(message)


def _now() -> str:
    return clock.now().isoformat(timespec="seconds")


def _answer(conn: sqlite3.Connection, row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    return {"uid": row["uid"], "app": row["app"], "kind": row["kind"], "item": row["item"], "title": row["title"], "url": row["url"],
            "day": row["day"], "space": tags.item_space(conn, KIND, row["uid"]) or "", "tags": tags.tags_for_object(conn, KIND, row["uid"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def get(conn: sqlite3.Connection, app: str, kind: str, item: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM app_links WHERE app = ? AND kind = ? AND item = ?", (app, kind, item)).fetchone()
    return _answer(conn, row) if row else None


def by_uid(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM app_links WHERE uid = ?", (uid,)).fetchone()
    return _answer(conn, row) if row else None


def _check(app: str, kind: str, item: str, title: str, url: str, day: str) -> None:
    if app not in APPS:
        raise LinkError("unknown_app", f"{app} does not keep links in Curodav")
    if not _NAME.match(kind):
        raise LinkError("invalid", "A kind is a short word in small letters, such as photo or song")
    if not item or len(item) > MAX_ITEM or any(c in item for c in "/\\\n\r\t"):
        raise LinkError("invalid", f"The item's id is 1 to {MAX_ITEM} characters, without slashes")
    if not title or len(title) > MAX_TITLE:
        raise LinkError("invalid", f"A link needs a title of at most {MAX_TITLE} characters")
    if not (url == f"/{app}" or url.startswith(f"/{app}/") or url.startswith(f"/{app}#")) or "//" in url or "\\" in url:
        raise LinkError("invalid", f"A link opens inside its app, at an address that starts with /{app}/")
    if day and not _DAY.match(day):
        raise LinkError("invalid", "A day is written YYYY-MM-DD")


def keep(conn: sqlite3.Connection, app: str, kind: str, item: str, *, title: str, url: str, day: str = "",
         space: str | None = None, names: list[str] | None = None) -> dict[str, Any]:
    """Makes or changes the link of an app's item and answers it. `names` (tags) and `space` are left as they are when None.

    Tags must exist and be from one space (tags.SpaceConflict otherwise); a space must exist. Nothing is written when either is
    refused. The caller commits."""
    title, url, day = (title or "").strip(), (url or "").strip(), (day or "").strip()
    _check(app, kind, item, title, url, day)
    chosen = _tags(conn, names) if names is not None else None
    if space is not None and space.strip() and not _space(conn, space):
        raise LinkError("invalid", f"There is no space named {space.strip()}")
    found = conn.execute("SELECT uid FROM app_links WHERE app = ? AND kind = ? AND item = ?", (app, kind, item)).fetchone()
    if chosen is not None:
        tags.check_space(conn, chosen)
    now = _now()
    if found:
        uid = found["uid"]
        conn.execute("UPDATE app_links SET title = ?, url = ?, day = ?, updated_at = ? WHERE uid = ? AND (title != ? OR url != ? OR day != ?)",
                     (title, url, day, now, uid, title, url, day))
    else:
        uid = secrets.token_hex(8)
        conn.execute("INSERT INTO app_links (uid, app, kind, item, title, url, day, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (uid, app, kind, item, title, url, day, now, now))
    if chosen is not None and chosen != tags.tags_for_object(conn, KIND, uid):
        _write_tags(conn, uid, chosen)
    if space is not None:
        wanted = _space(conn, space) if space.strip() else None
        if wanted != tags.item_space(conn, KIND, uid):
            _write_space(conn, uid, wanted)
    return by_uid(conn, uid)


def _tags(conn: sqlite3.Connection, names: list[str]) -> list[str]:
    out: list[str] = []
    for name in (str(n).strip() for n in names):
        tag = tags.get_tag(conn, name) if name else None
        if name and not tag:
            raise LinkError("invalid", f"There is no tag named {name}")
        if tag and tag["name"] not in out:
            out.append(tag["name"])
    return sorted(out, key=str.lower)


def _space(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute("SELECT name FROM label_groups WHERE name = ? COLLATE NOCASE", ((name or "").strip(),)).fetchone()
    return row["name"] if row else None


def _write_tags(conn: sqlite3.Connection, uid: str, names: list[str]) -> None:
    """The link's tags, written as db.set_object_labels writes every item's, without its commit: keep() is one change."""
    conn.execute("DELETE FROM object_labels WHERE object_type = ? AND object_id = ?", (KIND, uid))
    conn.executemany("INSERT OR IGNORE INTO object_labels (object_type, object_id, label_name) VALUES (?, ?, ?)", [(KIND, uid, n) for n in names])
    tags.sync_space(conn, KIND, uid)


def _write_space(conn: sqlite3.Connection, uid: str, space: str | None) -> None:
    held = tags.spaces_of(conn, tags.tags_for_object(conn, KIND, uid))
    if space and any(s.lower() != space.lower() for s in held):
        raise tags.SpaceConflict([space, *held])
    if space:
        conn.execute("INSERT INTO object_spaces (object_type, object_id, space) VALUES (?, ?, ?) "
                     "ON CONFLICT(object_type, object_id) DO UPDATE SET space = excluded.space", (KIND, uid, space))
    else:
        conn.execute("DELETE FROM object_spaces WHERE object_type = ? AND object_id = ?", (KIND, uid))


def forget(conn: sqlite3.Connection, app: str, kind: str, item: str) -> bool:
    """Takes an app's item out of the registry with its tags and space. The caller commits."""
    found = conn.execute("SELECT uid FROM app_links WHERE app = ? AND kind = ? AND item = ?", (app, kind, item)).fetchone()
    if not found:
        return False
    conn.execute("DELETE FROM object_labels WHERE object_type = ? AND object_id = ?", (KIND, found["uid"]))
    conn.execute("DELETE FROM object_spaces WHERE object_type = ? AND object_id = ?", (KIND, found["uid"]))
    conn.execute("DELETE FROM app_links WHERE uid = ?", (found["uid"],))
    return True


MAX_BATCH = 500


def keep_many(conn: sqlite3.Connection, app: str, items: list[dict[str, Any]], gone: list[dict[str, Any]]) -> dict[str, Any]:
    """Many links of one app at once, as a worker sends them after a scan: each item is kept or refused on its own, so one bad
    item never stops the rest. `gone` names (kind, item) pairs to forget. Commits."""
    if len(items) > MAX_BATCH or len(gone) > MAX_BATCH:
        raise LinkError("too_many", f"At most {MAX_BATCH} links and {MAX_BATCH} gone at once")
    kept, refused = 0, []
    for entry in items:
        kind, item = str(entry.get("kind") or ""), str(entry.get("item") or "")
        names = entry.get("tags")
        conn.execute("SAVEPOINT link")
        try:
            keep(conn, app, kind, item, title=str(entry.get("title") or ""), url=str(entry.get("url") or ""), day=str(entry.get("day") or ""),
                 space=entry.get("space") if isinstance(entry.get("space"), str) else None,
                 names=[str(n) for n in names] if isinstance(names, list) else None)
            kept += 1
        except (LinkError, tags.SpaceConflict) as exc:
            conn.execute("ROLLBACK TO link")
            refused.append({"kind": kind, "item": item, "error": getattr(exc, "error", "space_conflict"), "message": str(exc)})
        conn.execute("RELEASE link")
    forgot = sum(forget(conn, app, str(g.get("kind") or ""), str(g.get("item") or "")) for g in gone)
    conn.commit()
    return {"kept": kept, "gone": forgot, "refused": refused}


def listing(conn: sqlite3.Connection, app: str, *, kind: str = "", tag: str = "", space: str = "", day: str = "",
            after: str = "", limit: int = 100) -> dict[str, Any]:
    """One page of an app's links, by uid: {items, next}. `next` is "" on the last page."""
    where, args = ["l.app = ?", "l.uid > ?"], [app, after]
    if kind:
        where.append("l.kind = ?")
        args.append(kind)
    if day:
        where.append("l.day = ?")
        args.append(day)
    if tag:
        where.append("EXISTS (SELECT 1 FROM object_labels o WHERE o.object_type = 'link' AND o.object_id = l.uid AND o.label_name = ? COLLATE NOCASE)")
        args.append(tag)
    if space:
        where.append("EXISTS (SELECT 1 FROM object_spaces s WHERE s.object_type = 'link' AND s.object_id = l.uid AND s.space = ? COLLATE NOCASE)")
        args.append(space)
    limit = max(1, min(int(limit), MAX_PAGE))
    rows = conn.execute(f"SELECT l.* FROM app_links l WHERE {' AND '.join(where)} ORDER BY l.uid LIMIT ?", (*args, limit + 1)).fetchall()
    page = rows[:limit]
    return {"items": [_answer(conn, r) for r in page], "next": page[-1]["uid"] if len(rows) > limit else ""}


# ---------------------------------------------------------------- spaces and tags, as every app reads them

def spaces(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every space with its look, in the sidebar's order."""
    rows = conn.execute("SELECT name, icon, color FROM label_groups ORDER BY COALESCE(sidebar_order, 0), name COLLATE NOCASE").fetchall()
    return [{"name": r["name"], "icon": r["icon"] or "", "color": r["color"] or "gray"} for r in rows]


def tag_list(conn: sqlite3.Connection, space: str = "") -> list[dict[str, Any]]:
    """Every tag (or one space's), with its space, look and whether it is archived."""
    return [{"name": t["name"], "space": t["space"], "color": t["color"], "icon": t["icon"], "archived": bool(t.get("archived_at"))}
            for t in tags.list_tags(conn, space or None)]


NOTIFY_KINDS = ("reminder", "problem")
MAX_KEY = 120
MAX_BODY = 1000


def notify(conn: sqlite3.Connection, app: str, *, key: str, kind: str, title: str, body: str = "", url: str = "") -> bool:
    """A bell notification from an app beside the hub: its key is the app's own (one per thing to tell, so a worker that says it
    twice stores it once) and its address opens inside the app. False when that key was told before. Raises LinkError."""
    key, title, body, url = (key or "").strip(), (title or "").strip(), (body or "").strip(), (url or "").strip()
    if app not in APPS:
        raise LinkError("unknown_app", f"{app} does not keep links in Curodav")
    if kind not in NOTIFY_KINDS:
        raise LinkError("invalid", "A notification is a reminder or a problem")
    if not key or len(key) > MAX_KEY:
        raise LinkError("invalid", f"A notification needs a key of at most {MAX_KEY} characters")
    if not title or len(title) > MAX_TITLE or len(body) > MAX_BODY:
        raise LinkError("invalid", f"A notification has a title of at most {MAX_TITLE} characters and a text of at most {MAX_BODY}")
    if url and (not (url == f"/{app}" or url.startswith(f"/{app}/") or url.startswith(f"/{app}#")) or "//" in url or "\\" in url):
        raise LinkError("invalid", f"A notification opens inside its app, at an address that starts with /{app}/")
    from . import notifications

    return notifications.notify(conn, kind, title, body, url or f"/{app}", key=f"app:{app}:{key}")


def search(conn: sqlite3.Connection, query: str, *, app: str = "", limit: int = 20) -> list[dict[str, Any]]:
    """Links whose title holds every word of the query, newest day first: what the hub's search, MCP and Home can name of an
    app's items while the app itself does not answer."""
    words = [w for w in (query or "").split() if w][:6]
    if not words:
        return []
    where = " AND ".join("l.title LIKE ? ESCAPE '\\'" for _ in words)
    args: list[Any] = ["%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for w in words]
    if app:
        where += " AND l.app = ?"
        args.append(app)
    rows = conn.execute(f"SELECT l.* FROM app_links l WHERE {where} ORDER BY l.day DESC, l.title LIMIT ?", (*args, max(1, min(limit, MAX_PAGE)))).fetchall()  # noqa: S608
    return [_answer(conn, r) for r in rows]


def on_day(conn: sqlite3.Connection, day: str, *, app: str = "", limit: int = 200) -> list[dict[str, Any]]:
    """An app's items of one day (a calendar day or Home's "on this day"), in title order."""
    if not _DAY.match(day or ""):
        return []
    sql, args = "SELECT * FROM app_links WHERE day = ?", [day]
    if app:
        sql, args = sql + " AND app = ?", [day, app]
    rows = conn.execute(sql + " ORDER BY app, kind, title LIMIT ?", (*args, max(1, min(limit, MAX_PAGE)))).fetchall()
    return [_answer(conn, r) for r in rows]
