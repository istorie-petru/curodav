"""What listening leaves behind: playlists (made by hand or by rules), plays, favourites, and the collections and figures
worked out from them. The phone Media app is the first to use them.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

A track is remembered by its path inside the music folder. A file renamed or moved outside Curodav keeps its number and
what listening knows, and a path a phone kept from before the move still reaches the song (music.repoint). A track
that is not in the index keeps its place in a playlist and is reported as missing. A play carries an id made on the
device, so sending it twice counts once.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import modules, music, music_fill, music_latin, music_loudness

MAX_TRACKS = 5000
RULES = ("artist", "genre", "year_from", "year_to", "favourite", "min_plays", "added_days", "order", "limit")
ORDERS = ("recently_added", "most_played", "title", "year", "random")


def _schema(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS music_playlists (uid TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        rules TEXT NOT NULL DEFAULT '', picture BLOB, picture_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        deleted_at TEXT NOT NULL DEFAULT '')""")
    conn.execute("""CREATE TABLE IF NOT EXISTS music_playlist_tracks (playlist_uid TEXT NOT NULL, position INTEGER NOT NULL, path TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '', artist TEXT NOT NULL DEFAULT '', PRIMARY KEY (playlist_uid, position))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS music_plays (uid TEXT PRIMARY KEY, path TEXT NOT NULL, at TEXT NOT NULL, day TEXT NOT NULL,
        seconds INTEGER NOT NULL DEFAULT 0, title TEXT NOT NULL DEFAULT '', artist TEXT NOT NULL DEFAULT '', album TEXT NOT NULL DEFAULT '')""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_music_plays_day ON music_plays(day)")
    conn.execute("CREATE TABLE IF NOT EXISTS music_favourites (path TEXT PRIMARY KEY, at TEXT NOT NULL)")
    conn.execute("""CREATE TABLE IF NOT EXISTS music_lyrics (path TEXT PRIMARY KEY, synced TEXT NOT NULL DEFAULT '', plain TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT '', at TEXT NOT NULL)""")


modules.migration("music", "002_listening", _schema)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def relative(root: Path, path: str) -> str:
    prefix = str(root).rstrip("/") + "/"
    if path.startswith(prefix):  # plain string work: pathlib's relative_to made a library of thousands of songs slow to list
        return path[len(prefix):]
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return Path(path).name


# The last list made, by what it was made from: the care pages and the library each ask for every song, and the names and readings
# of thousands of songs take a good part of a second to work out again (on a small server, seconds).
_made: dict[str, tuple[int, list[dict[str, Any]]]] = {}
_made_lock = threading.Lock()


def tracks(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every indexed track with its play count and favourite mark, its path told from the music folder. Made again only when
    something it is made from changed; each caller gets its own copy."""
    root = music.folder() or music.place()
    plays = {r["path"]: (r["n"], r["last"]) for r in conn.execute("SELECT path, COUNT(*) AS n, MAX(at) AS last FROM music_plays GROUP BY path")}
    favourites = {r[0] for r in conn.execute("SELECT path FROM music_favourites")}
    rows = conn.execute("SELECT * FROM music_tracks ORDER BY albumartist, artist, album, discnumber, tracknumber, title").fetchall()
    kept, letters, spelled = music_fill.origins(conn), music_latin.shown(conn), music.spellings(conn)
    readings_now = tuple(conn.execute("SELECT COUNT(*), MAX(rowid) FROM music_latin").fetchone()) if letters else ()
    key = hash((str(root), tuple(map(tuple, rows)), tuple(sorted(plays.items())), tuple(sorted(favourites)),
                tuple(sorted((k, tuple(v.items())) for k, v in kept.items())), letters, tuple(sorted(spelled.items())), readings_now))
    place = str(conn.execute("PRAGMA database_list").fetchone()[2])
    with _made_lock:
        made = _made.get(place)
    if made is None or made[0] != key:
        made = (key, _tracks(rows, root, plays, favourites, kept, letters, spelled, conn))
        with _made_lock:
            _made[place] = made
    return [{**t, "artists": list(t["artists"]), "album_artists": list(t["album_artists"]),
             **({"latin": dict(t["latin"])} if "latin" in t else {})} for t in made[1]]


def _tracks(rows, root, plays, favourites, kept, letters, spelled, conn) -> list[dict[str, Any]]:
    out = []
    lists = music.artist_lists(rows, spelled)
    owners = [(album or song or [""])[0] or r["albumartist"] or r["artist"] for r, (song, album) in zip(rows, lists)]
    places = [music_fill.country(kept.get(music.fold(name)), r["releasecountry"]) for r, name in zip(rows, owners)]
    hints = [music_latin.chinese_hint(r["language"] or r["auto_language"], c) for r, c in zip(rows, places)]
    readings = music_latin.kept(conn, [(text, hint) for r, (song, album), hint in zip(rows, lists, hints)
                                       for text in (r["title"], r["album"], r["artist"], r["albumartist"], *song, *album)]) if letters else {}
    for r, (artists, album_artists), place, hint in zip(rows, lists, places, hints):
        rel = relative(root, r["path"])
        count, last = plays.get(rel, (0, ""))
        out.append({"id": r["id"], "uid": r["uid"], "path": rel, "title": r["title"], "artist": r["artist"], "albumartist": r["albumartist"], "album": r["album"],
                    "track": r["tracknumber"], "disc": r["discnumber"], "date": r["date"], "genre": r["genre"], "duration": r["duration"],
                    "added_at": r["added_at"], "has_cover": bool(r["has_cover"]), "version": r["mtime"], "plays": count, "last_played": last,
                    "favourite": rel in favourites, "artists": artists, "album_artists": album_artists,
                    "country": place, "language": r["language"] or r["auto_language"], "matched": bool(r["mb_albumid"]),
                    "gain": music_loudness.of(r)})
        if readings:
            latin = {key: readings[(r[field], hint)] for key, field in (("title", "title"), ("album", "album"), ("artist", "artist"),
                                                                        ("albumartist", "albumartist")) if (r[field], hint) in readings}
            for key, names in (("artists", artists), ("album_artists", album_artists)):
                if any((n, hint) in readings for n in names):
                    latin[key] = [readings.get((n, hint), n) for n in names]
            if latin:
                out[-1]["latin"] = latin
    return out


def in_latin(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The songs as the phone shows them: readings in Latin letters in place of the originals, which stay under "original"."""
    out = []
    for t in found:
        latin = t.get("latin")
        if not latin:
            out.append(t)
            continue
        t = {k: v for k, v in t.items() if k != "latin"}
        t["original"] = {k: t[k] for k in latin}
        t.update(latin)
        out.append(t)
    return out


def _when(value: Any) -> datetime:
    now = datetime.now(timezone.utc)
    if not value:
        return now
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if moment.tzinfo is None:
        raise ValueError("at must carry a time zone")
    return min(moment.astimezone(timezone.utc), now)


def _track_names(conn: sqlite3.Connection, root: Path, rel: str) -> dict[str, str]:
    """The title, artist and album of the song at a path in the music folder, read from its one row (not the whole library)."""
    row = conn.execute("SELECT title, artist, album FROM music_tracks WHERE path = ?", (str(root / rel),)).fetchone()
    return dict(row) if row else {}


def add_plays(conn: sqlite3.Connection, plays: Any) -> int:
    """Keeps plays sent by a device; returns how many were new."""
    if not isinstance(plays, list) or len(plays) > 1000:
        raise ValueError("plays must be a list of at most 1000")
    added, root = 0, music.folder() or music.place()
    for p in plays:
        if not isinstance(p, dict) or not str(p.get("uid") or "") or not str(p.get("path") or ""):
            raise ValueError("each play needs a uid and a path")
        moment = _when(p.get("at"))
        day = str(p.get("day") or moment.date().isoformat())
        date.fromisoformat(day)
        path = music.current(conn, str(p["path"])[:1000])
        t = _track_names(conn, root, path)
        added += conn.execute("INSERT OR IGNORE INTO music_plays (uid, path, at, day, seconds, title, artist, album) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                              (str(p["uid"])[:64], path, moment.isoformat(timespec="seconds"), day, max(0, min(int(p.get("seconds") or 0), 86400)),
                               t.get("title", ""), t.get("artist", ""), t.get("album", ""))).rowcount
    conn.commit()
    return added


def set_favourite(conn: sqlite3.Connection, path: str, on: bool) -> str:
    """Marks or unmarks a song; returns its present path."""
    path = music.current(conn, path)
    if on:
        conn.execute("INSERT OR IGNORE INTO music_favourites (path, at) VALUES (?, ?)", (path[:1000], _now()))
    else:
        conn.execute("DELETE FROM music_favourites WHERE path = ?", (path,))
    conn.commit()
    return path


# Playlists

def _rules(value: Any) -> str:
    if not value:
        return ""
    if not isinstance(value, dict) or any(k not in RULES for k in value):
        raise ValueError(f"rules may hold only: {', '.join(RULES)}")
    clean: dict[str, Any] = {}
    for key, v in value.items():
        if v in (None, ""):
            continue
        if key in ("year_from", "year_to", "min_plays", "added_days", "limit"):
            clean[key] = max(0, int(v))
        elif key == "favourite":
            clean[key] = bool(v)
        elif key == "order":
            if v not in ORDERS:
                raise ValueError(f"order must be one of {', '.join(ORDERS)}")
            clean[key] = v
        else:
            clean[key] = str(v)[:200]
    return json.dumps(clean or {"order": "recently_added"})


def matching(all_tracks: list[dict[str, Any]], rules: dict[str, Any], today: date | None = None, listed: Any = music.GENRES) -> list[str]:
    """The paths a smart playlist's rules pick, in its order. `listed` is the genre list (music.genres)."""
    today = today or date.today()
    out = []
    since = (today - timedelta(days=rules["added_days"])).isoformat() if rules.get("added_days") else ""
    for t in all_tracks:
        year = int(t["date"][:4]) if t["date"][:4].isdigit() else 0
        if rules.get("artist") and rules["artist"].casefold() not in f"{t['artist']}\n{t['albumartist']}".casefold():
            continue
        wanted = rules.get("genre")
        # A genre from the list means that genre among the song's own ("Pop" is not "Synth-Pop"); other words are looked for inside them.
        if wanted and (wanted not in music.split_genres(t["genre"]) if wanted in listed else wanted.casefold() not in t["genre"].casefold()):
            continue
        if rules.get("year_from") and year < rules["year_from"] or rules.get("year_to") and not 0 < year <= rules["year_to"]:
            continue
        if rules.get("favourite") and not t["favourite"]:
            continue
        if t["plays"] < rules.get("min_plays", 0) or since and t["added_at"][:10] < since:
            continue
        out.append(t)
    order = rules.get("order", "recently_added")
    if order == "recently_added":
        out.sort(key=lambda t: t["added_at"], reverse=True)
    elif order == "most_played":
        out.sort(key=lambda t: t["plays"], reverse=True)
    elif order == "year":
        out.sort(key=lambda t: t["date"])
    elif order == "title":
        out.sort(key=lambda t: t["title"].casefold())
    else:
        import random

        random.Random(today.toordinal()).shuffle(out)  # the same shuffle all day, so the list does not jump under the listener
    return [t["path"] for t in out[: rules.get("limit") or 500]]


def playlists(conn: sqlite3.Connection, all_tracks: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Every playlist with its paths; `all_tracks` (tracks()) saves reading the library again."""
    rows = conn.execute("SELECT uid, name, description, rules, picture_at, updated_at FROM music_playlists WHERE deleted_at = '' ORDER BY name COLLATE NOCASE").fetchall()
    if any(r["rules"] for r in rows) and all_tracks is None:
        all_tracks = tracks(conn)
    listed = music.genres(conn)
    out = []
    for r in rows:
        rules = json.loads(r["rules"]) if r["rules"] else None
        paths = matching(all_tracks or [], rules, listed=listed) if rules is not None else [
            x[0] for x in conn.execute("SELECT path FROM music_playlist_tracks WHERE playlist_uid = ? ORDER BY position", (r["uid"],))]
        out.append({"uid": r["uid"], "name": r["name"], "description": r["description"], "rules": rules, "picture": r["picture_at"],
                    "updated_at": r["updated_at"], "tracks": paths})
    return out


def _live(conn: sqlite3.Connection, uid: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM music_playlists WHERE uid = ? AND deleted_at = ''", (uid,)).fetchone()
    if row is None:
        raise KeyError(uid)
    return row


def save_playlist(conn: sqlite3.Connection, body: dict[str, Any], uid: str = "") -> str:
    """Makes a playlist (with the device's uid, so sending twice makes one) or changes the fields given."""
    now = _now()
    if not uid:
        uid = str(body.get("uid") or uuid.uuid4())[:64]
        if conn.execute("SELECT 1 FROM music_playlists WHERE uid = ?", (uid,)).fetchone():
            return uid
        if not str(body.get("name") or "").strip():
            raise ValueError("A playlist needs a name")
        conn.execute("INSERT INTO music_playlists (uid, name, created_at, updated_at) VALUES (?, ?, ?, ?)", (uid, str(body["name"]).strip()[:200], now, now))
    else:
        _live(conn, uid)
    if "name" in body:
        name = str(body["name"] or "").strip()
        if not name:
            raise ValueError("A playlist needs a name")
        conn.execute("UPDATE music_playlists SET name = ? WHERE uid = ?", (name[:200], uid))
    if "description" in body:
        conn.execute("UPDATE music_playlists SET description = ? WHERE uid = ?", (str(body["description"] or "")[:2000], uid))
    if "rules" in body:
        conn.execute("UPDATE music_playlists SET rules = ? WHERE uid = ?", (_rules(body["rules"]), uid))
    if "tracks" in body:
        paths = body["tracks"]
        if not isinstance(paths, list) or len(paths) > MAX_TRACKS or not all(isinstance(p, str) for p in paths):
            raise ValueError(f"tracks must be a list of at most {MAX_TRACKS} paths")
        paths = [music.current(conn, p) for p in paths]
        known = {t["path"]: t for t in tracks(conn)}
        old = {r["path"]: (r["title"], r["artist"]) for r in conn.execute("SELECT path, title, artist FROM music_playlist_tracks WHERE playlist_uid = ?", (uid,))}
        conn.execute("DELETE FROM music_playlist_tracks WHERE playlist_uid = ?", (uid,))
        for i, p in enumerate(paths):
            title, artist = (known[p]["title"], known[p]["artist"]) if p in known else old.get(p, ("", ""))
            conn.execute("INSERT INTO music_playlist_tracks (playlist_uid, position, path, title, artist) VALUES (?, ?, ?, ?, ?)", (uid, i, p, title, artist))
    conn.execute("UPDATE music_playlists SET updated_at = ? WHERE uid = ?", (now, uid))
    conn.commit()
    return uid


def delete_playlist(conn: sqlite3.Connection, uid: str) -> None:
    conn.execute("UPDATE music_playlists SET deleted_at = ? WHERE uid = ? AND deleted_at = ''", (_now(), uid))
    conn.commit()


def restore_playlist(conn: sqlite3.Connection, uid: str) -> None:
    if conn.execute("UPDATE music_playlists SET deleted_at = '' WHERE uid = ?", (uid,)).rowcount == 0:
        raise KeyError(uid)
    conn.commit()


def set_picture(conn: sqlite3.Connection, uid: str, data: bytes) -> None:
    """Keeps a playlist's picture, redrawn as a JPEG of at most 800 pixels; empty data removes it."""
    import io

    from PIL import Image, ImageOps

    _live(conn, uid)
    stored, stamp = None, ""
    if data:
        try:
            with Image.open(io.BytesIO(data)) as img:
                img = ImageOps.exif_transpose(img)
                img.thumbnail((800, 800))
                out = io.BytesIO()
                img.convert("RGB").save(out, format="JPEG", quality=85)
                stored, stamp = out.getvalue(), uuid.uuid4().hex[:10]
        except Exception:
            raise ValueError("That file is not a picture Curodav can read") from None
    conn.execute("UPDATE music_playlists SET picture = ?, picture_at = ?, updated_at = ? WHERE uid = ?", (stored, stamp, _now(), uid))
    conn.commit()


def picture(conn: sqlite3.Connection, uid: str) -> bytes:
    data = _live(conn, uid)["picture"]
    if not data:
        raise KeyError(uid)
    return data


# Collections and figures

def _top(conn: sqlite3.Connection, since: str, until: str = "9999-12-31", minimum: int = 1, limit: int = 100) -> list[str]:
    return [r[0] for r in conn.execute("SELECT path FROM music_plays WHERE day BETWEEN ? AND ? GROUP BY path HAVING COUNT(*) >= ? "
                                       "ORDER BY COUNT(*) DESC, SUM(seconds) DESC, path LIMIT ?", (since, until, minimum, limit))]


def collections(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, Any]]:
    """The collections made from listening. Only those with something in them; each says from which day it counts."""
    today = today or date.today()
    first = conn.execute("SELECT MIN(day) FROM music_plays").fetchone()[0] or ""
    out = []

    def add(key: str, name: str, paths: list[str], since: str = "") -> None:
        if paths:
            out.append({"key": key, "name": name, "since": max(since, first) if since else first, "tracks": paths})

    for year in [r[0] for r in conn.execute("SELECT DISTINCT substr(day, 1, 4) FROM music_plays ORDER BY 1 DESC")]:
        add(f"top-{year}", f"Top {year}", _top(conn, f"{year}-01-01", f"{year}-12-31"), f"{year}-01-01")
    month = today.replace(day=1)
    add("top-month", f"Top of {today:%B}", _top(conn, month.isoformat(), limit=50), month.isoformat())
    add("on-repeat", "On repeat", _top(conn, (today - timedelta(days=30)).isoformat(), minimum=3, limit=50), (today - timedelta(days=30)).isoformat())
    add("recently-played", "Recently played", [r[0] for r in conn.execute("SELECT path FROM music_plays GROUP BY path ORDER BY MAX(at) DESC LIMIT 100")])
    add("most-played", "Most played", _top(conn, "0000-01-01"))
    add("favourites", "Favourites", [r[0] for r in conn.execute("SELECT path FROM music_favourites ORDER BY at DESC")])
    return out


def stats(conn: sqlite3.Connection, start: date, end: date) -> dict[str, Any]:
    lo, hi = start.isoformat(), end.isoformat()
    total = conn.execute("SELECT COUNT(*) AS plays, COALESCE(SUM(seconds), 0) AS seconds, COUNT(DISTINCT day) AS days FROM music_plays WHERE day BETWEEN ? AND ?", (lo, hi)).fetchone()

    def top(query: str) -> list[dict[str, Any]]:
        return [dict(r) for r in conn.execute(query, (lo, hi))]

    return {"from": lo, "to": hi, "plays": total["plays"], "seconds": total["seconds"], "days": total["days"],
            "songs": top("SELECT path, title, artist, COUNT(*) AS plays, SUM(seconds) AS seconds FROM music_plays WHERE day BETWEEN ? AND ? "
                         "GROUP BY path ORDER BY plays DESC, seconds DESC LIMIT 10"),
            "artists": top("SELECT artist, COUNT(*) AS plays, SUM(seconds) AS seconds FROM music_plays WHERE day BETWEEN ? AND ? AND artist != '' "
                           "GROUP BY artist ORDER BY plays DESC, seconds DESC LIMIT 10"),
            "albums": top("SELECT album, artist, COUNT(*) AS plays, SUM(seconds) AS seconds FROM music_plays WHERE day BETWEEN ? AND ? AND album != '' "
                          "GROUP BY album, artist ORDER BY plays DESC, seconds DESC LIMIT 10")}


def library(conn: sqlite3.Connection, today: date | None = None) -> dict[str, Any]:
    """What Sound's page shows: every song, the playlists and the collections. An empty index is read from the folder at
    once; rows waiting to be read again (a new column, a changed file) are read in the background, and `reading` says so,
    so opening Sound never waits for a whole scan (István, 2026-12-13: Home did not show on the first open)."""
    from . import media_calibre_audit

    root, read = music.folder(), music.reader()
    found = tracks(conn)
    if root is not None and read is not None:
        if not found:
            music.scan(conn, root, read)
            found = tracks(conn)
        elif music.unread(conn, root):
            media_calibre_audit.start_job(conn, "music_scan", queue=True)
    state = media_calibre_audit.job_state(conn)
    reading = state.get("job") == "music_scan" and state.get("state") == "running"
    from . import music_care

    names = {n for t in found for n in (*t["artists"], *t["album_artists"])}
    music_fill.nudge(conn, now=False)  # country, language and Latin letters, filled in the background
    music_loudness.nudge(conn)  # songs not yet measured, a few at a time
    return {"tracks": found, "playlists": playlists(conn, found), "collections": collections(conn, today), "reading": reading,
            "artist_pictures": music_care.artist_pictures(names), "letters": music_latin.shown(conn)}

