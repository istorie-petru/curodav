"""Brings a Pineart collection into Curodav's Art. Pineart is only ever read.

    python -m src.art_import /path/to/pineart-data [--database /path/to/curodav.sqlite] [--dry-run]

It can be run again: pictures are matched by the hash Pineart knows them by, what is new is added, and what changed in
Pineart is brought over unless it was also changed in Curodav. Deletions are not carried over. Each file is copied byte for byte and the copy is checked. The report names files it could not find
and counts those whose stored form differs from the hash (Pineart hashes a picture before re-encoding it).

Feature document: curodav-notes: plan-next-2026-11-26/android/media/4-art-and-pineart-migration.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import art, art_links, config, db


def _rows(src: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    if not src.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone():
        return []
    cursor = src.execute('SELECT * FROM "' + table.replace('"', "") + '"')
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def _stamp(value: Any) -> str:
    return str(value or "").replace(" ", "T")[:19] + "+00:00" if value else ""


def run(conn: sqlite3.Connection, source: Path, dry_run: bool = False) -> dict[str, Any]:
    database = source / "db.sqlite3"
    if not database.is_file():
        raise ValueError(f"No Pineart database in {source}")
    src = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return _run(conn, src, source.resolve(), dry_run)
    finally:
        src.close()


class _Merge:
    """Brings Pineart's state in without undoing what was done here: a field changes only while it still holds what the
    last import saw, and something removed here is not made again."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.changed = 0

    def seen(self, kind: str, key: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT data FROM art_seen WHERE kind = ? AND key = ?", (kind, key)).fetchone()
        return json.loads(row["data"]) if row else None

    def apply(self, kind: str, key: str, incoming: dict[str, Any], current: dict[str, Any] | None) -> dict[str, Any] | None:
        """The fields to write: all of them for something new, those Pineart changed for something here, None when it
        was removed here."""
        before = self.seen(kind, key)
        self.conn.execute("INSERT OR REPLACE INTO art_seen (kind, key, data) VALUES (?, ?, ?)", (kind, key, json.dumps(incoming)))
        if current is None:
            if before is not None:
                return None
            self.changed += 1
            return incoming
        # Without a record of an earlier import, what is here stays.
        out = {k: v for k, v in incoming.items() if before is not None and k in before and current.get(k) == before[k] and v != before[k]}
        self.changed += bool(out)
        return out


def _update(conn, table: str, key: str, value: str, fields: dict[str, Any]) -> None:
    if fields:
        columns = ", ".join(f"{c} = ?" for c in fields)
        conn.execute(f"UPDATE {table} SET {columns} WHERE {key} = ?", (*fields.values(), value))  # noqa: S608 (names are this module's own)


def _row(conn, sql: str, *args) -> dict[str, Any] | None:
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


def _run(conn: sqlite3.Connection, src: sqlite3.Connection, source: Path, dry_run: bool) -> dict[str, Any]:
    report: dict[str, Any] = {"pictures": 0, "added": 0, "already_here": 0, "changed": 0, "missing_files": [], "failed_copies": [], "hash_of_original": 0,
                              "tags": 0, "boards": 0, "dry_run": dry_run}
    items = _rows(src, "items")
    report["pictures"] = len(items)
    have = {r["hash"]: r["uid"] for r in conn.execute("SELECT hash, uid FROM art_items")}
    merge = _Merge(conn)
    uids: dict[int, str] = {}
    fresh: set[int] = set()
    for item in items:
        digest = item["hash"]
        if digest in have:
            uids[item["id"]] = have[digest]
            report["already_here"] += 1
            continue
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "pineart:" + digest))
        if merge.seen("item", uid) is not None:
            continue  # removed here
        path = (source / item["storage_path"]).resolve()
        if not path.is_relative_to(source) or not path.is_file():
            report["missing_files"].append(item["storage_path"])
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            report["hash_of_original"] += 1
        uids[item["id"]] = uid
        fresh.add(item["id"])
        report["added"] += 1
        if dry_run:
            continue
        name = f"{digest[:2]}/{digest}{path.suffix.lower()}"
        target = art.folder() / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        if target.read_bytes() != data:
            report["failed_copies"].append(item["storage_path"])
            del uids[item["id"]]
            fresh.discard(item["id"])
            report["added"] -= 1
            continue
        conn.execute("INSERT INTO art_items (uid, hash, file, width, height, filesize, mime, color, added_at, updated_at, deleted_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (uid, digest, name, item.get("width") or 0, item.get("height") or 0, len(data), item.get("mime_type") or "",
                      item.get("dominant_color") or "", _stamp(item.get("added_at")), _stamp(item.get("updated_at")) or _stamp(item.get("added_at")),
                      (_stamp(item.get("deleted_at")) or _stamp(item.get("updated_at")) or "1970-01-01T00:00:00+00:00") if item.get("is_deleted") else ""))
    categories = {c["id"]: c for c in _rows(src, "tag_categories")}
    tags = {t["id"]: t for t in _rows(src, "tags")}
    report["tags"] = len(tags)
    boards = _rows(src, "boards")
    report["boards"] = len(boards)
    if dry_run:
        return report

    for c in categories.values():
        incoming = {"color": c.get("color") or "", "icon": c.get("icon") or "", "links_enabled": 1 if c.get("links_enabled") else 0, "position": c.get("position") or 0}
        current = _row(conn, "SELECT color, icon, links_enabled, position FROM art_categories WHERE name = ?", c["name"])
        fields = merge.apply("category", c["name"].casefold(), incoming, current)
        if fields is not None:
            if current is None:
                conn.execute("INSERT INTO art_categories (name) VALUES (?)", (c["name"],))
            _update(conn, "art_categories", "name", c["name"], fields)

    # A keyword renamed here keeps its new name.
    renamed = {r["key"]: json.loads(r["data"])["to"] for r in conn.execute("SELECT key, data FROM art_seen WHERE kind = 'renamed'")}
    names: dict[int, str] = {}
    for t in tags.values():
        if t["name"].casefold() in renamed:
            names[t["id"]] = renamed[t["name"].casefold()]
            continue
        # Pineart has called the hiding mark "nsfw" and "hide_from_feed".
        incoming = {"color": t.get("color") or "", "category": (categories.get(t.get("category_id")) or {}).get("name", ""),
                    "sensitive": 1 if t.get("nsfw") or t.get("hide_from_feed") else 0, "link_url": t.get("link_url") or "", "icon": t.get("icon") or ""}
        current = _row(conn, "SELECT color, category, sensitive, link_url, icon FROM art_tags WHERE name = ?", t["name"])
        fields = merge.apply("keyword", t["name"].casefold(), incoming, current)
        if fields is None:
            continue
        if current is None:
            conn.execute("INSERT INTO art_tags (name) VALUES (?)", (t["name"],))
        _update(conn, "art_tags", "name", t["name"], fields)
        names[t["id"]] = t["name"]

    links = _rows(src, "item_tags")
    for item in items:
        uid = uids.get(item["id"])
        if uid is None:
            continue
        mine = sorted({names[x["tag_id"]] for x in links if x["item_id"] == item["id"] and x["tag_id"] in names}, key=str.casefold)
        incoming = {"title": item.get("title") or "", "description": item.get("description") or "", "source_url": item.get("source_url") or "",
                    "version_of": uids.get(item.get("version_of_id"), ""), "canonical": uids.get(item.get("canonical_version_id"), ""),
                    "parent": uids.get(item.get("parent_item_id"), ""), "variant_label": item.get("variant_label") or "",
                    "crop_target": item.get("derivative_target") or "", "tags": mine}
        current = _row(conn, "SELECT title, description, source_url, version_of, canonical, parent, variant_label, crop_target FROM art_items WHERE uid = ?", uid)
        if current is None:
            continue
        current["tags"] = sorted((r["tag"] for r in conn.execute("SELECT tag FROM art_item_tags WHERE item = ?", (uid,))), key=str.casefold)
        before = merge.seen("item", uid)
        fields = merge.apply("item", uid, incoming, current)
        if item["id"] in fresh and before is None:
            fields = incoming
        if not fields:
            continue
        new_tags = fields.pop("tags", None)
        _update(conn, "art_items", "uid", uid, fields)
        if new_tags is not None:
            conn.execute("DELETE FROM art_item_tags WHERE item = ?", (uid,))
            for tag in new_tags:
                conn.execute("INSERT OR IGNORE INTO art_item_tags (item, tag) VALUES (?, (SELECT name FROM art_tags WHERE name = ?))", (uid, tag))

    queries = _rows(src, "board_query_tags")
    members = _rows(src, "board_items")
    subs = _rows(src, "board_subboard_tags")
    for b in boards:
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "pineart-board:" + b["slug"]))
        mine = [q for q in queries if q["board_id"] == b["id"]]
        incoming = {"name": b["name"], "description": b.get("description") or "", "dynamic": 1 if b.get("is_dynamic") else 0,
                    "match_mode": (mine[0].get("match_mode") or "any") if mine else "any", "cover": uids.get(b.get("cover_item_id"), ""),
                    "position": b.get("position") or 0,
                    "query": sorted({names[q["tag_id"]] for q in mine if q["tag_id"] in names}, key=str.casefold),
                    "subs": sorted({names[x["tag_id"]] for x in subs if x["board_id"] == b["id"] and x["tag_id"] in names and x.get("is_active", 1)}, key=str.casefold),
                    "members": [uids[m["item_id"]] for m in sorted(members, key=lambda m: (m.get("position") or 0, m["item_id"]))
                                if m["board_id"] == b["id"] and m["item_id"] in uids]}
        current = _row(conn, "SELECT name, description, dynamic, match_mode, cover, position FROM art_boards WHERE uid = ?", uid)
        if current is not None:
            for key, kind in (("query", "query"), ("subs", "sub")):
                current[key] = sorted((r["tag"] for r in conn.execute("SELECT tag FROM art_board_tags WHERE board = ? AND kind = ? AND active = 1", (uid, kind))), key=str.casefold)
            current["members"] = [r["item"] for r in conn.execute("SELECT item FROM art_board_items WHERE board = ? ORDER BY position, item", (uid,))]
        fields = merge.apply("board", uid, incoming, current)
        if fields is None:
            continue
        if current is None:
            conn.execute("INSERT INTO art_boards (uid, name, source) VALUES (?, ?, 'pineart')", (uid, b["name"]))
        for key, kind in (("query", "query"), ("subs", "sub")):
            if key in fields:
                conn.execute("DELETE FROM art_board_tags WHERE board = ? AND kind = ?", (uid, kind))
                for tag in fields.pop(key):
                    conn.execute("INSERT OR IGNORE INTO art_board_tags (board, tag, kind) VALUES (?, ?, ?)", (uid, tag, kind))
        if "members" in fields:
            conn.execute("DELETE FROM art_board_items WHERE board = ?", (uid,))
            for position, item_uid in enumerate(fields.pop("members")):
                conn.execute("INSERT OR IGNORE INTO art_board_items (board, item, position) VALUES (?, ?, ?)", (uid, item_uid, position))
        _update(conn, "art_boards", "uid", uid, fields)

    def category(key: Any) -> str:
        return (categories.get(key) or {}).get("name", "")

    for r in _rows(src, "tag_graph_rules"):
        incoming = {"name": r.get("name") or "", "from_category": category(r.get("from_category_id")), "to_category": category(r.get("to_category_id")),
                    "via_category": category(r.get("via_category_id"))}
        if not all((incoming["from_category"], incoming["to_category"], incoming["via_category"])):
            continue
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "pineart-rule:" + "|".join(incoming[k] for k in ("from_category", "to_category", "via_category"))))
        current = _row(conn, "SELECT name, from_category, to_category, via_category FROM art_rules WHERE uid = ?", uid)
        fields = merge.apply("rule", uid, incoming, current)
        if fields is not None:
            if current is None:
                conn.execute("INSERT INTO art_rules (uid, from_category, to_category, via_category) VALUES (?, '', '', '')", (uid,))
            _update(conn, "art_rules", "uid", uid, fields)

    # Pineart's links are Feeds links with the keyword Pineart (art_links.py); one deleted here is not made again.
    for link in _rows(src, "link_directory"):
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "pineart-link:" + str(link.get("url"))))
        incoming = {"title": link.get("title") or link.get("url") or "", "url": link.get("url") or "", "description": link.get("description") or "",
                    "group_name": link.get("group_name") or link.get("category") or "", "position": link.get("position") or 0,
                    "cover": uids.get(link.get("cover_item_id"), "")}
        row = conn.execute("SELECT * FROM feed_links WHERE uid = ? OR origin_uid = ? ORDER BY deleted_at LIMIT 1", (uid, uid)).fetchone()
        if row is not None and row["deleted_at"]:
            conn.execute("INSERT OR REPLACE INTO art_seen (kind, key, data) VALUES ('link', ?, ?)", (uid, json.dumps(incoming)))
            continue
        words = [k for k in row["keywords"].split(",") if k] if row is not None else []
        current = None if row is None else {"title": row["title"], "url": row["url"], "description": row["note"], "group_name": art_links.group_of(words),
                                            "position": row["position"], "cover": row["cover"]}
        fields = merge.apply("link", uid, incoming, current)
        if fields is None:
            continue
        if row is None:
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
            conn.execute("INSERT INTO feed_links (uid, url, title, keywords, note, summary, created_at, updated_at, cover, position, origin_uid) VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?)",
                         (uid, fields["url"], fields["title"], ",".join(art_links.keywords_for([], fields)), fields["description"], stamp, stamp, fields["cover"], fields["position"], uid))
            continue
        changes = {{"description": "note"}.get(k, k): v for k, v in fields.items() if k != "group_name"}
        if "group_name" in fields:
            changes["keywords"] = ",".join(art_links.keywords_for(words, fields))
        _update(conn, "feed_links", "uid", row["uid"], changes)

    for key, row in ((str(r.get("key")), r) for r in _rows(src, "settings")):
        if not key.startswith("auth."):  # Pineart's password stays behind
            conn.execute("INSERT OR REPLACE INTO art_kept (kind, key, data) VALUES ('settings', ?, ?)", (key, json.dumps(row, default=str)))
    report["changed"] = merge.changed
    conn.commit()
    return report


