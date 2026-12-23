"""Music, part of the Library: an index of the one music folder (plan-next-2026-11-26/music.md).

The music lives in one place, `libraries/Music` next to the database: Syncthing syncs it there, the explorer, the player and the
Library read it from there. A local build may point that place at an existing folder once (`CC_MUSIC_DIR` makes it a link), so
nothing is moved or copied; it never comes from a web form, so a browser session cannot point the stream at other files. Tags
are read with mutagen and edited from the explorer's information pane; music_brainz.py fills an album from MusicBrainz.
"""

from __future__ import annotations

import functools
import json
import os
import re
from stat import S_ISLNK, S_ISREG
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from . import images, modules, stable_ids
from .log import get_logger

log = get_logger(__name__)

MODULE_KEY = "library"  # music is part of the Library
EXTENSIONS = (".flac", ".mp3", ".m4a", ".ogg", ".opus", ".wav")
COVER_NAMES = ("cover.jpg", "cover.png", "folder.jpg", "folder.png", "front.jpg")
EDITABLE = ("title", "artist", "albumartist", "album", "tracknumber", "discnumber", "date", "genre", "releasecountry", "language")
# The only genres a song can be given (Forgesmith's list). A file keeps another one until it is changed.
GENRES = (
    "Electronic", "House", "Techno", "Trance", "Ambient", "Drum and Bass", "Dubstep", "Synthwave", "Darkwave", "Industrial", "IDM", "Chillout",
    "Rock", "Alternative", "Indie", "Progressive Rock", "Psychedelic", "Punk", "Grunge", "Hard Rock",
    "Metal", "Heavy Metal", "Death Metal", "Black Metal", "Thrash Metal", "Pop", "Indie Pop", "Synth-Pop",
    "Soul", "R&B", "Funk", "Disco", "Hip-Hop", "Trap", "Lo-fi", "Jazz", "Blues", "Jazz Fusion", "Classical", "Opera", "Baroque",
    "Folk", "Acoustic", "Singer-Songwriter", "Country", "Bluegrass", "Americana",
    "World Music", "Latin", "Reggae", "Gospel", "New Age", "Soundtrack", "Spoken Word", "Comedy",
)


GENRES_KEY = "music_genres"


def genres(conn) -> list[str]:
    """The genre list songs pick from: the user's own (Sound > Settings), else GENRES. Sorted, no doubles."""
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (GENRES_KEY,)).fetchone()
    names = GENRES
    if row and row[0]:
        try:
            kept = json.loads(row[0])
        except ValueError:
            kept = None
        if isinstance(kept, list) and all(isinstance(n, str) for n in kept):
            names = kept
    return sorted(dict.fromkeys(n for n in names if n), key=str.casefold)


def set_genres(conn, names: list[str] | None) -> list[str]:
    """Keeps the user's genre list; None (or an empty list) goes back to the built-in one. Songs keep the genres they have."""
    if names is not None and (not isinstance(names, list) or not all(isinstance(n, str) for n in names)):
        raise ValueError("genres is a list of names")
    clean = list(dict.fromkeys(n.strip()[:100] for n in names or [] if n.strip()))
    if len(clean) > 500:
        raise ValueError("At most 500 genres")
    if clean and sorted(clean, key=str.casefold) != sorted(GENRES, key=str.casefold):
        conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (GENRES_KEY, json.dumps(clean, ensure_ascii=False)))
    else:
        conn.execute("DELETE FROM app_meta WHERE key = ?", (GENRES_KEY,))
    conn.commit()
    return genres(conn)


# A song has up to three genres (István, 2026-12-13). The file keeps them as separate values of its genre field; Curodav
# keeps them as one text, joined by "; ", so every place that passes a song's details around stays one field.
GENRE_SEP = "; "
MAX_GENRES = 3


def split_genres(text: str | None) -> list[str]:
    """A song's genres, in order, without doubles: "Rock; Pop" is Rock and Pop."""
    return list(dict.fromkeys(g.strip() for g in str(text or "").split(";") if g.strip()))


def join_genres(names) -> str:
    return GENRE_SEP.join(dict.fromkeys(n.strip() for n in names if n and n.strip()))


