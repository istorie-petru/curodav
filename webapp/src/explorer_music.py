"""The Music folder of the explorer: artists, albums and genres as folders, tracks as items (plan-next-2026-11-26/music.md).

Folder keys: `music`, `music:artists`, `music:artist:<name>`, `music:albums`, `music:album:<album artist>|<album>`, `music:genres`,
`music:genre:<genre>`, `music:recent`, `music:playlists`, `music:playlist:<uid>`. An album's folder carries the cover of its first track,
a playlist's folder its own picture.
"""

from __future__ import annotations

import sqlite3
from typing import Any
from urllib.parse import urlencode

from . import modules, music

TOP = (("music:artists", "Artists", "mic"), ("music:albums", "Albums", "disc-3"), ("music:genres", "Genres", "tags"), ("music:recent", "Recently added", "clock"),
       ("music:playlists", "Playlists", "list-music"))
_ARTIST = "COALESCE(NULLIF(albumartist, ''), NULLIF(artist, ''), 'Unknown artist')"
_ALBUM = "COALESCE(NULLIF(album, ''), 'Unknown album')"


def enabled() -> bool:
    return modules.is_enabled("library")  # music is part of the Library


def tree(conn: sqlite3.Connection) -> dict[str, Any] | None:
    if not enabled():
        return None
    tracks = conn.execute("SELECT COUNT(*) FROM music_tracks").fetchone()[0]
    counts = _counts(conn)
    return {"key": "music", "name": "Music", "icon": "music", "count": tracks,
            "children": [{"key": k, "name": n, "icon": i, "count": counts[k]} for k, n, i in TOP]}


def _genre_counts(conn) -> dict[str, int]:
    from collections import Counter

    return dict(Counter(g for (text,) in conn.execute("SELECT genre FROM music_tracks WHERE genre != ''") for g in music.split_genres(text)))


def _counts(conn) -> dict[str, int]:
    row = conn.execute(f"SELECT COUNT(DISTINCT {_ARTIST}), COUNT(DISTINCT {_ARTIST} || '|' || {_ALBUM}), COUNT(*) FROM music_tracks").fetchone()
    lists = conn.execute("SELECT COUNT(*) FROM music_playlists WHERE deleted_at = ''").fetchone()[0]
    return {"music:artists": row[0], "music:albums": row[1], "music:genres": len(_genre_counts(conn)), "music:recent": min(row[2], RECENT), "music:playlists": lists}


def _href(folder: str) -> str:
    return "/explorer?" + urlencode({"folder": folder})


def _albums(conn, where: str = "", args: tuple = ()) -> list[dict[str, Any]]:
    rows = conn.execute(f"SELECT {_ARTIST} AS who, {_ALBUM} AS what, COUNT(*) AS n, MIN(id) AS first, MAX(has_cover) AS cover, MIN(date) AS date"
                        f" FROM music_tracks {where} GROUP BY who, what ORDER BY LOWER(who), date, LOWER(what)", args).fetchall()
    return [{"name": r["what"], "href": _href("music:album:" + r["who"] + "|" + r["what"]), "count": r["n"], "icon": "disc-3", "color": "",
             "drop_space": "", "drop_tag": "", "sub": r["who"] + (" · " + r["date"][:4] if r["date"][:4].isdigit() else ""),
             "cover": f"/music/track/{r['first']}/cover?size=300" if r["cover"] else ""} for r in rows]


def subfolders(conn: sqlite3.Connection, folder: str) -> list[dict[str, Any]]:
    def fold(name, key, count, icon):
        return {"name": name, "href": _href(key), "count": count, "icon": icon, "color": "", "drop_space": "", "drop_tag": "", "sub": "", "cover": ""}

    if folder == "music":
        counts = _counts(conn)
        return [fold(n, k, counts[k], i) for k, n, i in TOP]
    if folder == "music:artists":
        rows = conn.execute(f"SELECT {_ARTIST} AS who, COUNT(DISTINCT {_ALBUM}) AS n FROM music_tracks GROUP BY who ORDER BY LOWER(who)").fetchall()
        return [fold(r["who"], "music:artist:" + r["who"], r["n"], "mic") for r in rows]
    if folder.startswith("music:artist:"):
        return _albums(conn, f"WHERE {_ARTIST} = ?", (folder[len("music:artist:"):],))
    if folder == "music:albums":
        return _albums(conn)
    if folder == "music:genres":
        counts = _genre_counts(conn)
        return [fold(g, "music:genre:" + g, n, "tag") for g, n in sorted(counts.items(), key=lambda x: x[0].casefold())]
    if folder.startswith("music:genre:"):  # a song has up to three genres, kept as "a; b; c"
        return _albums(conn, "WHERE '; ' || genre || '; ' LIKE '%; ' || ? || '; %'", (folder[len("music:genre:"):],))
    if folder == "music:playlists":
        from . import music_listening

        return [{**fold(p["name"], "music:playlist:" + p["uid"], len(p["tracks"]), "list-music"), "sub": "Smart playlist" if p["rules"] is not None else "",
                 "cover": f"/music/playlist/{p['uid']}/picture?v={p['picture']}" if p["picture"] else ""} for p in music_listening.playlists(conn)]
    return []


