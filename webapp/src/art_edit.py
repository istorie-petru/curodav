"""Changes to Art made from the phone: pictures, versions and crops, keywords and their categories, graph rules, boards,
links, the profile and the bin. Pineart's behaviour is the model (curodav-notes: plan-next-2026-11-26/android/pineart/).

Every function commits. A missing thing is a KeyError, a refused value a ValueError. What is removed for good is noted in
`art_seen`, so a later Pineart import does not bring it back.
"""

from __future__ import annotations

import io
import json
import sqlite3
import uuid
from typing import Any

from . import art, art_links, feeds, link_preview, user_profile

CROP_TARGETS = ("new", "version", "avatar", "banner", "board_cover")


def _text(value: Any, most: int) -> str:
    return str(value or "").strip()[:most]


def _name(value: Any) -> str:
    name = " ".join(str(value or "").split())[:100]
    if not name:
        raise ValueError("A name is needed")
    if "/" in name:
        raise ValueError("A name cannot hold a slash")
    return name


def _touch(conn, uid: str) -> None:
    conn.execute("UPDATE art_items SET updated_at = ? WHERE uid = ?", (art._now(), uid))


def _forget(conn, kind: str, key: str) -> None:
    """Remembers that something was removed here, even if no import has seen it yet."""
    conn.execute("INSERT OR IGNORE INTO art_seen (kind, key, data) VALUES (?, ?, '{}')", (kind, key))


# --- pictures ---

def _keyword(conn, name: str) -> str:
    conn.execute("INSERT OR IGNORE INTO art_tags (name) VALUES (?)", (name,))
    return conn.execute("SELECT name FROM art_tags WHERE name = ?", (name,)).fetchone()["name"]


def _add_keywords(conn, uid: str, names: list[str]) -> None:
    for name in dict.fromkeys(_name(n) for n in names if str(n).strip()):
        conn.execute("INSERT OR IGNORE INTO art_item_tags (item, tag) VALUES (?, ?)", (uid, _keyword(conn, name)))


