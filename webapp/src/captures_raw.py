"""RAW photos in Captures (DNG, Canon CR2 and CR3, Nikon NEF, Sony ARW, Olympus ORF, Panasonic RW2, Fujifilm RAF).

The original is kept exactly as it came. What the app shows is made from the JPEG preview every camera embeds in its RAW file
(or from rawpy, when that optional package is installed), so no RAW developer is needed on the server; the date, camera and
position come from the RAW's own EXIF where Pillow can read it, else from the preview's.
Feature document: curodav-notes/documentation/plan-photos-app-2026-12-06.md
"""

from __future__ import annotations

import io
from pathlib import Path

from .log import get_logger

logger = get_logger(__name__)
MIME = {"dng": "image/x-adobe-dng", "cr2": "image/x-canon-cr2", "cr3": "image/x-canon-cr3", "nef": "image/x-nikon-nef", "arw": "image/x-sony-arw",
        "orf": "image/x-olympus-orf", "rw2": "image/x-panasonic-rw2", "raf": "image/x-fuji-raf"}
EXTENSIONS = set(MIME)
_SOI = b"\xff\xd8\xff"
MAX_TRIES = 40  # JPEG starts looked at in one file; the big preview is among the first few in every format we know


def is_raw(name: str | Path) -> bool:
    return str(name).rsplit(".", 1)[-1].lower() in EXTENSIONS


def _rawpy_preview(path: Path) -> bytes | None:
    try:
        import rawpy  # type: ignore[import-not-found]
    except ImportError:
        return None
    try:
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
            if thumb.format == rawpy.ThumbFormat.JPEG:
                return bytes(thumb.data)
    except Exception:  # noqa: BLE001  an odd file falls back to the scan below
        logger.info("rawpy could not read the preview of %s", path.name)
    return None


def preview(path: Path) -> bytes | None:
    """The largest JPEG embedded in the RAW file, as bytes, or None when there is none."""
    from PIL import Image

    found = _rawpy_preview(path)
    if found:
        return found
    data = path.read_bytes()
    best, best_area, at, tries = None, 0, data.find(_SOI), 0
    while at >= 0 and tries < MAX_TRIES:
        tries += 1
        try:
            with Image.open(io.BytesIO(data[at:])) as img:
                area = img.size[0] * img.size[1]
                if area > best_area:
                    end = data.find(b"\xff\xd9", at + 2)
                    while end >= 0:  # the image's own end: the first FFD9 after which the picture still decodes
                        candidate = data[at:end + 2]
                        try:
                            with Image.open(io.BytesIO(candidate)) as whole:
                                whole.load()
                            best, best_area = candidate, area
                            break
                        except (OSError, SyntaxError):
                            end = data.find(b"\xff\xd9", end + 2)
        except (OSError, SyntaxError, ValueError):
            pass
        at = data.find(_SOI, at + 3)
    return best
