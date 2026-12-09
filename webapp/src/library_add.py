"""The "Add to the library" window: one search over the user's own library and the online sources, and the entry made from the
answer chosen there, with its cover, its details and a dropped file.

Feature document: curodav-notes/documentation/features/library-entries.md
"""

from __future__ import annotations

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from typing import Any, BinaryIO

from . import db, media, media_books, media_metadata

KINDS = [("", "All"), ("book", "Books"), ("film", "Films"), ("tv", "Series"), ("game", "Games"), ("article-journal", "Articles")]
KIND_TYPES = {"book": ("book", "manga", "chapter"), "film": ("film",), "tv": ("tv", "anime"), "game": ("game",),
              "article-journal": ("article-journal", "conference-paper", "report", "thesis", "webpage")}
_ALL = ("book", "film", "tv")
_URL = re.compile(r"^https?://\S+$", re.I)
_ISBN = re.compile(r"^(97[89])?\d{9}[\dX]$", re.I)
_DOI = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/)?(10\.\d{4,9}/\S+)$", re.I)
_OWN_LIMIT = 5
_JOINED = "SELECT DISTINCT c.uid FROM citations c LEFT JOIN citation_editions e ON e.citation_uid = c.uid WHERE "
_BY_ISBN = _JOINED + "replace(replace(upper(e.isbn), '-', ''), ' ', '') = ? OR replace(replace(upper(c.isbn), '-', ''), ' ', '') = ? LIMIT ?"
_BY_DOI = _JOINED + "lower(e.doi) = ? OR lower(c.doi) = ? LIMIT ?"
_BY_URL = _JOINED + "e.url = ? OR c.url = ? LIMIT ?"


def _bare_isbn(q: str) -> str:
    bare = re.sub(r"[\s-]", "", q)
    return bare.upper() if _ISBN.match(bare) else ""


def _doi(q: str) -> str:
    m = _DOI.match(q.strip())
    return m.group(1) if m else ""


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _own_row(conn: sqlite3.Connection, c: dict[str, Any]) -> dict[str, Any]:
    kind = db.kind_of(conn, c.get("type") or "book")
    return {"uid": c["uid"], "title": c["title"], "authors": c.get("authors") or [], "year": c.get("year") or "", "kind": kind.name,
            "icon": kind.icon, "cover": db.cover_url(c), "url": f"/library/{c['uid']}"}


def own(conn: sqlite3.Connection, q: str, kind: str = "") -> list[dict[str, Any]]:
    """The user's own entries that match: by ISBN, DOI or link when the text is one, else by title and author."""
    q = " ".join((q or "").split())
    if not q:
        return []
    isbn, doi = _bare_isbn(q), _doi(q)
    if isbn or doi or _URL.match(q):
        sql, value = (_BY_ISBN, isbn) if isbn else (_BY_DOI, doi.lower()) if doi else (_BY_URL, q)
        uids = [r[0] for r in conn.execute(sql, (value, value, _OWN_LIMIT)).fetchall()]
        found = [c for c in (db.get_citation(conn, u) for u in uids) if c]
    else:
        found = db.page_citations(conn, q=q, types=list(KIND_TYPES[kind]) if kind in KIND_TYPES else None, limit=_OWN_LIMIT)["items"]
    if kind in KIND_TYPES:
        found = [c for c in found if (c.get("type") or "book") in KIND_TYPES[kind]]
    return [_own_row(conn, c) for c in found[:_OWN_LIMIT]]


