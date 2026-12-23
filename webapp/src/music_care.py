"""Looking after the music files, after Forgesmith: duplicates, genres, artists, lyrics, MusicBrainz matching and tidy
file names. Every change is made in the files (which a Syncthing folder carries to the other computers), written down so
it can be undone, and a removed file waits in a bin beside the music folder.

Feature document: curodav-notes/documentation/features/web-sound.md
"""

from __future__ import annotations

import difflib
import io
import functools
import itertools
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from . import db, media_metadata, modules, music, music_brainz, music_fill, music_lyrics, music_listening
from .log import get_logger

logger = get_logger(__name__)
SIDECARS = (".lrc", ".txt", ".ttml")
PAIRS = {"tracknumber": "tracktotal", "discnumber": "disctotal"}
LOSSLESS = (".flac", ".wav")
TEMPLATES = {"folder": "{albumartist}/{album}", "file": "{tracknumber:02d} - {title}"}
PLACES = ("title", "artist", "albumartist", "album", "tracknumber", "discnumber", "year", "genre")
_changing = threading.RLock()  # one change to the files at a time
MISS_DAYS = 30  # a song or album the service had nothing for is not asked again sooner, unless asked alone
GIVE_UP_AFTER = 5  # unanswered songs or albums in a row
ALIKE = 0.8  # how close two titles must be, once case, marks and release extras are gone, to be one song
SURE_SCORE, NEAR = 90, 5  # an album is matched by itself only from a candidate this good, with no other album this close


