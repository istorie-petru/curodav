"""Feeds and links: the sources the reader follows, what they published, and the saved web addresses.

Feature document: curodav-notes/documentation/features/rss-reader.md
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse


def feed_tables(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feed_sources (
            uid TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            site_url TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            keyword TEXT NOT NULL DEFAULT '',
            importance TEXT NOT NULL DEFAULT 'medium',
            keep_limit INTEGER NOT NULL DEFAULT 200,
            etag TEXT NOT NULL DEFAULT '',
            last_modified TEXT NOT NULL DEFAULT '',
            last_fetch TEXT NOT NULL DEFAULT '',
            next_fetch TEXT NOT NULL DEFAULT '',
            interval_min INTEGER NOT NULL DEFAULT 60,
            failures INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            deleted_at TEXT NOT NULL DEFAULT ''
        )""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feed_items (
            uid TEXT PRIMARY KEY,
            source_uid TEXT NOT NULL,
            guid TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            link TEXT NOT NULL DEFAULT '',
            author TEXT NOT NULL DEFAULT '',
            published TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            is_read INTEGER NOT NULL DEFAULT 0,
            starred INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT NOT NULL,
            UNIQUE (source_uid, guid)
        )""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_feed_items_time ON feed_items(published DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_feed_items_source ON feed_items(source_uid, is_read)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS feed_links (
            uid TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            keywords TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            deleted_at TEXT NOT NULL DEFAULT '',
            cover TEXT NOT NULL DEFAULT '',
            position INTEGER NOT NULL DEFAULT 0,
            origin_uid TEXT NOT NULL DEFAULT ''
        )""")
    conn.commit()


_LINK_COLUMNS = (("cover", "ALTER TABLE feed_links ADD COLUMN cover TEXT NOT NULL DEFAULT ''"),
                 ("position", "ALTER TABLE feed_links ADD COLUMN position INTEGER NOT NULL DEFAULT 0"),
                 ("origin_uid", "ALTER TABLE feed_links ADD COLUMN origin_uid TEXT NOT NULL DEFAULT ''"))


def address_key(url: str) -> str:
    """An address without scheme, a leading www. and a trailing slash, lowercased, to tell that two links are the same page."""
    parts = urlparse(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    return host + (f":{parts.port}" if parts.port else "") + parts.path.rstrip("/") + (f"?{parts.query}" if parts.query else "")


def _merge_keywords(*lists: str) -> str:
    seen: list[str] = []
    for word in (w.strip() for text in lists for w in text.split(",")):
        if word and word.lower() not in (s.lower() for s in seen):
            seen.append(word)
    return ",".join(seen)


def pineart_links(conn: sqlite3.Connection) -> None:
    """Pineart's links become Feeds links (plan-pineart-links-into-feeds-2026-12-06.md). Idempotent; art_links is only read.

    The uid stays, the group becomes a keyword, every moved link gets the keyword Pineart and a group naming NSFW also
    gets the keyword NSFW; the description becomes the note; the cover (an Art picture) is kept. A live Feeds link with the same
    address takes the keywords, cover and note it lacks instead of a second row.
    """
    have = {r[1] for r in conn.execute("PRAGMA table_info(feed_links)")}
    for name, statement in _LINK_COLUMNS:
        if name not in have:
            conn.execute(statement)
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'art_links'").fetchone():
        return
    old = conn.execute("SELECT uid, title, url, description, group_name, position, cover FROM art_links ORDER BY position, title COLLATE NOCASE").fetchall()
    live = {address_key(r[1]): r[0] for r in conn.execute("SELECT uid, url FROM feed_links WHERE deleted_at = ''")}
    known = {r[0] for r in conn.execute("SELECT uid FROM feed_links")} | {r[0] for r in conn.execute("SELECT origin_uid FROM feed_links WHERE origin_uid != ''")}
    now = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
    moved = merged = 0
    for index, (uid, title, url, description, group, position, cover) in enumerate(old):
        if uid in known:
            continue
        group = (group or "").strip().replace(",", " ")
        words = _merge_keywords(group, "NSFW" if "nsfw" in group.lower() else "", "Pineart")
        same = live.get(address_key(url))
        if same:
            row = conn.execute("SELECT keywords, note, cover FROM feed_links WHERE uid = ?", (same,)).fetchone()
            conn.execute("UPDATE feed_links SET keywords = ?, note = ?, cover = ?, position = ?, origin_uid = ? WHERE uid = ?",
                         (_merge_keywords(row[0], words), row[1] or description or "", row[2] or cover or "", position or 0, uid, same))
            merged += 1
            continue
        stamp = (now - timedelta(seconds=index)).strftime("%Y-%m-%dT%H:%M:%S")
        conn.execute("INSERT INTO feed_links (uid, url, title, keywords, note, summary, created_at, updated_at, cover, position, origin_uid) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?)",
                     (uid, url, title or url, words, description or "", stamp, stamp, cover or "", position or 0, uid))
        live[address_key(url)] = uid
        moved += 1
    if moved or merged:
        conn.execute("INSERT INTO app_meta (key, value) VALUES ('pineart_links_moved', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (json.dumps({"moved": moved, "merged": merged, "total": len(old)}),))
