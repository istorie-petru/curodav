"""Plack's Library care, as Sound's: what is missing, author spellings to merge, entries that look doubled, and details
found online. Nothing found online is written until the user ticks it (Review); every change is one run with one Undo
(api_history, kind "library_many"). István 2026-12-17.
"""

from __future__ import annotations

import difflib
import json
import re
import sqlite3
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import api_history, db, media_books, media_metadata, plack_genres
from .log import get_logger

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
    out, locked = [], own(conn)
    for c in db.list_citations(conn):
        lacks = [label for label, gone in (("Author", not c["authors"]), ("Year", not (c.get("year") or "").strip()),
                                           ("Cover", not (c.get("cover_custom") or c.get("cover_fetched"))), ("Genres", not c.get("genres")))
                 if gone and not (label == "Author" and c["type"] in ("film", "tv", "anime"))]
        if lacks:
            out.append({"uid": c["uid"], "title": c["title"], "type": c["type"], "authors": [_name(a) for a in c["authors"]],
                        "year": c.get("year") or "", "genres": c.get("genres") or [], "lacks": lacks,
                        "own": c["uid"] in locked})
    return out


# ---- authors spelled more than one way ----
def _fold(name: str) -> str:
    """One key for spellings of the same person: accents, case, dots, and "Family, Given" against "Given Family"."""
    plain = "".join(ch for ch in unicodedata.normalize("NFD", name) if unicodedata.category(ch) != "Mn").lower().replace(".", " ")
    if "," in plain:
        family, _, given = plain.partition(",")
        plain = given + " " + family
    return " ".join(sorted(plain.split()))