def _schema(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS music_changes (id INTEGER PRIMARY KEY AUTOINCREMENT, batch TEXT NOT NULL, at TEXT NOT NULL,
        kind TEXT NOT NULL, summary TEXT NOT NULL, path TEXT NOT NULL, data TEXT NOT NULL, picture BLOB, undone_at TEXT NOT NULL DEFAULT '')""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_music_changes_batch ON music_changes(batch)")
    conn.execute("CREATE TABLE IF NOT EXISTS music_lyrics_state (path TEXT PRIMARY KEY, stamp TEXT NOT NULL, state TEXT NOT NULL)")


modules.migration("music", "003_care", _schema)


def _lookups_schema(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS music_album_lookups (album TEXT PRIMARY KEY, state TEXT NOT NULL, at TEXT NOT NULL)")


modules.migration("music", "005_album_lookups", _lookups_schema)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _root() -> Path:
    root = music.folder()
    if root is None:
        raise ValueError("The music folder is not ready")
    return root


def bin_folder() -> Path:
    return music.place().parent / "MusicBin"  # outside the music folder, so nothing syncs it back


def _file(conn, track_id: int) -> tuple[dict, Path, str]:
    row = music.track(conn, int(track_id))
    root = _root()
    if row is None or music.inside(root, row["path"]) is None:
        raise KeyError(track_id)
    return row, Path(row["path"]), music_listening.relative(root, row["path"])


def _audio(path: Path):
    from . import music_tags

    return music_tags.AudioFile(path)


def _log(conn, batch: str, kind: str, summary: str, path: str, data: dict, picture: bytes | None = None) -> None:
    conn.execute("INSERT INTO music_changes (batch, at, kind, summary, path, data, picture) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (batch, _now(), kind, summary, path, json.dumps(data), picture))
    conn.commit()


def _touched(conn, path: Path) -> None:
    """Has the next scan read this file again, even when its size and second are the same."""
    conn.execute("UPDATE music_tracks SET mtime = -1 WHERE path = ?", (str(path),))


def rescan(conn) -> None:
    conn.commit()
    root, read = music.folder(), music.reader()
    if root is not None and read is not None:
        music.scan(conn, root, read)


# ---------------------------------------------------------------- tags

def _write(conn, batch: str, track_id: int, tags: dict[str, str], summary: str, artists: list[str] | None = None, art: bytes | None = None) -> bool:
    _, path, rel = _file(conn, track_id)
    audio = _audio(path)
    have = audio.get_tags()
    wanted = {k: str(v or "").strip() for k, v in tags.items()}
    for number, total in PAIRS.items():  # a number and its total are one field in some formats
        if number in wanted or total in wanted:
            wanted.setdefault(number, have.get(number, ""))
            wanted.setdefault(total, have.get(total, ""))
    new = {k: v for k, v in wanted.items() if v != have.get(k, "") or k in PAIRS or k in PAIRS.values()}
    data: dict[str, Any] = {"old": {k: have.get(k, "") for k in new}, "new": new}
    changed = any(v != have.get(k, "") for k, v in new.items())
    if artists is not None and artists != audio.get_artists():
        data["artists"], changed = audio.get_artists(), True
    picture = None
    if art is not None:  # empty removes the cover
        picture = audio.get_cover()
        if art or picture:
            changed = data["cover"] = True
    if not changed:
        return False
    audio.set_tags(new)
    if "artists" in data:
        audio.set_artists(artists or [])
    if data.get("cover"):
        audio.set_cover(art) if art else audio.clear_cover()
    _log(conn, batch, "tags", summary, rel, data, picture)
    audio.save()
    _touched(conn, path)
    conn.execute("DELETE FROM music_lyrics WHERE path = ? AND source = ''", (rel,))  # new names, ask again
    return True


def genres(conn) -> dict[str, Any]:
    found = music_listening.tracks(conn)
    counts = Counter(g for t in found for g in music.split_genres(t["genre"]))  # a song with three genres counts in each
    listed = [{"name": name, "songs": n} for name, n in sorted(counts.items(), key=lambda x: x[0].casefold())]
    return {"genres": listed, "without": sum(1 for t in found if not music.split_genres(t["genre"])), "suggestions": _genre_suggestions(counts, music.genres(conn)), "allowed": music.genres(conn)}


# Online sources spell one genre many ways; these are Forgesmith's replacements, applied to whole names only.
REPLACEMENTS = {
    "hip hop/rap": "Hip-Hop", "hip-hop/rap": "Hip-Hop", "hip hop": "Hip-Hop", "rap": "Hip-Hop", "alternative/indie": "Indie",
    "singer/songwriter": "Singer-Songwriter", "electronica": "Electronic", "electronic/dance": "Electronic", "edm": "Electronic",
    "r&b/soul": "R&B", "rnb": "R&B", "drum & bass": "Drum and Bass", "dnb": "Drum and Bass", "synthpop": "Synth-Pop",
    "synth pop": "Synth-Pop", "lofi": "Lo-fi", "prog rock": "Progressive Rock", "score": "Soundtrack", "worldwide": "World Music",
}


_fold = music.fold


def _genre_suggestions(counts: Counter, allowed: list[str]) -> list[dict[str, Any]]:
    """Other spellings of a genre on the list, proposed to be written as the list has it."""
    listed = {_fold(g): g for g in allowed}
    groups: dict[str, list[str]] = defaultdict(list)
    for name in counts:
        to = listed.get(_fold(REPLACEMENTS.get(name.casefold(), name))) if name else None
        if to and name != to:
            groups[to].append(name)
    out = [{"from": sorted(names), "to": to, "songs": sum(counts[n] for n in names)} for to, names in groups.items()]
    return sorted(out, key=lambda x: -x["songs"])


def set_genre(conn, names: list[str], to: str) -> int:
    """Renames or merges: in every song that has one of `names`, that genre becomes `to` (its other genres stay); an empty `to`
    removes it. `to` may be up to three genres ("Rock; Pop", István 2026-12-17: one genre off the list can become two); a
    song keeps at most three, its first ones."""
    to, wanted = music.join_genres(music.split_genres(to.strip()[:200])), set(names)
    if not wanted or "" in wanted:
        raise ValueError("Choose a genre")
    music.check_genre(conn, to)
    new = music.split_genres(to)
    batch, done = uuid.uuid4().hex, 0
    label = ", ".join(sorted(wanted)) + (f" → {to}" if to else " removed")

    def changed(text: str) -> str:
        kept = [n for g in music.split_genres(text) for n in (new if g in wanted else [g])]
        return music.join_genres(list(dict.fromkeys(kept))[:music.MAX_GENRES])

    with _changing:
        rows = [r for r in conn.execute("SELECT id, genre FROM music_tracks").fetchall() if wanted & set(music.split_genres(r["genre"]))]
        for row in _each("Changing the genre", rows):
            done += _try(lambda: _write(conn, batch, row["id"], {"genre": changed(row["genre"])}, f"Genre: {label}"))
        rescan(conn)
    return done


def _try(work: Callable[[], bool]) -> int:
    """One file that cannot be written must not stop the others."""
    try:
        return int(bool(work()))
    except Exception:
        logger.exception("A music file could not be changed")
        return 0


# ---------------------------------------------------------------- one song's details

def details(conn, track_id: int) -> dict[str, Any]:
    """The editable tags as the file has them (the index fills gaps from the file name; the window must not)."""
    _, path, rel = _file(conn, track_id)
    audio = _audio(path)
    have = audio.get_tags()
    shown = next((t for t in music_listening.tracks(conn) if t["id"] == int(track_id)), {})
    tags = {k: str(have.get(k, "") or "") for k in music.EDITABLE}
    # The country and language Sound filled in show as the song's own until the user picks others (music_fill.py).
    tags["releasecountry"] = shown.get("country") or tags["releasecountry"]
    tags["language"] = tags["language"] or shown.get("language") or ""
    return {"path": rel, "tags": tags, "cover": bool(audio.get_cover()), "artists": shown.get("artists") or [], "genres": music.genres(conn)}


def _picture(data: bytes) -> bytes:
    """A chosen cover as a JPEG of at most 1200 pixels; empty stays empty."""
    from PIL import Image, ImageOps

    if not data:
        return b""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1200, 1200))
            out = io.BytesIO()
            img.convert("RGB").save(out, format="JPEG", quality=90)
            return out.getvalue()
    except Exception:
        raise ValueError("That file is not a picture Curodav can read") from None


def _credit(names: list[str]) -> str:
    return " & ".join([", ".join(names[:-1]), names[-1]] if len(names) > 2 else names)


credit, picture = _credit, _picture  # for music_add.py


def edit(conn, track_id: int, changes: dict[str, Any], lyrics: str | None = None, cover: bytes | None = None,
         artists: list[str] | None = None) -> int:
    """One song's tags, words, cover and artists, undone together. None leaves a part alone; empty removes it.
    Given artists are kept one by one in ARTISTS, and ARTIST becomes the credit that names them all."""
    art = None if cover is None else _picture(cover)
    clean = {k: str(v or "").strip()[:300] for k, v in changes.items() if k in music.EDITABLE}
    if artists is not None:
        artists = list(dict.fromkeys(n for n in (str(a).strip()[:300] for a in artists) if n))
        clean["artist"] = _credit(artists)
    if not clean and lyrics is None and art is None:
        raise ValueError("Nothing to change")
    for key in ("tracknumber", "discnumber"):
        if clean.get(key) and not clean[key].isdigit():
            raise ValueError("A track or disc number is a whole number")
    with _changing:
        row, path, _ = _file(conn, track_id)
        music.check_genre(conn, clean.get("genre", ""), str(_audio(path).get_tags().get("genre", "") or ""))
        label = f"Edited: {row['artist']} - {row['title']}"
        _remember_fixes(conn, [row], clean, artists)
        batch = uuid.uuid4().hex
        done = int(_write(conn, batch, track_id, clean, label, artists=artists, art=art)) if clean or art is not None else 0
        if lyrics is not None:
            done = int(set_lyrics(conn, track_id, lyrics, batch))
        rescan(conn)
    if "releasecountry" in clean:  # a song's country is its artist's: the choice is theirs from now on
        music_fill.set_country_of(conn, [int(track_id)], clean["releasecountry"])
    return done


SHARED = ("albumartist", "album", "date", "genre", "discnumber", "releasecountry", "language")  # what several songs can be given at once


def _remember_fixes(conn, rows: list[dict], clean: dict[str, str], artists: list[str] | None) -> None:
    """A name written again with only its case, marks or punctuation changed is the user choosing its spelling: kept, so a
    match or the most common spelling does not undo it."""
    for row in rows:
        old_names = [n for n in str(row.get("artists") or "").split(music.SEP) if n] + [row.get("artist") or ""]
        for new in artists or []:
            olds = [o for o in old_names if o and o != new and music.fold(o) == music.fold(new)]
            if olds:
                music.remember_spelling(conn, "artist", olds, new)
        for key, kind in (("artist", "artist"), ("albumartist", "artist"), ("album", "album")):
            old, new = str(row.get(key) or ""), clean.get(key, "")
            if old and new and old != new and music.fold(old) == music.fold(new):
                music.remember_spelling(conn, kind, [old], new)


def edit_many(conn, ids: list[int], changes: dict[str, Any], artists: list[str] | None = None, cover: bytes | None = None) -> int:
    """The same details written into several songs, undone together. A field not given, or empty, is left as each song has it.
    A given cover is written into every song (None leaves each song's own)."""
    art = _picture(cover) if cover else None
    clean = {k: str(v).strip()[:300] for k, v in changes.items() if k in SHARED and str(v or "").strip()}
    names = list(dict.fromkeys(n for n in (str(a).strip()[:300] for a in artists or []) if n))
    if names:
        clean["artist"] = _credit(names)
    if not clean and art is None:
        raise ValueError("Nothing to change")
    if clean.get("discnumber") and not clean["discnumber"].isdigit():
        raise ValueError("A track or disc number is a whole number")
    music.check_genre(conn, clean.get("genre", ""), "")
    batch, done = uuid.uuid4().hex, 0
    label = f"Edited {len(ids)} songs"
    _remember_fixes(conn, [music.track(conn, i) or {} for i in ids], clean, names or None)
    with _changing:
        for track_id in _each("Writing the songs", ids):
            done += _try(lambda: _write(conn, batch, track_id, clean, label, artists=names or None, art=art))
        rescan(conn)
    if "releasecountry" in clean:
        music_fill.set_country_of(conn, ids, clean["releasecountry"])
    return done


# ---------------------------------------------------------------- artists

SPLIT = re.compile(r"\s*(?:;|,| feat\.? | ft\.? | featuring |&| x )\s*", re.IGNORECASE)


def artist_suggestions(conn) -> list[dict[str, Any]]:
    """Two proposals: one name spelled several ways, and "Main feat. Guest" where Main is the album's own artist."""
    rows = music_listening.tracks(conn)
    chosen = music.spellings(conn)
    counts = Counter(name for t in rows for name in (t["artist"], t["albumartist"]) if name)
    spellings: dict[str, list[str]] = defaultdict(list)
    for name in counts:
        spellings[_fold(name)].append(name)
    out = []
    for names in spellings.values():
        if len(names) > 1 and _fold(names[0]):
            to = chosen.get("artist:" + _fold(names[0])) or max(names, key=lambda n: (counts[n], n[:1].isupper(), n))
            songs = [t["id"] for t in rows if any(v in names and v != to for v in (t["artist"], t["albumartist"]))]
            out.append({"kind": "spelling", "from": sorted(n for n in names if n != to), "to": to, "ids": songs})
    guests: dict[tuple[str, str], list[int]] = defaultdict(list)
    for t in rows:
        parts = [p for p in SPLIT.split(t["artist"]) if p]
        main = t["albumartist"]
        if main and len(parts) > 1 and parts[0].casefold() == main.casefold():
            guests[(t["artist"], main)].append(t["id"])
    out += [{"kind": "guests", "from": [whole], "to": main, "ids": ids} for (whole, main), ids in sorted(guests.items())]
    return out + _alike(rows)


ALIKE_NAMES = 0.8  # how close two artists' names must be, once folded, to be offered as one ("3 Sud Est", "3rei Sud Est")


def _alike(rows: list[dict]) -> list[dict[str, Any]]:
    """Names that are probably one artist written two ways (István, 2026-12-16): close once folded, and sharing a word, so
    a library of thousands of artists is compared in pairs that can match only. The user approves each one."""
    songs: dict[str, list[int]] = defaultdict(list)
    for t in rows:
        for name in dict.fromkeys([*t["artists"], *t["album_artists"]]):
            songs[name].append(t["id"])
    by_word: dict[str, set[str]] = defaultdict(set)
    for name in songs:
        for word in re.findall(r"\w{3,}", music.fold_words(name)):
            by_word[word].add(name)
    seen, out = set(), []
    for group in by_word.values():
        if len(group) > 60:  # a word as common as "the" or "band" says nothing
            continue
        for a, b in itertools.combinations(sorted(group), 2):
            fa, fb = music.fold(a), music.fold(b)
            if (a, b) in seen or fa == fb or min(len(fa), len(fb)) < 5:
                continue
            seen.add((a, b))
            if difflib.SequenceMatcher(None, fa, fb).ratio() >= ALIKE_NAMES:
                to, other = sorted((a, b), key=lambda n: (-len(songs[n]), n))
                out.append({"kind": "alike", "from": [other], "to": to, "ids": sorted(set(songs[other]))})
    return sorted(out, key=lambda s: s["to"].casefold())


def _renamed_in(credit: str, wanted: set[str], to: str) -> str:
    """A credit such as "3rei Sud Est feat. Lou" with each wanted name, as a whole name, written as `to`."""
    for name in sorted(wanted, key=len, reverse=True):
        if name and name != to:
            credit = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", lambda _: to, credit, flags=re.IGNORECASE)
    return credit


def set_artist(conn, kind: str, names: list[str], to: str) -> int:
    """Writes several names of one artist as one (`spelling`, `alike`, `merge`), or moves guests out of a credit (`guests`).
    A merged name is remembered, so a later MusicBrainz match writes `to` instead (music.spelled)."""
    to, wanted = to.strip()[:300], {n.strip() for n in names if n.strip()}
    if not to or not wanted:
        raise ValueError("Choose an artist and a name for it")
    batch, done = uuid.uuid4().hex, 0
    if kind != "guests":
        music.remember_spelling(conn, "artist", wanted, to)
    folded = {music.fold(n) for n in wanted}
    with _changing:
        rows = []
        for r in conn.execute("SELECT id, artist, albumartist, artists FROM music_tracks").fetchall():
            credited = [n for n in r["artists"].split(music.SEP) if n]
            parts = {music.fold(p) for text in (r["artist"], r["albumartist"]) for p in [text, *music._guests(text), *JOINT_PARTS.split(text)] if p}
            if r["artist"] in wanted or kind != "guests" and (folded & parts or folded & {music.fold(n) for n in credited}):
                rows.append(r)
        for row in _each("Changing the artist", rows):
            tags, extra = {}, None
            credited = [n for n in row["artists"].split(music.SEP) if n]
            if kind != "guests" and folded & {music.fold(n) for n in credited}:  # the file's own list too, or the old name stays on show
                extra = list(dict.fromkeys(to if music.fold(n) in folded else n for n in credited))
            if kind == "guests":
                if row["artist"] in wanted:
                    tags["artist"] = to
                    extra = [p for p in SPLIT.split(row["artist"]) if p]
            else:
                for key in ("artist", "albumartist"):
                    new = to if music.fold(row[key]) in folded else _renamed_in(row[key], wanted, to)
                    if new != row[key]:
                        tags[key] = new
            if tags or extra:
                done += _try(lambda: _write(conn, batch, row["id"], tags, f"Artist: {', '.join(sorted(wanted))} → {to}", extra))
        rescan(conn)
    if kind in ("merge", "alike"):
        _keep_merge(conn, sorted(wanted - {to}), to, batch)
    return done


# A merge is listed (Library care, Artists) until undone: its names, the one kept, and the batch that wrote the files.
MERGES_KEY = "music_artist_merges"
JOINT_PARTS = re.compile(r"\s*(?:&|,| x | and )\s*", re.IGNORECASE)


def merges(conn) -> list[dict[str, Any]]:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (MERGES_KEY,)).fetchone()
    try:
        kept = json.loads(row[0]) if row and row[0] else []
    except ValueError:
        kept = []
    return kept if isinstance(kept, list) else []


