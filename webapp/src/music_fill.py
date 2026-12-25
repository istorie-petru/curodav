"""Sound fills in a song's country and language, and its readings in Latin letters, by itself (István, 2026-12-17).

It runs in the background after the music folder is scanned (and once in a while when Sound opens), fills only what is
empty, says nothing, and never changes a music file: what it finds is kept in the database (music.py, migration 008).
The user's own values always win: a language in the file, a country chosen for an artist (Library care, a song's
Country row, Add a song).

- Country is the artist's own country (the album artist, else the song's first artist), from MusicBrainz: through a
  matched release when the artist has one, else by name, only when every artist of exactly that name agrees.
- Language, in this order: MusicBrainz's language for the song's matched release, the lyrics (music_language.py), the
  title's script, then what most songs of the same album, then of the same artist, are in.
- What nothing could be found for waits in Library care ("Country and language").

fill_song(conn, track) and fill_artist(name, release) are plain functions, so a later shared fill engine can call them.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import music, music_language, music_latin
from .log import get_logger

log = get_logger("media")

AUTO = True  # tests turn the background runs off
NOT_REAL = {"", "XW", "XE", "XU", "ZZ"}  # MusicBrainz's "worldwide", "Europe", "unknown"
ASK_AGAIN_AFTER = timedelta(days=30)  # an artist nothing was found for is asked about again after this
EVERY = 3600  # seconds between the runs Sound's opening starts
_lock = threading.Lock()
_state = {"running": False, "again": False, "last": 0.0}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- what is kept

def owners(rows: list) -> list[str]:
    """Each row's artist for its country: the album's first artist, else the song's."""
    out = []
    for r, (song, album) in zip(rows, music.artist_lists(rows)):
        out.append((album or song or [""])[0] or r["albumartist"] or r["artist"] or "")
    return out