def check_genre(conn, genre: str, kept: str = "") -> None:
    """Refuses more than three genres, and a genre that is not on the list unless the song already has it."""
    wanted = split_genres(genre)
    if len(wanted) > MAX_GENRES:
        raise ValueError("A song has at most three genres")
    allowed, had = set(genres(conn)), set(split_genres(kept))
    if any(g not in allowed and g not in had for g in wanted):
        raise ValueError("Choose a genre from the list")
FIELDS = ("title", "artist", "albumartist", "album", "tracknumber", "discnumber", "date", "genre", "duration", "mb_albumid", "has_cover", "artists",
          "releasecountry", "language")

Reader = Callable[[Path], "dict | None"]
_scanning = threading.Lock()  # one scan at a time, whoever asks


def _schema(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS music_tracks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        path TEXT NOT NULL UNIQUE,
        size INTEGER NOT NULL DEFAULT 0,
        mtime INTEGER NOT NULL DEFAULT 0,
        title TEXT NOT NULL DEFAULT '',
        artist TEXT NOT NULL DEFAULT '',
        albumartist TEXT NOT NULL DEFAULT '',
        album TEXT NOT NULL DEFAULT '',
        tracknumber INTEGER NOT NULL DEFAULT 0,
        discnumber INTEGER NOT NULL DEFAULT 0,
        date TEXT NOT NULL DEFAULT '',
        genre TEXT NOT NULL DEFAULT '',
        duration REAL NOT NULL DEFAULT 0,
        mb_albumid TEXT NOT NULL DEFAULT '',
        has_cover INTEGER NOT NULL DEFAULT 0,
        added_at TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_music_tracks_album ON music_tracks(albumartist, album)")


modules.migration("music", "001_tracks", _schema)


def _artists_schema(conn) -> None:
    if "artists" not in {r[1] for r in conn.execute("PRAGMA table_info(music_tracks)")}:
        conn.execute("ALTER TABLE music_tracks ADD COLUMN artists TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE music_tracks SET mtime = -1")  # read every file's artists once


modules.migration("music", "004_artists", _artists_schema)


def _moves_schema(conn) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS music_moves (old TEXT PRIMARY KEY, new TEXT NOT NULL, at TEXT NOT NULL)")


modules.migration("music", "006_moves", _moves_schema)


def _country_language_schema(conn) -> None:
    """A song's country (the releasecountry tag, as MusicBrainz Picard writes it) and language (ISO 639-3, such as ron or eng)."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(music_tracks)")}
    added = False
    for name in ("releasecountry", "language"):
        if name not in have:
            conn.execute(f"ALTER TABLE music_tracks ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
            added = True
    if added:
        conn.execute("UPDATE music_tracks SET mtime = -1")  # read every file's country and language once, in the background


modules.migration("music", "007_country_language", _country_language_schema)


def _fill_schema(conn) -> None:
    """What Sound fills in by itself (music_fill.py, István 2026-12-17): a song's language guessed from its lyrics or title,
    the artists' countries from MusicBrainz, release languages, and readings in Latin letters (music_latin.py). Kept in
    the database only: the music files are never changed for it."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(music_tracks)")}
    for name, kind in (("guess_language", "TEXT NOT NULL DEFAULT ''"), ("auto_language", "TEXT NOT NULL DEFAULT ''"),
                       ("filled_mtime", "INTEGER NOT NULL DEFAULT 0")):
        if name not in have:
            conn.execute(f"ALTER TABLE music_tracks ADD COLUMN {name} {kind}")
    conn.execute("""CREATE TABLE IF NOT EXISTS music_origins (
        artist TEXT PRIMARY KEY,
        country TEXT NOT NULL DEFAULT '',
        mbid TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL DEFAULT 'found',
        at TEXT NOT NULL DEFAULT '')""")
    conn.execute("CREATE TABLE IF NOT EXISTS music_release_languages (release TEXT PRIMARY KEY, language TEXT NOT NULL DEFAULT '', at TEXT NOT NULL DEFAULT '')")
    conn.execute("""CREATE TABLE IF NOT EXISTS music_latin (
        text TEXT NOT NULL,
        kind TEXT NOT NULL,
        latin TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (text, kind))""")