def _save_merges(conn, kept: list[dict[str, Any]]) -> None:
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (MERGES_KEY, json.dumps(kept, ensure_ascii=False)))
    conn.commit()


def _keep_merge(conn, names: list[str], to: str, batch: str) -> None:
    if names:
        _save_merges(conn, [{"from": names, "to": to, "batch": batch, "at": _now()}, *merges(conn)])


def undo_merge(conn, batch: str) -> dict[str, int]:
    """Puts a merge back: its files, when it wrote any, and the remembered names, so the old names show apart again."""
    kept = merges(conn)
    found = next((m for m in kept if m.get("batch") == batch), None)
    if found is None:
        raise KeyError(batch)
    if conn.execute("SELECT 1 FROM music_changes WHERE batch = ? AND undone_at = ''", (batch,)).fetchone():
        return undo(conn, batch)  # which forgets the merge too
    _drop_merge(conn, batch)
    return {"undone": 0, "failed": 0}


def _drop_merge(conn, batch: str) -> None:
    kept = merges(conn)
    for m in kept:
        if m.get("batch") == batch:
            music.forget_spelling(conn, "artist", m["from"], m["to"])
    if any(m.get("batch") == batch for m in kept):
        _save_merges(conn, [m for m in kept if m.get("batch") != batch])


# ---------------------------------------------------------------- duplicates and the bin

def duplicates(conn, by_artist: bool = True, by_title: bool = True, by_duration: bool = True, within: float = 2.0) -> list[list[dict]]:
    if not (by_artist or by_title):
        raise ValueError("Match by artist, title or both")
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for t in music_listening.tracks(conn):
        buckets[(_fold(t["artist"]) if by_artist else "", _fold(t["title"]) if by_title else "")].append(t)
    groups = []
    for items in buckets.values():
        if by_duration:
            items = sorted(items, key=lambda t: t["duration"])
            runs = [items[:1]]
            for before, now in zip(items, items[1:]):
                if now["duration"] - before["duration"] <= within:
                    runs[-1].append(now)
                else:
                    runs.append([now])
        else:
            runs = [items]
        groups += [r for r in runs if len(r) > 1]
    root = _root()
    out = []
    for group in groups:
        found = []
        for t in group:
            path = root / t["path"]
            size = path.stat().st_size if path.is_file() else 0
            found.append({"id": t["id"], "path": t["path"], "title": t["title"], "artist": t["artist"], "album": t["album"], "duration": t["duration"],
                          "size": size, "format": path.suffix.lstrip(".").upper(), "plays": t.get("plays", 0), "favourite": t.get("favourite", False)})
        # The one to keep comes first: lossless, then the larger file.
        found.sort(key=lambda f: (f["path"].lower().endswith(LOSSLESS), f["size"], f["plays"]), reverse=True)
        out.append(found)
    return sorted(out, key=lambda g: (g[0]["artist"].casefold(), g[0]["title"].casefold()))


def _stamp(path: str, folders: dict[str, dict[str, os.DirEntry]]) -> str:
    """The times of a song's file and its sidecar files, as `_beside` finds them, from one listing of its folder. Plain strings:
    on thousands of songs, Path objects as keys cost more than the listing."""
    parent, name = os.path.split(path)
    here = folders.get(parent)
    if here is None:
        with os.scandir(parent) as listing:
            here = folders[parent] = {e.name: e for e in listing}
    if name not in here:
        raise FileNotFoundError(path)
    stem = os.path.splitext(name)[0]
    names = [name, *(n for s in SIDECARS if (n := stem + s) in here and here[n].is_file(follow_symlinks=True) and not here[n].is_symlink())]
    return ":".join(str(here[n].stat().st_mtime_ns) for n in names)


def _beside(path: Path) -> list[Path]:
    return [f for s in SIDECARS if (f := path.with_suffix(s)).is_file() and not f.is_symlink()]


def _to_bin(conn, batch: str, path: Path, rel: str, summary: str, extra: dict | None = None) -> None:
    holder = bin_folder() / uuid.uuid4().hex
    holder.mkdir(parents=True)
    _log(conn, batch, "trash", summary, rel, {"holder": holder.name, **(extra or {})})
    shutil.move(str(path), str(holder / path.name))


def trash(conn, ids: list[int], keep: int | None = None) -> int:
    """Moves songs (with their lyrics files) to the bin. With `keep`, playlists, favourites and plays move to that copy."""
    batch, done = uuid.uuid4().hex, 0
    with _changing:
        kept = _file(conn, keep)[2] if keep is not None else None
        for track_id in _each("Moving songs to the bin", ids):
            if keep is not None and int(track_id) == int(keep):
                continue
            row, path, rel = _file(conn, track_id)
            moved = music.repoint(conn, rel, kept) if kept else {}
            for side in _beside(path):
                if not any(path.with_suffix(e).is_file() for e in music.EXTENSIONS if path.with_suffix(e) != path):
                    _to_bin(conn, batch, side, side.relative_to(_root()).as_posix(), "Removed " + side.name)
            _to_bin(conn, batch, path, rel, f"Removed {row['artist']} - {row['title']}",
                    {"added_at": row["added_at"], "uid": row["uid"], "kept": kept, "moved": moved})
            conn.execute("DELETE FROM music_tracks WHERE id = ?", (row["id"],))
            conn.commit()
            done += 1
        rescan(conn)
    return done


def _point_back(conn, rel: str, moved: dict) -> None:
    for uid, position in moved.get("lists", []):
        conn.execute("UPDATE music_playlist_tracks SET path = ? WHERE playlist_uid = ? AND position = ?", (rel, uid, position))
    for uid in moved.get("plays", []):
        conn.execute("UPDATE music_plays SET path = ? WHERE uid = ?", (rel, uid))
    if moved.get("liked"):
        conn.execute("INSERT OR IGNORE INTO music_favourites (path, at) VALUES (?, ?)", (rel, moved["liked"]))


def bin_size() -> int:
    return sum(f.stat().st_size for f in bin_folder().rglob("*") if f.is_file()) if bin_folder().is_dir() else 0


