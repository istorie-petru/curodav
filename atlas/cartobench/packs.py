"""Data packs: download approved sources once, pin them by checksum, read them offline."""

from __future__ import annotations

import hashlib
import json
import math
import os
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "config" / "sources.yaml"
from . import paths as _paths
PACKS_DIR = _paths.packs_dir()   # ~/.local/share/cartobench/packs (or data/packs from before 0.8)
# Inside Curodav the code folder is replaced on every update, so the lock lives with the data (CARTOBENCH_LOCK), seeded from
# the pinned copy that ships with the code.
LOCK_FILE = Path(os.environ["CARTOBENCH_LOCK"]) if os.environ.get("CARTOBENCH_LOCK") else ROOT / "sources.lock"


def _seed_lock() -> None:
    if LOCK_FILE != ROOT / "sources.lock" and not LOCK_FILE.exists() and (ROOT / "sources.lock").exists():
        LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOCK_FILE.write_text((ROOT / "sources.lock").read_text())


_seed_lock()
USER_AGENT = "cartobench/0.1 (map builder)"


def load_sources() -> dict:
    return yaml.safe_load(SOURCES_FILE.read_text())


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(req, timeout=120) as resp, tmp.open("wb") as out:
        while chunk := resp.read(1 << 20):
            out.write(chunk)
    tmp.replace(dest)


def read_lock() -> dict:
    return json.loads(LOCK_FILE.read_text()) if LOCK_FILE.exists() else {}


def write_lock(lock: dict) -> None:
    LOCK_FILE.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")


def fetch_files(log=print) -> dict:
    """Download every file listed in config/sources.yaml that is missing locally."""
    lock = read_lock()
    for pack_id, meta in load_sources().items():
        for name, url in (meta.get("files") or {}).items():
            dest = PACKS_DIR / pack_id / name
            if not dest.exists():
                log(f"  downloading {pack_id}/{name}")
                _download(url, dest)
            lock.setdefault(pack_id, {})[name] = {"url": url, "sha256": sha256(dest)}
    write_lock(lock)
    return lock


def fetch_pattern(pack_id: str, name: str, log=print) -> Path:
    """Download one file of a pack that lists `file_pattern` (e.g. any historical-basemaps year)."""
    dest = PACKS_DIR / pack_id / name
    meta = load_sources().get(pack_id, {})
    if not dest.exists():
        url = (meta.get("files") or {}).get(name)
        if not url and meta.get("file_pattern"):
            url = meta["file_pattern"].format(file=name)
        if not url:
            raise FileNotFoundError(f"{pack_id}/{name} is not a known file of {pack_id}")
        log(f"  downloading {pack_id}/{name}")
        _download(url, dest)
    lock = read_lock()
    if name not in lock.get(pack_id, {}):
        lock.setdefault(pack_id, {})[name] = {"sha256": sha256(dest)}
        write_lock(lock)
    return dest


def pack_path(pack_id: str, name: str, verify: bool = True) -> Path:
    """Path of a local pack file; refuses files that changed since they were locked."""
    path = PACKS_DIR / pack_id / name
    if not path.exists():
        raise FileNotFoundError(f"{pack_id}/{name} is missing: run `carto fetch` first")
    if verify:
        locked = read_lock().get(pack_id, {}).get(name)
        if locked and locked["sha256"] != sha256(path):
            raise RuntimeError(f"{pack_id}/{name} differs from sources.lock; refusing to build")
    return path


# --- terrain tiles ---------------------------------------------------------

def lonlat_to_tile(lon: float, lat: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    y = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    return x, y


def tile_to_lonlat(x: float, y: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lon, lat


def tile_range(bbox, z: int):
    x0, y1 = lonlat_to_tile(bbox[0], bbox[1], z)
    x1, y0 = lonlat_to_tile(bbox[2], bbox[3], z)
    return range(int(x0), int(x1) + 1), range(int(y0), int(y1) + 1)


def fetch_tiles(bbox, z: int, log=print) -> None:
    """Download terrain tiles covering bbox (lon/lat) and pin them in sources.lock."""
    template = load_sources()["terrain_tiles"]["tiles"]
    lock = read_lock()
    entry = lock.setdefault("terrain_tiles", {})
    xs, ys = tile_range(bbox, z)
    for x in xs:
        for y in ys:
            name = f"{z}/{x}/{y}.png"
            dest = PACKS_DIR / "terrain_tiles" / name
            if not dest.exists():
                log(f"  downloading terrain tile {name}")
                _download(template.format(z=z, x=x, y=y), dest)
            entry[name] = {"sha256": sha256(dest)}
    write_lock(lock)
