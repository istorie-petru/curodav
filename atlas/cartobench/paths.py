"""Where Cartobench keeps things on disk: one place, following the XDG base directories.

  config   $XDG_CONFIG_HOME/cartobench  (~/.config/cartobench)       settings, memory.yaml, secrets
  data     $XDG_DATA_HOME/cartobench    (~/.local/share/cartobench)  your data library and the data packs
             types/<type>.yaml           your own data types
             data/<type>/<dataset>.yaml  your datasets (battles, routes, peoples …)
             packs/<source>/…            downloaded sources (Natural Earth, Pleiades …), pinned in sources.lock
  cache    $XDG_CACHE_HOME/cartobench   (~/.cache/cartobench)        anything that can be made again

The repository keeps code, config/ (approved sources, built-in types, names) and maps/. Data packs
downloaded before 0.8 sit in the repository's data/packs; they are still read from there until
`carto data migrate` moves them.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEGACY_PACKS = ROOT / "data" / "packs"
LEGACY_CACHE = ROOT / "data" / "cache"


def _xdg(var: str, default: str) -> Path:
    base = os.environ.get(var) or str(Path.home() / default)
    return Path(base) / "cartobench"


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share")


def user_styles_dir() -> Path:
    """Styles made in the map maker: each extends a built-in one and keeps only what it changes."""
    return data_dir() / "styles"


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache")


def cache(*parts: str) -> Path:
    """A folder in the cache, made if needed."""
    p = cache_dir().joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def packs_dir() -> Path:
    """The data packs: $CARTOBENCH_PACKS if set; else the data folder once anything is there (or when
    there are no old packs to read); else the repository's data/packs from before 0.8."""
    if os.environ.get("CARTOBENCH_PACKS"):
        return Path(os.environ["CARTOBENCH_PACKS"])
    new = data_dir() / "packs"
    if new.exists() and any(new.iterdir()):
        return new
    if LEGACY_PACKS.exists() and any(LEGACY_PACKS.iterdir()):
        return LEGACY_PACKS
    return new


def types_dirs() -> list[Path]:
    """Built-in types first, then yours (a type of yours with the same id replaces the built-in one)."""
    return [ROOT / "config" / "types", data_dir() / "types"]


def library_dir() -> Path:
    return data_dir() / "data"


def describe() -> list[tuple[str, Path, str]]:
    """(what, where, note) for `carto paths`."""
    pk = packs_dir()
    return [
        ("config", config_dir(), "settings, remembered choices, tokens"),
        ("data library", library_dir(), "your datasets, one folder per type"),
        ("your types", data_dir() / "types", "data types of your own"),
        ("data packs", pk, "old location: run `carto data migrate` to move them" if pk == LEGACY_PACKS else
         "downloaded sources, pinned in sources.lock"),
        ("cache", cache_dir(), "safe to delete"),
        ("built-in types", ROOT / "config" / "types", "shipped with Cartobench"),
    ]


def migrate(log=print) -> dict:
    """Move the packs and caches of before 0.8 out of the repository. Every file is moved (never
    deleted); a file already at the new place is left where it was and reported. Returns sizes."""
    import shutil
    moved = {"packs": 0, "cache": 0, "kept": []}
    for src, dst, key in ((LEGACY_PACKS, data_dir() / "packs", "packs"), (LEGACY_CACHE, cache_dir(), "cache")):
        if not src.exists():
            continue
        for f in sorted(p for p in src.rglob("*") if p.is_file()):
            target = dst / f.relative_to(src)
            if target.exists():
                moved["kept"].append(str(f))
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            size = f.stat().st_size
            shutil.move(str(f), str(target))
            moved[key] += size
        for d in sorted((p for p in src.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
            try:
                d.rmdir()  # only folders left empty by the move
            except OSError:
                pass
        log(f"  {src} -> {dst}")
    return moved
