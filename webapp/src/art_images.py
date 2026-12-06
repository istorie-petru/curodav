"""Pineart as the image store for the rest of Curodav: a paged list, albums, renditions from a fixed ladder, and slots, which
copy a picture (cropped and re-encoded without metadata) to where another feature keeps its own.

Feature document: curodav-notes/documentation/audit-images-pineart-2026-12-05.md
"""

from __future__ import annotations

import base64
import io
import sqlite3
from pathlib import Path
from typing import Any

from . import art, banner_files, clock, db, music_listening, user_profile

LADDER = (160, 480, 960, 1600, 2400)
MAX_PAGE = 200
# slot -> (width, height) of the output; a fixed ratio is cropped to, free (None height) keeps the picture's own shape
SLOTS: dict[str, tuple[int, int | None]] = {
    "avatar": (240, 240), "banner": (2400, 200), "cover": (900, 1350), "square": (800, 800), "figure": (1600, None)}
KINDS = {"profile": "avatar", "contact": "avatar", "banner": "banner", "cover": "cover", "playlist": "square"}


HIDE = " AND uid NOT IN (SELECT item FROM art_item_tags WHERE tag IN (SELECT name FROM art_tags WHERE sensitive = 1))"


def _hide(sensitive: bool) -> str:
    return "" if sensitive else HIDE