def empty_bin(conn) -> int:
    """Deletes what the bin holds, for good."""
    with _changing:
        freed = bin_size()
        shutil.rmtree(bin_folder(), ignore_errors=True)
        conn.execute("UPDATE music_changes SET undone_at = 'gone' WHERE kind = 'trash' AND undone_at = ''")
        conn.commit()
    return freed


# ---------------------------------------------------------------- the list of changes

def changes(conn, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT batch, MIN(at) AS at, MIN(kind) AS kind, summary, COUNT(*) AS files, SUM(undone_at = '') AS open, MAX(id) AS last "
                        "FROM music_changes GROUP BY batch ORDER BY last DESC LIMIT ?", (limit,))
    return [{"batch": r["batch"], "at": r["at"], "kind": r["kind"], "summary": r["summary"], "files": r["files"], "undo": bool(r["open"])} for r in rows]


def undo(conn, batch: str) -> dict[str, int]:
    """Puts one action back, newest file first. A file that has since moved or gone is left and counted."""
    done = failed = 0
    with _changing:
        rows = conn.execute("SELECT * FROM music_changes WHERE batch = ? AND undone_at = '' ORDER BY id DESC", (batch,)).fetchall()
        if not rows:
            raise KeyError(batch)
        restored: list[tuple[str, str, str]] = []
        for row in _each("Putting files back", rows):
            data = json.loads(row["data"])
            try:
                _revert(conn, row, data)
                conn.execute("UPDATE music_changes SET undone_at = ? WHERE id = ?", (_now(), row["id"]))
                conn.commit()
                done += 1
                if data.get("added_at"):
                    restored.append((data["added_at"], data.get("uid", ""), str(_root() / row["path"])))
            except Exception:
                logger.exception("A change could not be undone")
                failed += 1
        rescan(conn)
        conn.executemany("UPDATE music_tracks SET added_at = ?, uid = COALESCE(NULLIF(?, ''), uid) WHERE path = ?", restored)
        conn.commit()
        _drop_merge(conn, batch)  # an undone merge no longer joins the names on show either
    return {"undone": done, "failed": failed}


def _revert(conn, row, data: dict) -> None:
    root = _root()
    path = root / row["path"]
    if row["kind"] == "trash":
        holder = bin_folder() / data["holder"]
        held = holder / path.name
        if not held.is_file() or path.exists():
            raise ValueError("It is not in the bin, or its place is taken")
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(held), str(path))
        holder.rmdir()
        _point_back(conn, row["path"], data.get("moved") or {})
        return
    if row["kind"] == "move":
        _move(conn, root / data["to"], path)
        return
    if music.inside(root, str(path)) is None:
        raise ValueError("The file is gone")
    audio = _audio(path)
    if row["kind"] == "lyrics":
        audio.set_lyrics(synced=data["synced"], plain=data["plain"])
    else:
        audio.set_tags(data["old"])
        if "artists" in data:
            audio.set_artists(data["artists"])
        if data.get("cover"):
            if row["picture"]:
                audio.set_cover(bytes(row["picture"]))
            else:
                audio.clear_cover()
    audio.save()
    _touched(conn, path)


# ---------------------------------------------------------------- lyrics

def _state(path: Path) -> str:
    found = music_lyrics._beside(path) or music_lyrics._tags(path)
    if not found:
        return "none"
    return "synced" if found[0] and (music_lyrics.SYNCED.search(found[0]) or found[0].lstrip().startswith("<")) else "plain"


def lyrics_overview(conn) -> dict[str, Any]:
    """Which songs have words, and which have them timed. Each file is read once, and again when it changes."""
    root = _root()
    known = {r["path"]: (r["stamp"], r["state"]) for r in conn.execute("SELECT * FROM music_lyrics_state")}
    songs, fresh = [], []
    folders: dict[str, dict[str, os.DirEntry]] = {}
    base = str(root)
    for t in music_listening.tracks(conn):
        try:
            stamp = _stamp(os.path.join(base, t["path"]), folders)
        except OSError:
            continue
        old = known.get(t["path"])
        state = old[1] if old and old[0] == stamp else _state(root / t["path"])
        if not old or old[0] != stamp:
            fresh.append((t["path"], stamp, state))
        songs.append({"id": t["id"], "title": t["title"], "artist": t["artist"], "album": t["album"], "state": state})
    conn.executemany("INSERT OR REPLACE INTO music_lyrics_state (path, stamp, state) VALUES (?, ?, ?)", fresh)
    conn.commit()
    counts = Counter(s["state"] for s in songs)
    return {"songs": songs, "counts": {k: counts.get(k, 0) for k in ("synced", "plain", "none")}, "online": music_lyrics.online(conn)}


def lyrics_of(conn, track_id: int) -> dict[str, str]:
    _, path, _rel = _file(conn, track_id)
    found = music_lyrics._beside(path) or music_lyrics._tags(path) or ("", "")
    return {"synced": found[0], "plain": found[1]}


def _said(words) -> str:
    return " · ".join(w for w in words if w)


def lyrics_search(conn, track_id: int) -> dict[str, Any]:
    """What the online service offers for a song, for choosing by hand, and the stripped words that found it, if those."""
    row, *_ = _file(conn, track_id)
    if not music_lyrics.online(conn):
        raise ValueError("Online lyrics are switched off")
    found, bare = music_lyrics.search(row["artist"], row["title"])
    if found is None:
        raise ValueError("The lyrics service cannot be reached")
    out = []
    for r in found:
        synced, plain = music_lyrics._texts(r)
        out.append({"title": r.get("trackName") or "", "artist": r.get("artistName") or "", "album": r.get("albumName") or "",
                    "duration": r.get("duration") or 0, "synced": synced, "plain": plain})
    asked = (row["artist"], music_lyrics._plain_title(row["title"]))
    return {"results": out[:12], "asked": _said(asked), "instead": _said(bare) if bare else ""}


def set_lyrics(conn, track_id: int, text: str, batch: str = "") -> bool:
    """Writes the words into the song file (timed lines are recognised); empty text removes them. A .lrc or .txt beside
    the song would hide what is written, so it goes to the bin."""
    row, path, rel = _file(conn, track_id)
    text = (text or "").strip()[: music_lyrics.MAX_BYTES]
    synced = text if music_lyrics.SYNCED.search(text) else ""
    batch = batch or uuid.uuid4().hex
    label = f"Lyrics: {row['artist']} - {row['title']}"
    with _changing:
        audio = _audio(path)
        old = audio.get_lyrics()
        for side in _beside(path):
            _to_bin(conn, batch, side, side.relative_to(_root()).as_posix(), label)
        audio.set_lyrics(synced=synced, plain="" if synced else text)
        _log(conn, batch, "lyrics", label, rel, {"synced": old[0], "plain": old[1]})
        audio.save()
        _touched(conn, path)
        conn.execute("DELETE FROM music_lyrics WHERE path = ?", (rel,))
        conn.execute("DELETE FROM music_lyrics_state WHERE path = ?", (rel,))
        conn.commit()
    return True


def fetch_lyrics(conn, ids: list[int], progress: Callable[..., None]) -> str:
    """Asks the online service for each song that needs it and writes what it finds into the file. A song that has plain
    words only takes timed ones, never other plain ones. A miss is remembered, so several songs at once skip it for a while."""
    batch, written, missed, skipped, failed, in_a_row, stopped = uuid.uuid4().hex, 0, 0, 0, 0, 0, 0
    since = (datetime.now(timezone.utc) - timedelta(days=MISS_DAYS)).isoformat(timespec="seconds")
    for n, track_id in enumerate(ids, 1):
        progress(n, len(ids), f"{written} found" + (f", {failed} unanswered" if failed else ""))
        try:
            row, path, rel = _file(conn, track_id)
            have = _state(path)
            if have == "synced" or not (row["artist"] and row["title"]):
                continue
            kept = conn.execute("SELECT synced, plain, at FROM music_lyrics WHERE path = ?", (rel,)).fetchone()
            text = (kept["synced"] if have == "plain" else kept["synced"] or kept["plain"]) if kept else ""
            if not text:
                if kept and len(ids) > 1 and not (kept["synced"] or kept["plain"]) and kept["at"] >= since:
                    skipped += 1
                    continue
                answer = music_lyrics._ask(row)
                if answer is None:
                    failed += 1
                    in_a_row += 1
                    if in_a_row >= GIVE_UP_AFTER:
                        stopped = len(ids) - n
                        break
                    continue
                in_a_row = 0
                text = answer[0] if have == "plain" else answer[0] or answer[1]
                if not text:
                    music_lyrics.keep(conn, rel, "", "")
                    missed += 1
                    continue
            set_lyrics(conn, track_id, text, batch)
            written += 1
        except Exception:
            logger.exception("Lyrics for track %s failed", track_id)
            failed += 1
    conn.execute("UPDATE music_changes SET summary = ? WHERE batch = ?", (f"Lyrics found for {written} songs", batch))
    rescan(conn)
    parts = [f"{written} written", f"{missed} not found"]
    if skipped:
        parts.append(f"{skipped} not asked again yet")
    if failed:
        parts.append(f"{failed} unanswered")
    message = ", ".join(parts)
    if in_a_row >= GIVE_UP_AFTER:
        message = f"The lyrics service is not answering, so the look-up stopped with {stopped} songs left. {message}. Run it again later."
    return message


