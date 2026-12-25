"""Art, part of the Library: a picture collection with tags and boards, moved in from Pineart
(curodav-notes: plan-next-2026-11-26/android/media/4-art-and-pineart-migration.md).

The pictures live in `libraries/Art` next to the database, named by their content hash, so a picture sent twice is kept
once. Smaller copies are made on first use. Tags and boards are the module's own, apart from Curodav's tags.
"""

from __future__ import annotations

import hashlib
import io
import sqlite3
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import art_links, feeds, modules, user_profile

MODULE_KEY = "pineart"  # its own module since István 2026-12-24 (it was part of the Library)
MAX_BYTES = 60 * 1024 * 1024
SIZES = (480, 1600)
FORMATS = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "WEBP": ("webp", "image/webp"), "GIF": ("gif", "image/gif"), "AVIF": ("avif", "image/avif")}


def _schema(conn) -> None:
    for sql in (
        """CREATE TABLE IF NOT EXISTS art_items (uid TEXT PRIMARY KEY, hash TEXT NOT NULL UNIQUE, file TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
           description TEXT NOT NULL DEFAULT '', source_url TEXT NOT NULL DEFAULT '', width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
           filesize INTEGER NOT NULL DEFAULT 0, mime TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '', added_at TEXT NOT NULL,
           updated_at TEXT NOT NULL, deleted_at TEXT NOT NULL DEFAULT '', version_of TEXT NOT NULL DEFAULT '', canonical TEXT NOT NULL DEFAULT '',
           parent TEXT NOT NULL DEFAULT '', variant_label TEXT NOT NULL DEFAULT '', crop_target TEXT NOT NULL DEFAULT '')""",
        """CREATE TABLE IF NOT EXISTS art_tags (name TEXT PRIMARY KEY COLLATE NOCASE, color TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
           sensitive INTEGER NOT NULL DEFAULT 0, link_url TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '')""",
        "CREATE TABLE IF NOT EXISTS art_item_tags (item TEXT NOT NULL, tag TEXT NOT NULL COLLATE NOCASE, PRIMARY KEY (item, tag))",
        """CREATE TABLE IF NOT EXISTS art_boards (uid TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', dynamic INTEGER NOT NULL DEFAULT 0,
           match_mode TEXT NOT NULL DEFAULT 'any', cover TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL DEFAULT '')""",
        "CREATE TABLE IF NOT EXISTS art_board_items (board TEXT NOT NULL, item TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (board, item))",
        """CREATE TABLE IF NOT EXISTS art_board_tags (board TEXT NOT NULL, tag TEXT NOT NULL COLLATE NOCASE, kind TEXT NOT NULL DEFAULT 'query',
           active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY (board, tag, kind))""",
        # What the web page for Art will need later (tag categories, graph rules, links, settings), kept as it was.
        "CREATE TABLE IF NOT EXISTS art_kept (kind TEXT NOT NULL, key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (kind, key))",
    ):
        conn.execute(sql)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_art_item_tags_tag ON art_item_tags(tag)")


modules.migration("art", "001_art", _schema)


def _schema_pineart(conn) -> None:
    """What Pineart has beyond pictures and boards: keyword categories, graph rules, links, the profile, and what the last
    import saw, so a later one can tell a change made in Pineart from one made here."""
    for sql in (
        """CREATE TABLE IF NOT EXISTS art_categories (name TEXT PRIMARY KEY COLLATE NOCASE, color TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '',
           links_enabled INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL DEFAULT 0)""",
        """CREATE TABLE IF NOT EXISTS art_rules (uid TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', from_category TEXT NOT NULL, to_category TEXT NOT NULL,
           via_category TEXT NOT NULL)""",
        """CREATE TABLE IF NOT EXISTS art_links (uid TEXT PRIMARY KEY, title TEXT NOT NULL, url TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
           group_name TEXT NOT NULL DEFAULT '', icon TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0, cover TEXT NOT NULL DEFAULT '')""",
        "CREATE TABLE IF NOT EXISTS art_profile (key TEXT PRIMARY KEY, value TEXT NOT NULL DEFAULT '')",
        "CREATE TABLE IF NOT EXISTS art_seen (kind TEXT NOT NULL, key TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (kind, key))",
    ):
        conn.execute(sql)


modules.migration("art", "002_pineart", _schema_pineart)


