"""Brings a Pineart collection into Curodav's Art. Pineart is only ever read.

    python -m src.art_import /path/to/pineart-data [--database /path/to/curodav.sqlite] [--dry-run]

It can be run again: pictures are matched by the hash Pineart knows them by, what is new is added, and nothing already in
Curodav is overwritten. Each file is copied byte for byte and the copy is checked. The report names files it could not find
and counts those whose stored form differs from the hash (Pineart hashes a picture before re-encoding it).

Feature document: curodav-notes: plan-next-2026-11-26/android/media/4-art-and-pineart-migration.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Any

from . import art, config, db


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


def _run(conn: sqlite3.Connection, src: sqlite3.Connection, source: Path, dry_run: bool) -> dict[str, Any]:
    report: dict[str, Any] = {"pictures": 0, "added": 0, "already_here": 0, "missing_files": [], "failed_copies": [], "hash_of_original": 0, "tags": 0, "boards": 0, "dry_run": dry_run}
    items = _rows(src, "items")
    report["pictures"] = len(items)
    have = {r["hash"]: r["uid"] for r in conn.execute("SELECT hash, uid FROM art_items")}
    uids: dict[int, str] = {}
    fresh: set[int] = set()
    for item in items:
        digest = item["hash"]
        if digest in have:
            uids[item["id"]] = have[digest]
            report["already_here"] += 1
            continue
        path = (source / item["storage_path"]).resolve()
        if not path.is_relative_to(source) or not path.is_file():
            report["missing_files"].append(item["storage_path"])
            continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            report["hash_of_original"] += 1
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "pineart:" + digest))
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
        conn.execute("INSERT INTO art_items (uid, hash, file, title, description, source_url, width, height, filesize, mime, color, added_at, updated_at, "
                     "deleted_at, variant_label, crop_target) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (uid, digest, name, item.get("title") or "", item.get("description") or "", item.get("source_url") or "", item.get("width") or 0,
                      item.get("height") or 0, len(data), item.get("mime_type") or "", item.get("dominant_color") or "", _stamp(item.get("added_at")),
                      _stamp(item.get("updated_at")) or _stamp(item.get("added_at")),
                      (_stamp(item.get("deleted_at")) or _stamp(item.get("updated_at")) or "1970-01-01T00:00:00+00:00") if item.get("is_deleted") else "",
                      item.get("variant_label") or "", item.get("derivative_target") or ""))
    categories = {c["id"]: c for c in _rows(src, "tag_categories")}
    tags = {t["id"]: t for t in _rows(src, "tags")}
    report["tags"] = len(tags)
    boards = _rows(src, "boards")
    report["boards"] = len(boards)
    if dry_run:
        return report
    for item in items:
        if item["id"] not in fresh:
            continue
        for column, key in (("version_of", "version_of_id"), ("canonical", "canonical_version_id"), ("parent", "parent_item_id")):
            other = uids.get(item.get(key))
            if other:
                conn.execute({"version_of": "UPDATE art_items SET version_of = ? WHERE uid = ?", "canonical": "UPDATE art_items SET canonical = ? WHERE uid = ?",
                              "parent": "UPDATE art_items SET parent = ? WHERE uid = ?"}[column], (other, uids[item["id"]]))
    for t in tags.values():
        # Pineart has called the hiding mark "nsfw" and "hide_from_feed".
        conn.execute("INSERT OR IGNORE INTO art_tags (name, color, category, sensitive, link_url, icon) VALUES (?, ?, ?, ?, ?, ?)",
                     (t["name"], t.get("color") or "", (categories.get(t.get("category_id")) or {}).get("name", ""),
                      1 if t.get("nsfw") or t.get("hide_from_feed") else 0, t.get("link_url") or "", t.get("icon") or ""))
    for link in _rows(src, "item_tags"):
        # Tags of pictures already here are Curodav's now.
        if link["item_id"] in fresh and link["tag_id"] in tags:
            conn.execute("INSERT OR IGNORE INTO art_item_tags (item, tag) VALUES (?, ?)", (uids[link["item_id"]], tags[link["tag_id"]]["name"]))
    queries = _rows(src, "board_query_tags")
    members = _rows(src, "board_items")
    subs = _rows(src, "board_subboard_tags")
    for b in boards:
        uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "pineart-board:" + b["slug"]))
        new_board = conn.execute("SELECT 1 FROM art_boards WHERE uid = ?", (uid,)).fetchone() is None
        mine = [q for q in queries if q["board_id"] == b["id"]]
        if new_board:
            conn.execute("INSERT INTO art_boards (uid, name, description, dynamic, match_mode, cover, position, source) VALUES (?, ?, ?, ?, ?, ?, ?, 'pineart')",
                         (uid, b["name"], b.get("description") or "", 1 if b.get("is_dynamic") else 0, mine[0].get("match_mode") or "any" if mine else "any",
                          uids.get(b.get("cover_item_id"), ""), b.get("position") or 0))
            for q in mine:
                if q["tag_id"] in tags:
                    conn.execute("INSERT OR IGNORE INTO art_board_tags (board, tag, kind) VALUES (?, ?, 'query')", (uid, tags[q["tag_id"]]["name"]))
            for s in subs:
                if s["board_id"] == b["id"] and s["tag_id"] in tags:
                    conn.execute("INSERT OR IGNORE INTO art_board_tags (board, tag, kind, active) VALUES (?, ?, 'sub', ?)", (uid, tags[s["tag_id"]]["name"], 1 if s.get("is_active", 1) else 0))
        for m in members:
            if m["board_id"] == b["id"] and m["item_id"] in fresh:
                conn.execute("INSERT OR IGNORE INTO art_board_items (board, item, position) VALUES (?, ?, ?)", (uid, uids[m["item_id"]], m.get("position") or 0))
    for table, key in (("tag_categories", "id"), ("tag_graph_rules", "id"), ("link_directory", "id"), ("settings", "key")):
        for row in _rows(src, table):
            if table == "settings" and str(row.get("key", "")).startswith("auth."):
                continue  # Pineart's password stays behind
            conn.execute("INSERT OR IGNORE INTO art_kept (kind, key, data) VALUES (?, ?, ?)", (table, str(row.get(key)), json.dumps(row, default=str)))
    conn.commit()
    return report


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
