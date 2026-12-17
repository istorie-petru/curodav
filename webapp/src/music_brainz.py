"""MusicBrainz album lookup for the Music module (taken from Forgesmith's providers/musicbrainz.py and artwork.py).

A search lists candidate releases for an album folder; applying one writes its titles, numbers, date and ids into the album's
files by position, and its front cover from the Cover Art Archive when there is one. Requests go through media_metadata's
fetch, one per second, with an application name, since MusicBrainz refuses anonymous clients.
"""

from __future__ import annotations

import threading
import time
import unicodedata
from typing import Any, Callable
from urllib.parse import quote, urlencode

from . import media_metadata, music, release as app_release

BASE = "https://musicbrainz.org/ws/2"
COVERS = "https://coverartarchive.org/release"
AGENT = {"User-Agent": f"Curodav/{app_release.VERSION} (self-hosted music library)"}
TIMEOUT = 15
PATIENCE = 30  # seconds spent asking again; the service often answers "busy, retry in 1 s"
KEPT_FOR, KEPT = 3600, 64
_kept: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()
_last = [0.0]


def _get(path: str, params: dict[str, str]) -> dict:
    url = f"{BASE}{path}?{urlencode(params | {'fmt': 'json'})}"
    held = _kept.get(url)
    if held and time.monotonic() - held[0] < KEPT_FOR:
        return held[1]

    def ask() -> dict:
        with _lock:
            time.sleep(max(0.0, 1.1 - (time.monotonic() - _last[0])))
            _last[0] = time.monotonic()
        return media_metadata._json(url, headers=AGENT, timeout=TIMEOUT) or {}

    data = media_metadata.patiently(ask, PATIENCE)
    if len(_kept) >= KEPT:
        _kept.pop(next(iter(_kept)), None)
    _kept[url] = (time.monotonic(), data)
    return data


def _escape(s: str) -> str:
    return "".join("\\" + ch if ch in r'\+-!(){}[]^"~*?:/' else ch for ch in s)


def _name(ac: dict) -> str:
    """An artist by their own MusicBrainz name, not as one release credits them: "3 Sud Est" credited as "3rei Sud Est" on one
    album would otherwise become two artists (István, 2026-12-16). The user's chosen spellings still win (music.spelled)."""
    return (ac.get("artist") or {}).get("name") or ac.get("name") or ""


def _credit(data: dict) -> str:
    return "".join(_name(ac) + (ac.get("joinphrase") or "") for ac in data.get("artist-credit") or [] if isinstance(ac, dict)).strip()


APOSTROPHES = "'’ʼ‘`´"


def stripped(text: str) -> str:
    """Only letters (of any script, with their accents), digits and single spaces. Apostrophes go, other marks become
    spaces: "What's Up?!" is "Whats Up", "AC/DC" is "AC DC"."""
    kept = "".join("" if c in APOSTROPHES else c if unicodedata.category(c)[0] in "LMN" else " " for c in text)
    return " ".join(kept.split())


def retried(ask: Callable[..., list], *words: str) -> tuple[list, tuple[str, ...] | None]:
    """ask(*words), and when that finds nothing, once more with the words stripped of marks, unless stripping changes
    nothing or leaves nothing. Returns the answer and the stripped words when they were asked."""
    found = ask(*words)
    bare = tuple(stripped(w) for w in words)
    if found or bare == tuple(" ".join(w.split()) for w in words) or not any(bare):
        return found, None
    return ask(*bare), bare


def search(artist: str, album: str, track_count: int = 0) -> list[dict]:
    terms = [f'release:"{_escape(album)}"'] if album else []
    if artist:
        terms.append(f'artist:"{_escape(artist)}"')
    if not terms:
        return []
    found = _get("/release", {"query": " AND ".join(terms), "limit": "10"}).get("releases") or []
    out = [{"id": r["id"], "title": r.get("title") or "", "artist": _credit(r), "date": r.get("date") or "", "country": r.get("country") or "",
            "tracks": r.get("track-count") or 0, "score": int(r.get("score") or 0), "group": (r.get("release-group") or {}).get("id") or ""}
           for r in found if r.get("id")]
    out.sort(key=lambda r: (-(r["tracks"] == track_count), -r["score"]))
    return out