modules.migration("music", "008_fill", _fill_schema)
modules.migration("music", "009_uids", lambda conn: stable_ids.give(conn, "music_tracks"))


SEP = "\x1f"
# A guest marker or ";" always separates two names; "&", "," and "x" only when one side is known as an artist by itself.
GUEST = re.compile(r"\s*(?:;|[(\[]?\s*\b(?:feat\.?|ft\.?|featuring)\s)\s*", re.IGNORECASE)
JOINT = re.compile(r"\s*(?:&|,| x )\s*", re.IGNORECASE)


def _guests(text: str) -> list[str]:
    first, *rest = GUEST.split(text or "")
    return [p for p in [first.strip(), *(r.strip().rstrip(")]").strip() for r in rest)] if p]


def _split(text: str, tagged: list[str], alone: set[str]) -> list[str]:
    """The artists in a credit. The file's own list wins, as long as it still agrees with the credit."""
    whole = (text or "").casefold()
    if tagged and (any(n.casefold() == whole for n in tagged) or all(n.casefold() in whole for n in tagged)):
        return tagged
    out = []
    for part in _guests(text):
        names = [n for n in JOINT.split(part) if n]
        out += names if len(names) > 1 and any(n.casefold() in alone for n in names) else [part]
    return out


# The spellings the user chose in Library care or a song's window (István, 2026-12-13: a chosen artist or album name must stay,
# not flip back to the most common spelling or to MusicBrainz's after a match). Keyed "artist:<fold>" / "album:<fold>".
SPELLINGS_KEY = "music_spellings"


def fold(name: str) -> str:
    """The letters and digits alone, so spelling variants meet: "Synth Pop", "synth-pop", "SynthPop", "Beyoncé", "Beyonce"."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", (name or "").casefold().replace("&", " and "))
    return "".join(c for c in plain if c.isalnum())


def fold_words(name: str) -> str:
    """As fold, with the spaces between words kept."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", (name or "").casefold().replace("&", " and "))
    return " ".join("".join(c if c.isalnum() else " " for c in plain if not unicodedata.combining(c)).split())


def spellings(conn) -> dict[str, str]:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (SPELLINGS_KEY,)).fetchone()
    try:
        kept = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def remember_spelling(conn, kind: str, names, to: str) -> None:
    """Keeps `to` as the way every name in `names` (and `to` itself) is written from now on."""
    to = (to or "").strip()
    if not to or kind not in ("artist", "album"):
        return
    kept = spellings(conn)
    for name in {*names, to}:
        if fold(name):
            kept[f"{kind}:{fold(name)}"] = to
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (SPELLINGS_KEY, json.dumps(kept, ensure_ascii=False)))
    conn.commit()


def forget_spelling(conn, kind: str, names, unless: str = "") -> None:
    """Drops the kept spelling of every name in `names` that `unless` does not share (a merge undone)."""
    kept = spellings(conn)
    for name in names:
        if fold(name) and fold(name) != fold(unless):
            kept.pop(f"{kind}:{fold(name)}", None)
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (SPELLINGS_KEY, json.dumps(kept, ensure_ascii=False)))
    conn.commit()


def spelled(chosen: dict[str, str], kind: str, name: str, alike: str = "") -> str:
    """How a name is written: the user's chosen spelling first (it wins over MusicBrainz's too), then `alike` when only
    case, marks or punctuation set the two apart, else the name as it is."""
    if not name:
        return name
    key = fold(name)
    if f"{kind}:{key}" in chosen:
        return chosen[f"{kind}:{key}"]
    return alike if alike and fold(alike) == key else name


