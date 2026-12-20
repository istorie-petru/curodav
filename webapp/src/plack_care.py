"""Plack's Library care, as Sound's: what is missing, author spellings to merge, entries that look doubled, and details
found online. Nothing found online is written until the user ticks it (Review); every change is one run with one Undo
(api_history, kind "library_many"). István 2026-12-17.
"""

from __future__ import annotations

import difflib
import json
import sqlite3
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import api_history, db, media_books, media_metadata, plack_genres

FIND_AT_ONCE = 25  # entries looked up online in one run
REVIEW_KEY = "plack_care_review"
TOOL = "plack-care"
WRITABLE = ("authors", "year", "publisher", "isbn", "summary", "genres", "cover_url")


# ---- runs with one Undo ----
def _many(conn: sqlite3.Connection, uids: list[str]) -> dict[str, Any]:
    return {uid: api_history.SNAPSHOTS["library"](conn, uid) for uid in uids}


def _restore_many(conn: sqlite3.Connection, uids: list[str], snap: dict[str, Any] | None) -> None:
    for uid in uids:
        api_history.RESTORES["library"](conn, uid, (snap or {}).get(uid))


api_history.SNAPSHOTS["library_many"] = _many
api_history.RESTORES["library_many"] = _restore_many


def _run(conn: sqlite3.Connection, summary: str, uids: list[str], change) -> str:
    api_history.ensure_schema(conn)
    before = _many(conn, uids)
    change()
    return api_history.record(conn, tool=TOOL, summary=summary, kind="library_many", key=uids, before=before, after=_many(conn, uids), source="plack")


def history(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    api_history.ensure_schema(conn)
    return [c for c in api_history.list_changes(conn, 200) if c["tool"] in (TOOL, "undo") and c["source"] == "plack"]


def undo(conn: sqlite3.Connection, change_uid: str) -> str:
    return api_history.undo(conn, change_uid, source="plack")


# ---- what is missing ----
def _name(a: dict[str, str]) -> str:
    return " ".join(x for x in (a.get("given", ""), a.get("family", "")) if x)


def missing(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Entries without an author, a year, a cover or genres, with what each lacks."""
    out = []
    for c in db.list_citations(conn):
        lacks = [label for label, gone in (("Author", not c["authors"]), ("Year", not (c.get("year") or "").strip()),
                                           ("Cover", not (c.get("cover_custom") or c.get("cover_fetched"))), ("Genres", not c.get("genres")))
                 if gone and not (label == "Author" and c["type"] in ("film", "tv", "anime"))]
        if lacks:
            out.append({"uid": c["uid"], "title": c["title"], "type": c["type"], "authors": [_name(a) for a in c["authors"]],
                        "year": c.get("year") or "", "genres": c.get("genres") or [], "lacks": lacks})
    return out


# ---- authors spelled more than one way ----
def _fold(name: str) -> str:
    """One key for spellings of the same person: accents, case, dots, and "Family, Given" against "Given Family"."""
    plain = "".join(ch for ch in unicodedata.normalize("NFD", name) if unicodedata.category(ch) != "Mn").lower().replace(".", " ")
    if "," in plain:
        family, _, given = plain.partition(",")
        plain = given + " " + family
    return " ".join(sorted(plain.split()))


def author_groups(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Names that are spellings of one author, each with how many entries use it, most used first."""
    count: dict[str, int] = {}
    for c in db.list_citations(conn):
        for a in c["authors"]:
            n = _name(a)
            if n:
                count[n] = count.get(n, 0) + 1
    groups: dict[str, list[str]] = {}
    for n in count:
        groups.setdefault(_fold(n), []).append(n)
    out = []
    for names in groups.values():
        if len(names) > 1:
            names.sort(key=lambda n: (-count[n], n))
            out.append({"names": [{"name": n, "entries": count[n]} for n in names]})
    return sorted(out, key=lambda g: g["names"][0]["name"])


def merge_authors(conn: sqlite3.Connection, names: list[str], into: str) -> dict[str, Any]:
    """Every entry naming one of `names` names `into` instead (once). One run, one Undo."""
    names = [str(n) for n in names if str(n).strip()]
    into = " ".join(str(into or "").split())
    if not into or not names:
        raise ValueError("Pick the names and the one to keep")
    target = media_metadata.split_name(into)
    uids = [c["uid"] for c in db.list_citations(conn) if any(_name(a) in names for a in c["authors"])]

    def change() -> None:
        for uid in uids:
            c = db.get_citation_raw(conn, uid)
            authors, seen = [], False
            for a in c["authors"]:
                if _name(a) in names or _name(a) == into:
                    if not seen:
                        authors.append(target)
                        seen = True
                else:
                    authors.append(a)
            db.upsert_citation(conn, {**c, "authors": authors})
            media_books.push(conn, uid)

    change_uid = _run(conn, f"Authors merged into {into}", uids, change)
    return {"changed": len(uids), "change": change_uid}


# ---- entries that look doubled ----
def _same_title(t: str) -> str:
    plain = "".join(ch for ch in unicodedata.normalize("NFD", t or "") if unicodedata.category(ch) != "Mn").lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in plain).split())