# ---------------------------------------------------------------- MusicBrainz

def _key(artist: str, album: str) -> str:
    return artist + "\x1f" + album


def albums(conn) -> list[dict[str, Any]]:
    """Every album folder with its songs; `state` is what the last look-up left: "choice" (several fit) or "none" (nothing did),
    or "own" when the user keeps the album's own details (MusicBrainz lacks it) and it is never matched by itself again."""
    root = _root()
    found: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in conn.execute("SELECT * FROM music_tracks ORDER BY discnumber, tracknumber, path"):
        found[(r["albumartist"] or r["artist"], r["album"])].append(dict(r))
    looked = {r["album"]: r["state"] for r in conn.execute("SELECT album, state FROM music_album_lookups")}
    out, real_root = [], root.resolve() if root else None
    for (artist, album), rows in sorted(found.items(), key=lambda x: (x[0][0].casefold(), x[0][1].casefold())):
        if album and music.inside(root, rows[0]["path"], real_root):
            matched = all(r["mb_albumid"] for r in rows)
            out.append({"artist": artist, "album": album, "ids": [r["id"] for r in rows], "matched": matched,
                        "cover": any(r["has_cover"] for r in rows), "state": "" if matched else looked.get(_key(artist, album), "")})
    return out


def find_releases(artist: str, album: str, tracks: int) -> dict[str, Any]:
    """MusicBrainz's releases for an album, asked again without marks when there are none."""
    artist = "" if artist == "Unknown artist" else artist
    found, bare = music_brainz.retried(lambda a, b: music_brainz.search(a, b, tracks), artist, album)
    return {"releases": found, "asked": _said((artist, album)), "instead": _said(bare) if bare else ""}


def find_songs(title: str, artist: str = "", album: str = "") -> dict[str, Any]:
    """MusicBrainz's candidates for one song, asked again without marks when there are none."""
    found, bare = music_brainz.retried(music_brainz.songs, title, artist, album)
    return {"songs": found, "asked": _said((title, artist, album)), "instead": _said(bare) if bare else ""}


def sure_release(candidates: list[dict], tracks: int) -> dict | None:
    """The release to write without asking: the best one with the album's number of tracks, scored SURE_SCORE or more, when no
    candidate of another album (release group) with that number of tracks comes within NEAR of it. Editions of one album may tie."""
    fitting = sorted((c for c in candidates if c["tracks"] == tracks), key=lambda c: -c["score"])
    if not fitting or fitting[0]["score"] < SURE_SCORE:
        return None
    best = fitting[0]
    rivals = [c for c in fitting[1:] if c["score"] >= best["score"] - NEAR and (not best["group"] or c["group"] != best["group"])]
    return None if rivals else best


def _title(text: str) -> str:
    return _fold(music_lyrics._plain_title(text or ""))


PLACEHOLDER = re.compile(r"(track|piste|pista|titel|faixa|untitled|unknown|audiotrack)?\d*")


def _placeholder(title: str) -> bool:
    """A title that names no song: empty, "Track 03", "07", "Untitled"."""
    return bool(PLACEHOLDER.fullmatch(_title(title)))


def _fits(a: str, b: str) -> bool:
    """Two titles (or album names) are one, once case, marks and release extras are gone, a near spelling allowed."""
    a, b = _title(a), _title(b)
    return bool(a and b) and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= ALIKE)


def _same_album(a: str, b: str) -> bool:
    """Two album names are one album: alike, or one is the other with an edition added ("Trains", "Trains (Deluxe)")."""
    x, y = _title(a), _title(b)
    return _fits(a, b) or bool(x and y) and min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x))


def pair(files: list[dict], tracks: list[dict]) -> list[int | None]:
    """Which release track each file is: by title (case, marks and release extras ignored, a near spelling allowed), the
    same disc and number deciding between equals. When the counts are equal, files whose title names no song ("Track 03")
    take the tracks left over in order. A file with a real title and no fitting track gets None and keeps its tags: a
    release with the same number of tracks is no reason to write another song's details into it (István, 2026-12-17)."""
    offers = []
    for i, f in enumerate(files):
        for j, t in enumerate(tracks):
            a, b = _title(f["title"]), _title(t["title"])
            alike = 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0
            if alike >= ALIKE:
                same = int(f.get("tracknumber") or 0) == t["number"] and int(f.get("discnumber") or 1) == t["disc"]
                offers.append((-alike, not same, abs(i - j), i, j))
    out: list[int | None] = [None] * len(files)
    taken: set[int] = set()
    for *_, i, j in sorted(offers):
        if out[i] is None and j not in taken:
            out[i] = j
            taken.add(j)
    if len(files) == len(tracks):
        rest = iter(j for j in range(len(tracks)) if j not in taken)
        out = [next(rest) if j is None and _placeholder(f.get("title") or "") else j for f, j in zip(files, out)]
    return out


def _write_release(conn, batch: str, ids: list[int], release: dict, label: str) -> int:
    rows = [music.track(conn, i) or {"title": ""} for i in ids]
    by_id = dict(zip(ids, rows))
    art = music_brainz.cover(release["id"])
    chosen = music.spellings(conn)
    done = 0
    pairs = [(track_id, release["tracks"][j]) for track_id, j in zip(ids, pair(rows, release["tracks"])) if j is not None]
    for track_id, t in _each("Writing the album", pairs):
        # A name the user chose a spelling for keeps it; otherwise MusicBrainz's spelling is the canonical one. The file's
        # own list of artists follows, or the old spelling would stay on show.
        have = by_id[track_id]
        artist = music.spelled(chosen, "artist", t["artist"] or release["artist"])
        albumartist = music.spelled(chosen, "artist", release["artist"])
        album = music.spelled(chosen, "album", release["title"])
        credited = [n for n in str(have.get("artists") or "").split(music.SEP) if n]
        names = [music.spelled(chosen, "artist", n, next((x for x in (artist, albumartist) if music.fold(x) == music.fold(n)), "")) for n in credited]
        tags = {"title": t["title"], "artist": artist, "albumartist": albumartist, "album": album,
                "tracknumber": str(t["number"]), "tracktotal": str(sum(1 for x in release["tracks"] if x["disc"] == t["disc"])),
                "discnumber": str(t["disc"]), "disctotal": str(release["discs"]), "date": release["date"],
                "musicbrainz_albumid": release["id"], "musicbrainz_trackid": t["recording"], "musicbrainz_releasetrackid": t["id"],
                "musicbrainz_releasegroupid": release["group"], "musicbrainz_albumartistid": release["artist_id"]}
        done += _try(lambda: _write(conn, batch, track_id, tags, label, artists=names if names != credited else None, art=art))
    return done


def _release(release_id: str) -> dict:
    release = music_brainz.release(release_id)
    if release is None:
        raise ValueError("That release was not found")
    return release


def release_pairs(conn, ids: list[int], release_id: str) -> dict[str, Any]:
    """What applying a release would do: each file beside the track it becomes, or none when it keeps its tags."""
    release = _release(release_id)
    rows = [music.track(conn, i) or {"title": ""} for i in ids]
    paired = pair(rows, release["tracks"])
    by_title = sum(1 for r, j in zip(rows, paired) if j is not None and _title(r["title"]) and
                   difflib.SequenceMatcher(None, _title(r["title"]), _title(release["tracks"][j]["title"])).ratio() >= ALIKE)
    return {"tracks": len(release["tracks"]), "files": len(ids), "by_title": by_title, "kept": paired.count(None),
            "pairs": [{"file": r["title"], "track": release["tracks"][j]["title"] if j is not None else ""} for r, j in zip(rows, paired)]}


def apply_release(conn, ids: list[int], release_id: str) -> int:
    """Writes a MusicBrainz release into an album's files, each file into the track pair() gives it."""
    release = _release(release_id)
    with _changing:
        done = _write_release(conn, uuid.uuid4().hex, ids, release, f"Matched {release['artist']} - {release['title']}")
        rescan(conn)
    return done


def _remember(conn, artist: str, album: str, state: str) -> None:
    conn.execute("INSERT OR REPLACE INTO music_album_lookups (album, state, at) VALUES (?, ?, ?)", (_key(artist, album), state, _now()))
    conn.commit()