def artist_lists(rows: list, chosen: dict[str, str] | None = None) -> list[tuple[list[str], list[str]]]:
    """For each row: the song's artists and the album's, every name spelled as the user chose it, else as it is most often."""
    tagged = [[n for n in r["artists"].split(SEP) if n] for r in rows]
    alone = {p.casefold() for r in rows for text in (r["artist"], r["albumartist"]) for p in _guests(text) if not JOINT.search(p)}
    alone |= {n.casefold() for names in tagged for n in names}
    out = []
    for r, names in zip(rows, tagged):
        song = _split(r["artist"], names, alone)
        album = _split(r["albumartist"], names if r["albumartist"] == r["artist"] else [], alone) or song
        out.append((song, album))
    spelled: dict[str, Counter] = defaultdict(Counter)
    for pair in out:
        for name in (*pair[0], *pair[1]):
            spelled[name.casefold()][name] += 1
    chosen = chosen or {}
    best = {key: chosen.get("artist:" + fold(key)) or counts.most_common(1)[0][0] for key, counts in spelled.items()}
    return [tuple(list(dict.fromkeys(best[n.casefold()] for n in names)) for names in pair) for pair in out]


def place() -> Path:
    """The one music folder: `libraries/Music` next to the database."""
    from . import config

    return Path(os.environ.get("CC_DB_PATH") or config.default_db_path()).parent / "libraries" / "Music"


def folder() -> Path | None:
    """The music folder, made on first use; with `CC_MUSIC_DIR` set (a local build), a link to that folder instead."""
    path = place()
    raw = os.environ.get("CC_MUSIC_DIR", "").strip()
    if not path.exists() and not path.is_symlink():
        path.parent.mkdir(parents=True, exist_ok=True)
        if raw and Path(raw).expanduser().is_dir():
            path.symlink_to(Path(raw).expanduser().resolve(), target_is_directory=True)
        else:
            path.mkdir()
    return path if path.is_dir() else None


def _number(value) -> int:
    head = str(value or "").split("/")[0].strip()
    return int(head) if head.isdigit() else 0


def media_type(path: Path) -> str:
    """The audio type by the file's first bytes, since some files carry the wrong extension."""
    with open(path, "rb") as f:
        head = f.read(12)
    if head[4:8] == b"ftyp":
        return "audio/mp4"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    return {b"fLaC": "audio/flac", b"OggS": "audio/ogg", b"RIFF": "audio/wav"}.get(head[:4], "application/octet-stream")


def replay_gain(path: Path) -> float | None:
    """The track's ReplayGain in decibels, from whichever tag the file carries it in."""
    try:
        from mutagen import File

        tags = File(path).tags
        for key, value in tags.items():
            if "replaygain_track_gain" in str(key).lower():
                value = getattr(value, "text", value)
                value = value[0] if isinstance(value, (list, tuple)) else value
                value = bytes(value).decode() if isinstance(value, bytes) else str(value)
                return float(value.strip().lower().removesuffix("db").strip())
    except Exception:  # no tag, no mutagen, or a file it cannot read: play as it is
        pass
    return None


def mutagen_reader() -> Reader | None:
    try:
        from . import music_tags
    except ImportError:
        return None

    def read(path: Path) -> dict | None:
        try:
            audio = music_tags.AudioFile(path)
            tags = audio.get_tags()
        except Exception:
            return None
        return {**{f: tags.get(f, "") for f in EDITABLE}, "duration": audio.duration, "mb_albumid": tags.get("musicbrainz_albumid", ""),
                "has_cover": audio.has_cover(), "artists": SEP.join(n.strip() for n in audio.credited_artists() if n.strip())}

    return read


def reader() -> Reader | None:
    return mutagen_reader()


def _from_path(root: Path, path: Path) -> dict:
    """What the name and folders say, for a file with missing tags: "Artist/Album/03 Title", "Artist/Title" or "Artist - Title"."""
    parts = path.relative_to(root).parts
    number = re.match(r"^(\d{1,3})\s*[-._)]\s*(.+)$", path.stem) or re.match(r"^(0\d)\s+(.+)$", path.stem)  # not "99 Luftballons"
    out = {"tracknumber": number.group(1), "title": number.group(2)} if number else {"title": path.stem}
    if len(parts) >= 3:
        out.update(artist=parts[-3], album=parts[-2])
    elif len(parts) == 2:
        out.update(artist=parts[0])
    named = out["title"].split(" - ", 1)
    if len(named) == 2:
        out.update(artist=named[0], title=named[1])
    return out


