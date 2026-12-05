"""The user's one profile: name, picture, banner and bio. Curodav owns it; the web apps and the phone apps read and write this one.
Links to their pages elsewhere are stored here too, but no page and no API shows them yet.

Feature document: curodav-notes/documentation/features/profile.md
"""

from __future__ import annotations

import base64
import io
import json
import re
import sqlite3
from typing import Any
from urllib.parse import urlsplit

from . import banner_files, db
from .image_sniff import sniff_image_type

NAME_KEY = "dashboard_display_name"
BIO_KEY = "profile_bio"
LINKS_KEY = "profile_links"
BANNER_SCOPE = "__profile__"
MAX_NAME, MAX_BIO, MAX_LINKS, MAX_LINK_NAME, MAX_URL = 100, 2000, 30, 80, 2000
_SCHEMES = ("http", "https", "mailto")


def links(conn: sqlite3.Connection) -> list[dict[str, str]]:
    try:
        stored = json.loads(db.get_app_meta(conn, LINKS_KEY) or "[]")
    except (ValueError, TypeError):
        return []
    return [{"name": str(l.get("name", "")), "url": str(l.get("url", ""))} for l in stored if isinstance(l, dict)]


def get(conn: sqlite3.Connection) -> dict[str, Any]:
    """`avatar` and `banner` are the pictures' versions, empty when there is none."""
    photo = db.get_profile_photo(conn)
    banner = db.get_page_banner(conn, BANNER_SCOPE)
    return {"name": db.get_app_meta(conn, NAME_KEY) or "", "bio": db.get_app_meta(conn, BIO_KEY) or "",
            "avatar": photo["version"] if photo else "", "banner": str(banner.get("version") or "") if banner else ""}


def set_name(conn: sqlite3.Connection, name: str) -> None:
    db.set_app_meta(conn, NAME_KEY, " ".join(str(name or "").split())[:MAX_NAME])


def set_bio(conn: sqlite3.Connection, bio: str) -> None:
    db.set_app_meta(conn, BIO_KEY, str(bio or "").replace("\r\n", "\n").strip()[:MAX_BIO])


def _link(entry: Any) -> dict[str, str] | None:
    """One link, or None for an empty row. An address typed without a scheme is taken as https."""
    if not isinstance(entry, dict):
        raise ValueError("A link has a name and an address")
    name = " ".join(str(entry.get("name") or "").split())[:MAX_LINK_NAME]
    url = str(entry.get("url") or "").strip()
    if not url:
        if name:
            raise ValueError("A link needs an address")
        return None
    if "://" not in url and not url.lower().startswith("mailto:"):
        if re.match(r"[a-z][a-z0-9+.-]*:(?![0-9])", url, re.IGNORECASE):  # javascript:, data: and the like
            raise ValueError("That is not a web or email address")
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme.lower() not in _SCHEMES or not (parts.netloc or parts.path) or len(url) > MAX_URL or any(c.isspace() for c in url):
        raise ValueError("That is not a web or email address")
    return {"name": name or parts.netloc.removeprefix("www.") or parts.path, "url": url}


def set_links(conn: sqlite3.Connection, entries: list[Any]) -> None:
    if not isinstance(entries, list):
        raise ValueError("Links are a list")
    kept = [link for link in map(_link, entries) if link]
    if len(kept) > MAX_LINKS:
        raise ValueError(f"At most {MAX_LINKS} links")
    db.set_app_meta(conn, LINKS_KEY, json.dumps(kept))


def _shrunk(data: bytes, most: int) -> tuple[bytes, str]:
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((most, most))
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        out = io.BytesIO()
        img.save(out, format="WEBP", quality=90)
    return out.getvalue(), "webp"


def set_picture(conn: sqlite3.Connection, kind: str, data: bytes) -> None:
    """Keeps a smaller copy of `data` as the "avatar" or the "banner"."""
    if sniff_image_type(data) is None:
        raise ValueError("That is not a picture")
    if kind == "avatar":
        small, image_type = _shrunk(data, 512)
        db.set_profile_photo(conn, base64.b64encode(small).decode("ascii"), image_type)
    else:
        small, image_type = _shrunk(data, 2400)
        db.set_page_banner(conn, BANNER_SCOPE, {"kind": "upload", **banner_files.store(conn, small, image_type)})


def picture(conn: sqlite3.Connection, kind: str) -> tuple[bytes, str]:
    """The bytes and media type of the "avatar" or "banner"; KeyError when there is none."""
    if kind == "avatar":
        photo = db.get_profile_photo(conn)
        data = base64.b64decode(photo["photo_b64"]) if photo else None
        image_type = photo["photo_type"] if photo else ""
    else:
        banner = db.get_page_banner(conn, BANNER_SCOPE)
        data = banner_files.read(conn, banner) if banner else None
        image_type = str(banner.get("image_type") or "") if banner else ""
    if not data:
        raise KeyError(kind)
    return data, f"image/{image_type if image_type in banner_files.IMAGE_TYPES else 'jpeg'}"


# --- the shape Pineart's screens and the phone app already read ---

PICTURE_PREFIX = "profile-"


def for_art(conn: sqlite3.Connection) -> dict[str, Any]:
    """Pineart names its avatar and banner by picture uid, so the profile's get one of their own that changes with them."""
    mine = get(conn)
    shown = {kind: f"{PICTURE_PREFIX}{kind}-{mine[kind]}" if mine[kind] else "" for kind in ("avatar", "banner")}
    return {"profile": {"display_name": mine["name"], "description": mine["bio"], **shown}}


def art_picture(conn: sqlite3.Connection, uid: str) -> tuple[bytes, str] | None:
    """The picture behind one of `for_art`'s uids, or None for an ordinary picture's uid."""
    if not uid.startswith(PICTURE_PREFIX):
        return None
    kind = uid.split("-")[1]
    return picture(conn, "avatar" if kind == "avatar" else "banner")


def set_from_art(conn: sqlite3.Connection, fields: dict[str, Any]) -> None:
    if "display_name" in fields:
        set_name(conn, fields["display_name"])
    if "description" in fields:
        set_bio(conn, fields["description"])