RECENT = 200


def _track(r) -> dict[str, Any]:
    minutes, seconds = divmod(int(r["duration"] or 0), 60)
    return {"type": "track", "uid": str(r["id"]), "title": r["title"], "icon": "music", "color": "blue", "tags": [], "space": "",
            "sub": " · ".join(x for x in (r["artist"], r["album"]) if x), "updated": r["added_at"], "cover": "",
            "open_url": f"/music/track/{r['id']}/stream", "progress": f"{minutes}:{seconds:02d}",
            "number": r["tracknumber"] or "", "artist": r["artist"], "album": r["album"],
            "art": f"/music/track/{r['id']}/cover?size=512" if r["has_cover"] else ""}


def items(conn: sqlite3.Connection, folder: str) -> list[dict[str, Any]]:
    if folder.startswith("music:album:"):
        who, _, what = folder[len("music:album:"):].partition("|")
        rows = conn.execute(f"SELECT * FROM music_tracks WHERE {_ARTIST} = ? AND {_ALBUM} = ? ORDER BY discnumber, tracknumber, LOWER(title)", (who, what)).fetchall()
        return [_track(r) for r in rows]
    if folder == "music:recent":
        return [_track(r) for r in conn.execute("SELECT * FROM music_tracks ORDER BY added_at DESC, id DESC LIMIT ?", (RECENT,))]
    if folder.startswith("music:playlist:"):
        playlist = _playlist(conn, folder[len("music:playlist:"):])
        if playlist is None:
            return []
        rows = {r["path"]: r for r in conn.execute("SELECT * FROM music_tracks")}
        return [_track(rows[p]) for p in playlist["tracks"] if p in rows]
    return []


def _playlist(conn, uid: str) -> dict[str, Any] | None:
    from . import music_listening

    return next((p for p in music_listening.playlists(conn) if p["uid"] == uid), None)


def title(folder: str, conn: sqlite3.Connection | None = None) -> str:
    for prefix in ("music:artist:", "music:genre:"):
        if folder.startswith(prefix):
            return folder[len(prefix):]
    if folder.startswith("music:album:"):
        return folder.partition("|")[2]
    if folder.startswith("music:playlist:"):
        found = _playlist(conn, folder[len("music:playlist:"):]) if conn is not None else None
        return found["name"] if found else "Playlist"
    return dict((k, n) for k, n, _ in TOP).get(folder, "Music")


def parent(folder: str) -> str:
    if folder.startswith("music:artist:"):
        return _href("music:artists")
    if folder.startswith("music:genre:"):
        return _href("music:genres")
    if folder.startswith("music:album:"):
        return _href("music:artist:" + folder[len("music:album:"):].partition("|")[0])
    if folder.startswith("music:playlist:"):
        return _href("music:playlists")
    return _href("music") if ":" in folder else _href("library")


def info(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM music_tracks WHERE id = ?", (int(uid) if uid.isdigit() else -1,)).fetchone()
    if row is None:
        return None
    item = _track(row)
    item["fields"] = [("title", "Title", "type", row["title"]), ("artist", "Artist", "mic", row["artist"]), ("albumartist", "Album artist", "users", row["albumartist"]),
                      ("album", "Album", "disc-3", row["album"]), ("tracknumber", "Track", "hash", str(row["tracknumber"] or "")),
                      ("discnumber", "Disc", "disc", str(row["discnumber"] or "")), ("date", "Date", "calendar", row["date"]), ("genre", "Genre", "tag", row["genre"])]
    item["facts"] = [(k, v) for k, v in (("Length", item["progress"]), ("File", row["path"].rsplit("/", 1)[-1])) if v]
    item["app"] = True
    # The song's own genre stays among the choices when it is not on the list, so it is not lost by looking.
    listed = music.genres(conn)
    others = [row["genre"]] if row["genre"] and row["genre"] not in listed else []
    item["genres"] = [("", "No genre")] + [(g, g) for g in sorted([*listed, *others], key=str.casefold)]
    item["cover"] = item["art"]
    return item