def scan(conn, root: Path, read: Reader, progress: "Callable[[int, int], None] | None" = None) -> dict:
    """Brings the index in line with the folder: new and changed files are read, rows of files that are gone are dropped."""
    with _scanning:
        result = _scan(conn, root, read, progress)
    if result["added"] or result["changed"] or result["moved"]:
        from . import music_fill

        music_fill.nudge(conn)
    from . import music_loudness

    music_loudness.nudge(conn)  # new and changed songs are measured in the background
    return result


def _scan(conn, root: Path, read: Reader, progress) -> dict:
    known = {r["path"]: (r["size"], r["mtime"]) for r in conn.execute("SELECT path, size, mtime FROM music_tracks")}
    seen, fresh, changed, unreadable = set(), [], 0, 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    found: list[Path] = []
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        found += [Path(base) / name for name in sorted(files) if name.lower().endswith(EXTENSIONS) and not name.startswith(".")]
    for n, path in enumerate(found, 1):
        if progress:
            progress(n, len(found))
        if n % 100 == 0:
            conn.commit()  # a long first scan must not hold the database's write lock to the end
        key = str(path)
        seen.add(key)
        try:
            st = path.stat()
        except OSError:  # renamed or removed by a sync since the folder was listed
            seen.discard(key)
            continue
        stamp = (st.st_size, int(st.st_mtime))
        if known.get(key) == stamp:
            continue
        tags = read(path)
        if tags is None:
            unreadable += 1
            tags = {}
        values = {f: tags.get(f) or "" for f in FIELDS}
        values["genre"] = join_genres(split_genres(values["genre"]))
        for field, guess in _from_path(root, path).items():
            if field != "title" and not values[field] and (field != "artist" or not values["albumartist"]):
                values[field] = guess
        values["title"] = values["title"] or _from_path(root, path)["title"]
        values["tracknumber"], values["discnumber"] = _number(values["tracknumber"]), _number(values["discnumber"])
        values["duration"] = float(values["duration"] or 0)
        values["has_cover"] = 1 if values["has_cover"] or _folder_cover(path) else 0
        if key in known:
            conn.execute(f"UPDATE music_tracks SET size=?, mtime=?, {', '.join(f + '=?' for f in FIELDS)} WHERE path=?",
                         (*stamp, *(values[f] for f in FIELDS), key))
            changed += 1
        else:
            fresh.append((key, stamp, values))
    gone = {p for p in known if p not in seen}
    added = moved = 0
    for key, stamp, values in fresh:
        old = _moved_from(conn, gone, key, stamp[0], values)
        if old:  # the same song under a new name: it keeps its number, and what listening knows follows it
            gone.discard(old)
            conn.execute(f"UPDATE music_tracks SET path=?, size=?, mtime=?, {', '.join(f + '=?' for f in FIELDS)} WHERE path=?",
                         (key, *stamp, *(values[f] for f in FIELDS), old))
            repoint(conn, _relative(root, old), _relative(root, key))
            moved += 1
            continue
        conn.execute(f"INSERT INTO music_tracks (path, size, mtime, {', '.join(FIELDS)}, added_at) VALUES (?, ?, ?, {', '.join('?' * len(FIELDS))}, ?)",
                     (key, *stamp, *(values[f] for f in FIELDS), now))
        conn.execute("DELETE FROM music_moves WHERE old = ?", (_relative(root, key),))  # a file back at its old place is itself again
        added += 1
    conn.executemany("DELETE FROM music_tracks WHERE path = ?", [(p,) for p in gone])
    conn.commit()
    return {"added": added, "changed": changed, "moved": moved, "removed": len(gone), "unreadable": unreadable}


def _relative(root: Path, path: str) -> str:
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return Path(path).name


def _moved_from(conn, gone: set[str], key: str, size: int, values: dict) -> str:
    """The vanished file a new one is: the same size, length and kind of file. With two alike, the one with the same file name,
    then the one with the same title."""
    if not gone:
        return ""
    rows = conn.execute(f"SELECT path, duration, title FROM music_tracks WHERE size = ? AND path IN ({', '.join('?' * len(gone))})", (size, *gone)).fetchall()
    alike = [r for r in rows if abs(float(r["duration"] or 0) - values["duration"]) < 1 and Path(r["path"]).suffix.lower() == Path(key).suffix.lower()]
    alike.sort(key=lambda r: (Path(r["path"]).name != Path(key).name, r["title"].casefold() != str(values["title"]).casefold()))
    return alike[0]["path"] if alike else ""