def online(conn: sqlite3.Connection, q: str, kind: str = "") -> dict[str, Any]:
    """The online sources' answers for the kind (All asks books, films and series at once, taking their answers in turn)."""
    q = " ".join((q or "").split())
    if not q or kind == "game" or (_URL.match(q) and not _doi(q)):
        return {"results": [], "errors": [], "hint": ""}
    if _doi(q):
        kinds = ["article-journal"]
    elif _bare_isbn(q):
        kinds = ["book"]
    else:
        kinds = [kind] if kind else list(_ALL)
    tmdb, off, google = db.tmdb_key(conn), db.sources_off(conn), db.google_books_key(conn)

    def ask(k: str):
        try:
            return media_metadata.search(k, q, tmdb, off, google), ""
        except media_metadata.LookupError_:
            return [], media_metadata.PROVIDERS.get(media_metadata.provider_for(k, tmdb, off), k)

    with ThreadPoolExecutor(max_workers=len(kinds)) as pool:
        answers = list(pool.map(ask, kinds))
    lists = [found[: (8 if len(kinds) == 1 else 4)] for found, _ in answers]
    results = [r for turn in zip(*[lst + [None] * (max(map(len, lists), default=0) - len(lst)) for lst in lists]) for r in turn if r]
    for r in results:
        r["kind"] = media.kind_for(r.get("type") or "book").name
        r["source"] = media_metadata.PROVIDERS.get(r.get("provider") or "", "")
    hint = "Films are found online with a TMDB key, set in Settings, Library" if "film" in kinds and not results and media_metadata.provider_for("film", tmdb, off) != "tmdb" else ""
    return {"results": results, "errors": [e for _, e in answers if e], "hint": hint}


def search(conn: sqlite3.Connection, q: str, kind: str = "") -> dict[str, Any]:
    """Both lists for the window; an online answer the library already holds (same ISBN, or same title and year) is left out."""
    mine = own(conn, q, kind)
    found = online(conn, q, kind)
    held = {(_norm(m["title"]), str(m["year"])[:4]) for m in mine}
    found["results"] = [r for r in found["results"] if (_norm(r["title"]), str(r.get("year") or "")[:4]) not in held
                        and not (r.get("isbn") and db.find_duplicate(conn, {"isbn": r["isbn"], "title": ""}))]
    return {"own": mine, **found}


def _type_for(chosen: dict[str, Any], kind: str, filename: str) -> str:
    if chosen.get("type") in dict(db.CITATION_TYPES):
        return chosen["type"]
    if filename:
        from . import comic_info
        from pathlib import PurePath

        return "manga" if PurePath(filename).suffix.lower() in comic_info.COMICS else "book"
    if _URL.match(chosen.get("title") or "") and not kind:
        return "webpage"
    return kind or "book"


def create(conn: sqlite3.Connection, chosen: dict[str, Any], kind: str = "", space: str = "", stream: BinaryIO | None = None,
           filename: str = "") -> tuple[str, str]:
    """Makes the entry from an online answer, or from the typed text alone, and files a dropped file in its edition.
    Returns (uid, "") or ("", why not)."""
    title = " ".join(str(chosen.get("title") or "").split())[:500]
    if not title:
        return "", "The entry needs a title"
    type_ = _type_for(chosen, kind, filename)
    k = db.kind_of(conn, type_)
    if filename and not k.uploads:
        return "", f"{k.name} entries keep a link, not a file"
    link = title if _URL.match(title) else ""
    row: dict[str, Any] = {"type": type_, "title": title, "authors": [a for a in chosen.get("authors") or [] if isinstance(a, dict)],
                           "year": str(chosen.get("year") or "")[:10], "space": space}
    for key in ("subtitle", "container_title", "volume", "issue", "pages", "summary", "doi"):
        if chosen.get(key):
            row[key] = str(chosen[key]).strip()
    if link or (k.screen and chosen.get("url")) or (chosen.get("url") and not chosen.get("isbn") and not filename):
        row["url"] = link or str(chosen.get("url")).strip()
    uid = db.upsert_citation(conn, row)
    if not k.screen and (chosen.get("publisher") or chosen.get("isbn") or filename):
        edition = db.save_edition(conn, uid, {"publisher": str(chosen.get("publisher") or ""), "isbn": str(chosen.get("isbn") or "")})
        if filename and stream is not None:
            error = media_books.store_file(conn, edition, stream, filename) if media_books.uses_calibre(conn, type_) else db.set_edition_file(conn, edition, stream, filename)
            if error:
                media_books.delete_work(conn, uid)
                db.delete_citation(conn, uid)
                return "", error
    if chosen.get("provider") or chosen.get("cover_url"):
        from .routers import media as media_router

        media_router.apply_found(conn, uid, {"provider": chosen.get("provider") or "", "id": str(chosen.get("id") or ""),
                                             "cover_url": chosen.get("cover_url") or "", "total": str(chosen.get("total") or "")})
    media_books.push(conn, uid)
    return uid, ""
