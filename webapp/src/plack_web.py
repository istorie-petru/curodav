"""Curodav Plack in the browser: what its one page reads, put together from the phone's catalogue, the films and episodes on
the server, the status words of each kind and the rating scale.

Tracking is never finer than what the server holds (István 2026-12-13): a book shows how far it was read in the reader, a film
or series shows the episodes played from the server, and everything else shows its status only. So the web edits status and
rating, never typed page, episode or season counts.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import re

from . import api_library, api_media, api_service, book_convert, book_reader, citation_formats, db, log, media, media_books, media_metadata, plack_care, plack_collections, plack_genres, video, video_library

EDITABLE = ("status", "rating", "criteria")  # the tracking changed by track()
# The details Plack edits in its inspector since it stands on its own like Sound (István 2026-12-17). Counts stay out.
DETAILS = ("title", "authors", "year", "series", "volume", "publisher", "isbn", "summary", "keywords")
GENRES = ("genres",)  # up to three from plack_genres' list
DATES = ("started_on", "finished_on")


def _videos(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    if video.folder(conn) is None:
        return []
    video.scan(conn)
    return video_library.listing(conn)


def library(conn: sqlite3.Connection) -> dict[str, Any]:
    """Every entry with what the page shows on a cover or a row: `readable`, the `screen` summary of its server videos
    (count, watched, the next one to play and where it stopped) and the status words of its kind."""
    items = api_media.catalogue(conn)["items"]
    # What the reader opens (paged_source): its own formats, and what Calibre converts when the server has it.
    readable = set(book_reader.PAGED_FORMATS) | (set(book_convert.CONVERTIBLE) if book_convert.tools_available() else set())
    by_entry: dict[str, list[dict[str, Any]]] = {}
    for v in _videos(conn):
        if v["entry"]:
            by_entry.setdefault(v["entry"], []).append(v)
    for item in items:
        item["readable"] = any(f["format"].lower() in readable for f in item["files"])
        found = by_entry.get(item["uid"], [])
        if found:
            nxt = next((v for v in found if not v["watched"]), None)
            last = max((v["played_at"] for v in found if v["played_at"]), default="")
            item["screen"] = {"count": len(found), "watched": sum(1 for v in found if v["watched"]), "played_at": last,
                              "next": {"id": nxt["id"], "uid": nxt["uid"], "season": nxt["season"], "episode": nxt["episode"], "position": nxt["position"],
                                       "duration": nxt["duration"]} if nxt else None}
        else:
            item["screen"] = None
        # Counts typed by hand (or filled in by a lookup) stay out: they are not what the server holds.
        for name in ("progress", "progress_total"):
            item.pop(name, None)
    scale = db.rating_scale(conn)
    label, top, step = media.SCALES.get(scale, media.SCALES[media.DEFAULT_SCALE])
    words = {verb: dict(media.status_options(verb)) for verb in media.VERBS}
    return {"items": items, "words": words, "scale": {"key": scale, "label": label, "top": top, "step": step}, "genres": plack_genres.genre_list(conn),
            "collections": plack_collections.listing(conn, items)}


def item(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """One entry for the right panel: its summary and details, the rating with its criteria, its videos and the reference."""
    c = db.get_citation_raw(conn, uid)
    if c is None:
        raise KeyError(uid)
    videos = [v for v in _videos(conn) if v["entry"] == uid]
    full = db.get_citation(conn, uid) or c  # with the details its editions hold (publisher, ISBN)
    names = [" ".join(x for x in (a.get("given", ""), a.get("family", "")) if x) for a in c.get("authors") or []]
    return {"uid": uid, "summary": c.get("summary") or c.get("abstract") or "", "publisher": full.get("publisher") or "",
            "title": c.get("title") or "", "authors": names, "year": full.get("year") or "", "series": c.get("series") or "",
            "volume": c.get("volume") or "", "isbn": full.get("isbn") or "", "keywords": c.get("keywords") or [], "genres": c.get("genres") or [],
            "url": c.get("url") or "", "started_on": c.get("started_on") or "", "finished_on": c.get("finished_on") or "",
            "rating": api_media.rating(conn, uid), "videos": videos, "reference": citation_formats.bibliography(c), "own_cover": bool(c.get("cover_custom")),
            "own_details": uid in plack_care.own(conn),
            # The rest of what the entry holds, shown as text on its page (István 2026-12-23, as Goodreads shows a book).
            "subtitle": c.get("subtitle") or "", "edition": full.get("edition") or "", "pages": c.get("pages") or "", "place": full.get("place") or "",
            "container_title": c.get("container_title") or "", "issue": c.get("issue") or "", "doi": full.get("doi") or "", "editors": c.get("editors") or "",
            "added": (c.get("created_at") or "")[:10], "editions": int(full.get("edition_count") or 0)}


def track(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Status, rating and criteria only; anything else is refused."""
    unknown = [k for k in body if k not in EDITABLE]
    if unknown:
        raise ValueError(f"Plack changes only status and rating, not {', '.join(unknown)}")
    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    api_media.track(conn, uid, body)
    return {"uid": uid, "rating": api_media.rating(conn, uid)}