def duplicates(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Entries of one kind with the same title and a shared author (or none), as groups; volumes of a series are not doubles."""
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for c in db.list_citations(conn):
        key = (c["type"], _same_title(c["title"]), (c.get("volume") or "").strip())
        groups.setdefault(key, []).append(c)
    out = []
    for found in groups.values():
        if len(found) < 2:
            continue
        names = [{_fold(_name(a)) for a in c["authors"]} for c in found]
        if all(n for n in names) and not set.intersection(*names):
            continue
        out.append({"entries": [{"uid": c["uid"], "title": c["title"], "type": c["type"], "year": c.get("year") or "",
                                 "authors": [_name(a) for a in c["authors"]], "status": c.get("status") or "",
                                 "files": len(db.list_editions(conn, c["uid"]))} for c in found]})
    return out


# ---- details found online, kept for review ----
def _best(c: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any] | None:
    want = _same_title(c["title"])
    scored = [(difflib.SequenceMatcher(None, want, _same_title(r.get("title", ""))).ratio(), r) for r in results]
    scored = [s for s in scored if s[0] >= 0.85]
    return max(scored, key=lambda s: s[0])[1] if scored else None


def find(conn: sqlite3.Connection, uids: list[str]) -> dict[str, Any]:
    """Looks the entries up with the sources Find details uses; for each, the empty details a sure match would fill.
    Nothing is written: the proposals are kept for Review."""
    uids = [u for u in dict.fromkeys(uids)][:FIND_AT_ONCE]
    key, off = db.tmdb_key(conn), db.sources_off(conn)
    entries = [c for c in (db.get_citation(conn, u) for u in uids) if c]
    known = plack_genres.genre_list(conn)

    def one(c: dict[str, Any]) -> list[dict[str, Any]] | None:
        q = c["title"] + (" " + _name(c["authors"][0]) if c["authors"] and c["type"] == "book" else "")
        try:
            return media_metadata.search(c["type"], q, key, off)
        except media_metadata.LookupError_:
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(one, entries))
    proposals, failed = [], 0
    for c, results in zip(entries, answers):
        if results is None:
            failed += 1
            continue
        hit = _best(c, results)
        if hit is None:
            continue
        fields: dict[str, Any] = {}
        if not c["authors"] and hit.get("authors"):
            fields["authors"] = [_name(a) if isinstance(a, dict) else str(a) for a in hit["authors"]][:4]
        for name in ("year", "publisher", "isbn", "summary"):
            if not (c.get(name) or "").strip() and (hit.get(name) or "").strip():
                fields[name] = hit[name]
        if not c.get("genres"):
            genres = plack_genres.from_tags(list(hit.get("genres") or []) + list(c.get("keywords") or []), known)
            if genres:
                fields["genres"] = genres
        if not (c.get("cover_custom") or c.get("cover_fetched")) and hit.get("cover_url"):
            fields["cover_url"] = hit["cover_url"]
        if fields:
            proposals.append({"uid": c["uid"], "title": c["title"], "source": hit.get("provider", ""), "match": hit.get("title", ""), "fields": fields})
    kept = review(conn)
    kept = [p for p in kept if p["uid"] not in {x["uid"] for x in proposals}] + proposals
    db.set_app_meta(conn, REVIEW_KEY, json.dumps(kept, ensure_ascii=False))
    return {"found": len(proposals), "looked": len(entries), "failed": failed}


def suggest_genres(conn: sqlite3.Connection, uids: list[str]) -> dict[str, Any]:
    """Genres read from the entries' keywords, kept for Review like a lookup's."""
    known = plack_genres.genre_list(conn)
    proposals = []
    for c in (db.get_citation_raw(conn, u) for u in uids):
        if c and not c.get("genres"):
            genres = plack_genres.from_tags(c.get("keywords") or [], known)
            if genres:
                proposals.append({"uid": c["uid"], "title": c["title"], "source": "keywords", "match": "", "fields": {"genres": genres}})
    kept = [p for p in review(conn) if p["uid"] not in {x["uid"] for x in proposals}] + proposals
    db.set_app_meta(conn, REVIEW_KEY, json.dumps(kept, ensure_ascii=False))
    return {"found": len(proposals), "looked": len(uids), "failed": 0}


def review(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    try:
        kept = json.loads(db.get_app_meta(conn, REVIEW_KEY) or "[]")
    except ValueError:
        kept = []
    return [p for p in kept if isinstance(p, dict) and db.get_citation_raw(conn, p.get("uid", "")) is not None]


def _filled(entry: dict[str, Any], name: str) -> bool:
    if name == "cover_url":
        return bool(entry.get("cover_custom") or entry.get("cover_fetched"))
    value = entry.get(name)
    return bool(value.strip() if isinstance(value, str) else value)


def apply(conn: sqlite3.Connection, picks: list[dict[str, Any]]) -> dict[str, Any]:
    """Writes the ticked proposals ({uid, fields: [names]}): only what is still empty, one run with one Undo. Applied and
    dismissed ones leave Review."""
    kept = {p["uid"]: p for p in review(conn)}
    chosen = [(kept[p["uid"]], [f for f in p.get("fields") or [] if f in WRITABLE]) for p in picks if p.get("uid") in kept]
    uids = [p["uid"] for p, names in chosen if names]

    def change() -> None:
        from . import api_library

        for p, names in chosen:
            now = db.get_citation(conn, p["uid"])
            if now is None:
                continue
            values = {n: p["fields"][n] for n in names if n in p["fields"] and not _filled(now, n)}  # typed since Find: kept
            entry = {k: v for k, v in values.items() if k in ("authors", "year", "publisher", "isbn", "summary")}
            if "authors" in entry:
                entry["authors"] = [a if isinstance(a, dict) else media_metadata.split_name(str(a)) for a in entry["authors"]]
            if entry:
                api_library.save_entry(conn, entry=entry, uid=p["uid"], allow_duplicate=True)
            if "genres" in values:
                db.set_citation_genres(conn, p["uid"], plack_genres.clean(conn, values["genres"]))
            if "cover_url" in values and db.auto_covers(conn):
                data = media_metadata.download_cover(str(values["cover_url"]))
                if data:
                    db.set_cover(conn, p["uid"], data, "fetched")

    change_uid = _run(conn, (f"Details from the sources for {len(uids)} entries" if len(uids) != 1 else "Details from the sources for 1 entry"), uids, change) if uids else ""
    done = {p["uid"] for p, _ in chosen}
    db.set_app_meta(conn, REVIEW_KEY, json.dumps([p for p in kept.values() if p["uid"] not in done], ensure_ascii=False))
    return {"applied": len(uids), "change": change_uid}


def dismiss(conn: sqlite3.Connection, uids: list[str]) -> dict[str, Any]:
    kept = [p for p in review(conn) if p["uid"] not in set(uids)]
    db.set_app_meta(conn, REVIEW_KEY, json.dumps(kept, ensure_ascii=False))
    return {"left": len(kept)}


# ---- files (István 2026-12-17, plan step 9): the books in Collections/Books beside the entries ----
def _store(conn: sqlite3.Connection):
    """The plain-folder book store, or None (no Books folder, or a Calibre library, which keeps its own folders)."""
    from . import book_store

    lib = media_books.library(conn)
    return lib if isinstance(lib, book_store.Store) else None


def files(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Three lists in one: books with no entry ("new"), entries whose book is gone or empty ("gone"), and books whose folder is
    not the `Author/Title` their details give ("moved"; a folder the user moved stays unless they tidy it here)."""
    from . import book_store

    lib = _store(conn)
    if lib is None:
        return []
    books = {b["uuid"]: b for b in lib.books()}
    linked: dict[str, dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for c in db.list_citations(conn):
        for e in db.list_editions(conn, c["uid"]):
            if not e.get("calibre_uuid"):
                continue
            b = books.get(e["calibre_uuid"])
            linked[e["calibre_uuid"]] = c
            if b is None or not b["formats"] or not (lib.folder / b["path"]).is_dir():
                out.append({"kind": "gone", "uid": c["uid"], "book": e["calibre_uuid"], "edition": e["uid"], "title": c["title"],
                            "authors": [_name(a) for a in c["authors"]], "path": b["path"] if b else ""})
    for uuid, b in books.items():
        if uuid not in linked:
            out.append({"kind": "new", "uid": "", "book": uuid, "title": b["title"], "authors": b["authors"], "path": b["path"]})
            continue
        want = book_store.plain_path(b["title"], b["authors"])
        if b["formats"] and b["path"] != want and not b["path"].startswith(want + " ("):
            out.append({"kind": "moved", "uid": linked[uuid]["uid"], "book": uuid, "title": b["title"], "authors": b["authors"],
                        "path": b["path"], "want": want})
    return out


def add_unlisted(conn: sqlite3.Connection) -> dict[str, Any]:
    """Books with no entry get one, in the background (the same import as Settings > Web apps > Plack)."""
    media_books.pull_soon(conn, force=True)
    return {"started": True}


def _paths(conn: sqlite3.Connection, uuids: list[str]) -> dict[str, str]:
    out = {}
    for uuid in uuids:
        row = conn.execute("SELECT path FROM book_store WHERE uuid = ?", (uuid,)).fetchone()
        if row:
            out[uuid] = row[0]
    return out


def _put_paths(conn: sqlite3.Connection, uuids: list[str], snap: dict[str, str] | None) -> None:
    """Moves each book's folder to the path the snapshot names; a folder taken by something else is left where it is."""
    import shutil

    from . import book_store, files_tree

    lib = _store(conn)
    if lib is None:
        return
    now = _paths(conn, uuids)
    for uuid, path in (snap or {}).items():
        old = now.get(uuid)
        if not old or old == path:
            continue
        source, target = lib.folder / old, lib.folder / path
        if not source.is_dir() or target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        book_store._prune(lib.folder, source.parent)
        conn.execute("UPDATE book_store SET path = ? WHERE uuid = ?", (path, uuid))
    conn.commit()
    files_tree.kick(conn)


api_history.SNAPSHOTS["plack_folders"] = _paths
api_history.RESTORES["plack_folders"] = _put_paths


def tidy_folders(conn: sqlite3.Connection, uuids: list[str]) -> dict[str, Any]:
    """Moves the picked books to the `Author/Title` folder their details give, as one run with one Undo."""
    from . import book_store

    lib = _store(conn)
    if lib is None:
        raise ValueError("Books are not kept in Collections/Books on this server")
    wanted = {}
    for uuid in dict.fromkeys(uuids):
        b = lib.book(uuid)
        if b is not None:
            wanted[uuid] = lib.free_path(book_store.plain_path(b["title"], b["authors"]), b["path"])
    keys = list(wanted)
    if not keys:
        return {"moved": 0, "change": ""}
    api_history.ensure_schema(conn)
    before = _paths(conn, keys)
    _put_paths(conn, keys, wanted)
    after = _paths(conn, keys)
    moved = sum(1 for k in keys if before.get(k) != after.get(k))
    change = api_history.record(conn, tool=TOOL, summary=f"{moved} book folder{'s' if moved != 1 else ''} named after their details",
                                kind="plack_folders", key=keys, before=before, after=after, source="plack") if moved else ""
    return {"moved": moved, "change": change}


def forget_gone(conn: sqlite3.Connection, editions: list[str]) -> dict[str, Any]:
    """Entries whose book is gone keep their details and become Cited works: the edition forgets the book, and the store's
    record of it (with no files left) goes. Nothing on disk is touched."""
    lib = _store(conn)
    done = 0
    for uid in dict.fromkeys(editions):
        e = db.get_edition(conn, uid)
        if not e or not e.get("calibre_uuid"):
            continue
        b = lib.book(e["calibre_uuid"]) if lib is not None else None
        if b is not None and b["formats"] and (lib.folder / b["path"]).is_dir():
            continue  # its file is there after all
        if lib is not None and b is not None:
            conn.execute("DELETE FROM book_store_files WHERE uuid = ?", (e["calibre_uuid"],))
            conn.execute("DELETE FROM book_store WHERE uuid = ?", (e["calibre_uuid"],))
        db.set_edition_calibre(conn, uid, "", "")
        done += 1
    conn.commit()
    return {"forgotten": done}