def keep_own(conn, wanted: list[tuple[str, str]], own: bool = True) -> int:
    """Marks albums as kept with their own details (István, 2026-12-16: MusicBrainz lacks some of his albums), or matchable
    again. Nothing in the files changes, so it is undone by turning it off."""
    for artist, album in wanted:
        if own:
            _remember(conn, artist, album, "own")
        else:
            conn.execute("DELETE FROM music_album_lookups WHERE album = ? AND state = 'own'", (_key(artist, album),))
    conn.commit()
    return len(wanted)


def match_albums(conn, wanted: list[tuple[str, str]] | None, progress: Callable[..., None]) -> str:
    """Matches several albums on MusicBrainz, or every one not matched yet. A release is written only when sure_release
    finds it; otherwise the album waits for a choice by hand. Nothing found is remembered for MISS_DAYS, unless asked alone."""
    every = albums(conn)
    if wanted is None:
        todo = [a for a in every if not a["matched"] and a.get("state") != "own"]
    else:
        keys = {_key(*w) for w in wanted}
        todo = [a for a in every if _key(a["artist"], a["album"]) in keys]
    batch = uuid.uuid4().hex
    matched = choice = missed = skipped = failed = in_a_row = stopped = 0
    since = (datetime.now(timezone.utc) - timedelta(days=MISS_DAYS)).isoformat(timespec="seconds")
    misses = {r["album"] for r in conn.execute("SELECT album FROM music_album_lookups WHERE state = 'none' AND at >= ?", (since,))}
    for n, a in enumerate(todo, 1):
        progress(n, len(todo), f"{matched} matched" + (f", {failed} unanswered" if failed else ""))
        if len(todo) > 1 and _key(a["artist"], a["album"]) in misses:
            skipped += 1
            continue
        found, release = [], None
        try:
            found = find_releases(a["artist"], a["album"], len(a["ids"]))["releases"]
            sure = sure_release(found, len(a["ids"]))
            release = _release(sure["id"]) if sure else None
            if release and len(release["tracks"]) != len(a["ids"]):
                release = None
            if release and None in pair([music.track(conn, i) or {"title": ""} for i in a["ids"]], release["tracks"]):
                release = None  # a song of the folder is not on it: the user chooses (István, 2026-12-17)
        except media_metadata.LookupError_ as exc:
            if exc.status not in (400, 404):
                failed += 1
                in_a_row += 1
                if in_a_row >= GIVE_UP_AFTER:
                    stopped = len(todo) - n
                    break
                continue
        except ValueError:  # the release is gone
            release = None
        except Exception:
            logger.exception("Matching %s - %s failed", a["artist"], a["album"])
            failed += 1
            continue
        in_a_row = 0
        if release:
            with _changing:
                _write_release(conn, batch, a["ids"], release, f"Matched {release['artist']} - {release['title']}")
            conn.execute("DELETE FROM music_album_lookups WHERE album = ?", (_key(a["artist"], a["album"]),))
            matched += 1
        elif found:
            _remember(conn, a["artist"], a["album"], "choice")
            choice += 1
        else:
            _remember(conn, a["artist"], a["album"], "none")
            missed += 1
    conn.execute("UPDATE music_changes SET summary = ? WHERE batch = ?", (f"Matched {matched} albums on MusicBrainz", batch))
    conn.commit()
    if matched:
        rescan(conn)
    parts = [f"{matched} matched", f"{choice} need a choice", f"{missed} not found"]
    if skipped:
        parts.append(f"{skipped} not asked again yet")
    if failed:
        parts.append(f"{failed} unanswered")
    message = ", ".join(parts)
    if in_a_row >= GIVE_UP_AFTER:
        message = f"MusicBrainz is not answering, so the matching stopped with {stopped} albums left. {message}. Run it again later."
    return message


# ---------------------------------------------------------------- single songs on MusicBrainz
# Songs with no MusicBrainz release yet, often "Unknown artist" or "Unknown album" with only a title (István, 2026-12-16).
# A song is recognised by its sound first (AcoustID), then by its title and the details it has; it takes the release
# music_brainz ranks first: the album it names, else the original studio album. Only its details change, never its place.

SONG = "\x1esong"  # music_album_lookups keys a song's look-up as SONG + SEP + its path in the music folder
SURE_SOUND = 0.9  # an AcoustID score this good names the recording by itself
SONG_FIELDS = ("title", "artist", "albumartist", "album", "tracknumber", "discnumber", "date", "country", "release", "recording", "group", "albumartist_id")
UNKNOWN = {"", "unknown artist", "unknown album", "unknown", "[unknown]"}


def _song_key(rel: str) -> str:
    return _key(SONG, rel)


def loose(conn) -> list[dict[str, Any]]:
    """Every song not matched on MusicBrainz, with what its last look-up left (as albums) and whether details are missing."""
    root = _root()
    looked = {r["album"]: r["state"] for r in conn.execute("SELECT album, state FROM music_album_lookups WHERE album LIKE ?", (SONG + "%",))}
    out, real_root = [], root.resolve() if root else None
    for r in conn.execute("SELECT * FROM music_tracks WHERE mb_albumid = '' ORDER BY artist, album, title"):
        if music.inside(root, r["path"], real_root) is None:
            continue
        rel = music_listening.relative(root, r["path"])
        bare = any(str(r[k] or "").strip().casefold() in UNKNOWN for k in ("artist", "album"))
        out.append({"id": r["id"], "title": r["title"], "artist": r["artist"], "album": r["album"], "path": rel, "bare": bare,
                    "state": looked.get(_song_key(rel), "")})
    return out


def _can_listen(conn) -> bool:
    from . import music_acoustid

    return music_acoustid.available() and bool(db.acoustid_key(conn)) and "acoustid" not in db.sources_off(conn)


def _known(text: str) -> str:
    return "" if str(text or "").strip().casefold() in UNKNOWN else str(text).strip()


def song_candidates(conn, track_id: int, by_sound: bool = True) -> tuple[list[dict], bool]:
    """MusicBrainz's rows for one song, the best first, and whether they are sure: by its sound when AcoustID can listen and
    is sure of one song; else by its title, sure only when the best row has the file's own title and artist."""
    from . import music_acoustid

    t = music.track(conn, track_id)
    if t is None:
        raise KeyError(track_id)
    album = _known(t["album"])
    if by_sound and _can_listen(conn):
        path = music.inside(music.folder(), t["path"])
        if path is not None and path.is_file():
            try:
                duration, print_ = music_acoustid.fingerprint(path)
                heard = music_acoustid.lookup(db.acoustid_key(conn), duration, print_)
            except ValueError:
                heard = []
            sure_ids = list(dict.fromkeys(rid for score, rid in heard if score >= SURE_SOUND))[:music_acoustid.MOST]
            if sure_ids:
                rows = music_brainz.recordings(sure_ids, album)
                if rows and len({_title(r["title"]) for r in rows}) == 1:  # every sure recording is the same song
                    return rows, agrees(t, rows[0])
    title, artist = t["title"], _known(t["artist"])
    if not title:
        return [], False
    rows = find_songs(title, artist, album)["songs"]
    best = rows[0] if rows else None
    sure = bool(best and artist and _title(best["title"]) == _title(title) and agrees(t, best))
    return rows, sure


def _same_artist(have: str, row: dict) -> bool:
    names = [row.get("artist") or "", row.get("albumartist") or "", *(row.get("artists") or [])]
    return any(music.fold(have) == music.fold(n) or difflib.SequenceMatcher(None, music.fold(have), music.fold(n)).ratio() >= ALIKE_NAMES
               for n in names if music.fold(n))


def agrees(have: dict, row: dict) -> bool:
    """Whether a MusicBrainz row can be written into a song without asking: it may fill what the song lacks, never turn it
    into another song, another artist's or another album's. A song with its own title, artist or album keeps them, near
    spellings allowed (István, 2026-12-17: songs were moved onto albums they are not on, with all their details changed)."""
    title, artist, album = have.get("title") or "", _known(have.get("artist") or ""), _known(have.get("album") or "")
    if not _placeholder(title) and not _fits(title, row.get("title") or ""):
        return False
    if artist and not _same_artist(artist, row):
        return False
    return not album or _same_album(album, row.get("album") or "")


def find_song(conn, track_id: int, by_sound: bool, title: str = "", artist: str = "", album: str = "") -> dict[str, Any]:
    """For the song window: by its sound, or by the words typed, as Edit song's MusicBrainz search."""
    if by_sound:
        rows, _ = song_candidates(conn, track_id, True)
        return {"songs": rows, "asked": "the song's sound", "instead": ""}
    return find_songs(title, artist, album)


