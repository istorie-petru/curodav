"""What a comic file says about itself: ComicInfo.xml inside a CBZ, else the series and volume in its file name."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePath
from typing import BinaryIO
from xml.etree import ElementTree

COMICS = (".cbz", ".cbr", ".cb7")
_MAX_XML = 256 * 1024
_TAGS = re.compile(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}")
_NAMED = (r"^(.*?)[\s,.\-–]*\b(?:volume|vol|v)[\s.]*(\d{1,4}(?:\.\d+)?)\b", r"^(.*?)\s*#\s*(\d{1,4}(?:\.\d+)?)\b",
          # A bare number counts only at the end and up to three digits, so a year is not read as a volume.
          r"^(.*?\D)[\s\-–]+(\d{1,3}(?:\.\d+)?)$")


def _number(text: str) -> str:
    try:
        value = float(text.strip())
    except ValueError:
        return ""
    return f"{value:g}" if 0 <= value < 10000 else ""


def from_name(filename: str) -> dict[str, str]:
    """{"series", "volume"} from names such as "Series v03", "Series Vol. 3", "Series #3" or "Series 03"; {} otherwise."""
    stem = " ".join(_TAGS.sub(" ", PurePath(filename).stem.replace("_", " ")).split())
    for pattern in _NAMED:
        m = re.match(pattern, stem, re.I)
        if m and m.group(1).strip(" -–,."):
            return {"series": m.group(1).strip(" -–,."), "volume": _number(m.group(2))}
    return {}


def read(data: bytes | BinaryIO) -> dict[str, str]:
    """series, volume, writers (joined with " & "), year, publisher and language from ComicInfo.xml; {} without one.
    A stream is left where it started."""
    stream = io.BytesIO(data) if isinstance(data, bytes) else data
    start = stream.tell()
    try:
        with zipfile.ZipFile(stream) as z:
            name = next((n for n in z.namelist() if PurePath(n).name.lower() == "comicinfo.xml"), None)
            if name is None:
                return {}
            with z.open(name) as f:
                raw = f.read(_MAX_XML + 1)
        # No real ComicInfo.xml declares a document type, and refusing one rules out entity tricks.
        if len(raw) > _MAX_XML or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
            return {}
        root = ElementTree.fromstring(raw)
    except (zipfile.BadZipFile, ElementTree.ParseError, OSError, RuntimeError, ValueError, NotImplementedError):
        return {}
    finally:
        stream.seek(start)

    def text(tag: str) -> str:
        return (root.findtext(tag) or "").strip()

    series = text("Series")
    volume = _number(text("Volume"))
    # Manga files give the volume in Volume or, often, in Number; a four digit Volume is a Western series' start year.
    if not volume or float(volume) < 1 or float(volume) >= 1900:
        volume = _number(text("Number"))
    year = text("Year")
    found = {"series": series, "volume": volume if series else "",
             "writers": " & ".join(w.strip() for w in text("Writer").split(",") if w.strip()),
             "year": year if year.isdigit() and len(year) == 4 else "", "publisher": text("Publisher"), "language": text("LanguageISO")}
    return {k: v for k, v in found.items() if v}


def details(data: bytes | BinaryIO, filename: str) -> dict[str, str]:
    """ComicInfo.xml first, the file name for what it leaves out. {} for files that are not comics."""
    if PurePath(filename).suffix.lower() not in COMICS:
        return {}
    inside = read(data)
    named = from_name(filename)
    if inside.get("series"):
        if not inside.get("volume") and named.get("series", "").casefold() == inside["series"].casefold():
            inside["volume"] = named.get("volume", "")
        return inside
    return {**inside, **named}
