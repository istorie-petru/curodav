"""Feed sources, their articles and saved links; the fetcher that keeps them current.

Feature document: curodav-notes/documentation/features/rss-reader.md

A source belongs to the Feeds collection of the explorer as a `.rss` file; a saved address is a `.link` file. The server keeps only
the title and the first lines of an article; the Android app opens the full page itself. Every address fetched, redirects
included, must be public (link_preview.public).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

import httpx

from . import feed_parse, link_preview
from .log import get_logger

logger = get_logger(__name__)
IMPORTANCE = ("high", "medium", "low")
MAX_BYTES = 4 * 1024 * 1024
HEADERS = {"User-Agent": "Curodav-Feeds/1.0 (+self-hosted reader)", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.5"}


class FeedsError(ValueError):
    """A change that cannot be made; `code` is invalid, not_found or conflict."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


# ---- Fetching ----

Getter = Callable[[str, dict[str, str]], "tuple[int, bytes, dict[str, str], str]"]


def http_get(url: str, headers: dict[str, str]) -> tuple[int, bytes, dict[str, str], str]:
    """(status, body, response headers, final address); the body is cut at MAX_BYTES. Raises FeedsError for a non-public address."""
    with httpx.Client(timeout=httpx.Timeout(15.0, connect=6.0), follow_redirects=False) as client:
        for _ in range(5):
            if not link_preview.public(url):
                raise FeedsError("invalid", "That address is not a public web address")
            with client.stream("GET", url, headers={**HEADERS, **headers}) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                body = b""
                if response.status_code == 200:
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            break
                return response.status_code, body, {k.lower(): v for k, v in response.headers.items()}, url
    raise FeedsError("invalid", "Too many redirects")


def find_feed(url: str, get: Getter | None = None) -> tuple[str, feed_parse.Feed]:
    """The feed address for what the user typed: the address itself when it is a feed, else the feed its page points to, else a usual place."""
    get = get or http_get
    url = url.strip()
    if not urlparse(url).scheme:
        url = "https://" + url
    if urlparse(url).scheme not in ("http", "https"):
        raise FeedsError("invalid", "A feed address starts with http or https")
    try:
        status, body, _, final = get(url, {})
    except httpx.HTTPError as exc:
        logger.warning("No answer from %s while adding a feed: %s", urlparse(url).hostname, type(exc).__name__)
        raise FeedsError("invalid", "The address did not answer") from None
    if status != 200:
        raise FeedsError("invalid", f"The address answered {status}")
    try:
        return final, feed_parse.parse(body, final)
    except feed_parse.FeedError:
        pass
    page = body.decode("utf-8", "replace")
    for candidate in feed_parse.discover(page, final) + feed_parse.guesses(final):
        try:
            code, data, _, where = get(candidate, {})
            if code == 200:
                return where, feed_parse.parse(data, where)
        except (FeedsError, feed_parse.FeedError, httpx.HTTPError):
            continue
    raise FeedsError("invalid", "No feed was found at that address")


# ---- Sources ----

def _source(row: sqlite3.Row, unread: int = 0) -> dict[str, Any]:
    return {"uid": row["uid"], "url": row["url"], "site_url": row["site_url"], "title": row["title"], "keyword": row["keyword"], "importance": row["importance"],
            "keep_limit": row["keep_limit"], "last_fetch": row["last_fetch"], "failures": row["failures"], "last_error": row["last_error"], "unread": unread}


