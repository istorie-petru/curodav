"""Songs recognised by their sound (taken from Forgesmith's providers/acoustid.py): Chromaprint's `fpcalc` makes a fingerprint
of the file, AcoustID names the MusicBrainz recordings that sound like it, and MusicBrainz gives their releases, offered in
Sound's Edit song like a MusicBrainz search. Nothing is written until the user picks a row and saves.

Needs `fpcalc` (Debian: libchromaprint-tools, installed by `curodav-ctl update`) and a free AcoustID application key
(Settings, Library, Find details).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from . import db, media_metadata, music, music_brainz

LOOKUP = "https://api.acoustid.org/v2/lookup"
LISTEN = 120  # seconds of the song the fingerprint is made from, as fpcalc does by default
SURE = 0.5  # AcoustID scores below this are other songs
MOST = 3  # recordings asked about at MusicBrainz


def available() -> bool:
    return shutil.which("fpcalc") is not None


def fingerprint(path: Path) -> tuple[float, str]:
    """The song's length and Chromaprint fingerprint."""
    if not available():
        raise ValueError("Recognising songs needs fpcalc on the server. Run: sudo curodav-ctl update")
    try:
        done = subprocess.run(["fpcalc", "-json", "-length", str(LISTEN), str(path)], capture_output=True, timeout=60, check=False)
        data = json.loads(done.stdout or b"{}")
    except (subprocess.TimeoutExpired, ValueError, OSError):
        data = {}
    if not data.get("fingerprint"):
        raise ValueError("The song's sound could not be read")
    return float(data.get("duration") or 0), str(data["fingerprint"])


def lookup(key: str, duration: float, print_: str) -> list[tuple[float, str]]:
    """AcoustID's recordings for a fingerprint, as (score, MusicBrainz recording id), the surest first."""
    body = urlencode({"client": key, "duration": str(int(round(duration))), "fingerprint": print_, "meta": "recordingids"}).encode()
    try:
        data = media_metadata._json(LOOKUP, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    except media_metadata.LookupError_ as exc:
        if exc.status == 400:  # AcoustID answers a wrong key with 400
            raise ValueError("AcoustID refused the key. Check it in Settings, Library, Find details.") from None
        raise ValueError("AcoustID could not be reached. Try again later.") from None
    if data.get("status") != "ok":
        message = (data.get("error") or {}).get("message") or "no answer"
        raise ValueError(f"AcoustID refused: {message}. Check the key in Settings, Library, Find details.")
    out: list[tuple[float, str]] = []
    for result in data.get("results") or []:
        score = float(result.get("score") or 0)
        out += [(score, r["id"]) for r in result.get("recordings") or [] if r.get("id")]
    return sorted(out, key=lambda r: -r[0])


def identify(conn, track_id: int) -> dict[str, Any]:
    """The candidates for one song from its sound, in the shape of music_care.find_songs."""
    off = db.sources_off(conn)
    if "acoustid" in off:
        raise ValueError("AcoustID is off. Turn it on in Curodav: Settings, Library, Find details.")
    if "musicbrainz" in off:
        raise ValueError("MusicBrainz is off. Turn it on in Curodav: Settings, Library, Find details.")
    key = db.acoustid_key(conn)
    if not key:
        raise ValueError("Recognising songs needs a free AcoustID key: Settings, Library, Find details.")
    t = music.track(conn, track_id)
    if t is None:
        raise KeyError(track_id)
    path = music.inside(music.folder(), t["path"])
    if path is None or not path.is_file():
        raise KeyError(track_id)
    duration, print_ = fingerprint(path)
    seen, ids = set(), []
    for score, rid in lookup(key, duration, print_):
        if score >= SURE and rid not in seen:
            seen.add(rid)
            ids.append(rid)
    songs = music_brainz.recordings(ids[:MOST], t["album"] or "") if ids else []
    return {"songs": songs, "asked": "the song's sound", "instead": ""}