def origins(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    """Every artist's kept country, by music.fold of the name."""
    return {r["artist"]: {"country": r["country"], "state": r["state"]} for r in conn.execute("SELECT artist, country, state FROM music_origins")}


def country(origin: dict[str, str] | None, tag: str) -> str:
    """A song's country: its artist's, else what the file says, unless that is only "worldwide" or a region."""
    if origin and origin["country"] and origin["state"] in ("found", "own"):
        return origin["country"]
    tag = (tag or "").strip().upper()
    return "" if tag in NOT_REAL else tag


def set_country(conn: sqlite3.Connection, name: str, code: str) -> None:
    """The user's choice for an artist: kept, and never looked up again. An empty code clears it (it is looked up again)."""
    key, code = music.fold(name), (code or "").strip().upper()[:2]
    if not key:
        raise ValueError("Which artist?")
    if code:
        conn.execute("INSERT INTO music_origins (artist, country, state, at) VALUES (?, ?, 'own', ?) "
                     "ON CONFLICT(artist) DO UPDATE SET country = excluded.country, state = 'own', at = excluded.at", (key, code, _now()))
    else:
        conn.execute("DELETE FROM music_origins WHERE artist = ?", (key,))
    conn.commit()


def set_country_of(conn: sqlite3.Connection, ids: list[int], code: str) -> None:
    """A country given to songs (their Country row, Add a song) is their artist's."""
    rows = [r for r in (conn.execute("SELECT * FROM music_tracks WHERE id = ?", (int(i),)).fetchone() for i in ids) if r]
    for name in dict.fromkeys(owners(rows)):
        if name and (code or "").strip().upper() not in NOT_REAL - {""}:
            set_country(conn, name, code)


# ---------------------------------------------------------------- one song, one artist

def _lyrics_text(conn: sqlite3.Connection, track: dict[str, Any]) -> str:
    """The song's words as Sound has them, without asking any service: a file beside it, its tags, or LRCLIB's kept answer."""
    from . import music_lyrics

    root = music.folder() or music.place()
    path = Path(track["path"])
    try:
        found = music_lyrics._beside(path) or music_lyrics._tags(path)
    except OSError:
        found = None
    if found:
        return found[0] or found[1]
    rel = str(track["path"])[len(str(root).rstrip("/")) + 1:] if str(track["path"]).startswith(str(root)) else ""
    row = conn.execute("SELECT synced, plain FROM music_lyrics WHERE path = ?", (rel,)).fetchone() if rel else None
    return (row[0] or row[1]) if row else ""


def fill_song(conn: sqlite3.Connection, track: dict[str, Any]) -> dict[str, str]:
    """What a song's own lyrics and title say about its language: {"language": code} or {}."""
    language = music_language.from_lyrics(_lyrics_text(conn, track)) or music_language.from_title(track.get("title") or "")
    return {"language": language} if language else {}


def fill_artist(name: str, release: str = "") -> dict[str, str] | None:
    """An artist's country from MusicBrainz (and their release's language): see music_brainz.artist_origin."""
    from . import music_brainz

    return music_brainz.artist_origin(name, release)


def chinese(conn: sqlite3.Connection, track: dict[str, Any]) -> bool:
    """Whether a song's Han characters are read as Chinese (its language, else its artist's country, says so)."""
    rows = conn.execute("SELECT * FROM music_tracks WHERE id = ?", (track["id"],)).fetchall()
    if not rows:
        return False
    r, name = rows[0], owners(rows)[0]
    origin = origins(conn).get(music.fold(name))
    return music_latin.chinese_hint(r["language"] or r["auto_language"], country(origin, r["releasecountry"]))


def lyrics_in_latin(conn: sqlite3.Connection, track: dict[str, Any], found: dict[str, Any]) -> dict[str, str]:
    """Found lyrics in Latin letters ({"synced", "plain"}; empty texts when they need none)."""
    hint = chinese(conn, track)
    return {key: music_latin.lyrics(conn, str(found.get(key) or ""), hint) for key in ("synced", "plain")}


# ---------------------------------------------------------------- the passes

def _guesses(conn: sqlite3.Connection) -> int:
    """Songs new or changed since their last guess are read again (lyrics and title). Offline."""
    rows = conn.execute("SELECT id, path, title, mtime FROM music_tracks WHERE filled_mtime != mtime").fetchall()
    for n, r in enumerate(rows, 1):
        guess = fill_song(conn, dict(r)).get("language", "")
        conn.execute("UPDATE music_tracks SET guess_language = ?, filled_mtime = ? WHERE id = ?", (guess, r["mtime"], r["id"]))
        if n % 200 == 0:
            conn.commit()
    conn.commit()
    return len(rows)


def _languages(conn: sqlite3.Connection) -> None:
    """Every song's filled-in language, from what is kept (no file is read): release, own guess, album, artist."""
    rows = conn.execute("SELECT * FROM music_tracks").fetchall()
    releases = {r[0]: r[1] for r in conn.execute("SELECT release, language FROM music_release_languages WHERE language != ''")}
    own = [releases.get(r["mb_albumid"]) or r["guess_language"] for r in rows]
    who = owners(rows)
    albums: dict[tuple, Counter] = defaultdict(Counter)
    artists: dict[str, Counter] = defaultdict(Counter)
    for r, lang, name in zip(rows, own, who):
        if lang:
            albums[(music.fold(name), music.fold(r["album"]))][lang] += 1
            artists[music.fold(name)][lang] += 1

    def most(counts: Counter) -> str:
        top = counts.most_common(2)
        return top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else ""

    for r, lang, name in zip(rows, own, who):
        lang = lang or (most(albums[(music.fold(name), music.fold(r["album"]))]) if r["album"] else "") or most(artists[music.fold(name)])
        if lang != r["auto_language"]:
            conn.execute("UPDATE music_tracks SET auto_language = ? WHERE id = ?", (lang, r["id"]))
    conn.commit()


def _readings(conn: sqlite3.Connection) -> int:
    """Readings in Latin letters for every title, album and artist that needs one. Offline."""
    rows = conn.execute("SELECT * FROM music_tracks").fetchall()
    kept = origins(conn)
    made = 0
    for r, (song, album), name in zip(rows, music.artist_lists(rows), owners(rows)):
        chinese = music_latin.chinese_hint(r["language"] or r["auto_language"], country(kept.get(music.fold(name)), r["releasecountry"]))
        for text in (r["title"], r["album"], *song, *album):
            if music_latin.needs(text) and not music_latin.latin(conn, text, chinese, make=False):
                made += bool(music_latin.latin(conn, text, chinese))
                if made % 100 == 0:
                    conn.commit()
    conn.commit()
    return made


def _online(conn: sqlite3.Connection, stop_at: float) -> None:
    """MusicBrainz, one question a second: languages of matched releases, then artists' countries. A failure ends the pass
    (the next run goes on from there)."""
    from . import music_brainz

    asked = {r[0] for r in conn.execute("SELECT release FROM music_release_languages")}
    for release in [r[0] for r in conn.execute("SELECT DISTINCT mb_albumid FROM music_tracks WHERE mb_albumid != ''") if r[0] not in asked]:
        if time.monotonic() > stop_at:
            return
        language = music_brainz.release_language(release)
        conn.execute("INSERT OR REPLACE INTO music_release_languages (release, language, at) VALUES (?, ?, ?)", (release, language, _now()))
        conn.commit()
    rows = conn.execute("SELECT * FROM music_tracks").fetchall()
    releases: dict[str, Counter] = defaultdict(Counter)
    names: dict[str, str] = {}
    for r, name in zip(rows, owners(rows)):
        if name:
            names.setdefault(music.fold(name), name)
            if r["mb_albumid"]:
                releases[music.fold(name)][r["mb_albumid"]] += 1
    again = (datetime.now(timezone.utc) - ASK_AGAIN_AFTER).isoformat(timespec="seconds")
    done = {r[0] for r in conn.execute("SELECT artist FROM music_origins WHERE state != 'none' OR at > ?", (again,))}
    for key, name in names.items():
        if key in done or not key:
            continue
        if time.monotonic() > stop_at:
            return
        release = releases[key].most_common(1)[0][0] if releases[key] else ""
        found = fill_artist(name, release)
        code = (found or {}).get("country", "")
        conn.execute("INSERT INTO music_origins (artist, country, mbid, state, at) VALUES (?, ?, ?, ?, ?) "
                     "ON CONFLICT(artist) DO UPDATE SET country = excluded.country, mbid = excluded.mbid, state = excluded.state, at = excluded.at "
                     "WHERE music_origins.state != 'own'",
                     (key, code, (found or {}).get("mbid", ""), "found" if code else "none", _now()))
        conn.commit()


def run(conn: sqlite3.Connection, online: bool = True, within: float = 3 * 3600) -> None:
    """One whole pass: offline guesses and readings first (quick), then MusicBrainz, then languages again."""
    _guesses(conn)
    _languages(conn)
    _readings(conn)
    if online:
        try:
            _online(conn, time.monotonic() + within)
        except Exception as exc:  # no network, MusicBrainz busy: tried again on the next run
            log.info("Country and language lookups paused: %s", exc)
        _languages(conn)
        _readings(conn)  # a country found may say a Han title is Chinese


def _loop(db_path: str) -> None:
    from . import db

    while True:
        try:
            with db.connect(Path(db_path), reuse_schema=True) as conn:
                run(conn)
        except Exception:
            log.exception("Filling in country, language and Latin letters failed")
        with _lock:
            if not _state["again"]:
                _state["running"] = False
                return
            _state["again"] = False


def nudge(conn: sqlite3.Connection, now: bool = True) -> None:
    """Starts a background run (one at a time; asked during a run, it runs once more after). now=False is Sound opening:
    then at most one run an hour."""
    if not AUTO:
        return
    row = conn.execute("PRAGMA database_list").fetchone()
    if not (row and row[2]):
        return
    with _lock:
        if not now and time.monotonic() - _state["last"] < EVERY and _state["last"]:
            return
        _state["last"] = time.monotonic()
        if _state["running"]:
            _state["again"] = True
            return
        _state["running"] = True
    threading.Thread(target=_loop, args=(row[2],), name="music-fill", daemon=True).start()


# ---------------------------------------------------------------- what waits for the user

def review(conn: sqlite3.Connection) -> dict[str, Any]:
    """Artists no country was found for, and albums none of whose songs has a language, once they were looked at."""
    rows = conn.execute("SELECT * FROM music_tracks").fetchall()
    kept = origins(conn)
    artists: dict[str, dict[str, Any]] = {}
    albums: dict[tuple, dict[str, Any]] = {}
    for r, name in zip(rows, owners(rows)):
        key = music.fold(name)
        origin = kept.get(key)
        if name and origin and origin["state"] == "none" and not country(None, r["releasecountry"]):
            artists.setdefault(key, {"name": name, "songs": 0})["songs"] += 1
        if r["filled_mtime"] == r["mtime"]:
            spot = albums.setdefault((key, music.fold(r["album"])), {"artist": name, "album": r["album"], "ids": [], "known": False})
            spot["ids"].append(r["id"])
            spot["known"] = spot["known"] or bool(r["language"] or r["auto_language"])
    return {"artists": sorted(artists.values(), key=lambda a: a["name"].casefold()),
            "albums": sorted(({k: v for k, v in a.items() if k != "known"} for a in albums.values() if not a["known"]),
                             key=lambda a: (a["artist"].casefold(), a["album"].casefold()))}