def list_sources(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    counts = dict(conn.execute("SELECT source_uid, COUNT(*) FROM feed_items WHERE is_read = 0 GROUP BY source_uid").fetchall())
    rows = conn.execute("SELECT * FROM feed_sources WHERE deleted_at = '' ORDER BY LOWER(keyword), LOWER(title)").fetchall()
    return [_source(r, counts.get(r["uid"], 0)) for r in rows]


def get_source(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM feed_sources WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone()
    if row is None:
        raise FeedsError("not_found", f"No feed with uid {uid}")
    return _source(row, conn.execute("SELECT COUNT(*) FROM feed_items WHERE source_uid = ? AND is_read = 0", (uid,)).fetchone()[0])


def _options(fields: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    out = dict(current)
    for key in ("title", "keyword"):
        if key in fields:
            if not isinstance(fields[key], str):
                raise FeedsError("invalid", f"{key} must be text")
            out[key] = fields[key].strip()
    if "importance" in fields:
        if fields["importance"] not in IMPORTANCE:
            raise FeedsError("invalid", "importance is high, medium or low")
        out["importance"] = fields["importance"]
    if "keep_limit" in fields:
        limit = fields["keep_limit"]
        if not isinstance(limit, int) or isinstance(limit, bool) or not 10 <= limit <= 5000:
            raise FeedsError("invalid", "keep_limit is a whole number from 10 to 5000")
        out["keep_limit"] = limit
    return out


NEW_KEY = "feeds_new_defaults"  # app_meta: what a newly followed feed starts with (Settings > Core > Feeds)
NEW_DEFAULTS = {"importance": "medium", "keep_limit": 200}
KEEP_CHOICES = (50, 100, 200, 500, 1000)


def new_defaults(conn: sqlite3.Connection) -> dict[str, Any]:
    """The importance and the number of articles kept that a newly followed feed starts with."""
    try:
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (NEW_KEY,)).fetchone()
        stored = json.loads(row[0]) if row and row[0] else {}
    except (sqlite3.OperationalError, ValueError):  # a database with only the feed tables, or a broken value
        stored = {}
    try:
        return _options({k: v for k, v in stored.items() if k in NEW_DEFAULTS}, dict(NEW_DEFAULTS))
    except FeedsError:
        return dict(NEW_DEFAULTS)


def set_new_defaults(conn: sqlite3.Connection, fields: dict[str, Any]) -> dict[str, Any]:
    """Stores what new feeds start with; FeedsError when a value is not allowed. Feeds already followed keep their own."""
    chosen = {k: v for k, v in _options({k: v for k, v in fields.items() if k in NEW_DEFAULTS}, new_defaults(conn)).items() if k in NEW_DEFAULTS}
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (NEW_KEY, json.dumps(chosen)))
    conn.commit()
    return chosen


def add_source(conn: sqlite3.Connection, url: str, fields: dict[str, Any], get: Getter | None = None) -> dict[str, Any]:
    address, feed = find_feed(url, get)
    if conn.execute("SELECT 1 FROM feed_sources WHERE url = ? AND deleted_at = ''", (address,)).fetchone():
        raise FeedsError("conflict", "That feed is already followed")
    options = _options(fields, {"title": feed.title or urlparse(address).hostname or address, "keyword": "", **new_defaults(conn)})
    uid = str(uuid.uuid4())
    conn.execute("INSERT INTO feed_sources (uid, url, site_url, title, keyword, importance, keep_limit, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (uid, address, feed.site_url, options["title"], options["keyword"], options["importance"], options["keep_limit"], _stamp(_now())))
    conn.commit()
    _store(conn, uid, feed, quiet=True)
    return get_source(conn, uid)


def change_source(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> dict[str, Any]:
    current = get_source(conn, uid)
    new = _options(fields, current)
    conn.execute("UPDATE feed_sources SET title = ?, keyword = ?, importance = ?, keep_limit = ? WHERE uid = ?",
                 (new["title"], new["keyword"], new["importance"], new["keep_limit"], uid))
    conn.commit()
    _trim(conn, uid)
    return get_source(conn, uid)


def delete_source(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    get_source(conn, uid)
    conn.execute("UPDATE feed_sources SET deleted_at = ? WHERE uid = ?", (_stamp(_now()), uid))
    conn.execute("DELETE FROM feed_items WHERE source_uid = ? AND starred = 0", (uid,))
    conn.commit()
    return {"deleted": uid}


# ---- Articles ----

def _store(conn: sqlite3.Connection, uid: str, feed: feed_parse.Feed, quiet: bool = False) -> int:
    """Keeps what is new. The first read of a feed arrives as already read apart from the newest few, so a new feed does not flood the list."""
    now = _stamp(_now())
    first = conn.execute("SELECT COUNT(*) FROM feed_items WHERE source_uid = ?", (uid,)).fetchone()[0] == 0
    newest = {i.guid for i in sorted(feed.items, key=lambda i: i.published, reverse=True)[:5]}
    added = 0
    for item in feed.items:
        if not item.guid:
            continue
        done = conn.execute("INSERT OR IGNORE INTO feed_items (uid, source_uid, guid, title, link, author, published, summary, is_read, fetched_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (str(uuid.uuid4()), uid, item.guid, item.title, item.link, item.author, item.published or now, item.summary,
                             1 if first and item.guid not in newest else 0, now))
        added += done.rowcount
    conn.commit()
    _trim(conn, uid)
    return added


def _trim(conn: sqlite3.Connection, uid: str) -> None:
    """Keeps a source's newest articles up to its limit; a starred one stays."""
    limit = conn.execute("SELECT keep_limit FROM feed_sources WHERE uid = ?", (uid,)).fetchone()
    if limit is None:
        return
    conn.execute("DELETE FROM feed_items WHERE source_uid = ? AND starred = 0 AND uid NOT IN "
                 "(SELECT uid FROM feed_items WHERE source_uid = ? ORDER BY published DESC, fetched_at DESC LIMIT ?)", (uid, uid, limit[0]))
    conn.commit()


def refresh_source(conn: sqlite3.Connection, uid: str, get: Getter | None = None) -> int:
    """Fetches one source now (conditional on its etag); returns how many articles are new."""
    get = get or http_get
    row = conn.execute("SELECT * FROM feed_sources WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone()
    if row is None:
        raise FeedsError("not_found", f"No feed with uid {uid}")
    headers = {k: v for k, v in (("If-None-Match", row["etag"]), ("If-Modified-Since", row["last_modified"])) if v}
    now = _now()
    added = 0
    try:
        status, body, response, _ = get(row["url"], headers)
        if status == 304:
            error, etag, modified = "", row["etag"], row["last_modified"]
        elif status == 200:
            feed = feed_parse.parse(body, row["url"])
            added = _store(conn, uid, feed)
            error, etag, modified = "", response.get("etag", ""), response.get("last-modified", "")
        else:
            raise FeedsError("invalid", f"The site answered {status}")
        failures = 0
    except (FeedsError, feed_parse.FeedError, httpx.HTTPError) as exc:
        error, etag, modified, failures = str(exc) or exc.__class__.__name__, row["etag"], row["last_modified"], row["failures"] + 1
    recent = [r[0] for r in conn.execute("SELECT published FROM feed_items WHERE source_uid = ? ORDER BY published DESC LIMIT 12", (uid,))]
    wait = feed_parse.interval_minutes(recent, failures, now)
    conn.execute("UPDATE feed_sources SET last_fetch = ?, next_fetch = ?, interval_min = ?, failures = ?, last_error = ?, etag = ?, last_modified = ? WHERE uid = ?",
                 (_stamp(now), _stamp(now + timedelta(minutes=wait)), wait, failures, error, etag, modified, uid))
    conn.commit()
    return added


def refresh_due(conn: sqlite3.Connection, get: Getter | None = None) -> int:
    due = conn.execute("SELECT uid FROM feed_sources WHERE deleted_at = '' AND next_fetch <= ? ORDER BY next_fetch LIMIT 40", (_stamp(_now()),)).fetchall()
    return sum(refresh_source(conn, r[0], get) for r in due)


def _item(row: sqlite3.Row) -> dict[str, Any]:
    return {"uid": row["uid"], "source": row["source_uid"], "source_title": row["source_title"], "keyword": row["keyword"], "importance": row["importance"],
            "title": row["title"], "link": row["link"], "author": row["author"], "published": row["published"], "summary": row["summary"],
            "read": bool(row["is_read"]), "starred": bool(row["starred"])}


def list_items(conn: sqlite3.Connection, *, source: str = "", state: str = "all", q: str = "", before: str = "", importance: str = "", limit: int = 50) -> dict[str, Any]:
    """Newest first; `before` is the `published|uid` of the last item of the previous page."""
    where, args = ["s.deleted_at = ''"], []
    if source:
        where.append("i.source_uid = ?"); args.append(source)
    if state == "unread":
        where.append("i.is_read = 0")
    elif state == "starred":
        where.append("i.starred = 1")
    elif state != "all":
        raise FeedsError("invalid", "state is all, unread or starred")
    if importance:
        where.append("s.importance = ?"); args.append(importance)
    for word in q.lower().split():
        where.append("(LOWER(i.title) LIKE ? OR LOWER(i.summary) LIKE ? OR LOWER(s.keyword) LIKE ?)"); args += [f"%{word}%"] * 3
    if before:
        moment, _, last = before.partition("|")
        where.append("(i.published < ? OR (i.published = ? AND i.uid < ?))"); args += [moment, moment, last]
    rows = conn.execute(
        "SELECT i.*, s.title AS source_title, s.keyword AS keyword, s.importance AS importance FROM feed_items i JOIN feed_sources s ON s.uid = i.source_uid "
        f"WHERE {' AND '.join(where)} ORDER BY i.published DESC, i.uid DESC LIMIT ?", (*args, limit + 1)).fetchall()
    page = rows[:limit]
    return {"items": [_item(r) for r in page], "next": f"{page[-1]['published']}|{page[-1]['uid']}" if len(rows) > limit else ""}


def mark_item(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> dict[str, Any]:
    if not conn.execute("SELECT 1 FROM feed_items WHERE uid = ?", (uid,)).fetchone():
        raise FeedsError("not_found", f"No article with uid {uid}")
    for key, column in (("read", "is_read"), ("starred", "starred")):
        if key in fields:
            if not isinstance(fields[key], bool):
                raise FeedsError("invalid", f"{key} is true or false")
            conn.execute(f"UPDATE feed_items SET {column} = ? WHERE uid = ?", (int(fields[key]), uid))
    conn.commit()
    row = conn.execute("SELECT i.*, s.title AS source_title, s.keyword AS keyword, s.importance AS importance FROM feed_items i JOIN feed_sources s ON s.uid = i.source_uid WHERE i.uid = ?", (uid,)).fetchone()
    return _item(row)


def mark_all_read(conn: sqlite3.Connection, source: str = "", before: str = "") -> dict[str, int]:
    """Marks every unread article read, optionally of one source and published up to `before`."""
    where, args = ["is_read = 0"], []
    if source:
        where.append("source_uid = ?"); args.append(source)
    if before:
        where.append("published <= ?"); args.append(before)
    done = conn.execute(f"UPDATE feed_items SET is_read = 1 WHERE {' AND '.join(where)}", args)
    conn.commit()
    return {"marked": done.rowcount}


# ---- Saved links ----

def _link(row: sqlite3.Row) -> dict[str, Any]:
    return {"uid": row["uid"], "url": row["url"], "title": row["title"], "keywords": [k for k in row["keywords"].split(",") if k], "note": row["note"],
            "summary": row["summary"], "created_at": row["created_at"], "updated_at": row["updated_at"], "cover": row["cover"], "position": row["position"]}


def sensitive_keywords(conn: sqlite3.Connection) -> set[str]:
    """The keywords that make a link NSFW, lower case: NSFW itself and every Pineart keyword marked sensitive."""
    words = {"nsfw"}
    try:
        words |= {r[0].lower() for r in conn.execute("SELECT name FROM art_tags WHERE sensitive = 1")}
    except sqlite3.OperationalError:  # no picture library on this server
        pass
    return words


def list_links(conn: sqlite3.Connection, q: str = "", keyword: str = "", by_position: bool = False, sensitive: bool = True) -> list[dict[str, Any]]:
    """The saved links, newest first (or by `position` then title); `keyword` keeps those that have it, whatever its case.
    `sensitive=False` leaves out NSFW links, even when the search names their keyword: they show only in Pineart's NSFW mode."""
    order = "position, title COLLATE NOCASE" if by_position else "created_at DESC"
    rows = conn.execute(f"SELECT * FROM feed_links WHERE deleted_at = '' ORDER BY {order}").fetchall()  # noqa: S608 (the two orders are this function's own)
    words = q.lower().split()
    wanted = keyword.strip().lower()
    hidden = set() if sensitive else sensitive_keywords(conn)
    out = []
    for r in rows:
        mine = [k.lower() for k in r["keywords"].split(",")]
        if (not wanted or wanted in mine) and not hidden.intersection(mine) \
                and all(w in " ".join((r["title"], r["url"], r["keywords"], r["note"], r["summary"])).lower() for w in words):
            out.append(_link(r))
    return out


def _keywords(value: Any) -> str:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise FeedsError("invalid", "keywords is a list of words")
    seen: list[str] = []
    for word in (v.strip().replace(",", " ") for v in value):
        if word and word.lower() not in (s.lower() for s in seen):
            seen.append(word)
    return ",".join(seen)


def page_title(url: str, get: Getter | None = None) -> tuple[str, str]:
    """The title and the first lines of a page, for a link saved without them; empty when the page cannot be read."""
    import re
    get = get or http_get
    try:
        status, body, _, _ = get(url, {})
    except (FeedsError, httpx.HTTPError):
        return "", ""
    if status != 200:
        return "", ""
    text = body[:512 * 1024].decode("utf-8", "replace")
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
    meta = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']*)', text, re.IGNORECASE)
    return feed_parse.plain(title.group(1) if title else "", 200), feed_parse.plain(meta.group(1) if meta else "")


def save_link(conn: sqlite3.Connection, *, uid: str = "", fields: dict[str, Any], get: Getter | None = None, trusted: bool = False) -> dict[str, Any]:
    """Saves a link. `trusted` (the server's own callers, never a request body) also lets `cover` (an Art picture), `position` and `origin_uid` be set."""
    existing = conn.execute("SELECT * FROM feed_links WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone() if uid else None
    if uid and existing is None:
        raise FeedsError("not_found", f"No link with uid {uid}")
    url = fields.get("url", existing["url"] if existing else "")
    if not isinstance(url, str) or urlparse(url.strip()).scheme not in ("http", "https") or not urlparse(url.strip()).hostname:
        raise FeedsError("invalid", "url is a web address starting with http or https")
    url = url.strip()
    title = fields.get("title", existing["title"] if existing else "")
    summary = existing["summary"] if existing else ""
    if (not existing or url != existing["url"]) and not title:
        title, summary = page_title(url, get)
    if not isinstance(title, str) or not isinstance(fields.get("note", ""), str):
        raise FeedsError("invalid", "title and note are text")
    keywords = _keywords(fields["keywords"]) if "keywords" in fields else (existing["keywords"] if existing else "")
    note = fields.get("note", existing["note"] if existing else "").strip()
    now = _stamp(_now())
    if existing:
        conn.execute("UPDATE feed_links SET url = ?, title = ?, keywords = ?, note = ?, summary = ?, updated_at = ? WHERE uid = ?", (url, title.strip(), keywords, note, summary, now, uid))
    else:
        uid = str(uuid.uuid4())
        conn.execute("INSERT INTO feed_links (uid, url, title, keywords, note, summary, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (uid, url, title.strip(), keywords, note, summary, now, now))
    if trusted:
        for column in ("cover", "position", "origin_uid"):
            if column in fields:
                conn.execute(f"UPDATE feed_links SET {column} = ? WHERE uid = ?", (fields[column], uid))  # noqa: S608 (the three names are this function's own)
    conn.commit()
    return _link(conn.execute("SELECT * FROM feed_links WHERE uid = ?", (uid,)).fetchone())


def delete_link(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    if not conn.execute("SELECT 1 FROM feed_links WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone():
        raise FeedsError("not_found", f"No link with uid {uid}")
    conn.execute("UPDATE feed_links SET deleted_at = ? WHERE uid = ?", (_stamp(_now()), uid))
    conn.commit()
    return {"deleted": uid}


# ---- OPML ----

def import_opml(conn: sqlite3.Connection, data: bytes, get: Getter | None = None) -> dict[str, Any]:
    try:
        wanted = feed_parse.opml_read(data)
    except feed_parse.FeedError as exc:
        raise FeedsError("invalid", str(exc)) from None
    added, skipped = 0, []
    for entry in wanted[:300]:
        try:
            add_source(conn, entry["url"], {"title": entry["title"], "keyword": entry["keyword"]}, get)
            added += 1
        except FeedsError as exc:
            skipped.append(f"{entry['title'] or entry['url']}: {exc}")
    return {"added": added, "skipped": skipped}


def export_opml(conn: sqlite3.Connection) -> bytes:
    return feed_parse.opml_write(list_sources(conn))


# ---- Background ----

def start_scheduler(db_path) -> "threading.Event":
    """Fetches the sources that are due, every five minutes, the first pass a minute after start."""
    from . import db

    stop = threading.Event()

    def loop() -> None:
        if stop.wait(60):
            return
        from . import heartbeat

        while True:
            heartbeat.beat("feeds", 600)  # up to 40 slow sources a pass
            try:
                with db.connect(db_path, reuse_schema=True) as conn:
                    refresh_due(conn)
            except Exception:
                logger.exception("Feed fetching failed")
            if stop.wait(300):
                heartbeat.forget("feeds")
                return

    threading.Thread(target=loop, daemon=True, name="feeds").start()
    return stop
