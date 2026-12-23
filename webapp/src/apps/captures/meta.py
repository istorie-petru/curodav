"""What a picture or video says about itself: when it was taken, with what camera, where, and how big. Read when a file arrives."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EXIF_IFD, GPS_IFD = 0x8769, 0x8825
DATE_ORIGINAL, DATE_DIGITIZED, DATE_TIME, MAKE, MODEL, ORIENTATION = 0x9003, 0x9004, 0x0132, 0x010F, 0x0110, 0x0112


def _empty(taken_at: str) -> dict[str, Any]:
    return {"taken_at": taken_at, "camera": "", "lat": None, "lon": None, "width": 0, "height": 0, "duration": 0.0}


def _from_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def parse_date(text: object) -> str:
    """`YYYY:MM:DD HH:MM:SS` (EXIF) or an ISO date as `YYYY-MM-DDTHH:MM:SS`, or empty when it is not one."""
    match = re.match(r"^\s*(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})", str(text or ""))
    if not match or match.group(1) == "0000" or not 1 <= int(match.group(2)) <= 12 or not 1 <= int(match.group(3)) <= 31:
        return ""
    year, month, day, hour, minute, second = match.groups()
    return f"{year}-{month}-{day}T{hour}:{minute}:{second}"


def _degrees(value: Any, ref: Any) -> float | None:
    try:
        degrees, minutes, seconds = (float(x) for x in value)
    except (TypeError, ValueError):
        return None
    result = degrees + minutes / 60 + seconds / 3600
    return -result if str(ref).upper() in ("S", "W") else result


def _valid(lat: float | None, lon: float | None) -> bool:
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)


def read_photo(path: Path) -> dict[str, Any]:
    from PIL import Image

    meta = _empty(_from_mtime(path))
    try:
        with Image.open(path) as img:
            width, height = img.size
            exif = img.getexif()
            if exif.get(ORIENTATION, 1) in (5, 6, 7, 8):
                width, height = height, width
            meta["width"], meta["height"] = width, height
            inner = exif.get_ifd(EXIF_IFD) if exif else {}
            taken = parse_date(inner.get(DATE_ORIGINAL)) or parse_date(inner.get(DATE_DIGITIZED)) or parse_date(exif.get(DATE_TIME))
            if taken:
                meta["taken_at"] = taken
            maker, model = str(exif.get(MAKE, "")).strip("\x00 "), str(exif.get(MODEL, "")).strip("\x00 ")
            meta["camera"] = model if maker and model.lower().startswith(maker.lower()) else f"{maker} {model}".strip()
            gps = exif.get_ifd(GPS_IFD) if exif else {}
            lat, lon = _degrees(gps.get(2), gps.get(1)), _degrees(gps.get(4), gps.get(3))
            if _valid(lat, lon):
                meta["lat"], meta["lon"] = lat, lon
    except Exception:  # a picture Pillow cannot read (HEIC without its plug-in) is still kept, dated by its file
        pass
    return meta


_ISO6709 = re.compile(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")


def read_video(path: Path) -> dict[str, Any]:
    meta = _empty(_from_mtime(path))
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_entries",
                              "format=duration:format_tags=creation_time,location,com.apple.quicktime.location.ISO6709:stream=width,height,codec_type",
                              str(path)], capture_output=True, text=True, timeout=30, check=False)
        data = json.loads(out.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return meta
    fmt = data.get("format", {})
    try:
        meta["duration"] = round(float(fmt.get("duration", 0)), 2)
    except (TypeError, ValueError):
        pass
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video" and stream.get("width"):
            meta["width"], meta["height"] = int(stream["width"]), int(stream.get("height") or 0)
            break
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    meta["taken_at"] = parse_date(tags.get("creation_time")) or meta["taken_at"]
    where = _ISO6709.match(tags.get("location") or tags.get("com.apple.quicktime.location.iso6709") or "")
    if where and _valid(float(where.group(1)), float(where.group(2))):
        meta["lat"], meta["lon"] = float(where.group(1)), float(where.group(2))
    return meta


def read_raw(path: Path) -> dict[str, Any]:
    """A RAW photo: its own EXIF where Pillow reads it (the TIFF-based ones), the rest from its embedded preview."""
    import tempfile

    from . import raw as captures_raw

    meta = read_photo(path)
    jpeg = captures_raw.preview(path)
    if jpeg:
        with tempfile.NamedTemporaryFile(suffix=".jpg") as tmp:
            tmp.write(jpeg)
            tmp.flush()
            inner = read_photo(Path(tmp.name))
            inner_dated = inner["taken_at"] != _from_mtime(Path(tmp.name))
        own_date = meta["taken_at"] != _from_mtime(path)
        for key in ("camera", "lat", "lon"):
            if not meta[key] and inner[key]:
                meta[key] = inner[key]
        if not own_date and inner_dated:
            meta["taken_at"] = inner["taken_at"]
        if inner["width"] and (not meta["width"] or meta["width"] * meta["height"] < inner["width"] * inner["height"]):
            meta["width"], meta["height"] = inner["width"], inner["height"]
    return meta


def read(path: Path, kind: str, name: str = "") -> dict[str, Any]:
    """`name` is the file's real name when `path` is an upload still under a temporary one."""
    from . import raw as captures_raw

    if kind == "photo":
        return read_raw(path) if captures_raw.is_raw(name or path) else read_photo(path)
    return read_video(path)
