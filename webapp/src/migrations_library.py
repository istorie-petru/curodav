"""Library migrations: one entry is one edition (2026-11-30, plan-next-2026-11-26/views-one-field-per-row-plan.md).

An entry that held several editions keeps its first one (the first by year, then by when it was added); every other edition
becomes an entry of its own, a copy of the work with that edition, its file, its handle and the notes that cite it.
"""

from __future__ import annotations

import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Rows that belong to the work and follow it to each new entry; reading state, annotations and progress stay with the first.
_COPIED = ("citation_ratings",)
_COPIED_BY_OBJECT = ("object_labels", "object_spaces")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info('{table}')")]


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone())


def _text_columns(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Every text column of every ordinary table, where a reference "work@edition" can sit (note bodies, versions, exports)."""
    out = []
    for (table, sql) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"):
        if "fts" in table or (sql or "").upper().startswith("CREATE VIRTUAL"):
            continue
        for r in conn.execute(f"PRAGMA table_info('{table}')"):
            if (r[2] or "").upper() in ("TEXT", ""):
                out.append((table, r[1]))
    return out


def _copy_cover(conn: sqlite3.Connection, name: str, new_uid: str) -> str:
    """A copy of the cover under a new name, so deleting one entry's cover never takes the other's."""
    if not name:
        return name
    try:
        from .db.media import covers_dir

        folder = covers_dir(conn)
    except Exception:  # noqa: BLE001 -- no cover folder: the name stays shared
        return name
    source = Path(folder) / name
    if not source.is_file():
        return name
    target = f"{new_uid}-{name}"
    shutil.copy2(source, Path(folder) / target)
    return target


def split_editions(conn: sqlite3.Connection) -> None:
    if not _has(conn, "citation_editions"):
        return
    cols = _columns(conn, "citations")
    many = conn.execute("SELECT citation_uid FROM citation_editions GROUP BY citation_uid HAVING COUNT(*) > 1").fetchall()
    text_cols = _text_columns(conn) if many else []
    for (work,) in many:
        row = conn.execute("SELECT * FROM citations WHERE uid = ?", (work,)).fetchone()
        if row is None:
            continue
        editions = conn.execute("SELECT uid FROM citation_editions WHERE citation_uid = ? ORDER BY year, created_at", (work,)).fetchall()
        for (edition,) in editions[1:]:
            new = str(uuid.uuid4())
            values = dict(zip(cols, row))
            values["uid"] = new
            for cover in ("cover_custom", "cover_fetched"):
                if cover in values:
                    values[cover] = _copy_cover(conn, values[cover] or "", new)
            if "created_at" in values:
                values["created_at"] = values["created_at"] or _now()
            if "updated_at" in values:
                values["updated_at"] = _now()
            conn.execute(f"INSERT INTO citations ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})", [values[c] for c in cols])
            for table in _COPIED:
                if _has(conn, table):
                    tcols = _columns(conn, table)
                    rest = [c for c in tcols if c != "citation_uid"]
                    conn.execute(f"INSERT OR IGNORE INTO {table} (citation_uid, {', '.join(rest)}) SELECT ?, {', '.join(rest)} FROM {table} WHERE citation_uid = ?",
                                 (new, work))
            for table in _COPIED_BY_OBJECT:
                if _has(conn, table):
                    tcols = _columns(conn, table)
                    rest = [c for c in tcols if c != "object_id"]
                    conn.execute(f"INSERT OR IGNORE INTO {table} (object_id, {', '.join(rest)}) SELECT ?, {', '.join(rest)} FROM {table} WHERE object_id = ?",
                                 (new, work))
            conn.execute("UPDATE citation_editions SET citation_uid = ? WHERE uid = ?", (new, edition))
            if _has(conn, "citation_handles"):
                conn.execute("UPDATE citation_handles SET citation_uid = ? WHERE citation_uid = ? AND edition_uid = ?", (new, work, edition))
            if _has(conn, "notebook_citations"):
                conn.execute("UPDATE notebook_citations SET citation_uid = ? WHERE citation_uid = ? AND edition_uid = ?", (new, work, edition))
            old_ref, new_ref = f"{work}@{edition}", f"{new}@{edition}"
            for table, column in text_cols:
                conn.execute(f'UPDATE "{table}" SET "{column}" = replace("{column}", ?, ?) WHERE instr("{column}", ?) > 0',
                             (old_ref, new_ref, old_ref))


# ---- 174: custom kinds become built-in ones ------------------------------------------------------------------------------------
# Custom kinds were dropped (5.1.x: books and manga uploaded, films, series, anime and games tracked, articles as links). A custom
# kind moves to the built-in kind its name clearly says; a kind that says nothing clear (music, podcasts, "Stuff") is left as it is
# and logged, so its entries keep working until someone picks a kind for them by hand.
_KIND_WORDS = {
    "book": ("book", "books", "novel", "novels", "ebook", "ebooks", "e-book", "e-books", "audiobook", "audiobooks", "carte", "carti", "cărți", "roman", "romane", "light novel", "light novels"),
    "manga": ("manga", "mangas", "manhwa", "manhua", "webtoon", "webtoons", "comic", "comics", "graphic novel", "graphic novels", "benzi desenate"),
    "film": ("film", "films", "movie", "movies", "documentary", "documentaries", "filme"),
    "tv": ("tv", "tv series", "series", "show", "shows", "tv show", "tv shows", "serial", "seriale", "miniseries", "documentary series"),
    "anime": ("anime", "animes"),
    "game": ("game", "games", "video game", "video games", "videogame", "videogames", "board game", "board games", "jocuri", "joc"),
    "article-journal": ("article", "articles", "paper", "papers", "journal article", "journal articles", "essay", "essays", "articole"),
}


def closest_builtin(name: str, verb: str = "") -> str:
    """The built-in kind a custom kind's name clearly means, else "" (no guess)."""
    words = " ".join((name or "").lower().replace("_", " ").replace("-", " ").split())
    for key, names in _KIND_WORDS.items():
        if words in names:
            return key
    if verb == "play":  # only games are played
        return "game"
    return ""


def custom_kinds_to_builtin(conn: sqlite3.Connection) -> None:
    from .log import get_logger

    if not _has(conn, "media_kinds"):
        return
    log = get_logger(__name__)
    for row in conn.execute("SELECT uid, name, verb FROM media_kinds").fetchall():
        uid, name, verb = row[0], row[1], row[2]
        target = closest_builtin(name, verb)
        old = "custom:" + uid
        if not target:
            left = conn.execute("SELECT count(*) FROM citations WHERE type = ?", (old,)).fetchone()[0]
            log.info("Library kind %r has no clear built-in kind; its %d entries keep it until one is picked by hand", name, left)
            continue
        conn.execute("UPDATE citations SET type = ? WHERE type = ?", (target, old))
        if _has(conn, "rating_criteria"):
            conn.execute("UPDATE rating_criteria SET kinds_json = (SELECT json_group_array(value) FROM (SELECT DISTINCT CASE value WHEN ? THEN ? ELSE value END AS value "
                         "FROM json_each(rating_criteria.kinds_json))) WHERE kinds_json LIKE ?", (old, target, f"%{old}%"))
        conn.execute("DELETE FROM media_kinds WHERE uid = ?", (uid,))
        log.info("Library kind %r became %s", name, target)


def plack_genres(conn: sqlite3.Connection) -> None:
    """Each entry gets a genres list of its own (Plack, 2026-12-17), first filled from what its keywords say; keywords stay."""
    import json

    from . import migrations, plack_genres as pg

    if "genres_json" not in migrations._columns(conn, "citations"):
        conn.execute("ALTER TABLE citations ADD COLUMN genres_json TEXT NOT NULL DEFAULT '[]'")
    rows = conn.execute("SELECT uid, keywords_json FROM citations WHERE genres_json = '[]' AND keywords_json NOT IN ('', '[]')").fetchall()
    for uid, keywords in rows:
        try:
            found = pg.from_tags(json.loads(keywords or "[]"))
        except ValueError:
            continue
        if found:
            conn.execute("UPDATE citations SET genres_json = ? WHERE uid = ?", (json.dumps(found, ensure_ascii=False), uid))
    conn.commit()


def plack_collections(conn: sqlite3.Connection) -> None:
    """Plack's collections (2026-12-17), like Sound's playlists: hand-picked in order, or filled by rules (rules_json)."""
    conn.execute("""CREATE TABLE IF NOT EXISTS plack_collections (uid TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        rules_json TEXT NOT NULL DEFAULT '', picture BLOB, picture_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS plack_collection_entries (collection_uid TEXT NOT NULL, citation_uid TEXT NOT NULL,
        position INTEGER NOT NULL, PRIMARY KEY (collection_uid, citation_uid))""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_plack_collection_entries_citation ON plack_collection_entries(citation_uid)")
    conn.commit()


def plack_collection_icons(conn: sqlite3.Connection) -> None:
    """A collection's own Lucide icon (István 2026-12-17), shown in the sidebar and on its page when it has no cover."""
    from . import migrations

    if "icon" not in migrations._columns(conn, "plack_collections"):
        conn.execute("ALTER TABLE plack_collections ADD COLUMN icon TEXT NOT NULL DEFAULT ''")
    conn.commit()