def repoint(conn, old: str, new: str) -> dict:
    """Moves what listening knows from one path inside the music folder to another, and remembers the move, so a phone that
    still names the old path reaches the song. Returns what moved, so it can go back."""
    lists = [[r[0], r[1]] for r in conn.execute("SELECT playlist_uid, position FROM music_playlist_tracks WHERE path = ?", (old,))]
    plays = [r[0] for r in conn.execute("SELECT uid FROM music_plays WHERE path = ?", (old,))]
    liked = conn.execute("SELECT at FROM music_favourites WHERE path = ?", (old,)).fetchone()
    conn.execute("UPDATE music_playlist_tracks SET path = ? WHERE path = ?", (new, old))
    conn.execute("UPDATE music_plays SET path = ? WHERE path = ?", (new, old))
    if liked:
        conn.execute("INSERT OR IGNORE INTO music_favourites (path, at) VALUES (?, ?)", (new, liked[0]))
        conn.execute("DELETE FROM music_favourites WHERE path = ?", (old,))
    conn.execute("UPDATE OR IGNORE music_lyrics SET path = ? WHERE path = ?", (new, old))
    conn.execute("UPDATE OR IGNORE music_lyrics_state SET path = ? WHERE path = ?", (new, old))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute("UPDATE music_moves SET new = ?, at = ? WHERE new = ?", (new, now, old))  # an older name follows to the newest
    conn.execute("INSERT OR REPLACE INTO music_moves (old, new, at) VALUES (?, ?, ?)", (old, new, now))
    conn.execute("DELETE FROM music_moves WHERE old = ?", (new,))
    conn.execute("DELETE FROM music_moves WHERE old NOT IN (SELECT old FROM music_moves ORDER BY at DESC LIMIT 5000)")
    return {"lists": lists, "plays": plays, "liked": liked[0] if liked else ""}


def moves(conn) -> dict[str, str]:
    """Every remembered rename, old path to present path, so a phone can carry its own downloads and lists over."""
    return {r["old"]: r["new"] for r in conn.execute("SELECT old, new FROM music_moves ORDER BY at")}


def current(conn, rel: str) -> str:
    """The path a song has now, for a path a phone kept from before a rename or move; any other path as it is."""
    row = conn.execute("SELECT new FROM music_moves WHERE old = ?", (rel,)).fetchone()
    return row[0] if row else rel


def unread(conn, root: Path) -> bool:
    """Rows marked to be read again (a new column). A folder that looks missing or empty is left alone."""
    return bool(conn.execute("SELECT 1 FROM music_tracks WHERE mtime = -1 LIMIT 1").fetchone()) and any(root.glob("*"))


def _folder_cover(path: Path) -> Path | None:
    for name in COVER_NAMES:
        candidate = path.parent / name
        if candidate.is_file():
            return candidate
    return None


def counts(conn) -> dict:
    row = conn.execute("SELECT COUNT(*), COUNT(DISTINCT COALESCE(NULLIF(albumartist, ''), artist) || '|' || album), COUNT(DISTINCT COALESCE(NULLIF(albumartist, ''), artist)),"
                       " COALESCE(SUM(duration), 0) FROM music_tracks").fetchone()
    return {"tracks": row[0], "albums": row[1], "artists": row[2], "hours": round(row[3] / 3600, 1)}


