"""Schema changes of the study workflow (migrations 140-149), listed in `migrations.MIGRATIONS`. Each one can run twice."""

from __future__ import annotations

import sqlite3


def highlight_notes(conn: sqlite3.Connection) -> None:
    """A note per book made from its highlights, and which block of it holds which highlight."""
    conn.execute("CREATE TABLE IF NOT EXISTS book_highlight_notes (citation_uid TEXT PRIMARY KEY, notebook_uid TEXT NOT NULL, "
                 "automatic INTEGER NOT NULL DEFAULT 1)")
    conn.execute("CREATE TABLE IF NOT EXISTS book_highlight_blocks (annotation_uid TEXT PRIMARY KEY, notebook_uid TEXT NOT NULL, block_ids TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS book_highlight_optout (citation_uid TEXT PRIMARY KEY)")
