"""Finding something new to add from the phone: browse lists and search from the lookup sources, and adding a result.

Feature document: curodav-notes: documentation/features/api-and-mcp.md

The sources are the ones Find details uses, and a source switched off in Settings, Library stays unasked. Browse lists are kept
in memory for an hour. Adding goes by the same rules as the library window.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, Callable

from . import api_library, db, log, media, media_metadata, plack_genres
from .db import media as media_db
from .api_write import EditError

KINDS = ("anime", "manga", "book", "tv", "film")
KEPT_FOR = 3600
SHOWN = 18
GENRES = ("Action", "Adventure", "Comedy", "Drama", "Fantasy", "Horror", "Mystery", "Romance", "Sci-Fi", "Slice of Life", "Sports", "Thriller")
_kept: dict[tuple[Any, ...], tuple[float, list[dict[str, Any]]]] = {}

_MEDIA = """id siteUrl title { romaji english } startDate { year } episodes chapters genres description(asHtml: false)
  coverImage { extraLarge large } studios(isMain: true) { nodes { name } }"""


def _anilist_item(m: dict[str, Any], kind: str) -> dict[str, Any]:
    title = m.get("title") or {}
    cover = m.get("coverImage") or {}
    found = media_metadata._candidate(
        provider="anilist", id=str(m.get("id", "")), type=kind, title=title.get("english") or title.get("romaji") or "",
        publisher=", ".join(n["name"] for n in (m.get("studios") or {}).get("nodes", [])), year=str((m.get("startDate") or {}).get("year") or ""),
        total=(m.get("chapters") if kind == "manga" else m.get("episodes")) or 0, url=m.get("siteUrl", ""),
        summary=media_metadata._text(m.get("description")), cover_url=cover.get("extraLarge") or cover.get("large") or "")
    found["genres"] = list(m.get("genres") or [])[:5]
    return found


def _anilist_lists(kind: str, genre: str, year: int) -> list[tuple[str, str, list[dict[str, Any]]]]:
    today = date.today()
    season = ("WINTER", "SPRING", "SUMMER", "FALL")[(today.month - 1) // 3]
    kind_arg = "MANGA" if kind == "manga" else "ANIME"
    extra = (f', genre: "{genre}"' if genre else "") + (f", startDate_greater: {year - 1}1231, startDate_lesser: {year + 1}0101" if year else "")
    wanted = [("trending", "Trending now", "sort: TRENDING_DESC")]
    if genre or year:
        wanted = [("popular", "Most popular", "sort: POPULARITY_DESC"), ("top", "Highest rated", "sort: SCORE_DESC")]
    elif kind == "anime":
        wanted += [("season", "Popular this season", f"sort: POPULARITY_DESC, season: {season}, seasonYear: {today.year}"),
                   ("top", "All-time favourites", "sort: SCORE_DESC")]
    else:
        wanted += [("popular", "Most popular", "sort: POPULARITY_DESC"), ("top", "All-time favourites", "sort: SCORE_DESC")]
    query = "query {" + " ".join(
        f"{key}: Page(perPage: {SHOWN}) {{ media(type: {kind_arg}, isAdult: false, {args}{extra}) {{ {_MEDIA} }} }}" for key, _, args in wanted) + "}"
    data = media_metadata._json("https://graphql.anilist.co", json.dumps({"query": query}).encode(), {"Content-Type": "application/json"})
    pages = data.get("data") or {}
    return [(key, title, [_anilist_item(m, kind) for m in (pages.get(key) or {}).get("media", [])]) for key, title, _ in wanted]


def _books(period: str) -> list[dict[str, Any]]:
    data = media_metadata._json(f"https://openlibrary.org/trending/{period}.json?limit={SHOWN}")
    out = []
    for d in data.get("works", [])[:SHOWN]:
        out.append(media_metadata._candidate(
            provider="openlibrary", id=d.get("key", ""), type="book", title=d.get("title", ""),
            authors=[media_metadata.split_name(a) for a in d.get("author_name", [])[:4]], year=str(d.get("first_publish_year") or ""),
            cover_url=f"https://covers.openlibrary.org/b/id/{d['cover_i']}-L.jpg" if d.get("cover_i") else ""))
    return out


def _book_lists() -> list[tuple[str, str, list[dict[str, Any]]]]:
    """Open Library works each list out as it is asked and can be slow: one that does not answer is left out."""
    out = []
    failed = None
    for period, title in (("daily", "Trending today"), ("weekly", "Trending this week"), ("yearly", "Trending this year")):
        try:
            out.append((period, title, _books(period)))
        except media_metadata.LookupError_ as exc:
            failed = exc
    if not out and failed:
        raise failed
    return out


def _shows() -> list[tuple[str, str, list[dict[str, Any]]]]:
    shows = media_metadata._json("https://api.tvmaze.com/shows?page=0")

    def item(s: dict[str, Any]) -> dict[str, Any]:
        network = (s.get("network") or s.get("webChannel") or {}).get("name", "")
        found = media_metadata._candidate(
            provider="tvmaze", id=str(s.get("id", "")), type="tv", title=s.get("name", ""), year=(s.get("premiered") or "")[:4], publisher=network,
            url=s.get("url", ""), summary=media_metadata._text(s.get("summary")), cover_url=(s.get("image") or {}).get("original") or "")
        found["genres"] = list(s.get("genres") or [])[:5]
        return found

    shows = [s for s in shows if isinstance(s, dict)] if isinstance(shows, list) else []
    popular = sorted(shows, key=lambda s: s.get("weight") or 0, reverse=True)[:SHOWN]
    rated = sorted(shows, key=lambda s: (s.get("rating") or {}).get("average") or 0, reverse=True)[:SHOWN]
    return [("popular", "Popular", [item(s) for s in popular]), ("top", "Highest rated", [item(s) for s in rated])]


def _films(key: str) -> list[tuple[str, str, list[dict[str, Any]]]]:
    out = []
    for name, title, path in (("trending", "Trending now", "trending/movie/week"), ("popular", "Popular", "movie/popular"), ("top", "Highest rated", "movie/top_rated")):
        data = media_metadata._json(f"https://api.themoviedb.org/3/{path}?" + urllib.parse.urlencode({"api_key": key}))
        out.append((name, title, [media_metadata._candidate(
            provider="tmdb", id=str(m.get("id", "")), type="film", title=m.get("title", ""), year=(m.get("release_date") or "")[:4],
            summary=m.get("overview", ""), url=f"https://www.themoviedb.org/movie/{m.get('id')}",
            cover_url=f"https://image.tmdb.org/t/p/w780{m['poster_path']}" if m.get("poster_path") else "") for m in data.get("results", [])[:SHOWN]]))
    return out


def _check(kind: str) -> None:
    if kind not in KINDS:
        raise EditError("invalid", f"kind must be one of {', '.join(KINDS)}")


def _held(key: tuple[Any, ...], make: Callable[[], Any]) -> Any:
    found = _kept.get(key)
    if found and time.monotonic() - found[0] < KEPT_FOR:
        return found[1]
    made = make()
    if len(_kept) > 60:
        _kept.clear()
    _kept[key] = (time.monotonic(), made)
    return made


def _lists(kind: str, key: str, genre: str = "", year: int = 0) -> list[tuple[str, str, list[dict[str, Any]]]]:
    """A kind's browse lists, kept in memory for an hour. Asks no database, so it can run beside the other kinds."""
    if kind in ("anime", "manga"):
        return _held((kind, genre, year), lambda: _anilist_lists(kind, genre, year))
    if kind == "tv":
        return _held((kind,), _shows)
    if kind == "film":
        return _held((kind, key), lambda: _films(key))
    return _held((kind,), _book_lists)