def _same(a: str, b: str) -> bool:
    return "".join(filter(str.isalnum, a.casefold())) == "".join(filter(str.isalnum, b.casefold()))


def songs(title: str, artist: str = "", album: str = "", limit: int = 12) -> list[dict]:
    """A song's details from each release that carries it, the best fit first: the album it already names, else an official
    studio album, the earliest of them. Empty when nothing carries the title."""
    if not title:
        return []
    terms = [f'recording:"{_escape(title)}"'] + ([f'artist:"{_escape(artist)}"'] if artist else [])
    found: list[dict] = []
    for extra in ([f'release:"{_escape(album)}"'] if album else []), []:
        found = _get("/recording", {"query": " AND ".join(terms + extra), "limit": "100"}).get("recordings") or []
        found = [r for r in found if int(r.get("score") or 0) >= 85]
        if found:
            break

    return _ranked(found, title, album, limit)


def _ranked(found: list[dict], title: str, album: str, limit: int) -> list[dict]:
    """One row per release of the recordings, the best fit first and each title, artist, album, year and track once."""

    def rank(pair: tuple[dict, dict]) -> tuple:
        rec, rel = pair
        group = rel.get("release-group") or {}
        return (not (album and _same(rel.get("title") or "", album)), not (title and _same(rec.get("title") or "", title)), rel.get("status") != "Official",
                bool(group.get("secondary-types")), group.get("primary-type") != "Album", rec.get("first-release-date") or "9999",
                rel.get("date") or "9999", -int(rec.get("score") or 0))

    out, seen = [], set()
    for rec, rel in sorted(((rec, rel) for rec in found for rel in rec.get("releases") or []), key=rank):
        one = _details(rec, rel)
        key = (one["title"].casefold(), one["artist"].casefold(), one["album"].casefold(), one["date"][:4], one["tracknumber"])
        if key not in seen:
            seen.add(key)
            out.append(one)
        if len(out) >= limit:
            break
    return out


def recordings(ids: list[str], album: str = "", limit: int = 12) -> list[dict]:
    """The songs of recordings known by their MusicBrainz ids (AcoustID's answer), one row per release, ranked as `songs` ranks."""
    found = []
    for rid in ids:
        rec = _get(f"/recording/{quote(rid)}", {"inc": "releases+artist-credits+media+release-groups"})
        if rec.get("id"):
            for rel in rec.get("releases") or []:  # a lookup by id gives the release's own track list without the offset songs() reads
                for medium in rel.get("media") or []:
                    medium.setdefault("track-offset", next((i for i, t in enumerate(medium.get("tracks") or []) if (t.get("recording") or {}).get("id") == rid), 0))
            found.append(rec)
    return _ranked(found, "", album, limit)


def _details(rec: dict, rel: dict) -> dict[str, Any]:
    medium = (rel.get("media") or [{}])[0]
    number = str(((medium.get("track") or [{}])[0]).get("number") or "")
    names = [_name(ac) for ac in rec.get("artist-credit") or [] if isinstance(ac, dict)]
    return {"title": rec.get("title") or "", "artist": _credit(rec), "artists": [n for n in names if n], "albumartist": _credit(rel) or _credit(rec), "album": rel.get("title") or "",
            "tracknumber": number if number.isdigit() else str(medium["track-offset"] + 1) if "track-offset" in medium else "",
            "discnumber": str(medium.get("position") or ""), "date": rel.get("date") or "", "country": rel.get("country") or "",
            "release": rel.get("id") or "", "recording": rec.get("id") or "", "group": (rel.get("release-group") or {}).get("id") or "",
            "albumartist_id": (((rel.get("artist-credit") or rec.get("artist-credit") or [{}])[0] or {}).get("artist") or {}).get("id", "")}


