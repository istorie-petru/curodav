"""MusicBrainz album lookup for the Music module (taken from Forgesmith's providers/musicbrainz.py and artwork.py).

A search lists candidate releases for an album folder; applying one writes its titles, numbers, date and ids into the album's
files by position, and its front cover from the Cover Art Archive when there is one. Requests go through media_metadata's
fetch, one per second, with an application name, since MusicBrainz refuses anonymous clients.
"""

from __future__ import annotations

import threading
import time
from urllib.parse import quote, urlencode

from . import media_metadata, music

BASE = "https://musicbrainz.org/ws/2"
COVERS = "https://coverartarchive.org/release"
AGENT = {"User-Agent": "Curodav/5.1 (self-hosted music library)"}
_lock = threading.Lock()
_last = [0.0]


def _get(path: str, params: dict[str, str]) -> dict:
    for attempt in range(3):
        with _lock:
            wait = 1.05 * (attempt + 1) - (time.monotonic() - _last[0])
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.monotonic()
        try:
            return media_metadata._json(f"{BASE}{path}?{urlencode(params | {'fmt': 'json'})}", headers=AGENT) or {}
        except media_metadata.LookupError_ as exc:
            if "503" not in str(exc) or attempt == 2:
                raise
    return {}


def _escape(s: str) -> str:
    return "".join("\\" + ch if ch in r'\+-!(){}[]^"~*?:/' else ch for ch in s)


def _credit(data: dict) -> str:
    return "".join((ac.get("name") or ac.get("artist", {}).get("name", "")) + (ac.get("joinphrase") or "")
                   for ac in data.get("artist-credit") or [] if isinstance(ac, dict)).strip()


def search(artist: str, album: str, track_count: int = 0) -> list[dict]:
    terms = [f'release:"{_escape(album)}"'] if album else []
    if artist:
        terms.append(f'artist:"{_escape(artist)}"')
    if not terms:
        return []
    found = _get("/release", {"query": " AND ".join(terms), "limit": "10"}).get("releases") or []
    out = [{"id": r["id"], "title": r.get("title") or "", "artist": _credit(r), "date": r.get("date") or "", "country": r.get("country") or "",
            "tracks": r.get("track-count") or 0, "score": int(r.get("score") or 0)} for r in found if r.get("id")]
    out.sort(key=lambda r: (-(r["tracks"] == track_count), -r["score"]))
    return out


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
            "date": data.get("date") or "", "group": group.get("id") or "", "tracks": tracks, "discs": len(data.get("media") or [])}


def cover(release_id: str) -> bytes | None:
    try:
        data = media_metadata._fetch(f"{COVERS}/{quote(release_id)}/front-500", headers=AGENT)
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