def _write_song(conn, batch: str, track_id: int, row: dict, label: str) -> int:
    chosen = music.spellings(conn)
    have = music.track(conn, track_id) or {}
    artist = music.spelled(chosen, "artist", row.get("artist") or "")
    albumartist = music.spelled(chosen, "artist", row.get("albumartist") or artist)
    tags = {"title": row.get("title") or have.get("title") or "", "artist": artist, "albumartist": albumartist,
            "album": music.spelled(chosen, "album", row.get("album") or ""), "tracknumber": str(row.get("tracknumber") or ""),
            "discnumber": str(row.get("discnumber") or ""), "date": row.get("date") or "", "releasecountry": row.get("country") or "",
            "musicbrainz_albumid": row.get("release") or "", "musicbrainz_trackid": row.get("recording") or "",
            "musicbrainz_releasegroupid": row.get("group") or "", "musicbrainz_albumartistid": row.get("albumartist_id") or ""}
    tags = {k: v for k, v in tags.items() if v}
    names = [music.spelled(chosen, "artist", n) for n in row.get("artists") or [] if n] or None
    art = music_brainz.cover(row["release"]) if row.get("release") and not have.get("has_cover") else None
    return _try(lambda: _write(conn, batch, track_id, tags, label, artists=names, art=art or None))


def apply_song(conn, track_id: int, row: dict) -> int:
    """Writes one MusicBrainz row (as find_song gave it) into a song's file."""
    if not isinstance(row, dict) or not row.get("release") or not row.get("title"):
        raise ValueError("Choose a row first")
    clean = {k: str(row.get(k) or "")[:300] for k in SONG_FIELDS}
    clean["artists"] = [str(n)[:300] for n in row.get("artists") or [] if isinstance(n, str)][:20]
    t = music.track(conn, track_id)
    if t is None:
        raise KeyError(track_id)
    with _changing:
        done = _write_song(conn, uuid.uuid4().hex, track_id, clean, f"Matched {clean['artist']} - {clean['title']}")
        conn.execute("DELETE FROM music_album_lookups WHERE album = ?", (_song_key(music_listening.relative(_root(), t["path"])),))
        rescan(conn)
    return done


def keep_own_songs(conn, ids: list[int], own: bool = True) -> int:
    """As keep_own, for single songs."""
    root = _root()
    for track_id in ids:
        t = music.track(conn, track_id)
        if t is None:
            continue
        key = _song_key(music_listening.relative(root, t["path"]))
        if own:
            conn.execute("INSERT OR REPLACE INTO music_album_lookups (album, state, at) VALUES (?, 'own', ?)", (key, _now()))
        else:
            conn.execute("DELETE FROM music_album_lookups WHERE album = ? AND state = 'own'", (key,))
    conn.commit()
    return len(ids)


def match_songs(conn, wanted: list[int] | None, progress: Callable[..., None]) -> str:
    """Matches several songs, or every one not matched yet (those kept with their own details and recent misses left out).
    A song is written only when song_candidates is sure; otherwise it waits for a choice by hand."""
    every = loose(conn)
    todo = [s for s in every if s["state"] != "own"] if wanted is None else [s for s in every if s["id"] in set(wanted)]
    since = (datetime.now(timezone.utc) - timedelta(days=MISS_DAYS)).isoformat(timespec="seconds")
    misses = {r["album"] for r in conn.execute("SELECT album FROM music_album_lookups WHERE state = 'none' AND at >= ?", (since,))}
    batch = uuid.uuid4().hex
    matched = choice = missed = skipped = failed = in_a_row = stopped = 0
    for n, s in enumerate(todo, 1):
        progress(n, len(todo), f"{matched} matched" + (f", {failed} unanswered" if failed else ""))
        key = _song_key(s["path"])
        if len(todo) > 1 and key in misses:
            skipped += 1
            continue
        try:
            rows, sure = song_candidates(conn, s["id"])
        except media_metadata.LookupError_ as exc:
            if exc.status not in (400, 404):
                failed += 1
                in_a_row += 1
                if in_a_row >= GIVE_UP_AFTER:
                    stopped = len(todo) - n
                    break
            continue
        except Exception:
            logger.exception("Matching the song %s failed", s["path"])
            failed += 1
            continue
        in_a_row = 0
        if rows and sure:
            with _changing:
                _write_song(conn, batch, s["id"], rows[0], f"Matched {rows[0]['artist']} - {rows[0]['title']}")
            conn.execute("DELETE FROM music_album_lookups WHERE album = ?", (key,))
            matched += 1
        else:
            conn.execute("INSERT OR REPLACE INTO music_album_lookups (album, state, at) VALUES (?, ?, ?)", (key, "choice" if rows else "none", _now()))
            choice += bool(rows)
            missed += not rows
        conn.commit()
    conn.execute("UPDATE music_changes SET summary = ? WHERE batch = ?", (f"Matched {matched} songs on MusicBrainz", batch))
    conn.commit()
    if matched:
        rescan(conn)
    parts = [f"{matched} matched", f"{choice} need a choice", f"{missed} not found"]
    if skipped:
        parts.append(f"{skipped} not asked again yet")
    if failed:
        parts.append(f"{failed} unanswered")
    message = ", ".join(parts)
    if in_a_row >= GIVE_UP_AFTER:
        message = f"MusicBrainz is not answering, so the matching stopped with {stopped} songs left. {message}. Run it again later."
    return message


# ---------------------------------------------------------------- names and folders

def templates(conn) -> dict[str, str]:
    return {k: db.get_app_meta(conn, f"music_template_{k}") or v for k, v in TEMPLATES.items()}


def _clean(part: str) -> str:
    part = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", part).strip().strip(".").strip()
    return part.encode("utf-8")[:180].decode("utf-8", "ignore") or "Unknown"


def _target(row: dict, folder_template: str, file_template: str, suffix: str) -> str:
    _check_patterns(folder_template, file_template)
    values: dict[str, Any] = {k: _clean(str(row.get(k) or "")) for k in ("title", "artist")}
    values["genre"] = _clean((music.split_genres(row.get("genre")) or [""])[0])  # a folder per genre: the first one
    values.update(albumartist=_clean(row["albumartist"] or row["artist"] or "Unknown artist"), album=_clean(row["album"] or "Unknown album"),
                  tracknumber=row["tracknumber"] or 0, discnumber=row["discnumber"] or 1, year=(row["date"] or "")[:4])
    try:
        parts = [_clean(p.format(**values)) for p in folder_template.split("/") if p]
        name = _clean(file_template.format(**values))
    except (KeyError, ValueError, IndexError, AttributeError):
        raise ValueError("A pattern may use " + ", ".join("{%s}" % p for p in PLACES)) from None
    return "/".join([*parts, name]) + suffix


@functools.lru_cache(maxsize=64)
def _check_patterns(folder_template: str, file_template: str) -> None:
    """Only a bare name, or a number's zero padding: str.format would otherwise reach into the values. Checked once per
    pattern, not once per song."""
    for pattern in (folder_template, file_template):
        for inside in re.findall(r"\{([^{}]*)\}", pattern):
            name, _, shape = inside.partition(":")
            if name not in PLACES or shape and not re.fullmatch(r"0?\dd", shape):
                raise ValueError("A pattern may use " + ", ".join("{%s}" % p for p in PLACES))


def place_for(conn, row: dict, suffix: str) -> str:
    """Where a new song goes in the music folder, by the folder and file name patterns; with no track number, its title alone."""
    pattern = templates(conn)
    file_pattern = pattern["file"] if row.get("tracknumber") or "tracknumber" not in pattern["file"] else "{title}"
    return _target({"title": "", "artist": "", "albumartist": "", "album": "", "date": "", "genre": "", **row}, pattern["folder"], file_pattern, suffix)


def plan_moves(conn, folder_template: str, file_template: str) -> list[dict[str, Any]]:
    if not file_template.strip() or "/" in file_template:
        raise ValueError("The file name pattern is a name, without folders")
    root = _root()
    out, taken = [], set()
    real_root = root.resolve() if root else None
    base = str(root)
    for r in conn.execute("SELECT * FROM music_tracks ORDER BY path").fetchall():
        if music.inside(root, r["path"], real_root) is None:
            continue
        old = music_listening.relative(root, r["path"])
        new = _target(dict(r), folder_template, file_template, Path(old).suffix)
        if new == old:
            continue
        clash = new.casefold() in taken or (new.casefold() != old.casefold() and os.path.exists(os.path.join(base, new)))
        taken.add(new.casefold())
        out.append({"id": r["id"], "from": old, "to": new, "clash": clash})
    return out


