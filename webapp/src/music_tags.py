"""Tags, cover and lyrics of an audio file in one field set for FLAC, MP3, M4A, Ogg Vorbis and Opus (taken from Forgesmith's audiofile.py).

The format comes from the file's content, not its extension, since some files are named wrongly. MP3 keeps MusicBrainz ids in
TXXX frames and M4A in freeform iTunes atoms, keyed by the field name.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from mutagen.flac import FLAC, Picture
from mutagen.mp3 import MP3
from mutagen.id3 import (
    APIC, COMM, TALB, TBPM, TCMP, TCOM, TCON, TCOP,
    TDOR, TDRC, TEXT, TIT2, TLAN, TMOO, TPE1, TPE2, TPE3, TPOS, TPUB, TRCK,
    TSRC, TXXX, USLT,
)
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm
from mutagen.oggvorbis import OggVorbis
from mutagen.oggopus import OggOpus

SIMPLE_FIELDS: tuple[str, ...] = (
    "title", "artist", "albumartist", "album", "date", "originaldate",
    "genre", "composer", "conductor", "lyricist", "label", "copyright",
    "isrc", "comment", "mood", "language",
    "releasestatus", "releasecountry", "barcode",
    "musicbrainz_releasetrackid", "musicbrainz_trackid",
    "musicbrainz_albumid", "musicbrainz_artistid",
    "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
)
NUMBER_PAIRS: tuple[tuple[str, str], ...] = (
    ("tracknumber", "tracktotal"),
    ("discnumber", "disctotal"),
)
BOOL_FIELDS: tuple[str, ...] = ("compilation",)
ALL_TEXT_FIELDS: tuple[str, ...] = (
    SIMPLE_FIELDS + tuple(f for pair in NUMBER_PAIRS for f in pair)
    + BOOL_FIELDS + ("bpm",)
)


class UnsupportedFormatError(Exception):
    pass


def _kind(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(12)
    if head[:4] == b"fLaC":
        return "flac"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return "id3"
    return ""


def _jpeg_or_png(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return "image/jpeg"



def _genres(values) -> str:
    """A song's genres as one text, "Rock; Pop": every value of the field, each perhaps itself "a; b"."""
    seen: dict[str, None] = {}
    for v in values:
        for g in str(v).split(";"):
            if g.strip():
                seen[g.strip()] = None
    return "; ".join(seen)


def _values(field: str, value: str) -> list[str]:
    """What a field is written as: genres as separate values (players list each), every other field as one."""
    if field == "genre":
        return [g.strip() for g in str(value).split(";") if g.strip()] or [str(value)]
    return [str(value)]

