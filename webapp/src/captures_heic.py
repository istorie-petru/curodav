"""HEIC and HEIF pictures (what iPhones and many Androids take): readable once the optional `pillow-heif` package is installed.

Importing this registers the opener with Pillow when the package is there, so pictures open, turn upright and give their EXIF like
any other. Without it HEIC files are still kept and dated by their file, but get no smaller copy and no EXIF, and nothing breaks.
"""

from __future__ import annotations


def register() -> bool:
    """True when HEIC can be read."""
    try:
        import pillow_heif  # type: ignore[import-not-found]
    except ImportError:
        return False
    pillow_heif.register_heif_opener()
    return True


AVAILABLE = register()
