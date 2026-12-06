"""The one place that opens, orients, shrinks and re-encodes pictures, so every feature treats EXIF the same way."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

FORMATS = {"webp": ("WEBP", "image/webp"), "jpeg": ("JPEG", "image/jpeg"), "png": ("PNG", "image/png")}


def _has_alpha(img: Any) -> bool:
    return img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)


@contextlib.contextmanager
def open_oriented(source: bytes | Path, draft: int | None = None) -> Iterator[Any]:
    """The picture turned upright by its EXIF orientation; `draft` lets JPEGs decode at reduced size."""
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(source) if isinstance(source, bytes) else source) as img:
        if draft:
            img.draft("RGB", (draft, draft))
        yield ImageOps.exif_transpose(img)


def fit(img: Any, width: int, height: int | None = None) -> Any:
    """Shrinks in place to fit the box (never enlarges) and returns the picture."""
    img.thumbnail((width, height or width))
    return img


def encode(img: Any, fmt: str = "webp", quality: int = 84, alpha: bool | None = None) -> bytes:
    """Encoded without any metadata. `alpha` keeps transparency (default: when the picture has some)."""
    name = FORMATS[fmt][0]
    keep = _has_alpha(img) if alpha is None else alpha
    if name == "JPEG":
        keep = False
    out = io.BytesIO()
    img.convert("RGBA" if keep else "RGB").save(out, format=name, **({} if name == "PNG" else {"quality": quality}))
    return out.getvalue()


def render(source: bytes | Path, size: int, fmt: str = "webp", quality: int = 84, draft: bool = False) -> bytes:
    """Upright, no larger than `size` on its longer side, stripped of metadata."""
    with open_oriented(source, size * 2 if draft else None) as img:
        return encode(fit(img, size), fmt, quality)