def _marked(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each result with the uid of the entry the library already holds for it, "" when it holds none."""
    out = []
    for item in items:
        twin = db.find_duplicate(conn, {"type": item["type"], "title": item["title"], "year": item["year"], "authors": item["authors"],
                                        "isbn": item["isbn"], "doi": "", "container_title": ""}, "")
        out.append({**item, "in_library": twin["uid"] if twin else ""})
    return out


def browse(conn: sqlite3.Connection, kind: str, genre: str = "", year: int = 0) -> dict[str, Any]:
    """The lists to look through for a kind. `note` says why there are none; genre and year narrow anime and manga."""
    _check(kind)
    if genre and genre not in GENRES:
        raise EditError("invalid", "unknown genre")
    year = year if kind in ("anime", "manga") and 1900 <= year <= 2100 else 0
    genre = genre if kind in ("anime", "manga") else ""
    key, off = db.tmdb_key(conn), db.sources_off(conn)
    source = media_metadata.provider_for(kind, key, off)
    answer: dict[str, Any] = {"sections": [], "note": "", "genres": list(GENRES) if kind in ("anime", "manga") else []}
    if not source or source in off:
        return {**answer, "note": "The source for this kind is switched off in Settings, Library."}
    if kind == "film" and source != "tmdb":
        return {**answer, "note": "Add a TMDB key in Settings, Library to browse films. Search works without it."}
    try:
        lists = _lists(kind, key, genre, year)
    except media_metadata.LookupError_:
        return {**answer, "note": f"{media_metadata.PROVIDERS[source]} could not be reached. Try again in a moment."}
    answer["sections"] = [{"key": k, "title": t, "items": _marked(conn, items)} for k, t, items in lists if items]
    return answer


def search(conn: sqlite3.Connection, kind: str, q: str) -> dict[str, Any]:
    _check(kind)
    key, off = db.tmdb_key(conn), db.sources_off(conn)
    try:
        results = media_metadata.search(kind, q, key, off)
    except media_metadata.LookupError_:
        return {"items": [], "note": "The source could not be reached. Try again in a moment."}
    return {"items": _marked(conn, [{**r, "type": r["type"] or kind} for r in results]), "note": ""}


NAMES = {"book": "Books", "manga": "Manga", "anime": "Anime", "tv": "Series", "film": "Films"}


def search_many(conn: sqlite3.Connection, kinds: list[str], q: str) -> dict[str, Any]:
    """One search over several kinds at once (Plack's Search with no kind picked), each source asked side by side.
    Answers a section per kind that found something, in the order asked; `failed` the kinds whose source did not answer."""
    for kind in kinds:
        _check(kind)
    key, off = db.tmdb_key(conn), db.sources_off(conn)

    def one(kind: str) -> list[dict[str, Any]] | None:
        try:
            return media_metadata.search(kind, q, key, off)
        except media_metadata.LookupError_:
            return None

    with ThreadPoolExecutor(max_workers=len(kinds) or 1) as pool:
        answers = list(pool.map(one, kinds))
    sections, failed = [], []
    for kind, results in zip(kinds, answers):
        if results is None:
            failed.append(kind)
        elif results:
            sections.append({"key": kind, "title": NAMES[kind], "items": _marked(conn, [{**r, "type": r["type"] or kind} for r in results])})
    return {"sections": sections, "failed": failed}


_starter_lock = threading.Lock()
def by_author(conn: sqlite3.Connection, name: str) -> dict[str, Any]:
    """An author page's "More by them": their best-known works from Open Library, each marked when the library holds it."""
    name = " ".join((name or "").split())[:120]
    if not name:
        raise EditError("invalid", "an author's name is needed")
    if "openlibrary" in db.sources_off(conn):
        return {"items": [], "note": "Open Library is switched off in Settings, Library."}

    def ask() -> list[dict[str, Any]]:
        params = {"author": name, "limit": "24", "sort": "editions", "fields": "key,title,author_name,first_publish_year,cover_i,subject"}
        data = media_metadata._json("https://openlibrary.org/search.json?" + urllib.parse.urlencode(params))
        out = []
        for d in data.get("docs", [])[:24]:
            found = media_metadata._candidate(
                provider="openlibrary", id=d.get("key", ""), type="book", title=d.get("title", ""),
                authors=[media_metadata.split_name(a) for a in d.get("author_name", [])[:4]], year=str(d.get("first_publish_year") or ""),
                cover_url=f"https://covers.openlibrary.org/b/id/{d['cover_i']}-L.jpg" if d.get("cover_i") else "")
            found["genres"] = [str(x) for x in (d.get("subject") or [])[:12]]
            out.append(found)
        return out

    try:
        items = _held(("author", name.lower()), ask)
    except media_metadata.LookupError_:
        return {"items": [], "note": "Open Library could not be reached. Try again in a moment."}
    return {"items": _marked(conn, items), "note": ""}


STARTER_SHOWN = 12
STARTER_FRESH = 12 * 3600  # older starter shelves are still shown at once, and fetched again behind them


def starter_file(db_path: Path) -> Path:
    """Plack's starter shelves, kept beside the database so Search is never empty, even right after a restart."""
    return Path(db_path).parent / "plack_starter.json"


def _starter_read(path: Path) -> dict[str, Any] | None:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        return kept if isinstance(kept, dict) and isinstance(kept.get("sections"), list) else None
    except (OSError, ValueError):
        return None


def starter_refresh(conn: sqlite3.Connection, path: Path) -> dict[str, Any]:
    """Asks every source for its first list side by side and keeps a dozen of each kind. A kind whose source is off or does
    not answer keeps what the file held for it before; nothing is written when no source answered at all."""
    with _starter_lock:
        return _starter_make(conn, path)


def _starter_make(conn: sqlite3.Connection, path: Path) -> dict[str, Any]:
    key, off = db.tmdb_key(conn), db.sources_off(conn)
    before = {s.get("key"): s for s in (_starter_read(path) or {}).get("sections", [])}

    def one(kind: str) -> tuple[str, list[dict[str, Any]]] | None:
        source = media_metadata.provider_for(kind, key, off)
        if not source or source in off or (kind == "film" and source != "tmdb"):
            return None
        try:
            lists = _lists(kind, key)
        except media_metadata.LookupError_:
            return None
        return next(((title, items[:STARTER_SHOWN]) for _, title, items in lists if items), None)

    with ThreadPoolExecutor(max_workers=len(NAMES)) as pool:
        answers = list(pool.map(one, NAMES))
    sections, fresh = [], 0
    for kind, got in zip(NAMES, answers):
        if got:
            fresh += 1
            sections.append({"key": kind, "title": NAMES[kind], "list": got[0], "items": got[1]})
        elif kind in before and (media_metadata.provider_for(kind, key, off) not in ("", *off)):
            sections.append(before[kind])
    made = {"at": time.time(), "sections": sections}
    if fresh:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_suffix(".part")
            part.write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
            part.replace(path)
        except OSError as exc:
            log.get_logger(__name__).warning("Plack starter shelves not kept: %s", exc)
    return made


def starter(conn: sqlite3.Connection, path: Path) -> dict[str, Any]:
    """The shelves Search shows before anything is typed: a few trending books, manga, anime, series and films. Answers what
    the file keeps at once; `stale` says it should be fetched again behind the page. With no file yet it is made now."""
    kept = _starter_read(path)
    if kept is None:
        kept, stale = starter_refresh(conn, path), False
    else:
        stale = time.time() - float(kept.get("at") or 0) > STARTER_FRESH
    off = db.sources_off(conn)
    key = db.tmdb_key(conn)
    sections = [{**s, "items": _marked(conn, s["items"])} for s in kept["sections"]
                if s.get("key") in NAMES and media_metadata.provider_for(s["key"], key, off) not in ("", *off) and s.get("items")]
    note = "" if sections else "The sources could not be reached. Try again in a moment."
    return {"sections": sections, "stale": stale, "note": note}


def covers_folder(db_path: Path) -> Path:
    """Where browse and search pictures are kept: beside the database, outside the backups and the synced folders."""
    return Path(db_path).parent / "browse_covers"


COVERS_KEPT = 3000  # browse and search pictures kept on the server; the oldest go first


def cover(url: str, cache: Path | None = None) -> bytes:
    """A result's picture, fetched by the server so the phone talks to no one else. With `cache` (a folder) a picture is
    fetched once: scrolling the same lists again asked the picture host for every cover each time."""
    kept = cache / (hashlib.sha1(url.encode()).hexdigest() + ".webp") if cache is not None else None
    if kept is not None:
        try:
            return kept.read_bytes()
        except OSError:
            pass
    data = media_metadata.download_cover(url, thumbnail=True)
    if data is None:
        raise EditError("not_found", "No picture")
    if kept is not None:
        _keep(kept, data)
    return data


def _keep(path: Path, data: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(data)
        part.replace(path)
        files = list(path.parent.glob("*.webp"))
        if len(files) > COVERS_KEPT:
            for old in sorted(files, key=lambda f: f.stat().st_mtime)[: len(files) - COVERS_KEPT]:
                old.unlink(missing_ok=True)
    except OSError:
        pass


def add(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """Body: a search or browse result (or at least {"type", "title"}), with "status" and "stars" (1 to 5) or "rating" if wanted."""
    kind = str(body.get("type") or "")
    _check(kind)
    entry = {"type": kind, "title": str(body.get("title") or "").strip(), "keywords": [str(g) for g in (body.get("genres") or [])][:8]}
    for name in ("authors", "year", "publisher", "isbn", "url", "summary"):
        if body.get(name):
            entry[name] = body[name]
    saved = api_library.save_entry(conn, entry=entry)["uid"]
    provider, source_id = str(body.get("provider") or ""), str(body.get("id") or "")
    if provider and source_id:
        db.set_tracking(conn, saved, {"external_json": json.dumps({provider: source_id})})
    total = media.parse_count(body.get("total"))
    if kind == "tv" and provider == "tvmaze" and not total:
        total = media_metadata.tvmaze_episode_count(source_id)
    genres = plack_genres.from_tags([str(g) for g in body.get("genres") or []], plack_genres.genre_list(conn))
    if genres:
        db.set_citation_genres(conn, saved, genres)
    status = str(body.get("status") or "")
    stars = body.get("stars")  # one to five, whatever scale the library rates in
    rating = media.to_scale(media.from_scale(stars, "stars5"), media_db.rating_scale(conn)) if stars else body.get("rating")
    if status or rating or total:
        api_library.set_tracking(conn, uid=saved, status=status or None, rating=rating or None, progress_total=total or None)
    if body.get("cover_url") and db.auto_covers(conn):
        data = media_metadata.download_cover(str(body["cover_url"]))
        if data:
            db.set_cover(conn, saved, data, "fetched")
    return {"uid": saved}