def _fix_orientation(conn) -> None:
    """Width and height of pictures kept before 5.4: those of rotated phone photos were stored swapped."""
    from PIL import Image, ImageOps

    rows = conn.execute("SELECT uid, file, width, height FROM art_items").fetchall()
    root = folder().resolve() if rows else None
    for r in rows:
        path = (root / r["file"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            continue
        try:
            with Image.open(path) as img:
                width, height = ImageOps.exif_transpose(img).size
        except Exception:
            continue
        if (width, height) != (r["width"], r["height"]):
            conn.execute("UPDATE art_items SET width = ?, height = ? WHERE uid = ?", (width, height, r["uid"]))


modules.migration("art", "003_orientation", _fix_orientation)


def folder() -> Path:
    """`libraries/Art` next to the database, made on first use."""
    from . import music

    path = music.place().parent / "Art"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def inspect(data: bytes) -> tuple[str, str, int, int, str]:
    """(extension, media type, width, height, dominant colour) of a picture; ValueError when it is not one."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as img:
            ext, mime = FORMATS[img.format or ""]
            width, height = ImageOps.exif_transpose(img).size  # a phone photo lying on its side is stored as standing
            small = img.convert("RGB")
            small.thumbnail((64, 64))
            colour = max(small.quantize(5).convert("RGB").getcolors(4096), key=lambda c: c[0])[1]
    except KeyError:
        raise ValueError("Only JPEG, PNG, WebP, GIF and AVIF pictures can be kept") from None
    except Exception:
        raise ValueError("That file is not a picture Curodav can read") from None
    return ext, mime, width, height, "#%02x%02x%02x" % colour


def add(conn: sqlite3.Connection, data: bytes, *, title: str = "", description: str = "", source_url: str = "", tags: list[str] | None = None,
        board: str = "") -> tuple[str, bool]:
    """Keeps a picture; returns (uid, whether it is new). One already kept gains the tags and board, and comes out of the bin."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError("The picture is empty or too large")
    if board and conn.execute("SELECT 1 FROM art_boards WHERE uid = ? AND dynamic = 0", (board,)).fetchone() is None:
        raise ValueError("Pictures can only be put on a board that is filled by hand")
    digest = hashlib.sha256(data).hexdigest()
    row = conn.execute("SELECT uid, deleted_at FROM art_items WHERE hash = ?", (digest,)).fetchone()
    if row:
        uid, new = row["uid"], False
        if row["deleted_at"]:
            conn.execute("UPDATE art_items SET deleted_at = '', updated_at = ? WHERE uid = ?", (_now(), uid))
    else:
        ext, mime, width, height, colour = inspect(data)
        name = f"{digest[:2]}/{digest}.{ext}"
        target = folder() / name
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        part.write_bytes(data)
        part.replace(target)
        uid, new = str(uuid.uuid4()), True
        conn.execute("INSERT INTO art_items (uid, hash, file, title, description, source_url, width, height, filesize, mime, color, added_at, updated_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (uid, digest, name, title.strip()[:300], description.strip()[:5000], source_url.strip()[:2000], width, height, len(data), mime, colour, _now(), _now()))
    for tag in dict.fromkeys(t.strip()[:100] for t in tags or [] if t.strip()):
        conn.execute("INSERT OR IGNORE INTO art_tags (name) VALUES (?)", (tag,))
        conn.execute("INSERT OR IGNORE INTO art_item_tags (item, tag) VALUES (?, (SELECT name FROM art_tags WHERE name = ?))", (uid, tag))
    if board:
        position = conn.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM art_board_items WHERE board = ?", (board,)).fetchone()[0]
        conn.execute("INSERT OR IGNORE INTO art_board_items (board, item, position) VALUES (?, ?, ?)", (board, uid, position))
    conn.commit()
    return uid, new


def _item(conn: sqlite3.Connection, uid: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM art_items WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    return row


def file_of(conn: sqlite3.Connection, uid: str) -> tuple[Path, str]:
    """The picture's own file; a picture with a chosen version shows that version. A binned one still has its file, which
    the bin shows."""
    row = conn.execute("SELECT * FROM art_items WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    if row["canonical"]:
        chosen = conn.execute("SELECT * FROM art_items WHERE uid = ? AND deleted_at = '' AND version_of = ?", (row["canonical"], uid)).fetchone()
        row = chosen or row
    path = (folder() / row["file"]).resolve()
    if not path.is_relative_to(folder().resolve()) or not path.is_file():
        raise KeyError(uid)
    return path, row["mime"]


def own_file(conn: sqlite3.Connection, uid: str) -> tuple[Path, str]:
    """A picture's own file, whichever version of it is shown."""
    row = conn.execute("SELECT file, mime FROM art_items WHERE uid = ?", (uid,)).fetchone()
    path = (folder() / row["file"]).resolve() if row else None
    if path is None or not path.is_relative_to(folder().resolve()) or not path.is_file():
        raise KeyError(uid)
    return path, row["mime"]


def thumbnail(conn: sqlite3.Connection, uid: str, size: int) -> Path:
    """A WebP no wider than one of `SIZES`, made once."""
    from PIL import Image, ImageOps

    path = file_of(conn, uid)[0]
    size = SIZES[0] if size <= SIZES[0] else SIZES[-1]
    target = folder() / ".thumbs" / f"{path.stem}_{size}.webp"
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img)
                img.thumbnail((size, size * 4))
                part = target.with_suffix(".part")
                img.convert("RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB").save(part, format="WEBP", quality=84)
                part.replace(target)
        except Exception:
            return path
    return target


def link_cover_path(conn: sqlite3.Connection, link_uid: str, size: int = 0) -> Path:
    """The file of a saved link's cover (a picture of the collection); KeyError when the link has none."""
    row = conn.execute("SELECT cover FROM feed_links WHERE uid = ? AND deleted_at = ''", (link_uid,)).fetchone()
    if row is None or not row["cover"]:
        raise KeyError(link_uid)
    return thumbnail(conn, row["cover"], size) if size else file_of(conn, row["cover"])[0]


def items(conn: sqlite3.Connection, sensitive: bool = False) -> list[dict[str, Any]]:
    """Every picture that is shown on its own (versions of another are not), newest first, with its tags."""
    tags: dict[str, list[str]] = {}
    for r in conn.execute("SELECT item, tag FROM art_item_tags ORDER BY tag"):
        tags.setdefault(r["item"], []).append(r["tag"])
    hidden = set() if sensitive else {r["name"].casefold() for r in conn.execute("SELECT name FROM art_tags WHERE sensitive = 1")}
    files = {r["uid"]: r for r in conn.execute("SELECT uid, width, height, hash, filesize, mime, variant_label, version_of, deleted_at FROM art_items ORDER BY added_at, uid")}
    versions: dict[str, list[str]] = {}
    for uid, r in files.items():
        if r["version_of"] and not r["deleted_at"]:
            versions.setdefault(r["version_of"], []).append(uid)

    def version(uid: str) -> dict[str, Any]:
        r = files[uid]
        return {"uid": uid, "width": r["width"], "height": r["height"], "filesize": r["filesize"], "label": r["variant_label"], "version": r["hash"][:12]}

    out = []
    for r in conn.execute("SELECT * FROM art_items WHERE deleted_at = '' AND version_of = '' AND crop_target = '' ORDER BY added_at DESC, uid"):
        mine = tags.get(r["uid"], [])
        if any(t.casefold() in hidden for t in mine):
            continue
        shown = files[r["canonical"] if r["canonical"] in versions.get(r["uid"], []) else r["uid"]]
        out.append({"uid": r["uid"], "title": r["title"], "description": r["description"], "source_url": r["source_url"], "width": shown["width"],
                    "height": shown["height"], "color": r["color"], "added_at": r["added_at"], "version": shown["hash"][:12], "tags": mine,
                    "filesize": shown["filesize"], "shown": shown["uid"],
                    "versions": [version(u) for u in [r["uid"], *versions[r["uid"]]]] if r["uid"] in versions else []})
    return out


def boards(conn: sqlite3.Connection, shown: list[dict[str, Any]], today: date | None = None) -> list[dict[str, Any]]:
    """The user's boards, then boards made for them: pictures added on this day in earlier years, and one per busy tag."""
    today = today or date.today()
    order = [i["uid"] for i in shown]
    visible = set(order)
    crops = {r["uid"] for r in conn.execute("SELECT uid FROM art_items WHERE crop_target = 'board_cover' AND deleted_at = ''")}
    out = []
    for b in conn.execute("SELECT * FROM art_boards ORDER BY position, name COLLATE NOCASE"):
        if b["dynamic"]:
            wanted = {r["tag"].casefold() for r in conn.execute("SELECT tag FROM art_board_tags WHERE board = ? AND kind = 'query'", (b["uid"],))}
            every = b["match_mode"] == "all"
            picked = [i["uid"] for i in shown if wanted and (wanted <= {t.casefold() for t in i["tags"]} if every else wanted & {t.casefold() for t in i["tags"]})]
        else:
            picked = [r["item"] for r in conn.execute("SELECT item FROM art_board_items WHERE board = ? ORDER BY position", (b["uid"],)) if r["item"] in visible]
        subs = [r["tag"] for r in conn.execute("SELECT tag FROM art_board_tags WHERE board = ? AND kind = 'sub' AND active = 1 ORDER BY tag", (b["uid"],))]
        cover = b["cover"] if b["cover"] in visible or b["cover"] in crops else (picked[0] if picked else "")
        query = [r["tag"] for r in conn.execute("SELECT tag FROM art_board_tags WHERE board = ? AND kind = 'query' ORDER BY tag", (b["uid"],))]
        out.append({"uid": b["uid"], "name": b["name"], "description": b["description"], "automatic": False, "by_hand": not b["dynamic"], "cover": cover,
                    "sub_tags": subs, "items": picked, "query": query, "match_mode": b["match_mode"]})

    def auto(uid: str, name: str, picked: list[str]) -> None:
        if picked:
            out.append({"uid": uid, "name": name, "description": "", "automatic": True, "by_hand": False, "cover": picked[0], "sub_tags": [], "items": picked})

    day = today.isoformat()[5:]
    auto("auto:on-this-day", "On this day", [i["uid"] for i in shown if i["added_at"][5:10] == day and i["added_at"][:4] != str(today.year)])
    by_tag: dict[str, list[str]] = {}
    for i in shown:
        for t in i["tags"]:
            by_tag.setdefault(t, []).append(i["uid"])
    for tag, picked in sorted(by_tag.items(), key=lambda kv: (-len(kv[1]), kv[0].casefold()))[:12]:
        if len(picked) >= 5:
            auto(f"auto:tag:{tag}", tag, picked)
    return out


def library(conn: sqlite3.Connection, sensitive: bool = True) -> dict[str, Any]:
    """Everything around the pictures: keywords and their categories, graph rules, links, the profile and the bin. `sensitive=False`
    leaves out the NSFW links, for a phone whose NSFW mode is off."""
    def rows(sql: str) -> list[dict[str, Any]]:
        return [dict(r) for r in conn.execute(sql)]

    last = conn.execute("SELECT data FROM art_kept WHERE kind = 'sync' AND key = 'last'").fetchone()
    return {
        "synced": last["data"] if last else "",
        "keywords": [r | {"sensitive": bool(r["sensitive"])} for r in rows("SELECT name, color, category, sensitive, link_url, icon FROM art_tags ORDER BY name COLLATE NOCASE")],
        "categories": [r | {"links_enabled": bool(r["links_enabled"])} for r in rows("SELECT name, color, icon, links_enabled FROM art_categories ORDER BY position, name COLLATE NOCASE")],
        "rules": rows("SELECT uid, name, from_category, to_category, via_category FROM art_rules ORDER BY name, uid"),
        "links": [art_links.payload(link) for link in feeds.list_links(conn, keyword=art_links.MARK, by_position=True, sensitive=sensitive)],
        **user_profile.for_art(conn),
        "trash": rows("SELECT uid, title, deleted_at, substr(hash, 1, 12) AS version, width, height, color FROM art_items "
                      "WHERE deleted_at != '' AND version_of = '' AND crop_target = '' ORDER BY deleted_at DESC, uid"),
    }


def related(shown: list[dict[str, Any]], uid: str, limit: int = 12) -> list[str]:
    """Pictures sharing the most tags, topped up with the closest in colour."""
    me = next((i for i in shown if i["uid"] == uid), None)
    if me is None:
        raise KeyError(uid)
    mine = {t.casefold() for t in me["tags"]}

    def distance(colour: str) -> int:
        if len(colour) != 7 or len(me["color"]) != 7:
            return 10**9
        return sum((int(colour[i:i + 2], 16) - int(me["color"][i:i + 2], 16)) ** 2 for i in (1, 3, 5))

    others = [i for i in shown if i["uid"] != uid]
    others.sort(key=lambda i: (-len(mine & {t.casefold() for t in i["tags"]}), distance(i["color"])))
    return [i["uid"] for i in others[:limit]]