def year(conn: sqlite3.Connection) -> dict[str, Any]:
    """This year's reading for the quiet line on Home: time read and books finished."""
    found = api_service.reading_stats(conn, "year")
    finished = found.get("finished") or {}
    return {"seconds": int(found.get("seconds") or 0), "finished": int(finished.get("total") if isinstance(finished, dict) else finished or 0)}


def edit(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """One or more details from the inspector, each saved as typed; a book's files follow (media_books.push). Dates are
    YYYY-MM-DD or empty. Anything else is refused, typed counts included."""
    unknown = [k for k in body if k not in DETAILS + DATES + GENRES]
    if unknown:
        raise ValueError(f"Plack does not change {', '.join(unknown)} here")
    for name in DATES:
        if name in body and body[name] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(body[name])):
            raise ValueError(f"{name} must be a date like 2026-12-17")
    current = db.get_citation_raw(conn, uid)
    if current is None:
        raise KeyError(uid)
    genres = plack_genres.clean(conn, body["genres"], keep=current.get("genres") or []) if "genres" in body else None
    entry = {k: v for k, v in body.items() if k in DETAILS}
    if "title" in entry and not str(entry["title"] or "").strip():
        raise ValueError("An entry needs a title")
    if "authors" in entry:
        entry["authors"] = [a if isinstance(a, dict) else media_metadata.split_name(str(a)) for a in entry["authors"] or []
                            if (a if isinstance(a, dict) else str(a).strip())][:20]  # "Ursula K. Le Guin": family "Le Guin"
    if "keywords" in entry:
        entry["keywords"] = list(dict.fromkeys(str(k).strip() for k in entry["keywords"] or [] if str(k).strip()))[:30]
    if entry:
        api_library.save_entry(conn, entry=entry, uid=uid, allow_duplicate=True)
    if genres is not None:
        db.set_citation_genres(conn, uid, genres)
    dates = {k: str(body[k] or "") for k in DATES if k in body}
    if dates:
        api_library.set_tracking(conn, uid=uid, **dates)
    return item(conn, uid)


COVER_MOST = 6 * 1024 * 1024  # a cropped cover, as the Library's upload takes


def set_cover(conn: sqlite3.Connection, uid: str, data: bytes) -> dict[str, Any]:
    """The entry's own cover, cropped 2:3 in the browser; a book's folder gets it as cover.jpg (media_books.push)."""
    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    webp = media_metadata.to_webp(data) if data and len(data) <= COVER_MOST else None
    if webp is None:
        raise ValueError("That file is not a picture Curodav can read")
    db.set_cover(conn, uid, webp, "custom")
    media_books.push(conn, uid)
    return item(conn, uid)