def _move(conn, old: Path, new: Path) -> None:
    root = _root()
    if not old.is_file():
        raise ValueError("The file is gone")
    if new.exists() and not new.samefile(old):
        raise ValueError("Another file is already there")
    if not new.resolve().is_relative_to(root.resolve()):
        raise ValueError("That place is outside the music folder")
    new.parent.mkdir(parents=True, exist_ok=True)
    sides = _beside(old)
    old.rename(new)
    for side in sides:
        if not new.with_suffix(side.suffix).exists():
            side.rename(new.with_suffix(side.suffix))
    conn.execute("UPDATE music_tracks SET path = ? WHERE path = ?", (str(new), str(old)))
    music.repoint(conn, old.relative_to(root).as_posix(), new.relative_to(root).as_posix())
    conn.commit()
    _tidy(old.parent, new.parent)


def _tidy(left: Path, to: Path) -> None:
    """When no music is left in a folder, its cover pictures follow and the empty folders go."""
    root = _root()
    if left == root or not left.is_dir() or any(f.suffix.lower() in music.EXTENSIONS for f in left.rglob("*")):
        return
    for name in music.COVER_NAMES:
        if (left / name).is_file() and not (to / name).exists():
            shutil.move(str(left / name), str(to / name))
    while left != root and left.is_dir() and not any(left.iterdir()):
        left.rmdir()
        left = left.parent


def apply_moves(conn, folder_template: str, file_template: str, ids: list[int]) -> int:
    wanted, root = {int(i) for i in ids}, _root()
    batch, done = uuid.uuid4().hex, 0
    with _changing:
        for m in _each("Renaming files", [m for m in plan_moves(conn, folder_template, file_template) if m["id"] in wanted and not m["clash"]]):
            def work(m=m) -> bool:
                _move(conn, root / m["from"], root / m["to"])
                _log(conn, batch, "move", "Renamed and sorted files", m["from"], {"to": m["to"]})
                return True

            done += _try(work)
        db.set_app_meta(conn, "music_template_folder", folder_template)
        db.set_app_meta(conn, "music_template_file", file_template)
        rescan(conn)
    return done


# ---------------------------------------------------------------- long work, in the background

_job: dict[str, Any] = {"running": False, "name": "", "done": 0, "total": 0, "note": "", "message": ""}
_job_lock = threading.Lock()


def job() -> dict[str, Any]:
    return {**_job, "edit": dict(_edit)}


# A change the page waits for (one at a time, under _changing), counted for its progress bar.
_edit: dict[str, Any] = {"running": False, "name": "", "done": 0, "total": 0}


def _each(name: str, items: list) -> Iterator:
    _edit.update(running=True, name=name, done=0, total=len(items))
    try:
        for n, item in enumerate(items, 1):
            yield item
            _edit["done"] = n
    finally:
        _edit["running"] = False


def start(db_path, name: str, work: Callable[[sqlite3.Connection, Callable[[int, int], None]], str]) -> dict[str, Any]:
    with _job_lock:
        if _job["running"]:
            raise ValueError(f"Still busy: {_job['name']}")
        _job.update(running=True, name=name, done=0, total=0, note="", message="")

    from . import notifications

    seen = {"at": 0.0}

    def run() -> None:
        state = "failed"
        with db.connect(Path(db_path), reuse_schema=True) as conn:

            def progress(done: int, total: int, note: str = "") -> None:
                notifications.check("sound-care")  # the bell's Stop ends the work here, between two songs
                _job.update(done=done, total=total, note=note)
                now = time.monotonic()
                if now - seen["at"] > 2 or done == total:  # the process list follows, without a write per song
                    seen["at"] = now
                    notifications.report(conn, "sound-care", name, done=done, total=total, note=note, kind="sound", url="/sound#/care")

            notifications.report(conn, "sound-care", name, kind="sound", url="/sound#/care")
            try:
                with notifications.stoppable("sound-care"):
                    _job["message"] = work(conn, progress)
                state = "done"
            except notifications.Stopped:
                state = "stopped"
                _job["message"] = notifications.STOPPED
            except Exception:
                logger.exception("%s failed", name)
                _job["message"] = f"{name} failed; see Settings, Logs"
                notifications.problem(conn, f"{name} failed", "See Settings, Logs", key=None)
            finally:
                _job["running"] = False
                notifications.report(conn, "sound-care", name, state, _job["done"], _job["total"], message=_job["message"] or "")

    threading.Thread(target=run, daemon=True).start()
    return job()


# ---------------------------------------------------------------- artists' own pictures

ARTIST_PICTURE = "artist.jpg"  # in the artist's folder, where Jellyfin, Kodi and Navidrome look for it too


def _artist_picture_path(name: str) -> Path:
    root = music.folder()
    if root is None:
        raise ValueError("The music folder is not ready")
    name = name.strip()
    if not name:
        raise ValueError("An artist needs a name")
    path = root / _clean(name) / ARTIST_PICTURE
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("That place is outside the music folder")
    return path


def artist_pictures(names: Any) -> dict[str, int]:
    """The artists among `names` with a picture of their own, each with the picture's time (to tell browsers it changed)."""
    root = music.folder()
    if root is None:
        return {}
    out = {}
    for name in set(names):
        try:
            out[name] = int((root / _clean(name) / ARTIST_PICTURE).stat().st_mtime)
        except (OSError, ValueError):
            continue
    return out


def artist_picture(name: str) -> bytes:
    try:
        return _artist_picture_path(name).read_bytes()
    except OSError:
        raise KeyError(name) from None


def set_artist_picture(name: str, data: bytes) -> bool:
    """Keeps the picture as the artist's artist.jpg (at most 1200 pixels); no data removes it. True when one is kept."""
    path = _artist_picture_path(name)
    art = _picture(data)
    if not art:
        path.unlink(missing_ok=True)
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(art)
    part.replace(path)
    return True



# ---------------------------------------------------------------- matches that made a song another one
# Before 2026-12-17 a match could write another song's details into a file: a release with as many tracks as the folder
# took its files in order, and a song took the first release of a recording heard or named alike (István: songs ended up
# on albums they are not on, with everything changed). Such changes are found in the list of changes and put back.

def _strayed(old: dict, new: dict) -> bool:
    """A match that changed a song's own title or album into one that is not it."""
    for key in ("title", "album"):
        was, now = str(old.get(key) or ""), str(new.get(key) or "")
        alike = _fits if key == "title" else _same_album
        if key in new and _known(was) and not (key == "title" and _placeholder(was)) and now and not alike(was, now):
            return True
    return False


def _followed(rel: str, after: int, moves: list) -> str:
    """Where a file is now, after the renames made since a change."""
    for move in moves:
        if move["id"] > after and move["path"] == rel:
            rel = json.loads(move["data"]).get("to") or rel
    return rel


def wrong_matches(conn) -> list[dict[str, Any]]:
    """Every match still in a file that made the song another one, with the details it had and has. A file changed by
    hand since keeps the change and is left out."""
    root = _root()
    now = {music_listening.relative(root, r["path"]): r for r in conn.execute("SELECT id, path, title, artist, album FROM music_tracks")}
    moves = conn.execute("SELECT id, path, data FROM music_changes WHERE kind = 'move' AND undone_at = '' ORDER BY id").fetchall()
    out = []
    for row in conn.execute("SELECT id, path, data FROM music_changes WHERE kind = 'tags' AND undone_at = '' AND summary LIKE 'Matched %' ORDER BY id"):
        data = json.loads(row["data"])
        old, new = data.get("old") or {}, data.get("new") or {}
        if not _strayed(old, new):
            continue
        t = now.get(_followed(row["path"], row["id"], moves))
        if t is None or any(k in new and str(t[k] or "") != str(new[k] or "") for k in ("title", "album")):
            continue
        out.append({"change": row["id"], "id": t["id"], "title": t["title"], "artist": t["artist"], "album": t["album"],
                    "was": {k: str(old.get(k, t[k]) or "") for k in ("title", "artist", "album")}})
    return out


def put_back(conn, changes: list[int] | None = None) -> int:
    """Gives the songs of wrong_matches (or the ones asked) their own details, cover and artists back, as one change that
    can itself be undone."""
    wanted = None if changes is None else {int(c) for c in changes}
    found = [w for w in wrong_matches(conn) if wanted is None or w["change"] in wanted]
    batch, done = uuid.uuid4().hex, 0
    with _changing:
        for w in found:
            row = conn.execute("SELECT data, picture FROM music_changes WHERE id = ?", (w["change"],)).fetchone()
            data = json.loads(row["data"])
            art = (bytes(row["picture"]) if row["picture"] else b"") if data.get("cover") else None
            done += _try(lambda: _write(conn, batch, w["id"], data["old"], f"Put back {w['was']['title']}", artists=data.get("artists"), art=art))
        conn.execute("UPDATE music_changes SET summary = ? WHERE batch = ?", (f"Put back {done} wrongly matched songs", batch))
        conn.commit()
        if done:
            rescan(conn)
    return done