def _tags(conn: sqlite3.Connection, uids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for i in range(0, len(uids), 500):
        part = uids[i:i + 500]
        for r in conn.execute(f"SELECT item, tag FROM art_item_tags WHERE item IN ({','.join('?' * len(part))}) ORDER BY tag", part):  # noqa: S608
            out.setdefault(r["item"], []).append(r["tag"])
    return out


def _board_filter(conn: sqlite3.Connection, album: str) -> tuple[str, list[Any]]:
    board = conn.execute("SELECT * FROM art_boards WHERE uid = ?", (album,)).fetchone()
    if board is None:
        raise KeyError(album)
    if not board["dynamic"]:
        return " AND uid IN (SELECT item FROM art_board_items WHERE board = ?)", [album]
    wanted = [r["tag"] for r in conn.execute("SELECT tag FROM art_board_tags WHERE board = ? AND kind = 'query'", (album,))]
    if not wanted:
        return " AND 0", []
    marks = ",".join("?" * len(wanted))
    if board["match_mode"] == "all":
        return (f" AND uid IN (SELECT item FROM art_item_tags WHERE tag IN ({marks}) GROUP BY item HAVING COUNT(DISTINCT tag) = ?)", [*wanted, len(wanted)])  # noqa: S608
    return f" AND uid IN (SELECT item FROM art_item_tags WHERE tag IN ({marks}))", wanted  # noqa: S608


def fitting(ratio: float) -> tuple[float, float]:
    """The widths-over-heights that crop to `ratio` without losing most of the picture: within half as much again either way, and for a
    very wide shape (a banner) any picture clearly wider than tall."""
    if ratio >= 2:
        return 1.3, 1e9
    return ratio / 1.5, ratio * 1.5


def page(conn: sqlite3.Connection, q: str = "", album: str = "", cursor: str = "", limit: int = 60, sensitive: bool = False, fit: float = 0) -> dict[str, Any]:
    """One page of pictures, newest first; `cursor` is what the previous page returned as `next`. `fit` keeps the pictures that suit that shape."""
    limit = max(1, min(limit, MAX_PAGE))
    where, args = "deleted_at = '' AND version_of = '' AND crop_target = ''", []
    if album:
        extra, more = _board_filter(conn, album)
        where, args = where + extra, args + more
    if fit > 0:
        low, high = fitting(fit)
        where += " AND height > 0 AND width * 1.0 / height BETWEEN ? AND ?"
        args += [low, high]
    words = [w for w in q.split() if w]
    for w in words:
        like = f"%{w.replace('%', '').replace('_', '')}%"
        where += " AND (title LIKE ? OR description LIKE ? OR uid IN (SELECT item FROM art_item_tags WHERE tag LIKE ?))"
        args += [like, like, like]
    if cursor:
        added, _, uid = cursor.partition("|")
        where += " AND (added_at < ? OR (added_at = ? AND uid > ?))"
        args += [added, added, uid]
    where += _hide(sensitive)
    rows = conn.execute(f"SELECT * FROM art_items WHERE {where} ORDER BY added_at DESC, uid LIMIT ?", [*args, limit + 1]).fetchall()  # noqa: S608
    more, rows = len(rows) > limit, rows[:limit]
    tags = _tags(conn, [r["uid"] for r in rows])
    shown = [{"uid": r["uid"], "title": r["title"], "width": r["width"], "height": r["height"], "color": r["color"], "version": r["hash"][:12],
              "added_at": r["added_at"], "tags": tags.get(r["uid"], [])} for r in rows]
    return {"items": shown, "next": f"{rows[-1]['added_at']}|{rows[-1]['uid']}" if more else ""}


def albums(conn: sqlite3.Connection, sensitive: bool = False) -> list[dict[str, Any]]:
    """The boards with their picture count and a cover; the boards made for the user (on this day, by tag) are left out."""
    out = []
    for b in conn.execute("SELECT * FROM art_boards ORDER BY position, name COLLATE NOCASE"):
        extra, args = _board_filter(conn, b["uid"])
        uids = [r["uid"] for r in conn.execute("SELECT uid FROM art_items WHERE deleted_at = '' AND version_of = '' AND crop_target = ''"  # noqa: S608
                                               f"{extra}{_hide(sensitive)} ORDER BY added_at DESC, uid", args)]
        own = b["cover"] if b["cover"] in uids else ""
        out.append({"uid": b["uid"], "name": b["name"], "count": len(uids), "cover": own or (uids[0] if uids else ""), "by_hand": not b["dynamic"]})
    return out


def _visible(conn: sqlite3.Connection, uid: str, sensitive: bool) -> None:
    row = conn.execute(f"SELECT 1 FROM art_items WHERE uid = ? AND deleted_at = '' AND crop_target = ''{_hide(sensitive)}", (uid,)).fetchone()  # noqa: S608
    if row is None:
        raise KeyError(uid)


def rendition(conn: sqlite3.Connection, uid: str, width: int, sensitive: bool = False) -> Path:
    """A WebP of the picture no wider than the nearest step of `LADDER` above `width`, upright and without metadata, made once."""
    from PIL import Image, ImageOps

    _visible(conn, uid, sensitive)
    path = art.file_of(conn, uid)[0]
    size = next((s for s in LADDER if s >= width), LADDER[-1])
    target = art.folder() / ".thumbs" / f"{path.stem}_{size}.webp"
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
            raise ValueError("That picture cannot be shown") from None
    return target


def render(conn: sqlite3.Connection, uid: str, slot: str, box: list[float] | None = None) -> bytes:
    """The picture cut to the slot's shape (the crop box as fractions, else the middle) and sized for it, as WebP without metadata."""
    from PIL import Image, ImageOps

    if slot not in SLOTS:
        raise ValueError("Unknown slot")
    _visible(conn, uid, True)
    if box is not None and not (len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
        raise ValueError("The crop is not inside the picture")
    out_w, out_h = SLOTS[slot]
    with Image.open(art.file_of(conn, uid)[0]) as img:
        img = ImageOps.exif_transpose(img)
        w, h = img.size
        if box is None and out_h is not None:
            ratio = out_w / out_h
            cw, ch = (w, w / ratio) if w / h < ratio else (h * ratio, h)
            left, top = (w - cw) / 2, (h - ch) / 2
            box_px = (round(left), round(top), round(left + cw), round(top + ch))
        elif box is not None:
            box_px = (round(box[0] * w), round(box[1] * h), max(round(box[2] * w), round(box[0] * w) + 1), max(round(box[3] * h), round(box[1] * h) + 1))
        else:
            box_px = (0, 0, w, h)
        part = img.crop(box_px)
        if part.width > out_w:
            part = part.resize((out_w, max(1, round(part.height * out_w / part.width))), Image.Resampling.LANCZOS)
        part = part.convert("RGBA" if part.mode in ("RGBA", "LA", "P") else "RGB")
        data = io.BytesIO()
        part.save(data, format="WEBP", quality=88)
    return data.getvalue()


def set_slot(conn: sqlite3.Connection, kind: str, target: str, uid: str, box: list[float] | None = None) -> None:
    """Puts a copy of the picture where `kind` reads it: the profile's avatar or banner ("avatar", "banner"), a contact's photo, a page
    banner (the page's label, empty for Home), a library entry's cover or a playlist's picture."""
    if kind not in KINDS:
        raise ValueError("Unknown slot")
    slot = KINDS[kind]
    if kind == "profile":
        if target not in ("avatar", "banner"):
            raise ValueError("The profile has an avatar and a banner")
        slot = target
    data = render(conn, uid, slot, box)
    if kind == "profile":
        user_profile.set_picture(conn, target, data)
    elif kind == "contact":
        row = db.get_contact(conn, target)
        if not row:
            raise KeyError(target)
        row = dict(row)
        row["photo_b64"], row["photo_type"] = base64.b64encode(data).decode("ascii"), "WEBP"
        row["updated_at"] = clock.now().isoformat()
        db.upsert_contact(conn, row, record_server_write=not row.get("is_draft"))
    elif kind == "banner":
        db.set_page_banner(conn, target, {"kind": "upload", **banner_files.store(conn, data, "webp")})
    elif kind == "cover":
        if conn.execute("SELECT 1 FROM citations WHERE uid = ?", (target,)).fetchone() is None:
            raise KeyError(target)
        db.set_cover(conn, target, data, "custom")
    else:
        music_listening.set_picture(conn, target, data)
