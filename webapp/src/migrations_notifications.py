"""Stored notifications and the process list (plan-notifications-2026-12-10.md)."""

from __future__ import annotations

import sqlite3


def notification_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY,
            key TEXT UNIQUE,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            read_at TEXT
        );
        CREATE INDEX IF NOT EXISTS notifications_unread ON notifications (read_at, id);
        CREATE TABLE IF NOT EXISTS processes (
            id INTEGER PRIMARY KEY,
            ref TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'running',
            done INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL DEFAULT 0,
            note TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT '',
            url TEXT NOT NULL DEFAULT '',
            started_at TEXT NOT NULL,
            finished_at TEXT
        );
        CREATE INDEX IF NOT EXISTS processes_state ON processes (state, id);
        CREATE INDEX IF NOT EXISTS processes_ref ON processes (ref, state);
        """
    )