def clear_cover(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Drops the entry's own cover; a fetched one shows again."""
    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    db.clear_cover(conn, uid, "custom")
    media_books.push(conn, uid)
    return item(conn, uid)


def forget_place(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Remove reading progress (István 2026-12-17): the place read or played is forgotten, so the entry leaves Continue
    reading or watching. Its status, dates and the episodes already watched stay."""
    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    book_reader.forget_position(conn, uid)
    for v in _videos(conn):
        if v["entry"] == uid and not v["watched"]:
            video.forget_place(conn, v["id"])
    return {"uid": uid}


def delete(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Deletes the entry; its book goes to the Explorer's Bin first, so it can be put back from there: the book's folder in
    Collections/Books (or a Calibre library), and any file kept in Curodav's own store. All or nothing: when a move fails,
    what was already moved goes back and the entry stays. Without a Bin nothing is deleted."""
    import shutil

    from . import explorer_files, files_tree

    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    if explorer_files.bin_dir(conn) is None:
        raise ValueError("This server has no Bin folder")
    lib = media_books.library(conn)
    root = files_tree.root_for(conn)
    moves: list[tuple[Path, str]] = []  # what goes to the Bin, with where it can be put back
    books: list[str] = []
    for e in db.list_editions(conn, uid):
        book = (lib.book(e["calibre_uuid"]) if lib is not None and e.get("calibre_uuid") else None) or {}
        if book.get("path"):
            folder = lib.folder / book["path"]
            if folder.exists():
                moves.append((folder, folder.relative_to(root).as_posix() if root is not None and folder.is_relative_to(root) else "Collections/Books/" + book["path"]))
            books.append(e["calibre_uuid"])
        real = db.edition_file_path(conn, e["uid"])
        if real is not None:
            label = files_tree.safe_name(Path(e.get("file_label") or real.name).stem) + real.suffix.lower()
            moves.append((real, "Collections/Books/" + label))
    done: list[tuple[Path, Path]] = []
    try:
        for path, origin in moves:
            place = explorer_files.move_to_bin(conn, path, origin)
            if place is None:
                raise OSError(f"{path.name} could not go to the Bin")
            done.append((path, place))
    except OSError as exc:
        for path, place in reversed(done):  # put back what already moved; the entry stays as it was
            place_dir = place.parent
            shutil.move(str(place), str(path))
            shutil.rmtree(place_dir, ignore_errors=True)
        raise ValueError("The entry's files could not go to the Bin, so nothing was deleted") from exc
    for book in books:
        lib.delete_book(book)  # its records; the folder is in the Bin already
    db.delete_citation(conn, uid)
    files_tree.kick(conn)  # the entry's card and copies in Collections leave with the next look
    return {"uid": uid, "binned": len(done)}


# ---- Plack settings (István 2026-12-17, plan step 8): the genre list, the rating scale and the lookup sources, in the app ----
PLACK_SOURCES = ("openlibrary", "googlebooks", "anilist", "tvmaze", "tmdb", "itunes", "mangadex")


def settings(conn: sqlite3.Connection) -> dict[str, Any]:
    """What Plack's own Settings page shows. Keys for the sources that need one stay in Settings > Web apps > Plack."""
    off = db.sources_off(conn)
    keyed = {"tmdb": bool(db.tmdb_key(conn))}
    return {"genres": plack_genres.genre_list(conn), "built_in": list(plack_genres.GENRES), "scale": db.rating_scale(conn),
            "scales": [{"key": k, "label": v[0]} for k, v in media.SCALES.items()],
            "sources": [{"key": k, "name": media_metadata.PROVIDERS[k], "used_for": media_metadata.SOURCES[k]["used_for"], "on": k not in off,
                         "needs_key": media_metadata.SOURCES[k]["keyed"] and not keyed.get(k, False)} for k in PLACK_SOURCES]}


def save_settings(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """One or more of {"genres": [...] or null, "scale": key, "source": {"key", "on"}}; anything else is refused."""
    unknown = [k for k in body if k not in ("genres", "scale", "source")]
    if unknown:
        raise ValueError(f"Plack settings do not hold {', '.join(unknown)}")
    if "genres" in body:
        plack_genres.set_genre_list(conn, body["genres"])
    if "scale" in body:
        if body["scale"] not in media.SCALES:
            raise ValueError("That is not a rating scale")
        db.set_rating_scale(conn, body["scale"])
    if "source" in body:
        source = body["source"] or {}
        if source.get("key") not in PLACK_SOURCES:
            raise ValueError("That is not one of Plack's sources")
        db.set_source_off(conn, source["key"], not source.get("on"))
    return settings(conn)


# ---- Add (István 2026-12-17): one entry for every kind Plack holds, with its one file when the kind keeps files ----
ADD_KINDS = ("book", "manga", "film", "tv", "anime")
# Plack's parts (István 2026-12-23), each at /plack/<part>: which part an entry's kind lives in; anything else is Books.
PART_OF = {"manga": "asiart", "anime": "asiart", "film": "video", "tv": "video", "game": "games"}


def part_of(kind: str | None) -> str:
    return PART_OF.get(kind or "", "books")


ADD_ACCEPT = ",".join(dict.fromkeys(db.citation_library.UPLOAD_ACCEPT.split(",") + media_books.ACCEPT.split(",") + list(video.EXTENSIONS)))


def add(conn: sqlite3.Connection, chosen: dict[str, Any], kind: str, status: str = "", token: str = "",
        folder: dict[str, Any] | None = None) -> dict[str, Any]:
    """`chosen` is a search result, or {"title"} typed alone. Without a file the entry is a tracked work, as adding from Search.
    `token` names a file the window sent before (receive): a book or comic goes into the entry's edition (1 entry = 1 file),
    a film or episode into Videos. `folder` is one manga's folder (add_manga). The waiting files are gone afterwards."""
    from . import api_discover

    if folder:
        return add_manga(conn, chosen, status, folder)
    if kind not in ADD_KINDS:
        raise ValueError("Pick what kind of entry this is")
    if not " ".join(str(chosen.get("title") or "").split()):
        raise ValueError("The entry needs a title")
    if status and status not in {k for k, _ in media.NEUTRAL_STATUSES if k != "none"}:
        raise ValueError("Unknown status")

    # Names typed in the window ("Ursula K. Le Guin") become the entry's author records; a source's come as records already.
    chosen = {**chosen, "type": kind, "authors": [media_metadata.split_name(a) if isinstance(a, str) else a for a in chosen.get("authors") or [] if a]}
    if not token:
        return api_discover.add(conn, {**chosen, "status": status})
    path, filename = _waiting(conn, token)
    if db.kind_of(conn, kind).screen:
        return _add_video(conn, chosen, kind, status, path, filename)
    if path.suffix.lower() in video.EXTENSIONS:
        raise ValueError("A video file is added as a film or a series")
    uid, error = add_waiting(conn, chosen, kind, "", token)
    if error:
        raise ValueError(error)
    genres = plack_genres.from_tags([str(g) for g in chosen.get("genres") or []], plack_genres.genre_list(conn))
    if genres:
        db.set_citation_genres(conn, uid, genres)
    if status:
        api_library.set_tracking(conn, uid=uid, status=status)
    return {"uid": uid}


# ---- One manga from a folder (István 2026-12-17): its chapter files joined into one .cbz, so 1 entry = 1 file still holds ----

def add_manga(conn: sqlite3.Connection, chosen: dict[str, Any], status: str, folder: dict[str, Any]) -> dict[str, Any]:
    """`folder` = {"chapters": [{"token", "folders"}], "details": token, "cover": token, "into": uid}. The chapters (sent before,
    one by one) are joined into one .cbz (manga_folder.join) for a new manga entry, or added to the file of `into`, a manga
    the library holds, keeping its chapters and the reading place. details.json fills what the window left empty; the
    cover image becomes the entry's own cover."""
    import uuid

    from . import library_add, manga_folder

    chapters = [c for c in folder.get("chapters") or [] if isinstance(c, dict)]
    if not chapters:
        raise ValueError("The folder holds no chapters")
    if status and status not in {k for k, _ in media.NEUTRAL_STATUSES if k != "none"}:
        raise ValueError("Unknown status")
    files = []
    for c in chapters:
        path, name = _waiting(conn, str(c.get("token") or ""))
        files.append((path, name, [str(f)[:200] for f in c.get("folders") or [] if isinstance(f, str)][:6]))
    details: dict[str, Any] = {}
    if folder.get("details"):
        path, _ = _waiting(conn, str(folder["details"]))
        details = manga_folder.read_details(path.read_bytes()[: 512 * 1024 + 1])
    cover = _waiting(conn, str(folder["cover"]))[0] if folder.get("cover") else None
    title = " ".join(str(chosen.get("title") or details.get("title") or "").split())
    if not title:
        raise ValueError("The entry needs a title")
    names = [a if isinstance(a, str) else " ".join(x for x in (a.get("given", ""), a.get("family", "")) if x) for a in chosen.get("authors") or []]
    about = {**details, "authors": [n for n in names if n] or details.get("authors", [])}

    into = str(folder.get("into") or "")
    edition_uid, existing = "", None
    if into:
        entry = db.get_citation_raw(conn, into)
        if entry is None or entry.get("type") != "manga":
            raise KeyError(into)
        editions = db.list_editions(conn, into)
        found = media_books.file_for(conn, editions[0]["uid"], "cbz") if editions else None
        if found is None or found[0].suffix.lower() != ".cbz":
            raise ValueError("That manga has no comic file to add chapters to")
        if not manga_folder.contents(found[0])["chapters"]:
            raise ValueError(f"{entry.get('title')} already has a file that is not made of chapters. Give this one another title to add it as its own entry")
        edition_uid, existing = editions[0]["uid"], found[0]
    joined = _room(conn) / f"{uuid.uuid4().hex}--joined.cbz"
    try:
        counts = manga_folder.join(files, joined, title, about, existing, None if "mangadex" in db.sources_off(conn) else _ask_mangadex)
        with open(joined, "rb") as stream:
            if into:
                uid = into
                store = media_books.store_file if media_books.uses_calibre(conn, "manga") else db.set_edition_file
                error = store(conn, edition_uid, stream, f"{title}.cbz")
            else:
                made = {**chosen, "title": title, "authors": [media_metadata.split_name(n) for n in about["authors"]],
                        "summary": chosen.get("summary") or details.get("summary", "")}
                uid, error = library_add.create(conn, made, "manga", "", stream, f"{title}.cbz")
        if error:
            raise ValueError(error)
    finally:
        _drop_path(joined)
    if cover is not None:
        webp = media_metadata.to_webp(cover.read_bytes()[: 20 * 1024 * 1024])
        if webp:
            db.set_cover(conn, uid, webp, "custom")
            media_books.push(conn, uid)
    if not into:
        tags = [str(g) for g in chosen.get("genres") or details.get("genres") or []]
        genres = plack_genres.from_tags(tags, plack_genres.genre_list(conn))
        if genres:
            db.set_citation_genres(conn, uid, genres)
    if status:
        api_library.set_tracking(conn, uid=uid, status=status)
    for path, _, _ in files:
        _drop_path(path)
    for key in ("details", "cover"):
        if folder.get(key):
            drop_waiting(conn, str(folder[key]))
    return {"uid": uid, **counts}


def _ask_mangadex(title: str, known_id: str) -> tuple[str, dict[str, str]]:
    """manga_folder.mangadex_volumes over the network; MangaDex out of reach places nothing and the Add goes on."""
    from . import manga_folder

    try:
        return manga_folder.mangadex_volumes(title, known_id, media_metadata._json)
    except (media_metadata.LookupError_, ValueError, TypeError, AttributeError) as exc:
        log.get_logger(__name__).info("MangaDex could not place the chapters of %s: %s", title, exc)
        return known_id, {}


# A dropped file waits beside the files tree (never inside it, so nothing indexes or syncs it) until Add or the window closes.
_TOKEN = re.compile(r"^[0-9a-f]{32}$")
KEEP_HOURS = 24


def _room(conn: sqlite3.Connection):
    from . import files_tree

    root = files_tree.root_for(conn)
    if root is None:
        raise ValueError("This server has no files folder")
    room = root.parent / "PlackIncoming"
    room.mkdir(parents=True, exist_ok=True)
    return room


def _waiting(conn: sqlite3.Connection, token: str):
    """The waiting file and the name it was sent with."""
    if not _TOKEN.match(token or ""):
        raise KeyError(token)
    found = sorted(_room(conn).glob(token + "--*"))
    if not found:
        raise KeyError(token)
    return found[0], found[0].name.split("--", 1)[1]


def _drop_path(path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def receive(conn: sqlite3.Connection, filename: str, stream: Any, part: bool = False) -> dict[str, Any]:
    """Keeps a dropped file aside (sent once, used again by Add) and returns what it says about itself, with its token. A
    `part` of a manga folder (a chapter, details.json, the cover) is only kept: add_manga reads them all together."""
    import time
    import uuid
    from pathlib import PurePath

    from . import files_tree, uploads

    if uploads.size_of(stream) > uploads.max_bytes():
        raise ValueError(uploads.too_large())
    room = _room(conn)
    for old in room.iterdir():
        try:
            if time.time() - old.stat().st_mtime > KEEP_HOURS * 3600:
                old.unlink()
        except OSError:
            pass
    token = uuid.uuid4().hex
    name = files_tree.safe_name(PurePath(filename or "file").name, "file")
    path = room / f"{token}--{name}"
    uploads.save(stream, path)
    if part:
        return {"token": token, "name": name}
    with open(path, "rb") as f:
        found = read_file(f, name)
    return {**found, "token": token, "name": name}


def add_waiting(conn: sqlite3.Connection, chosen: dict[str, Any], kind: str, space: str, token: str) -> tuple[str, str]:
    """The entry of one waiting file, the file in its edition; the file is gone from the waiting ones once it is added."""
    from . import library_add

    path, filename = _waiting(conn, token)
    with open(path, "rb") as stream:
        uid, error = library_add.create(conn, chosen, kind, space, stream, filename)
    if not error:
        _drop_path(path)
    return uid, error


def drop_waiting(conn: sqlite3.Connection, token: str) -> dict[str, Any]:
    try:
        _drop_path(_waiting(conn, token)[0])
    except KeyError:
        pass
    return {"token": token}


def read_file(stream: Any, filename: str) -> dict[str, Any]:
    """What a book or comic file says about itself, for the Add window to fill in before anything is stored: title, author
    names, year, and whether it is a comic. Nothing is written."""
    from pathlib import PurePath

    from . import book_convert, comic_info, drops

    if PurePath(filename).suffix.lower() in video.EXTENSIONS:
        d = video.describe(PurePath(filename).name)
        episode = d["kind"] == "episode"
        return {"title": d["show"] if episode else d["title"], "authors": [], "year": d["year"], "kind": "tv" if episode else "film",
                "season": d["season"], "episode": d["episode"]}
    title, authors = drops._guess(filename)
    names = [" ".join(x for x in (a.get("given", ""), a.get("family", "")) if x) for a in authors]
    inside = book_convert.read_metadata(stream, filename)
    if hasattr(stream, "seek"):
        stream.seek(0)
    if inside.get("title") and inside["title"].lower() not in ("unknown", filename.lower()):
        title = inside["title"]
        if inside.get("authors"):
            names = [a.strip() for a in inside["authors"].split(" & ") if a.strip()]
    comic = comic_info.details(stream, filename)
    if hasattr(stream, "seek"):
        stream.seek(0)
    if comic.get("series"):
        title = f"{comic['series']} Vol. {comic['volume']}" if comic.get("volume") else comic["series"]
        names = []
    if comic.get("writers"):
        names = [a.strip() for a in comic["writers"].split(" & ") if a.strip()]
    kind = "manga" if PurePath(filename).suffix.lower() in comic_info.COMICS else "book"
    return {"title": title, "authors": names, "year": str(comic.get("year") or inside.get("year") or "")[:4], "kind": kind}


def _add_video(conn: sqlite3.Connection, chosen: dict[str, Any], kind: str, status: str, source, filename: str) -> dict[str, Any]:
    """A film or an episode goes into Collections/Videos, where Plack plays it from: a film in "Title (Year)/", an episode in
    "Show/Season N/". Its entry is the one of that title the library holds, else a new one; episodes of one show share it."""
    import shutil
    from pathlib import PurePath

    from . import api_discover, files_tree

    suffix = PurePath(filename).suffix.lower()
    if suffix not in video.EXTENSIONS:
        raise ValueError("Films and series take a video file: " + ", ".join(e.lstrip(".") for e in video.EXTENSIONS))
    root = video.folder(conn)
    if root is None:
        raise ValueError("This server has no Videos folder")
    name = " ".join(str(chosen.get("title") or "").split())
    year = str(chosen.get("year") or "")[:4]
    d = video.describe(PurePath(filename).name)
    # Named after the title picked, not the file's own spelling, so the video finds its entry ("Mushi-shi S01E01" of Mushishi)
    if d["kind"] == "episode" and kind != "film":
        label = f"{name} S{d['season']:02d}E{d['episode']:02d}" + (f" - {d['title']}" if d["title"] else "")
        target = root / files_tree.safe_name(name) / f"Season {d['season']}" / (files_tree.safe_name(label) + suffix)
    else:
        label = f"{name} ({year})" if year else name
        target = root / files_tree.safe_name(label) / (files_tree.safe_name(label) + suffix)
    if target.exists():
        raise ValueError("That file is already in Videos")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))  # the waiting file moves in whole; a failed move leaves no half file in Videos
    video.scan(conn)
    # the show's entry whatever its kind: an anime Mushishi takes episodes added as a series
    twin = video_library.entry_for({"kind": "episode" if kind != "film" else "film", "show": name, "title": name, "year": year},
                                   video_library._entries(conn))
    if twin:
        return {"uid": twin, "file": target.relative_to(root).as_posix()}
    made = api_discover.add(conn, {**chosen, "status": status})
    return {**made, "file": target.relative_to(root).as_posix()}