def _plain(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn").lower().replace(".", " ")


def _split(name: str) -> tuple[str, str]:
    """(given, family) of a written name, "Family, Given" too."""
    plain = _plain(name)
    if "," in plain:
        family, _, given = plain.partition(",")
        return " ".join(given.split()), " ".join(family.split())
    words = plain.split()
    return (" ".join(words[:-1]), words[-1]) if words else ("", "")


def _sound(word: str) -> str:
    """One spelling for transliterations of a family name: Dostoevsky, Dostoyevsky and Dostoievski give the same."""
    w = "".join(ch for ch in word if ch.isalpha())
    for a, b in (("yo", "o"), ("ye", "e"), ("ie", "e"), ("y", "i"), ("ks", "x"), ("w", "v"), ("ph", "f"), ("ck", "k")):
        w = w.replace(a, b)
    w = "".join(ch for i, ch in enumerate(w) if i == 0 or ch != w[i - 1])  # doubled letters once
    return w[:-1] if len(w) > 4 and w.endswith("i") else w


def _givens_fit(a: str, b: str) -> bool:
    """Two given names of one person: the same, one the other's initials, or close (Leo and Lev)."""
    wa, wb = a.split(), b.split()
    if not wa or not wb:
        return True
    if all(len(w) == 1 for w in wa) or all(len(w) == 1 for w in wb):
        short, full = (wa, wb) if all(len(w) == 1 for w in wa) else (wb, wa)
        return full[0][0] == short[0] and all(i >= len(full) or full[i][0] == s for i, s in enumerate(short))
    return wa[0][0] == wb[0][0] and (_sound(wa[0]) == _sound(wb[0]) or difflib.SequenceMatcher(None, wa[0], wb[0]).ratio() >= 0.66)


def author_groups(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Names that are spellings of one author, each with how many entries use it, most used first. `sure` groups differ only in
    accents, case, dots or "Family, Given" order and the whole-library run merges them by itself; the others ("Dostoievski" and
    "Dostoevsky", "Leo" and "Lev", "T." and "Timothy") wait for a yes. An initial that fits two different people joins neither."""
    count: dict[str, int] = {}
    for c in db.list_citations(conn):
        for a in c["authors"]:
            n = _name(a)
            if n:
                count[n] = count.get(n, 0) + 1
    by_family: dict[str, list[str]] = {}
    for n in count:
        by_family.setdefault(_sound(_split(n)[1]), []).append(n)
    out = []
    for names in by_family.values():
        if len(names) < 2:
            continue
        full = [n for n in names if not all(len(w) == 1 for w in _split(n)[0].split()) or not _split(n)[0]]
        initials = [n for n in names if n not in full]
        clusters: list[list[str]] = []
        for n in sorted(full, key=lambda n: -count[n]):
            home = next((c for c in clusters if _givens_fit(_split(c[0])[0], _split(n)[0])), None)
            if home is None:
                clusters.append([n])
            else:
                home.append(n)
        for n in initials:
            fits = [c for c in clusters if _givens_fit(_split(n)[0], _split(c[0])[0])]
            if len(fits) == 1:
                fits[0].append(n)
            elif not fits:
                clusters.append([n])
        for group in clusters:
            if len(group) > 1:
                group.sort(key=lambda n: (-count[n], n))
                out.append({"names": [{"name": n, "entries": count[n]} for n in group], "sure": len({_fold(n) for n in group}) == 1})
    return sorted(out, key=lambda g: g["names"][0]["name"])


def merge_authors(conn: sqlite3.Connection, names: list[str], into: str) -> dict[str, Any]:
    """Every entry naming one of `names` names `into` instead (once). One run, one Undo."""
    names = [str(n) for n in names if str(n).strip()]
    into = " ".join(str(into or "").split())
    if not into or not names:
        raise ValueError("Pick the names and the one to keep")
    uids, target = _merge_into(conn, names, into)
    change_uid = _run(conn, f"Authors merged into {into}", uids, lambda: _rewrite_authors(conn, uids, names, into, target))
    return {"changed": len(uids), "change": change_uid}


# ---- entries that look doubled ----
def _same_title(t: str) -> str:
    plain = "".join(ch for ch in unicodedata.normalize("NFD", t or "") if unicodedata.category(ch) != "Mn").lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in plain).split())


def _people(c: dict[str, Any]) -> set[str]:
    return {_sound(_split(_name(a))[1]) for a in c["authors"] if _name(a)}


DOUBLES_KEY = "plack_care_doubles"
DOUBLES_RULE = {"kind": True, "author": True, "volume": True}


def doubles_rule(conn: sqlite3.Connection) -> dict[str, bool]:
    """What counts as a double, as Sound's "What counts as a copy": the same kind, a shared author, the same volume (each on
    unless turned off); the same title always."""
    try:
        got = json.loads(db.get_app_meta(conn, DOUBLES_KEY) or "{}")
    except ValueError:
        got = {}
    return {k: bool(got.get(k, v)) if isinstance(got, dict) else v for k, v in DOUBLES_RULE.items()}


def set_doubles_rule(conn: sqlite3.Connection, changes: dict[str, Any]) -> dict[str, bool]:
    rule = {**doubles_rule(conn), **{k: bool(v) for k, v in changes.items() if k in DOUBLES_RULE and v is not None}}
    db.set_app_meta(conn, DOUBLES_KEY, json.dumps(rule))
    return rule


def duplicates(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Entries with the same title, as groups; by default also of one kind, by a shared author and not other volumes of a series
    (doubles_rule). An entry with no author joins only when the title's other entries are all by one author (or none has one)."""
    rule = doubles_rule(conn)
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for c in db.list_citations(conn):
        key = (c["type"] if rule["kind"] else "", _same_title(c["title"]), (c.get("volume") or "").strip() if rule["volume"] else "")
        groups.setdefault(key, []).append(c)
    out = []
    for found in groups.values():
        if len(found) < 2:
            continue
        bare = [c for c in found if not _people(c)]
        clusters: list[tuple[set[str], list[dict[str, Any]]]] = []
        for c in (c for c in found if _people(c)):
            home = next((cl for cl in clusters if cl[0] & _people(c)), None)
            if home is None:
                clusters.append((set(_people(c)), [c]))
            else:
                home[0].update(_people(c))
                home[1].append(c)
        if len(clusters) <= 1 or not rule["author"]:
            clusters = [(set(), [c for cl in clusters for c in cl[1]] + bare)]
        for _, members in clusters:
            if len(members) < 2:
                continue
            out.append({"entries": [{"uid": c["uid"], "title": c["title"], "type": c["type"], "year": c.get("year") or "",
                                     "authors": [_name(a) for a in c["authors"]], "status": c.get("status") or "",
                                     "files": len(db.list_editions(conn, c["uid"]))} for c in members]})
    return out


# ---- details found online, kept for review ----
def _best(c: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any] | None:
    return _judge(c, results)[0]


def _judge(c: dict[str, Any], results: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, bool, str]:
    """The result that is this entry, whether it surely is (the run writes it by itself) and, when not, why: the title is
    nearly the same, and the author, the year or being the only close result settles it."""
    want = _same_title(c["title"])
    scored = sorted(((difflib.SequenceMatcher(None, want, _same_title(r.get("title", ""))).ratio(), r) for r in results), key=lambda s: -s[0])
    close = [s for s in scored if s[0] >= 0.85]
    if not close:
        return None, False, ""
    score, hit = close[0]
    if score < 0.95:
        return hit, False, "The title is only close"
    ours = _people(c)
    if ours:
        theirs = {_sound(_split(_name(a) if isinstance(a, dict) else str(a))[1]) for a in hit.get("authors") or []}
        if theirs and ours & theirs:
            return hit, True, ""
        return hit, False, "The author is not the same" if theirs else "The source names no author"
    year, found = (c.get("year") or "").strip()[:4], str(hit.get("year") or "").strip()[:4]
    if year and found:
        if year.isdigit() and found.isdigit() and abs(int(year) - int(found)) <= 1:
            return hit, True, ""
        return hit, False, "The year is not the same"
    if len(close) > 1:
        return hit, False, f"{len(close)} results have this title"
    if c["type"] in ("book", "manga", "comic"):  # a book with no author and no year: one title alone is too thin to write by itself
        return hit, False, "Only the title fits"
    return hit, True, ""


def _fields(c: dict[str, Any], hit: dict[str, Any], known: list[str]) -> dict[str, Any]:
    """The empty details of the entry that the result would fill."""
    fields: dict[str, Any] = {}
    if not c["authors"] and hit.get("authors"):
        fields["authors"] = [_name(a) if isinstance(a, dict) else str(a) for a in hit["authors"]][:4]
    for name in ("year", "publisher", "isbn", "summary"):
        if not str(c.get(name) or "").strip() and str(hit.get(name) or "").strip():
            fields[name] = str(hit[name])
    if not c.get("genres"):
        genres = plack_genres.from_tags(list(hit.get("genres") or []) + list(c.get("keywords") or []), known)
        if genres:
            fields["genres"] = genres
    if not (c.get("cover_custom") or c.get("cover_fetched")) and hit.get("cover_url"):
        fields["cover_url"] = hit["cover_url"]
    return fields


def _ask(conn: sqlite3.Connection):
    key, off = db.tmdb_key(conn), db.sources_off(conn)

    def one(c: dict[str, Any]) -> list[dict[str, Any]] | None:
        q = c["title"] + (" " + _name(c["authors"][0]) if c["authors"] and c["type"] == "book" else "")
        try:
            return media_metadata.search(c["type"], q, key, off)
        except media_metadata.LookupError_:
            return None
        except Exception:  # an answer the source mangled counts as no answer
            return None

    return one


def _keep_for_review(conn: sqlite3.Connection, proposals: list[dict[str, Any]]) -> None:
    fresh = {x["uid"] for x in proposals}
    kept = [p for p in review(conn) if p["uid"] not in fresh] + proposals
    db.set_app_meta(conn, REVIEW_KEY, json.dumps(kept, ensure_ascii=False))


def find(conn: sqlite3.Connection, uids: list[str]) -> dict[str, Any]:
    """Looks the entries up with the sources Find details uses; for each, the empty details a match would fill. Nothing is
    written: the proposals are kept for Review."""
    locked = own(conn)
    uids = [u for u in dict.fromkeys(uids) if u not in locked][:FIND_AT_ONCE]
    entries = [c for c in (db.get_citation(conn, u) for u in uids) if c]
    known = plack_genres.genre_list(conn)
    with ThreadPoolExecutor(max_workers=4) as pool:
        answers = list(pool.map(_ask(conn), entries))
    proposals, failed = [], 0
    for c, results in zip(entries, answers):
        if results is None:
            failed += 1
            continue
        hit, _, why = _judge(c, results)
        fields = _fields(c, hit, known) if hit else {}
        if fields:
            proposals.append({"uid": c["uid"], "title": c["title"], "source": hit.get("provider", ""), "match": hit.get("title", ""), "why": why, "fields": fields})
    _keep_for_review(conn, proposals)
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


def _write(conn: sqlite3.Connection, uid: str, fields: dict[str, Any]) -> bool:
    """Writes the proposed details that are still empty (anything typed meanwhile is kept); True when something was written."""
    from . import api_library

    now = db.get_citation(conn, uid)
    if now is None:
        return False
    values = {n: v for n, v in fields.items() if n in WRITABLE and not _filled(now, n)}
    entry = {k: v for k, v in values.items() if k in ("authors", "year", "publisher", "isbn", "summary")}
    if "authors" in entry:
        entry["authors"] = [a if isinstance(a, dict) else media_metadata.split_name(str(a)) for a in entry["authors"]]
    if entry:
        api_library.save_entry(conn, entry=entry, uid=uid, allow_duplicate=True)
    if "genres" in values:
        db.set_citation_genres(conn, uid, plack_genres.clean(conn, values["genres"]))
    if "cover_url" in values and db.auto_covers(conn):
        try:
            data = media_metadata.download_cover(str(values["cover_url"]))
        except Exception:
            data = None
        if data:
            db.set_cover(conn, uid, data, "fetched")
    return bool(values)


def apply(conn: sqlite3.Connection, picks: list[dict[str, Any]]) -> dict[str, Any]:
    """Writes the ticked proposals ({uid, fields: [names]}): only what is still empty, one run with one Undo. Applied and
    dismissed ones leave Review."""
    kept = {p["uid"]: p for p in review(conn)}
    chosen = [(kept[p["uid"]], [f for f in p.get("fields") or [] if f in WRITABLE]) for p in picks if p.get("uid") in kept]
    uids = [p["uid"] for p, names in chosen if names]

    typed = {p["uid"]: {k: v for k, v in (p.get("values") or {}).items() if k in WRITABLE and v is not None} for p in picks if p.get("uid") in kept}

    def change() -> None:
        for p, names in chosen:
            mine = typed.get(p["uid"], {})
            _write(conn, p["uid"], {n: (mine[n] if n in mine else p["fields"][n]) for n in names if n in p["fields"] or n in mine})

    change_uid = _run(conn, (f"Details from the sources for {len(uids)} entries" if len(uids) != 1 else "Details from the sources for 1 entry"), uids, change) if uids else ""
    done = {p["uid"] for p, _ in chosen}
    db.set_app_meta(conn, REVIEW_KEY, json.dumps([p for p in kept.values() if p["uid"] not in done], ensure_ascii=False))
    if uids:  # answered: the whole-library run leaves these alone for a while, as after a write of its own
        from datetime import datetime, timezone

        looked = _looked(conn)
        for uid in uids:
            looked[uid] = ["written", datetime.now(timezone.utc).isoformat()]
        db.set_app_meta(conn, LOOKED_KEY, json.dumps(looked))
    return {"applied": len(uids), "change": change_uid}


def dismiss(conn: sqlite3.Connection, uids: list[str]) -> dict[str, Any]:
    """Lets the found details go; the whole-library run does not ask about these entries again for LOOK_AGAIN_DAYS."""
    from datetime import datetime, timezone

    looked = _looked(conn)
    for uid in uids:
        looked[uid] = ["nothing", datetime.now(timezone.utc).isoformat()]
    db.set_app_meta(conn, LOOKED_KEY, json.dumps(looked))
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


# ---- the whole-library run (István 2026-12-21): like Sound's, on the server, with progress and Stop in the bell. What is
# sure is written at once, as ONE change with one Undo; what is not waits in Review.
SKIP_KEY = "plack_care_skipped"
LOOKED_KEY = "plack_care_looked"  # uid -> [state, when]: "written", "review", "nothing"
LOOK_AGAIN_DAYS = 30  # an entry the sources had nothing for is not asked again sooner by the run, only when picked
GIVE_UP_AFTER = 8  # sources unanswered this many times in a row: they are out of reach, the run stops asking
PROCESS = "plack-care"
_job: dict[str, Any] = {"running": False, "name": "", "done": 0, "total": 0, "note": "", "message": ""}
_job_lock = __import__("threading").Lock()


def job() -> dict[str, Any]:
    return dict(_job)


def _looked(conn: sqlite3.Connection) -> dict[str, list[str]]:
    try:
        got = json.loads(db.get_app_meta(conn, LOOKED_KEY) or "{}")
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


class _Change:
    """Every entry the run touches is kept as it was first; at the end the run is one change with one Undo."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn, self.before = conn, {}
        api_history.ensure_schema(conn)

    def touch(self, uids) -> None:
        for uid in uids:
            if uid not in self.before:
                self.before[uid] = api_history.SNAPSHOTS["library"](self.conn, uid)

    def record(self, summary: str) -> str:
        if not self.before:
            return ""
        uids = list(self.before)
        return api_history.record(self.conn, tool=TOOL, summary=summary, kind="library_many", key=uids, before=self.before,
                                  after=_many(self.conn, uids), source="plack")


def _merge_into(conn: sqlite3.Connection, names: list[str], into: str) -> tuple[list[str], dict[str, str]]:
    target = media_metadata.split_name(into)
    uids = [c["uid"] for c in db.list_citations(conn) if any(_name(a) in names for a in c["authors"])]
    return uids, target


def _rewrite_authors(conn: sqlite3.Connection, uids: list[str], names: list[str], into: str, target: dict[str, str]) -> None:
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


def tidy(conn: sqlite3.Connection, progress, uids: list[str] | None = None) -> str:
    """Spellings of one author that differ only in accents, case or dots become the most used one; genres come from keywords;
    every entry missing something (or the ones picked) is looked up, and a sure match fills its empty details. Returns what
    happened, in words."""
    from datetime import datetime, timedelta, timezone

    run = _Change(conn)
    merged = genred = written = waiting = nothing = failed = 0
    if uids is None:
        for g in author_groups(conn):
            if not g["sure"]:
                continue
            names = [n["name"] for n in g["names"]]
            touched, target = _merge_into(conn, names, names[0])
            touched = [u for u in touched if u not in own(conn)]  # an entry kept as typed keeps its spelling too
            run.touch(touched)
            _rewrite_authors(conn, touched, names, names[0], target)
            merged += len(names) - 1
    known = plack_genres.genre_list(conn)
    locked = own(conn)
    todo = [m["uid"] for m in missing(conn)] if uids is None else list(dict.fromkeys(uids))
    for uid in todo:  # genres from the entry's own keywords: no source asked
        c = db.get_citation_raw(conn, uid)
        if c and not c.get("genres") and uid not in locked:
            genres = plack_genres.from_tags(c.get("keywords") or [], known)
            if genres:
                run.touch([uid])
                db.set_citation_genres(conn, uid, plack_genres.clean(conn, genres))
                genred += 1
    looked = _looked(conn)
    now = datetime.now(timezone.utc)
    soon = (now - timedelta(days=LOOK_AGAIN_DAYS)).isoformat()
    if uids is None:
        todo = [m["uid"] for m in missing(conn) if not (looked.get(m["uid"], ["", ""])[0] in ("nothing", "written") and looked[m["uid"]][1] > soon)
                and looked.get(m["uid"], [""])[0] != "review"]
    entries = [c for c in (db.get_citation(conn, u) for u in todo if u not in locked) if c]
    total, ask, proposals, streak = len(entries), _ask(conn), [], 0
    progress(0, total, "")
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for start in range(0, total, 8):
                conn.commit()  # nothing of the run stays uncommitted while the sources are asked: the app keeps writing meanwhile
                batch = entries[start:start + 8]
                for c, results in zip(batch, pool.map(ask, batch)):
                    if results is None:
                        failed += 1
                        streak += 1
                        continue
                    streak = 0
                    hit, sure, why = _judge(c, results)
                    fields = _fields(c, hit, known) if hit else {}
                    if not fields:
                        nothing += 1
                        looked[c["uid"]] = ["nothing", now.isoformat()]
                    elif sure:
                        run.touch([c["uid"]])
                        try:
                            if _write(conn, c["uid"], fields):
                                written += 1
                        except Exception:  # one entry that will not take its details does not end the run
                            get_logger(__name__).exception("Library care could not write %s", c["uid"])
                            failed += 1
                            continue
                        looked[c["uid"]] = ["written", now.isoformat()]
                    else:
                        proposals.append({"uid": c["uid"], "title": c["title"], "source": hit.get("provider", ""), "match": hit.get("title", ""), "why": why, "fields": fields})
                        waiting += 1
                        looked[c["uid"]] = ["review", now.isoformat()]
                progress(min(start + 8, total), total, f"{written} written, {waiting} for you")
                if streak >= GIVE_UP_AFTER:
                    break
    finally:  # stopped from the bell or not: what was written stays one change with its Undo, and what was found waits in Review
        db.set_app_meta(conn, LOOKED_KEY, json.dumps(looked))
        _keep_for_review(conn, proposals)
        done = [f"{written} entr{'y' if written == 1 else 'ies'} filled in"] if written else []
        if merged:
            done.append(f"{merged} author spelling{'s' if merged != 1 else ''} merged")
        if genred:
            done.append(f"genres for {genred} from their keywords")
        run.record("Library tidied: " + (", ".join(done) if done else "nothing written"))
    words = (", ".join(done) or "Nothing was sure enough to write").capitalize()
    if waiting:
        words += f"; {waiting} wait for you in Review"
    if streak >= GIVE_UP_AFTER:
        words += ". The sources could not be reached, so the run stopped early"
    elif failed:
        words += f"; {failed} could not be looked up"
    return words


def start(db_path, uids: list[str] | None = None) -> dict[str, Any]:
    """Starts the run in the background; its progress, Stop and outcome show in the bell."""
    import threading
    from pathlib import Path

    from . import notifications

    name = "Tidying the library" if uids is None else "Looking up the picked entries"
    with _job_lock:
        if _job["running"]:
            raise ValueError("Library care is busy already")
        _job.update(running=True, name=name, done=0, total=0, note="", message="")

    def run() -> None:
        state = "failed"
        with db.connect(Path(db_path), reuse_schema=True) as conn:
            def progress(done: int, total: int, note: str = "") -> None:
                notifications.check(PROCESS)  # the bell's Stop ends the run here, between two batches
                _job.update(done=done, total=total, note=note)
                notifications.report(conn, PROCESS, name, done=done, total=total, note=note, kind="plack", url="/plack#/care")

            notifications.report(conn, PROCESS, name, kind="plack", url="/plack#/care")
            try:
                with notifications.stoppable(PROCESS):
                    _job["message"] = tidy(conn, progress, uids)
                state = "done"
            except notifications.Stopped:
                state = "stopped"
                _job["message"] = notifications.STOPPED
            except Exception:
                get_logger(__name__).exception("%s failed", name)
                _job["message"] = f"{name} failed; see Settings, Logs"
            finally:
                _job["running"] = False
                notifications.report(conn, PROCESS, name, state, _job["done"], _job["total"], message=_job["message"] or "")

    threading.Thread(target=run, daemon=True).start()
    return job()


# ---- the Review page in one call: figures, proposals not skipped, and what else is worth a look
def skipped(conn: sqlite3.Connection) -> set[str]:
    try:
        return set(json.loads(db.get_app_meta(conn, SKIP_KEY) or "[]"))
    except ValueError:
        return set()


def skip(conn: sqlite3.Connection, keys: list[str], on: bool) -> dict[str, Any]:
    """Skipped proposals stay hidden (on every device) until shown again; skipping found details lets them go."""
    details = [k.split(":", 1)[1] for k in keys if k.startswith("details:")]
    if details and on:
        dismiss(conn, details)
    now = skipped(conn)
    rest = {k for k in keys if not k.startswith("details:")}
    now = (now | rest) if on else (now - rest if keys else set())  # no keys: show every skipped one again
    db.set_app_meta(conn, SKIP_KEY, json.dumps(sorted(now)))
    return {"skipped": len(now)}


def _current(c: dict[str, Any], name: str) -> Any:
    if name == "authors":
        return [_name(a) for a in c["authors"]]
    if name == "cover_url":
        return ""
    return c.get(name) or ([] if name == "genres" else "")


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    entries = db.list_citations(conn)
    lacking = missing(conn)
    gone, locked = skipped(conn), own(conn)
    proposals: list[dict[str, Any]] = []
    for p in review(conn):
        c = db.get_citation_raw(conn, p["uid"])
        key = "details:" + p["uid"]
        if c is None or key in gone or p["uid"] in locked:
            continue
        proposals.append({"key": key, "kind": "details", "uid": p["uid"], "title": p["title"], "type": c["type"],
                          "authors": [_name(a) for a in c["authors"]], "year": c.get("year") or "", "source": p.get("source", ""),
                          "match": p.get("match", ""), "why": p.get("why", ""), "fields": p["fields"],
                          "now": {k: _current(c, k) for k in p["fields"]}, "cover": bool(c.get("cover_custom") or c.get("cover_fetched"))})
    for g in author_groups(conn):
        key = "authors:" + "|".join(sorted(n["name"] for n in g["names"]))
        if key not in gone:
            proposals.append({"key": key, "kind": "authors", "names": g["names"], "sure": g["sure"]})
    dups = duplicates(conn)
    for g in dups:
        key = "dup:" + ",".join(sorted(e["uid"] for e in g["entries"]))
        if key not in gone:
            proposals.append({"key": key, "kind": "duplicate", "entries": g["entries"]})
    files_now = files(conn)
    return {
        "total": len(entries),
        "complete": len(entries) - len(lacking),
        "without_cover": sum(1 for m in lacking if "Cover" in m["lacks"]),
        "without_genres": sum(1 for m in lacking if "Genres" in m["lacks"]),
        "duplicates": len(dups),
        "lookable": sum(1 for m in lacking),
        "files": {k: sum(1 for f in files_now if f["kind"] == k) for k in ("new", "gone", "moved")},
        "proposals": proposals,
        "skipped": sum(1 for k in gone if k.split(":")[0] in ("details", "authors", "dup")),
        "job": job(),
    }


# ---- doubles merged into one (István 2026-12-22, as Sound's "Keep it, bin the others")
_RANK = {"finished": 4, "current": 3, "paused": 2, "dropped": 1, "planned": 0}
_FILLED_FROM_OTHERS = ("year", "publisher", "place", "isbn", "summary", "subtitle", "series", "volume", "edition", "url")
_MOVES = (
    "UPDATE OR IGNORE citation_ratings SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE plack_collection_entries SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE book_annotations SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE book_bookmarks SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE book_highlight_notes SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE book_highlight_optout SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE media_progress_log SET citation_uid = ? WHERE citation_uid = ?",
    "UPDATE OR IGNORE book_reading_time SET citation_uid = ? WHERE citation_uid = ?",
)


def merge_doubles(conn: sqlite3.Connection, keep: str, others: list[str]) -> dict[str, Any]:
    """The entry kept takes over what the others have: the furthest status with its dates and progress, ratings, highlights,
    bookmarks, reading time, collections, the works citing them in Sources, and any detail or cover it lacks. When it has no
    file and another has, that file comes along (1 entry = 1 file). The others are then deleted as Plack's Delete does: their
    files go to the Explorer's Bin, where they can be put back."""
    from . import plack_web, sources
    from .db.media import covers_dir

    others = [u for u in dict.fromkeys(str(u) for u in others) if u and u != keep]
    kept = db.get_citation_raw(conn, keep)
    rows = [db.get_citation_raw(conn, u) for u in others]
    if kept is None or any(r is None for r in rows):
        raise KeyError(keep)
    if not others:
        raise ValueError("Pick the entry to keep and at least one other")
    merged = dict(kept)
    for r in rows:
        for name in _FILLED_FROM_OTHERS:
            if not str(merged.get(name) or "").strip() and str(r.get(name) or "").strip():
                merged[name] = r[name]
        if not merged.get("authors") and r.get("authors"):
            merged["authors"] = r["authors"]
        merged["keywords"] = list(dict.fromkeys(list(merged.get("keywords") or []) + list(r.get("keywords") or [])))
        if _RANK.get(r.get("status") or "", -1) > _RANK.get(merged.get("status") or "", -1):
            merged["status"] = r["status"]
        for name, pick in (("started_on", min), ("finished_on", max)):
            dates = [d for d in (merged.get(name), r.get(name)) if d]
            merged[name] = pick(dates) if dates else ""
        if (r.get("progress") or 0) > (merged.get("progress") or 0):
            merged["progress"], merged["progress_total"] = r.get("progress"), r.get("progress_total")
        merged["repeats"] = max(merged.get("repeats") or 0, r.get("repeats") or 0)
        if not merged.get("score") and r.get("score"):
            merged["score"] = r["score"]
    db.upsert_citation(conn, merged)
    if not kept.get("genres"):
        genres = next((r["genres"] for r in rows if r.get("genres")), [])
        if genres:
            db.set_citation_genres(conn, keep, genres)
    if not (kept.get("cover_custom") or kept.get("cover_fetched")):
        for r in rows:
            name, which = (r.get("cover_custom"), "custom") if r.get("cover_custom") else (r.get("cover_fetched"), "fetched")
            path = covers_dir(conn) / name if name else None
            if path is not None and path.is_file():
                db.set_cover(conn, keep, path.read_bytes(), which)
                break
    has_file = bool(db.list_editions(conn, keep))
    for uid in others:
        for move in _MOVES:  # on a clash the kept entry's own row wins
            try:
                conn.execute(move, (keep, uid))
            except sqlite3.OperationalError:  # a table this database does not have yet
                pass
        if not conn.execute("SELECT 1 FROM book_reading_state WHERE citation_uid = ?", (keep,)).fetchone():
            conn.execute("UPDATE book_reading_state SET citation_uid = ? WHERE citation_uid = ?", (keep, uid))
        try:
            conn.execute("UPDATE university_readings SET citation_id = ? WHERE citation_id = ?", (keep, uid))
        except sqlite3.OperationalError:
            pass
        if not has_file:
            editions = db.list_editions(conn, uid)
            if editions:
                conn.execute("UPDATE citation_editions SET citation_uid = ? WHERE uid = ?", (keep, editions[0]["uid"]))
                has_file = True
        try:
            linked = conn.execute("UPDATE sources SET plack_uid = ?, plack_edition = '' WHERE plack_uid = ?", (keep, uid)).rowcount
        except sqlite3.OperationalError:
            linked = 0
        conn.commit()
        if linked:
            sources.write_file(conn)
    binned = 0
    for uid in others:
        binned += plack_web.delete(conn, uid)["binned"]
    media_books.push(conn, keep)
    return {"kept": keep, "merged": len(others), "binned": binned}


# ---- details the owner keeps as typed: no lookup asks about them, by the run or picked
OWN_KEY = "plack_care_own"


def own(conn: sqlite3.Connection) -> set[str]:
    try:
        got = json.loads(db.get_app_meta(conn, OWN_KEY) or "[]")
    except ValueError:
        got = []
    return {str(u) for u in got} if isinstance(got, list) else set()


def set_own(conn: sqlite3.Connection, uids: list[str], on: bool) -> dict[str, Any]:
    now = own(conn)
    now = (now | set(uids)) if on else (now - set(uids))
    db.set_app_meta(conn, OWN_KEY, json.dumps(sorted(now)))
    if on:
        kept = [p for p in review(conn) if p["uid"] not in set(uids)]
        db.set_app_meta(conn, REVIEW_KEY, json.dumps(kept, ensure_ascii=False))
    return {"own": len(now)}


# ---- the first words of a book, and a title read from them (a scan with its OCR copy too)
FIRST_WORDS = 160
_JUNK = re.compile(r"copyright|isbn|©|\ball rights\b|\bprinted\b|\bpublish|\bpress\b|\beditura\b|\btipar|www\.|https?:|\bcontents\b|\bcuprins\b|"
                   r"\btable of\b|\bchapter\b|\bcapitolul\b|\bvolume\b|\bpage\b|\bpagina\b", re.I)


def _title_from(lines: list[str]) -> str:
    """The line most like a title among the first lines of a book: a few words, mostly letters, written large (capitals) or
    Title Case, near the start; nothing that reads like the copyright page or a table of contents."""
    best, score_best = "", 0.0
    for at, line in enumerate(lines[:40]):
        line = " ".join(line.split()).strip(" .-–—:;,")
        words = line.split()
        letters = sum(ch.isalpha() for ch in line)
        if not 1 <= len(words) <= 12 or letters < 3 or letters / max(len(line.replace(" ", "")), 1) < 0.75 or _JUNK.search(line):
            continue
        capital = line.isupper() and letters > 3
        titled = sum(w[:1].isupper() for w in words if len(w) > 3) >= max(1, sum(len(w) > 3 for w in words) * 0.6)
        score = (3 if capital else 2 if titled else 0.5) + min(len(words), 6) * 0.3 - at * 0.08
        if score > score_best:
            best, score_best = line, score
    if best.isupper():
        small = {"of", "the", "and", "a", "an", "in", "on", "to", "for", "și", "si", "de", "din", "la", "în", "pe", "cu"}
        best = " ".join(w if w in ("I", "II", "III", "IV", "V", "VI") else w.lower() if i and w.lower() in small else w.capitalize()
                        for i, w in enumerate(best.split()))
    return best


_NAME_WORD = re.compile(r"^[A-ZÀ-ÖØ-ÞĂÂÎȘȚŞŢ][\w'’.-]*$|^[A-ZÀ-ÖØ-ÞĂÂÎȘȚŞŢ]\.$")


def _author_from(lines: list[str], title: str) -> str:
    """A line near the title that reads as a person's name: two to four capitalised words, no digits, nothing the copyright
    page or a heading would say."""
    for line in lines[:40]:
        line = " ".join(line.split()).strip(" .,;:")
        words = line.split()
        if not 2 <= len(words) <= 4 or any(ch.isdigit() for ch in line) or _JUNK.search(line) or _plain(line) == _plain(title):
            continue
        if all(_NAME_WORD.match(w) for w in words) and not any(w.lower() in ("de", "the", "of", "and", "si", "și") for w in words):
            return " ".join(w if len(w) <= 2 or not w.isupper() else w.capitalize() for w in words)
    return ""


def _epub_meta(path) -> tuple[str, list[str]]:
    import zipfile
    from xml.etree import ElementTree

    try:
        with zipfile.ZipFile(path) as z:
            container = ElementTree.fromstring(z.read("META-INF/container.xml"))
            rootfile = next(e.get("full-path") for e in container.iter() if e.tag.endswith("rootfile"))
            opf = ElementTree.fromstring(z.read(rootfile))
    except Exception:
        return "", []
    title = next(("".join(e.itertext()).strip() for e in opf.iter() if e.tag.endswith("}title")), "")
    creators = ["".join(e.itertext()).strip() for e in opf.iter() if e.tag.endswith("}creator")]
    return title, [c for c in creators if c]


def first_words(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """{words, title, authors, read_from}: the first words of the entry's book (a PDF's searchable copy when OCR made one),
    a title guessed from its first pages and, for an EPUB, the title and authors written inside it. Empty when there is no
    file or no text to read; nothing is written."""
    import shutil
    import subprocess

    from . import book_convert, book_search, book_text

    if db.get_citation_raw(conn, uid) is None:
        raise KeyError(uid)
    try:
        _, path, fmt = book_search.locate(conn, uid)
    except book_text.BookError:
        return {"words": "", "title": "", "authors": [], "read_from": ""}
    read_from, inside_title, inside_authors = fmt, "", []
    try:
        if fmt == "pdf":
            ocr = book_convert.ocr_path(conn, path)
            if ocr is not None:
                path, read_from = ocr, "ocr"
            tool = shutil.which("pdftotext")
            if not tool:
                return {"words": "", "title": "", "authors": [], "read_from": ""}
            run = subprocess.run([tool, "-f", "1", "-l", "8", "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=30, check=False)
            text = run.stdout.decode("utf-8", "replace") if run.returncode == 0 else ""
        else:
            if fmt == "epub":
                inside_title, inside_authors = _epub_meta(path)
            if fmt not in ("epub", "fb2", "txt", "md"):
                return {"words": "", "title": inside_title, "authors": inside_authors, "read_from": ""}
            text = "\n".join(s["text"] for s in book_text.sections_of(path, fmt)[:6])
    except (book_text.BookError, subprocess.TimeoutExpired, OSError):
        return {"words": "", "title": inside_title, "authors": inside_authors, "read_from": ""}
    lines = [ln for ln in text.replace("\f", "\n").splitlines() if ln.strip()]
    words = " ".join(" ".join(lines).split()[:FIRST_WORDS])
    title = inside_title or _title_from(lines)
    guessed = inside_authors or ([_author_from(lines, title)] if title else [])
    return {"words": words, "title": title, "authors": [a for a in guessed if a], "read_from": read_from if words else ""}


# ---- genres for many entries at once (the connector's plack_set_genres) ----
SET_GENRES_MOST = 500  # entries in one call


def set_genres(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Genres for many entries in one run with one Undo, each entry's list replacing its genres (empty clears them). Entries
    the user locked ("Keep my own details") are left alone, as care leaves them. Answers counts only, never the entries,
    so a long list costs little (István 2026-12-23): changed, already so, locked, and the ones that could not be set and why."""
    if not isinstance(items, list) or not items:
        raise ValueError("Give at least one entry: items as [{uid, genres}]")
    if len(items) > SET_GENRES_MOST:
        raise ValueError(f"At most {SET_GENRES_MOST} entries in one call")
    locked = own(conn)
    planned: dict[str, list[str]] = {}
    same, kept, failed = 0, [], []
    for it in items:
        uid = str((it or {}).get("uid") or "").strip() if isinstance(it, dict) else ""
        if not uid:
            failed.append({"uid": "", "why": "no uid"})
            continue
        current = db.get_citation_raw(conn, uid)
        if current is None:
            failed.append({"uid": uid, "why": "not found"})
            continue
        if uid in locked:
            kept.append(uid)
            continue
        try:
            genres = plack_genres.clean(conn, [str(g) for g in it.get("genres") or []], keep=current.get("genres") or [])
        except ValueError as exc:
            failed.append({"uid": uid, "why": str(exc)})
            continue
        if genres == list(current.get("genres") or []):
            same += 1
        else:
            planned[uid] = genres  # a uid given twice: the last list counts
    uids = list(planned)

    def change() -> None:
        for uid, genres in planned.items():
            db.set_citation_genres(conn, uid, genres)

    change_uid = _run(conn, f"Genres for {len(uids)} {'entry' if len(uids) == 1 else 'entries'}", uids, change) if uids else ""
    return {"changed": len(uids), "already_so": same, "locked": kept, "failed": failed, "change_uid": change_uid}