class AudioFile:
    """Load once, read and write the canonical fields, then save()."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        kind = _kind(self.path)
        if kind == "flac":
            self._backend, self._audio = "flac", FLAC(str(self.path))
        elif kind == "id3":
            self._backend, self._audio = "id3", MP3(str(self.path))
            if self._audio.tags is None:
                self._audio.add_tags()
        elif kind == "mp4":
            self._backend, self._audio = "mp4", MP4(str(self.path))
        elif kind == "ogg":
            self._backend = "vorbis"
            try:
                self._audio = OggOpus(str(self.path))
            except Exception:
                self._audio = OggVorbis(str(self.path))
        else:
            raise UnsupportedFormatError(f"not an audio file Curodav can tag: {self.path.name}")

    

    @property
    def duration(self) -> float:
        info = getattr(self._audio, "info", None)
        return float(getattr(info, "length", 0) or 0)

    @property
    def bitrate(self) -> int:
        info = getattr(self._audio, "info", None)
        return int(getattr(info, "bitrate", 0) or 0)

    @property
    def sample_rate(self) -> int:
        info = getattr(self._audio, "info", None)
        return int(getattr(info, "sample_rate", 0) or 0)


    def get_tags(self) -> dict[str, str]:
        if self._backend in ("flac", "vorbis"):
            return self._get_tags_vorbis()
        if self._backend == "id3":
            return self._get_tags_id3()
        return self._get_tags_mp4()

    def _get_tags_vorbis(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for f in SIMPLE_FIELDS:
            vals = self._audio.get(f)
            if vals:
                out[f] = _genres(vals) if f == "genre" else str(vals[0]).strip()
        for num, tot in NUMBER_PAIRS:
            v = self._audio.get(num)
            if v:
                out[num] = str(v[0]).split("/")[0].strip()
            t = self._audio.get(tot) or self._audio.get(f"total{num.replace('number','s')}")
            if t:
                out[tot] = str(t[0]).strip()
        comp = self._audio.get("compilation")
        if comp:
            out["compilation"] = str(comp[0]).strip()
        bpm = self._audio.get("bpm")
        if bpm:
            out["bpm"] = str(bpm[0]).strip()
        return out

    def _get_tags_id3(self) -> dict[str, str]:
        tags = self._audio.tags
        out: dict[str, str] = {}
        simple_frame = {
            "title": "TIT2", "artist": "TPE1", "albumartist": "TPE2",
            "album": "TALB", "genre": "TCON", "composer": "TCOM",
            "conductor": "TPE3", "lyricist": "TEXT", "label": "TPUB",
            "copyright": "TCOP", "isrc": "TSRC",
        }
        for field, frame_id in simple_frame.items():
            fr = tags.get(frame_id)
            if fr is not None:
                out[field] = (_genres(fr.text) if field == "genre" else str(fr.text[0]).strip()) if fr.text else ""
        for field, frame_id in (("date", "TDRC"), ("originaldate", "TDOR"),
                                 ("language", "TLAN"), ("mood", "TMOO")):
            fr = tags.get(frame_id)
            if fr is not None and fr.text:
                out[field] = str(fr.text[0]).strip()
        comm = tags.get("COMM::eng") or tags.get("COMM::XXX")
        if comm is None:
            for k in tags.keys():
                if k.startswith("COMM"):
                    comm = tags.get(k); break
        if comm is not None and comm.text:
            out["comment"] = str(comm.text[0]).strip()
        trck = tags.get("TRCK")
        if trck is not None and trck.text:
            parts = str(trck.text[0]).split("/")
            out["tracknumber"] = parts[0].strip()
            if len(parts) > 1:
                out["tracktotal"] = parts[1].strip()
        tpos = tags.get("TPOS")
        if tpos is not None and tpos.text:
            parts = str(tpos.text[0]).split("/")
            out["discnumber"] = parts[0].strip()
            if len(parts) > 1:
                out["disctotal"] = parts[1].strip()
        tcmp = tags.get("TCMP")
        if tcmp is not None and tcmp.text:
            out["compilation"] = "1" if str(tcmp.text[0]).strip() in ("1", "true", "True") else ""
        tbpm = tags.get("TBPM")
        if tbpm is not None and tbpm.text:
            out["bpm"] = str(tbpm.text[0]).strip()
        txxx_fields = (
            "releasestatus", "releasecountry", "barcode",
            "musicbrainz_releasetrackid", "musicbrainz_trackid",
            "musicbrainz_albumid", "musicbrainz_artistid",
            "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
        )
        for field in txxx_fields:
            fr = tags.get(f"TXXX:{field}")
            if fr is not None and fr.text:
                out[field] = str(fr.text[0]).strip()
        return out

    def _get_tags_mp4(self) -> dict[str, str]:
        tags = self._audio.tags or {}
        out: dict[str, str] = {}
        simple_atom = {
            "title": "\xa9nam", "artist": "\xa9ART", "albumartist": "aART",
            "album": "\xa9alb", "date": "\xa9day", "genre": "\xa9gen",
            "composer": "\xa9wrt", "comment": "\xa9cmt", "copyright": "cprt",
        }
        for field, atom in simple_atom.items():
            v = tags.get(atom)
            if v:
                out[field] = _genres(v) if field == "genre" else str(v[0]).strip()
        trkn = tags.get("trkn")
        if trkn:
            n, t = trkn[0]
            if n: out["tracknumber"] = str(n)
            if t: out["tracktotal"] = str(t)
        disk = tags.get("disk")
        if disk:
            n, t = disk[0]
            if n: out["discnumber"] = str(n)
            if t: out["disctotal"] = str(t)
        if "cpil" in tags:
            out["compilation"] = "1" if tags.get("cpil") else ""
        tmpo = tags.get("tmpo")
        if tmpo:
            out["bpm"] = str(tmpo[0])
        freeform_fields = (
            "originaldate", "conductor", "lyricist", "label", "isrc",
            "mood", "language", "releasestatus", "releasecountry", "barcode",
            "musicbrainz_releasetrackid", "musicbrainz_trackid",
            "musicbrainz_albumid", "musicbrainz_artistid",
            "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
        )
        for field in freeform_fields:
            key = f"----:com.apple.iTunes:{field}"
            v = tags.get(key)
            if v:
                try:
                    out[field] = bytes(v[0]).decode("utf-8", "replace").strip()
                except Exception:
                    pass
        return out


    def set_tags(self, tags: dict[str, str]) -> None:
        """Write canonical fields. An empty string clears that field."""
        if self._backend in ("flac", "vorbis"):
            self._set_tags_vorbis(tags)
        elif self._backend == "id3":
            self._set_tags_id3(tags)
        else:
            self._set_tags_mp4(tags)

    def _set_tags_vorbis(self, tags: dict[str, str]) -> None:
        for key, value in tags.items():
            key_up = key
            if value:
                self._audio[key_up] = _values(key_up, value)
            elif key_up in self._audio:
                del self._audio[key_up]

    def _set_tags_id3(self, tags: dict[str, str]) -> None:
        t = self._audio.tags
        simple_frame = {
            "title": (TIT2, "text"), "artist": (TPE1, "text"),
            "albumartist": (TPE2, "text"), "album": (TALB, "text"),
            "genre": (TCON, "text"), "composer": (TCOM, "text"),
            "conductor": (TPE3, "text"), "lyricist": (TEXT, "text"),
            "label": (TPUB, "text"), "copyright": (TCOP, "text"),
            "isrc": (TSRC, "text"), "date": (TDRC, "text"),
            "originaldate": (TDOR, "text"), "language": (TLAN, "text"),
            "mood": (TMOO, "text"),
        }
        for field, (frame_cls, _) in simple_frame.items():
            if field not in tags:
                continue
            value = tags[field]
            frame_id = frame_cls.__name__
            if value:
                t.setall(frame_id, [frame_cls(encoding=3, text=_values(field, value))])
            else:
                t.delall(frame_id)
        if "comment" in tags:
            t.delall("COMM")
            if tags["comment"]:
                t.setall("COMM", [COMM(encoding=3, lang="eng", desc="", text=[tags["comment"]])])
        if "tracknumber" in tags or "tracktotal" in tags:
            n = tags.get("tracknumber", "") or (t.get("TRCK").text[0].split("/")[0] if t.get("TRCK") else "")
            tot = tags.get("tracktotal", "")
            if not tot and t.get("TRCK") and "/" in str(t.get("TRCK").text[0]):
                tot = str(t.get("TRCK").text[0]).split("/", 1)[1]
            value = f"{n}/{tot}" if n and tot else (n or "")
            if value:
                t.setall("TRCK", [TRCK(encoding=3, text=[value])])
            else:
                t.delall("TRCK")
        if "discnumber" in tags or "disctotal" in tags:
            n = tags.get("discnumber", "") or (t.get("TPOS").text[0].split("/")[0] if t.get("TPOS") else "")
            tot = tags.get("disctotal", "")
            if not tot and t.get("TPOS") and "/" in str(t.get("TPOS").text[0]):
                tot = str(t.get("TPOS").text[0]).split("/", 1)[1]
            value = f"{n}/{tot}" if n and tot else (n or "")
            if value:
                t.setall("TPOS", [TPOS(encoding=3, text=[value])])
            else:
                t.delall("TPOS")
        if "compilation" in tags:
            v = tags["compilation"]
            if v:
                t.setall("TCMP", [TCMP(encoding=3, text=["1"])])
            else:
                t.delall("TCMP")
        if "bpm" in tags:
            v = tags["bpm"]
            if v:
                t.setall("TBPM", [TBPM(encoding=3, text=[str(v)])])
            else:
                t.delall("TBPM")
        txxx_fields = (
            "releasestatus", "releasecountry", "barcode",
            "musicbrainz_releasetrackid", "musicbrainz_trackid",
            "musicbrainz_albumid", "musicbrainz_artistid",
            "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
        )
        for field in txxx_fields:
            if field not in tags:
                continue
            value = tags[field]
            desc = field
            t.delall(f"TXXX:{desc}")
            if value:
                t.add(TXXX(encoding=3, desc=desc, text=[value]))

    def _set_tags_mp4(self, tags: dict[str, str]) -> None:
        t = self._audio.tags
        if t is None:
            self._audio.add_tags()
            t = self._audio.tags
        simple_atom = {
            "title": "\xa9nam", "artist": "\xa9ART", "albumartist": "aART",
            "album": "\xa9alb", "date": "\xa9day", "genre": "\xa9gen",
            "composer": "\xa9wrt", "comment": "\xa9cmt", "copyright": "cprt",
        }
        for field, atom in simple_atom.items():
            if field not in tags:
                continue
            value = tags[field]
            if value:
                t[atom] = _values(field, value)
            elif atom in t:
                del t[atom]
        if "tracknumber" in tags or "tracktotal" in tags:
            cur_n, cur_t = (t.get("trkn") or [(0, 0)])[0]
            n = int(tags.get("tracknumber") or cur_n or 0)
            tot = int(tags.get("tracktotal") or cur_t or 0)
            if n or tot:
                t["trkn"] = [(n, tot)]
            elif "trkn" in t:
                del t["trkn"]
        if "discnumber" in tags or "disctotal" in tags:
            cur_n, cur_t = (t.get("disk") or [(0, 0)])[0]
            n = int(tags.get("discnumber") or cur_n or 0)
            tot = int(tags.get("disctotal") or cur_t or 0)
            if n or tot:
                t["disk"] = [(n, tot)]
            elif "disk" in t:
                del t["disk"]
        if "compilation" in tags:
            t["cpil"] = bool(tags["compilation"])
        if "bpm" in tags:
            v = tags["bpm"]
            if v:
                try:
                    t["tmpo"] = [int(float(v))]
                except ValueError:
                    pass
            elif "tmpo" in t:
                del t["tmpo"]
        freeform_fields = (
            "originaldate", "conductor", "lyricist", "label", "isrc",
            "mood", "language", "releasestatus", "releasecountry", "barcode",
            "musicbrainz_releasetrackid", "musicbrainz_trackid",
            "musicbrainz_albumid", "musicbrainz_artistid",
            "musicbrainz_releasegroupid", "musicbrainz_albumartistid",
        )
        for field in freeform_fields:
            if field not in tags:
                continue
            key = f"----:com.apple.iTunes:{field}"
            value = tags[field]
            if value:
                t[key] = [MP4FreeForm(value.encode("utf-8"))]
            elif key in t:
                del t[key]


    def get_artists(self) -> list[str]:
        """The separate ARTISTS names, which players show beside the one ARTIST."""
        if self._backend in ("flac", "vorbis"):
            return [str(v) for v in self._audio.get("artists") or []]
        if self._backend == "id3":
            return [str(v) for f in self._audio.tags.getall("TXXX:ARTISTS") for v in f.text]
        found = (self._audio.tags or {}).get("----:com.apple.iTunes:ARTISTS") or []
        return [bytes(v).decode("utf-8", "replace") for v in found]

    def credited_artists(self) -> list[str]:
        """The ARTISTS names, else the several values of ARTIST where the format keeps more than one."""
        names = self.get_artists()
        if names:
            return names
        if self._backend in ("flac", "vorbis"):
            several = [str(v) for v in self._audio.get("artist") or []]
        elif self._backend == "id3":
            frame = self._audio.tags.get("TPE1") if self._audio.tags else None
            several = [str(v) for v in frame.text] if frame else []
        else:
            several = [str(v) for v in (self._audio.tags or {}).get("\xa9ART") or []]
        return several if len(several) > 1 else []

    def set_artists(self, names: list[str]) -> None:
        if self._backend in ("flac", "vorbis"):
            if names:
                self._audio["artists"] = names
            else:
                self._audio.pop("artists", None)
        elif self._backend == "id3":
            self._audio.tags.delall("TXXX:ARTISTS")
            if names:
                self._audio.tags.add(TXXX(encoding=3, desc="ARTISTS", text=names))
        else:
            if self._audio.tags is None:
                self._audio.add_tags()
            self._audio.tags.pop("----:com.apple.iTunes:ARTISTS", None)
            if names:
                self._audio.tags["----:com.apple.iTunes:ARTISTS"] = [MP4FreeForm(n.encode("utf-8")) for n in names]

    def has_cover(self) -> bool:
        return self.get_cover() is not None

    def get_cover(self) -> bytes | None:
        try:
            if self._backend == "flac":
                return self._audio.pictures[0].data if self._audio.pictures else None
            if self._backend == "vorbis":
                blocks = self._audio.get("metadata_block_picture")
                if not blocks:
                    return None
                pic = Picture(base64.b64decode(blocks[0]))
                return pic.data
            if self._backend == "id3":
                frames = self._audio.tags.getall("APIC")
                return frames[0].data if frames else None
            if self._backend == "mp4":
                covers = self._audio.tags.get("covr") if self._audio.tags else None
                return bytes(covers[0]) if covers else None
        except Exception:
            return None
        return None

    def set_cover(self, data: bytes, mime: str | None = None) -> None:
        mime = mime or _jpeg_or_png(data)
        if self._backend == "flac":
            pic = Picture()
            pic.type = 3
            pic.mime = mime
            pic.data = data
            self._audio.clear_pictures()
            self._audio.add_picture(pic)
        elif self._backend == "vorbis":
            pic = Picture()
            pic.type = 3
            pic.mime = mime
            pic.data = data
            encoded = base64.b64encode(pic.write()).decode("ascii")
            self._audio["metadata_block_picture"] = [encoded]
        elif self._backend == "id3":
            self._audio.tags.delall("APIC")
            self._audio.tags.add(APIC(encoding=3, mime=mime, type=3, desc="", data=data))
        elif self._backend == "mp4":
            fmt = MP4Cover.FORMAT_PNG if mime == "image/png" else MP4Cover.FORMAT_JPEG
            self._audio.tags["covr"] = [MP4Cover(data, imageformat=fmt)]

    def clear_cover(self) -> None:
        if self._backend == "flac":
            self._audio.clear_pictures()
        elif self._backend == "vorbis":
            self._audio.pop("metadata_block_picture", None)
        elif self._backend == "id3":
            self._audio.tags.delall("APIC")
        elif self._backend == "mp4" and self._audio.tags is not None:
            self._audio.tags.pop("covr", None)


    def get_lyrics(self) -> tuple[str, str]:
        """Return (synced, plain). Only FLAC/Vorbis distinguish the two."""
        if self._backend in ("flac", "vorbis"):
            synced = self._audio.get("lyrics")
            plain = self._audio.get("unsyncedlyrics")
            return (
                str(synced[0]).strip() if synced else "",
                str(plain[0]).strip() if plain else "",
            )
        if self._backend == "id3":
            for k in list(self._audio.tags.keys()):
                if k.startswith("USLT"):
                    fr = self._audio.tags.get(k)
                    if fr and fr.text:
                        return str(fr.text).strip(), ""
            return "", ""
        if self._backend == "mp4":
            v = (self._audio.tags or {}).get("\xa9lyr")
            return (str(v[0]).strip(), "") if v else ("", "")
        return "", ""

    def set_lyrics(self, *, synced: str = "", plain: str = "") -> None:
        if self._backend in ("flac", "vorbis"):
            if synced:
                self._audio["lyrics"] = [synced]
            elif "lyrics" in self._audio:
                del self._audio["lyrics"]
            if plain:
                self._audio["unsyncedlyrics"] = [plain]
            elif "unsyncedlyrics" in self._audio:
                del self._audio["unsyncedlyrics"]
        elif self._backend == "id3":
            self._audio.tags.delall("USLT")
            text = synced or plain
            if text:
                self._audio.tags.add(USLT(encoding=3, lang="eng", desc="", text=text))
        elif self._backend == "mp4":
            text = synced or plain
            t = self._audio.tags
            if t is None:
                self._audio.add_tags(); t = self._audio.tags
            if text:
                t["\xa9lyr"] = [text]
            elif "\xa9lyr" in t:
                del t["\xa9lyr"]

    def has_lyrics(self) -> bool:
        synced, plain = self.get_lyrics()
        return bool(synced or plain)

    def save(self) -> None:
        self._audio.save()


def read_tags(path: Path | str) -> dict[str, str]:
    return AudioFile(path).get_tags()