def track(conn, track_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM music_tracks WHERE id = ?", (track_id,)).fetchone()
    return dict(row) if row else None


def inside(root: Path | None, path: str, real_root: Path | None = None) -> Path | None:
    """The file, only when it sits inside the music folder. A loop over many songs passes `real_root` (root.resolve()) once,
    and its songs' folders are then resolved once each rather than once per song."""
    if root is None:
        return None
    if real_root is None:
        resolved = Path(path).resolve()
        return resolved if resolved.is_relative_to(root.resolve()) and resolved.is_file() else None
    try:
        mode = os.lstat(path).st_mode
    except (OSError, ValueError):
        return None
    if S_ISLNK(mode):  # a link points anywhere: resolved on its own
        resolved = Path(path).resolve()
        return resolved if resolved.is_relative_to(real_root) and resolved.is_file() else None
    if not S_ISREG(mode):
        return None
    parent, name = os.path.split(path)
    try:
        folder = _real_folder(parent, int(time.monotonic() // 10))
    except OSError:
        return None
    top = str(real_root)
    if not (folder == top or folder.startswith(top.rstrip(os.sep) + os.sep)):  # compared as text: Path objects cost more than the check
        return None
    return Path(folder, name)


@functools.lru_cache(maxsize=4096)
def _real_folder(folder: str, _period: int) -> str:
    """A folder resolved, kept ten seconds: what a link in its path points at is seen again after that."""
    return os.path.realpath(folder)


def cover(path: Path) -> tuple[bytes, str] | Path | None:
    """The embedded front cover as (bytes, media type), else a cover image in the album folder."""
    try:
        from . import music_tags

        data = music_tags.AudioFile(path).get_cover()
    except Exception:
        data = None
    if data:
        return data, "image/png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    return _folder_cover(path)


def cover_jpeg(found: tuple[bytes, str] | Path, size: int) -> bytes | None:
    """A cover scaled to fit `size` pixels (64 to 1200) as a JPEG; None when it cannot be read, so the original is sent.
    A JPEG is decoded at a reduced scale (draft), which makes a large embedded picture several times cheaper to shrink."""
    size = max(64, min(size, 1200))
    try:
        with images.open_oriented(found[0] if isinstance(found, tuple) else found, size * 2) as img:
            return images.encode(images.fit(img, size), "jpeg", 82)
    except Exception:
        return None


# Covers are made two at a time (2026-12-17: a page of 400 songs asked for all of theirs at once, each decoding a large
# picture, so the server ran out of time and memory and the last covers never came). Ready covers are read beside them.
_COVER_MAKING = threading.BoundedSemaphore(2)
_cover_limiter = None


def cover_limiter():
    """The threads cover requests run on, apart from the ones every other page shares, so a long list of covers never
    keeps the library, a song or a page waiting behind it."""
    global _cover_limiter
    if _cover_limiter is None:
        import anyio

        _cover_limiter = anyio.CapacityLimiter(4)
    return _cover_limiter


def _write_atomic(target: Path, data: bytes) -> None:
    part = target.with_name(target.name + ".part")
    part.write_bytes(data)
    part.replace(target)


def cover_scaled(path: Path, size: int) -> bytes | None:
    """The track's cover scaled to `size` as a JPEG, kept in libraries/MusicCache (beside the music folder, never inside
    it, so nothing syncs it). Each version of a file points (key.ref) at its picture's own fingerprint, and the scaled
    picture is kept once per fingerprint: the songs of an album share one cover, so it is decoded once, not per song.
    None when there is no cover to scale."""
    import hashlib

    size = max(64, min(size, 1200))
    try:
        stat, folder_stat = path.stat(), path.parent.stat()  # the folder's time changes when a cover.jpg comes or goes
    except OSError:
        return None
    key = hashlib.sha1(f"{path}|{stat.st_mtime_ns}|{stat.st_size}|{folder_stat.st_mtime_ns}".encode()).hexdigest()
    root = place().parent / "MusicCache" / "covers"
    cache = root / key[:2]
    old, none, ref = cache / f"{key}-{size}.jpg", cache / f"{key}.none", cache / f"{key}.ref"

    def shared(digest: str) -> Path:
        return root / digest[:2] / f"{digest}-{size}.jpg"

    try:
        return shared(ref.read_text().strip()).read_bytes()
    except (OSError, ValueError):
        pass
    try:
        return old.read_bytes()  # made before covers were shared (5.6.5 to 5.7.0)
    except OSError:
        pass
    if none.exists():
        return None
    with _COVER_MAKING:
        found = cover(path)
        if found is None:
            try:
                cache.mkdir(parents=True, exist_ok=True)
                none.touch()
            except OSError:
                pass
            return None
        try:
            raw = found[0] if isinstance(found, tuple) else found.read_bytes()
        except OSError:
            return None
        digest = hashlib.sha1(raw).hexdigest()
        target = shared(digest)
        try:
            data = target.read_bytes()  # another song of the album made it already
        except OSError:
            data = cover_jpeg((raw, ""), size)
        try:
            cache.mkdir(parents=True, exist_ok=True)
            if data:
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    _write_atomic(target, data)
            _write_atomic(ref, digest.encode())
        except OSError:
            pass  # a read-only cache only costs speed
        return data


WARM_SIZE = 300  # what Sound's album, artist and genre tiles ask for
_WARMING = threading.Lock()


def warm_covers(conn, size: int = WARM_SIZE) -> threading.Thread | None:
    """Makes every album's cover at the tiles' size ahead of time, on one thread at the lowest CPU priority, so a first look
    at the albums reads ready pictures instead of scaling 25 at once (2026-12-23, 0.5-0.7 s a cover on two cores). Albums
    whose cover is ready cost a small read each. None when the folder is not ready or a warm-up is already running."""
    root = folder()
    if root is None or not _WARMING.acquire(blocking=False):
        return None
    try:
        rows = conn.execute("SELECT MIN(id) AS id, path FROM music_tracks WHERE has_cover = 1 "
                            "GROUP BY lower(COALESCE(NULLIF(albumartist, ''), artist, '')), lower(COALESCE(album, ''))").fetchall()
    except Exception:
        _WARMING.release()
        raise
    paths = [r["path"] for r in rows]

    def run() -> None:
        try:
            try:
                os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 19)  # this thread only: pages and songs go first
            except (OSError, AttributeError):
                pass
            for rel in paths:
                path = inside(root, rel)
                if path is not None:
                    cover_scaled(path, size)
        except Exception:
            log.exception("Covers could not be made ahead of time")
        finally:
            _WARMING.release()

    thread = threading.Thread(target=run, name="cover-warm", daemon=True)
    thread.start()
    return thread


def cover_etag(path: Path, size: int) -> str | None:
    """A cover's validator from the file's and its folder's times alone, so a browser that has the cover gets a 304 without
    the picture being read or scaled again (a list of songs asks for all its covers each time it is shown)."""
    import hashlib

    try:
        stat, folder_stat = path.stat(), path.parent.stat()
    except OSError:
        return None
    key = f"{path}|{stat.st_mtime_ns}|{stat.st_size}|{folder_stat.st_mtime_ns}|{max(64, min(size, 1200)) if size else 0}"
    return '"' + hashlib.sha1(key.encode()).hexdigest()[:20] + '"'


def cover_answer(path: Path, size: int) -> tuple[bytes, str] | Path | None:
    """What a cover request sends: the scaled JPEG when a size is asked and it can be made, else the picture as it is."""
    small = cover_scaled(path, size) if size else None
    if small:
        return small, "image/jpeg"
    return cover(path)


def write_tags(conn, track_id: int, changes: dict[str, str]) -> dict:
    """Writes the changed tags into the file and the index. Only the editable fields; the file must sit in the music folder."""
    from . import music_tags

    row = track(conn, track_id)
    path = inside(folder(), row["path"]) if row else None
    if path is None:
        raise KeyError(track_id)
    clean = {k: str(v or "").strip() for k, v in changes.items() if k in EDITABLE}
    for k in ("tracknumber", "discnumber"):
        if clean.get(k) and not clean[k].isdigit():
            raise ValueError("A track or disc number is a whole number")
    check_genre(conn, clean.get("genre", ""), row["genre"])
    if "genre" in clean:
        clean["genre"] = join_genres(split_genres(clean["genre"]))
    audio = music_tags.AudioFile(path)
    audio.set_tags(clean)
    audio.save()
    st = path.stat()
    values = {k: (_number(v) if k in ("tracknumber", "discnumber") else v) for k, v in clean.items()}
    if values.get("title") == "":
        values["title"] = path.stem
    sets = ", ".join(f"{k} = ?" for k in values)
    conn.execute(f"UPDATE music_tracks SET {sets}, size = ?, mtime = ? WHERE id = ?", (*values.values(), st.st_size, int(st.st_mtime), track_id))
    conn.commit()
    return track(conn, track_id)