def change_item(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> None:
    art._item(conn, uid)
    for column, most in (("title", 300), ("description", 5000), ("source_url", 2000), ("variant_label", 100)):
        if column in fields:
            conn.execute(f"UPDATE art_items SET {column} = ? WHERE uid = ?", (_text(fields[column], most), uid))  # noqa: S608
    if "tags" in fields:
        conn.execute("DELETE FROM art_item_tags WHERE item = ?", (uid,))
        _add_keywords(conn, uid, fields["tags"] or [])
    _touch(conn, uid)
    conn.commit()


def bulk(conn: sqlite3.Connection, uids: list[str], *, add: list[str] | None = None, remove: list[str] | None = None, board: str = "", delete: bool = False) -> None:
    for uid in uids:
        art._item(conn, uid)
    for uid in uids:
        _add_keywords(conn, uid, add or [])
        for name in remove or []:
            conn.execute("DELETE FROM art_item_tags WHERE item = ? AND tag = ?", (uid, str(name)))
        _touch(conn, uid)
    if board:
        board_items(conn, board, add=uids)
    if delete:
        for uid in uids:
            trash(conn, uid)
    conn.commit()


def trash(conn: sqlite3.Connection, uid: str) -> None:
    art._item(conn, uid)
    now = art._now()
    conn.execute("UPDATE art_items SET deleted_at = ?, updated_at = ? WHERE uid = ? OR (version_of = ? AND deleted_at = '')", (now, now, uid, uid))
    conn.commit()


def restore(conn: sqlite3.Connection, uid: str) -> None:
    row = conn.execute("SELECT deleted_at FROM art_items WHERE uid = ? AND deleted_at != ''", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    conn.execute("UPDATE art_items SET deleted_at = '', updated_at = ? WHERE uid = ? OR (version_of = ? AND deleted_at = ?)", (art._now(), uid, uid, row["deleted_at"]))
    conn.commit()


def purge(conn: sqlite3.Connection, uid: str) -> None:
    """Removes a picture in the bin, with its versions and files, for good."""
    if conn.execute("SELECT 1 FROM art_items WHERE uid = ? AND deleted_at != ''", (uid,)).fetchone() is None:
        raise KeyError(uid)
    doomed = conn.execute("SELECT uid, file, hash FROM art_items WHERE uid = ? OR version_of = ?", (uid, uid)).fetchall()
    for row in doomed:
        _forget(conn, "item", row["uid"])
        for table, column in (("art_item_tags", "item"), ("art_board_items", "item"), ("art_items", "uid")):
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (row["uid"],))  # noqa: S608
        conn.execute("UPDATE art_boards SET cover = '' WHERE cover = ?", (row["uid"],))
        conn.execute("UPDATE feed_links SET cover = '' WHERE cover = ?", (row["uid"],))
    conn.commit()
    root = art.folder().resolve()
    for row in doomed:
        path = (root / row["file"]).resolve()
        if path.is_relative_to(root):
            path.unlink(missing_ok=True)
            for small in (root / ".thumbs").glob(f"{path.stem}_*.webp"):
                small.unlink(missing_ok=True)


# --- versions and crops ---

def _keep_file(conn, data: bytes, **columns: str) -> str:
    """Keeps a picture's file as a row of its own that no wall shows (a version or a crop)."""
    uid, new = art.add(conn, data)
    if new:
        for column, value in columns.items():
            conn.execute(f"UPDATE art_items SET {column} = ? WHERE uid = ?", (value, uid))  # noqa: S608
    elif columns.get("version_of"):
        raise ValueError("That file is already in the collection")
    conn.commit()
    return uid


def add_version(conn: sqlite3.Connection, uid: str, data: bytes, label: str = "") -> str:
    root = art._item(conn, uid)
    if root["version_of"]:
        raise ValueError("Add versions to the picture itself")
    return _keep_file(conn, data, version_of=uid, variant_label=_text(label, 100))


def show_version(conn: sqlite3.Connection, uid: str, version: str) -> None:
    art._item(conn, uid)
    if version != uid and art._item(conn, version)["version_of"] != uid:
        raise ValueError("That is not a version of this picture")
    conn.execute("UPDATE art_items SET canonical = ? WHERE uid = ?", ("" if version == uid else version, uid))
    _touch(conn, uid)
    conn.commit()


def detach_version(conn: sqlite3.Connection, uid: str, version: str) -> None:
    if art._item(conn, version)["version_of"] != uid:
        raise ValueError("That is not a version of this picture")
    conn.execute("UPDATE art_items SET version_of = '', variant_label = '' WHERE uid = ?", (version,))
    conn.execute("UPDATE art_items SET canonical = '' WHERE uid = ? AND canonical = ?", (uid, version))
    _touch(conn, uid)
    conn.commit()


def crop(conn: sqlite3.Connection, uid: str, box: list[float], target: str = "new", board: str = "", width: int = 0) -> str:
    """Cuts a part out of the shown file; `box` is left, top, right, bottom as fractions. It becomes a new picture,
    the avatar, the banner, a board's cover or another version of the picture; `width` scales the result down."""
    from PIL import Image, ImageOps

    if target not in CROP_TARGETS:
        raise ValueError("Unknown crop target")
    if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise ValueError("The crop is not inside the picture")
    if target == "board_cover" and conn.execute("SELECT 1 FROM art_boards WHERE uid = ?", (board,)).fetchone() is None:
        raise KeyError(board)
    path = art.file_of(conn, uid)[0]
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        w, h = img.size
        part = img.crop((round(box[0] * w), round(box[1] * h), max(round(box[2] * w), round(box[0] * w) + 1), max(round(box[3] * h), round(box[1] * h) + 1)))
        if 0 < width < part.width:
            part = part.resize((width, max(1, round(part.height * width / part.width))))
        if part.mode not in ("RGB", "RGBA"):
            part = part.convert("RGBA" if "A" in part.mode or part.mode == "P" else "RGB")
        out = io.BytesIO()
        part.save(out, format="PNG" if part.mode == "RGBA" else "JPEG", quality=92)
    source = art._item(conn, uid)
    if target == "new":
        made, _ = art.add(conn, out.getvalue(), title=source["title"], source_url=source["source_url"],
                          tags=[r["tag"] for r in conn.execute("SELECT tag FROM art_item_tags WHERE item = ?", (uid,))])
        conn.execute("UPDATE art_items SET parent = ? WHERE uid = ? AND uid != ?", (uid, made, uid))
    elif target == "version":
        made = add_version(conn, uid, out.getvalue())
    elif target == "board_cover":
        made = _keep_file(conn, out.getvalue(), crop_target=target, parent=uid)
        conn.execute("UPDATE art_boards SET cover = ? WHERE uid = ?", (made, board))
    else:
        user_profile.set_picture(conn, target, out.getvalue())
        made = user_profile.for_art(conn)["profile"][target]
    conn.commit()
    return made


def near_duplicates(conn: sqlite3.Connection, most: int = 50) -> list[list[str]]:
    """Pairs of pictures that look alike, by an 8x8 difference hash of their small copies."""
    from PIL import Image

    seen: list[tuple[str, int]] = []
    pairs: list[tuple[int, str, str]] = []
    for item in art.items(conn, True):
        try:
            with Image.open(art.thumbnail(conn, item["uid"], art.SIZES[0])) as img:
                px = img.convert("L").resize((9, 8)).tobytes()
        except Exception:
            continue
        mine = sum(1 << (row * 8 + col) for row in range(8) for col in range(8) if px[row * 9 + col] > px[row * 9 + col + 1])
        # A flat picture has no pattern to compare.
        if mine in (0, 2**64 - 1):
            continue
        pairs.extend((bin(mine ^ other).count("1"), uid, item["uid"]) for uid, other in seen if bin(mine ^ other).count("1") <= 4)
        seen.append((item["uid"], mine))
    return [[a, b] for _, a, b in sorted(pairs)[:most]]


# --- keywords, categories, rules ---

def save_keyword(conn: sqlite3.Connection, name: str, fields: dict[str, Any]) -> str:
    """Adds or changes a keyword; a new `name` renames it, joining one that already has that name."""
    name = _keyword(conn, _name(name))
    for column, most in (("color", 20), ("category", 100), ("link_url", 2000), ("icon", 50)):
        if column in fields:
            conn.execute(f"UPDATE art_tags SET {column} = ? WHERE name = ?", (_text(fields[column], most), name))  # noqa: S608
    if "sensitive" in fields:
        conn.execute("UPDATE art_tags SET sensitive = ? WHERE name = ?", (1 if fields["sensitive"] else 0, name))
    new = _name(fields["name"]) if "name" in fields else name
    if new != name:
        other = conn.execute("SELECT name FROM art_tags WHERE name = ?", (new,)).fetchone()
        if other is None or other["name"] == name:
            conn.execute("UPDATE art_tags SET name = ? WHERE name = ?", (new, name))
            _move_keyword(conn, name, new)
        else:
            return merge_keyword(conn, name, other["name"])
    conn.commit()
    return new


def _move_keyword(conn, old: str, new: str) -> None:
    for table in ("art_item_tags", "art_board_tags"):
        conn.execute(f"UPDATE OR IGNORE {table} SET tag = ? WHERE tag = ?", (new, old))  # noqa: S608
        if old.casefold() != new.casefold():
            conn.execute(f"DELETE FROM {table} WHERE tag = ?", (old,))  # noqa: S608
    if old.casefold() != new.casefold():
        _forget(conn, "keyword", old.casefold())
        # A Pineart import keeps using the new name.
        conn.execute("INSERT OR REPLACE INTO art_seen (kind, key, data) VALUES ('renamed', ?, ?)", (old.casefold(), json.dumps({"to": new})))
        conn.execute("DELETE FROM art_seen WHERE kind = 'renamed' AND key = ?", (new.casefold(),))


def merge_keyword(conn: sqlite3.Connection, source: str, into: str) -> str:
    rows = {n: conn.execute("SELECT name FROM art_tags WHERE name = ?", (n,)).fetchone() for n in (source, into)}
    if None in rows.values():
        raise KeyError(source)
    source, into = rows[source]["name"], rows[into]["name"]
    if source == into:
        raise ValueError("A keyword cannot be joined with itself")
    _move_keyword(conn, source, into)
    conn.execute("DELETE FROM art_tags WHERE name = ?", (source,))
    conn.commit()
    return into


def delete_keyword(conn: sqlite3.Connection, name: str) -> None:
    row = conn.execute("SELECT name FROM art_tags WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise KeyError(name)
    for table, column in (("art_item_tags", "tag"), ("art_board_tags", "tag"), ("art_tags", "name")):
        conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (row["name"],))  # noqa: S608
    _forget(conn, "keyword", row["name"].casefold())
    conn.commit()


def save_category(conn: sqlite3.Connection, name: str, fields: dict[str, Any]) -> str:
    name = _name(name)
    conn.execute("INSERT OR IGNORE INTO art_categories (name, position) VALUES (?, (SELECT COALESCE(MAX(position), 0) + 1 FROM art_categories))", (name,))
    name = conn.execute("SELECT name FROM art_categories WHERE name = ?", (name,)).fetchone()["name"]
    for column, most in (("color", 20), ("icon", 50)):
        if column in fields:
            conn.execute(f"UPDATE art_categories SET {column} = ? WHERE name = ?", (_text(fields[column], most), name))  # noqa: S608
    if "links_enabled" in fields:
        conn.execute("UPDATE art_categories SET links_enabled = ? WHERE name = ?", (1 if fields["links_enabled"] else 0, name))
    new = _name(fields["name"]) if "name" in fields else name
    if new != name:
        if new.casefold() != name.casefold() and conn.execute("SELECT 1 FROM art_categories WHERE name = ?", (new,)).fetchone():
            raise ValueError("A category with that name exists")
        conn.execute("UPDATE art_categories SET name = ? WHERE name = ?", (new, name))
        conn.execute("UPDATE art_tags SET category = ? WHERE category = ? COLLATE NOCASE", (new, name))
        for column in ("from_category", "to_category", "via_category"):
            conn.execute(f"UPDATE art_rules SET {column} = ? WHERE {column} = ? COLLATE NOCASE", (new, name))  # noqa: S608
        if new.casefold() != name.casefold():
            _forget(conn, "category", name.casefold())
    conn.commit()
    return new


def delete_category(conn: sqlite3.Connection, name: str) -> None:
    if not conn.execute("DELETE FROM art_categories WHERE name = ?", (name,)).rowcount:
        raise KeyError(name)
    conn.execute("UPDATE art_tags SET category = '' WHERE category = ? COLLATE NOCASE", (name,))
    conn.execute("DELETE FROM art_rules WHERE ? COLLATE NOCASE IN (from_category, to_category, via_category)", (name,))
    _forget(conn, "category", name.casefold())
    conn.commit()


def add_rule(conn: sqlite3.Connection, fields: dict[str, Any]) -> str:
    three = [str(fields.get(k) or "") for k in ("from_category", "to_category", "via_category")]
    known = {r["name"].casefold(): r["name"] for r in conn.execute("SELECT name FROM art_categories")}
    if any(t.casefold() not in known for t in three):
        raise ValueError("A rule names three categories")
    uid = str(uuid.uuid4())
    conn.execute("INSERT INTO art_rules (uid, name, from_category, to_category, via_category) VALUES (?, ?, ?, ?, ?)",
                 (uid, _text(fields.get("name"), 100), *(known[t.casefold()] for t in three)))
    conn.commit()
    return uid


def delete_rule(conn: sqlite3.Connection, uid: str) -> None:
    if not conn.execute("DELETE FROM art_rules WHERE uid = ?", (uid,)).rowcount:
        raise KeyError(uid)
    _forget(conn, "rule", uid)
    conn.commit()


# --- boards ---

def _board(conn, uid: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM art_boards WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    return row


def save_board(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> str:
    """Adds a board (empty `uid`) or changes one. `query` fills a saved-search board; `sub_tags` are its tabs."""
    if not uid:
        uid = str(uuid.uuid4())
        conn.execute("INSERT INTO art_boards (uid, name, dynamic, position) VALUES (?, ?, ?, (SELECT COALESCE(MAX(position), 0) + 1 FROM art_boards))",
                     (uid, _name(fields.get("name")), 1 if fields.get("dynamic") else 0))
    _board(conn, uid)
    if "name" in fields:
        conn.execute("UPDATE art_boards SET name = ? WHERE uid = ?", (_name(fields["name"]), uid))
    if "description" in fields:
        conn.execute("UPDATE art_boards SET description = ? WHERE uid = ?", (_text(fields["description"], 2000), uid))
    if "match_mode" in fields:
        conn.execute("UPDATE art_boards SET match_mode = ? WHERE uid = ?", ("all" if fields["match_mode"] == "all" else "any", uid))
    if "cover" in fields:
        conn.execute("UPDATE art_boards SET cover = ? WHERE uid = ?", (_text(fields["cover"], 60), uid))
    for key, kind in (("query", "query"), ("sub_tags", "sub")):
        if key in fields:
            conn.execute("DELETE FROM art_board_tags WHERE board = ? AND kind = ?", (uid, kind))
            for name in dict.fromkeys(_name(n) for n in fields[key] or []):
                conn.execute("INSERT OR IGNORE INTO art_board_tags (board, tag, kind) VALUES (?, ?, ?)", (uid, _keyword(conn, name), kind))
    conn.commit()
    return uid


def delete_board(conn: sqlite3.Connection, uid: str) -> None:
    _board(conn, uid)
    for table, column in (("art_board_items", "board"), ("art_board_tags", "board"), ("art_boards", "uid")):
        conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (uid,))  # noqa: S608
    _forget(conn, "board", uid)
    conn.commit()


def board_items(conn: sqlite3.Connection, uid: str, *, add: list[str] | None = None, remove: list[str] | None = None, order: list[str] | None = None) -> None:
    if _board(conn, uid)["dynamic"]:
        raise ValueError("A saved search fills itself")
    for item in add or []:
        art._item(conn, item)
        position = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM art_board_items WHERE board = ?", (uid,)).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO art_board_items (board, item, position) VALUES (?, ?, ?)", (uid, item, position))
    for item in remove or []:
        conn.execute("DELETE FROM art_board_items WHERE board = ? AND item = ?", (uid, item))
    for position, item in enumerate(order or []):
        conn.execute("UPDATE art_board_items SET position = ? WHERE board = ? AND item = ?", (position, uid, item))
    conn.commit()


# --- links and profile ---

def _link_row(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    link = next((x for x in feeds.list_links(conn) if x["uid"] == uid), None)
    if link is None:
        raise KeyError(uid)
    return link


def save_link(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> str:
    """Saves a Pineart link, which is a Feeds link with the keyword Pineart (art_links.py)."""
    old = _link_row(conn, uid) if uid else None
    url = _text(fields.get("url", old["url"] if old else ""), 2000)
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("A link starts with http:// or https://")
    values = {"url": url, "title": _text(fields.get("title", old["title"] if old else ""), 2000) or url,
              "note": _text(fields.get("description", old["note"] if old else ""), 2000),
              "keywords": art_links.keywords_for(old["keywords"] if old else [], fields)}
    extra = {} if old else {"position": conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM feed_links").fetchone()[0]}
    try:
        saved = feeds.save_link(conn, uid=uid, fields=values | extra, trusted=True)
    except feeds.FeedsError as exc:
        raise ValueError(str(exc)) from None
    # A new or changed address gets its page's preview picture, unless one was chosen already.
    if (old is None or url != old["url"]) and not saved["cover"]:
        fetch_link_cover(conn, saved["uid"])
    return saved["uid"]


def fetch_link_cover(conn: sqlite3.Connection, uid: str) -> str:
    """Gives a link the preview picture of its page and returns its uid; a page without one, or one that cannot be read, leaves
    the link as it was and returns what it had."""
    link = _link_row(conn, uid)
    data = link_preview.fetch(link["url"])
    if data:
        try:
            set_link_cover(conn, uid, data)
        except ValueError:
            return link["cover"]
        return _link_row(conn, uid)["cover"]
    return link["cover"]


def set_link_cover(conn: sqlite3.Connection, uid: str, data: bytes) -> None:
    _link_row(conn, uid)
    cover = _keep_file(conn, data, crop_target="link_cover")
    conn.execute("UPDATE feed_links SET cover = ? WHERE uid = ?", (cover, uid))
    conn.commit()


def delete_link(conn: sqlite3.Connection, uid: str) -> None:
    try:
        feeds.delete_link(conn, uid)
    except feeds.FeedsError:
        raise KeyError(uid) from None
    _forget(conn, "link", uid)
    conn.commit()


def set_profile(conn: sqlite3.Connection, fields: dict[str, Any]) -> None:
    """Pineart has no profile of its own: this writes Curodav's."""
    user_profile.set_from_art(conn, fields)
    conn.commit()