def release(release_id: str) -> dict | None:
    data = _get(f"/release/{quote(release_id)}", {"inc": "recordings+artist-credits+release-groups"})
    if not data.get("id"):
        return None
    group = data.get("release-group") or {}
    tracks = []
    for medium in data.get("media") or []:
        for t in medium.get("tracks") or []:
            rec = t.get("recording") or {}
            tracks.append({"disc": int(medium.get("position") or 1), "number": int(t.get("position") or 0), "title": t.get("title") or rec.get("title") or "",
                           "artist": _credit(t) or _credit(rec), "recording": rec.get("id") or "", "id": t.get("id") or ""})
    return {"id": data["id"], "title": data.get("title") or "", "artist": _credit(data), "artist_id": ((data.get("artist-credit") or [{}])[0].get("artist") or {}).get("id", ""),
            "date": data.get("date") or "", "country": data.get("country") or "", "group": group.get("id") or "", "tracks": tracks,
            "discs": len(data.get("media") or [])}


def _country(artist: dict) -> str:
    """An artist's country: MusicBrainz's own field, else the country code of their area."""
    code = artist.get("country") or next(iter((artist.get("area") or {}).get("iso-3166-1-codes") or []), "")
    return str(code or "").upper()[:2]


def release_language(release_id: str) -> str:
    """The language a release's words are in, as MusicBrainz has it (ISO 639-3); "" for none, several or no words."""
    rel = _get(f"/release/{quote(release_id)}", {})
    language = str((rel.get("text-representation") or {}).get("language") or "")
    return "" if language in ("mul", "zxx", "und") else language


def artist_origin(name: str, release_id: str = "") -> dict[str, str] | None:
    """Where an artist comes from, and the language of one of their releases: {"country", "mbid", "language"}.
    A matched release names the very artist; otherwise the name is searched and only an answer every artist of exactly
    that name agrees on counts. None when nothing sure was found (the artist waits in Library care)."""
    language = ""
    if release_id:
        rel = _get(f"/release/{quote(release_id)}", {"inc": "artist-credits"})
        language = str((rel.get("text-representation") or {}).get("language") or "")
        language = "" if language in ("mul", "zxx", "und") else language
        artist_id = ((rel.get("artist-credit") or [{}])[0].get("artist") or {}).get("id", "")
        if artist_id:
            found = _get(f"/artist/{quote(artist_id)}", {})
            if _country(found):
                return {"country": _country(found), "mbid": artist_id, "language": language}
    wanted = music.fold(name)
    if not wanted:
        return None
    data = _get("/artist", {"query": f'artist:"{_escape(name)}"', "limit": "10"})
    same = [a for a in data.get("artists") or [] if isinstance(a, dict) and int(a.get("score") or 0) >= 80
            and (music.fold(a.get("name") or "") == wanted or any(music.fold(al.get("name") or "") == wanted for al in a.get("aliases") or []))]
    countries = {_country(a) for a in same}
    if len(countries) != 1 or "" in countries:
        return {"country": "", "mbid": "", "language": language} if language else None
    return {"country": countries.pop(), "mbid": same[0].get("id") or "", "language": language}


def cover(release_id: str) -> bytes | None:
    try:
        data = media_metadata._fetch(f"{COVERS}/{quote(release_id)}/front-500", headers=AGENT, timeout=30)
    except media_metadata.LookupError_:
        return None
    return data if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" else None


def apply(conn, track_ids: list[int], rel: dict, art: bytes | None) -> int:
    """Writes the release into the album's files: the n-th file (in disc and track order) gets the n-th track. Returns files changed."""
    from . import music_tags

    rows = [music.track(conn, i) for i in track_ids]
    changed = 0
    for row, t in zip([r for r in rows if r], rel["tracks"]):
        path = music.inside(music.folder(), row["path"])
        if path is None:
            continue
        audio = music_tags.AudioFile(path)
        audio.set_tags({"title": t["title"], "artist": t["artist"] or rel["artist"], "albumartist": rel["artist"], "album": rel["title"],
                        "tracknumber": str(t["number"]), "tracktotal": str(sum(1 for x in rel["tracks"] if x["disc"] == t["disc"])),
                        "discnumber": str(t["disc"]), "disctotal": str(rel["discs"]), "date": rel["date"],
                        "musicbrainz_albumid": rel["id"], "musicbrainz_trackid": t["recording"], "musicbrainz_releasetrackid": t["id"],
                        "musicbrainz_releasegroupid": rel["group"], "musicbrainz_albumartistid": rel["artist_id"]})
        if art:
            audio.set_cover(art)
        audio.save()
        changed += 1
    return changed