def sync_folder(conn: sqlite3.Connection, folder: Path) -> dict[str, Any] | None:
    """Imports from a folder Syncthing keeps (Settings, Libraries): the database is read from a copy, since Pineart may be
    writing it. None when there is nothing to read yet or the copy is not whole; the caller tries again later."""
    holder = next((p for p in (folder, folder / "data") if (p / "db.sqlite3").is_file()), None)
    if holder is None:
        return None
    with tempfile.TemporaryDirectory(prefix="pineart-") as temp:
        for suffix in ("", "-wal"):
            source = holder / f"db.sqlite3{suffix}"
            if source.is_file():
                shutil.copyfile(source, Path(temp) / source.name)
        try:
            src = sqlite3.connect(Path(temp) / "db.sqlite3")
            try:
                if src.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    return None
                report = _run(conn, src, holder.resolve(), False)
                conn.execute("INSERT OR REPLACE INTO art_kept (kind, key, data) VALUES ('sync', 'last', ?)", (datetime.now(timezone.utc).isoformat(timespec="seconds"),))
                conn.commit()
                return report
            finally:
                src.close()
        except sqlite3.DatabaseError:
            conn.rollback()
            return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Bring a Pineart collection into Curodav's Art (Pineart is only read).")
    parser.add_argument("source", type=Path, help="Pineart's data folder, holding db.sqlite3 and images/")
    parser.add_argument("--database", type=Path, help="Curodav's database; the default one when left out")
    parser.add_argument("--dry-run", action="store_true", help="only report what would happen")
    args = parser.parse_args()
    if args.database:
        import os

        os.environ["CC_DB_PATH"] = str(args.database.resolve())
    path = args.database or config.default_db_path()
    if not Path(path).is_file():
        sys.stderr.write(f"No Curodav database at {path}; start Curodav once first.\n")
        return 1
    with db.connect(Path(path)) as conn:
        report = run(conn, args.source, args.dry_run)
    sys.stdout.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return 1 if report["missing_files"] or report["failed_copies"] else 0


if __name__ == "__main__":
    sys.exit(main())
