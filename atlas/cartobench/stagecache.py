"""Cached build stages: the parts of a map that did not change are not computed again.

Every stage result is stored under a content hash of everything it depends on: the stage's own inputs
(the layer's config, the map's area, projection and page, the year, the style values it reads), the
checksums of the data packs (sources.lock) and the code itself. Change any of them and the key changes,
so a stale result can never be used. Results live in memory (the map maker's server process) and on
disk in ~/.cache/cartobench/build/<stage>/<hash>.pkl.

    carto cache clear        empties it
    carto build --no-cache   builds without it (and CARTOBENCH_NO_CACHE=1)
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import shutil
import time
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from . import paths

_MEM: "OrderedDict[str, object]" = OrderedDict()
MEM_ITEMS = 96          # stage results kept in memory
DISK_ITEMS = 400        # files kept per stage on disk (oldest go first)
STATS = {"hit": 0, "disk": 0, "miss": 0}
_DISABLED = [bool(os.environ.get("CARTOBENCH_NO_CACHE"))]


def _lock_file():
    from . import packs
    return packs.LOCK_FILE


def enabled() -> bool:
    return not _DISABLED[0]


def disable(off: bool = True) -> None:
    _DISABLED[0] = off


@lru_cache(maxsize=1)
def code_version() -> str:
    """A hash of Cartobench's own code: new code, new keys."""
    h = hashlib.sha1()
    for f in sorted((paths.ROOT / "cartobench").rglob("*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def packs_version() -> str:
    """The data packs' checksums (sources.lock): new data, new keys."""
    f = _lock_file()
    st = f.stat() if f.exists() else None
    return _packs_version(st.st_mtime_ns if st else 0)


@lru_cache(maxsize=4)
def _packs_version(_mtime) -> str:
    f = _lock_file()
    return hashlib.sha1(f.read_bytes()).hexdigest()[:16] if f.exists() else "none"


def _default(o):
    if hasattr(o, "wkb"):                       # shapely geometries
        return hashlib.sha1(o.wkb).hexdigest()
    if isinstance(o, (set, frozenset)):
        return sorted(map(str, o))
    if isinstance(o, Path):
        st = o.stat() if o.exists() else None   # a file: its name, size and time
        return [str(o), st.st_size if st else 0, st.st_mtime_ns if st else 0]
    return repr(o)


def key(stage: str, *parts) -> str:
    raw = json.dumps([stage, code_version(), packs_version(), *parts], sort_keys=True, default=_default)
    return hashlib.sha1(raw.encode()).hexdigest()


def _dir(stage: str) -> Path:
    return paths.cache_dir() / "build" / stage


def get(stage: str, parts, make):
    """The stage's result for these inputs: from memory, from disk, or made now (and kept)."""
    if not enabled():
        return make()
    k = key(stage, *parts)
    mk = f"{stage}:{k}"
    if mk in _MEM:
        _MEM.move_to_end(mk)
        STATS["hit"] += 1
        return fresh(_MEM[mk])
    f = _dir(stage) / f"{k}.pkl"
    if f.exists():
        try:
            val = pickle.loads(f.read_bytes())
            STATS["disk"] += 1
            _remember(mk, val)
            return fresh(val)
        except Exception:
            f.unlink(missing_ok=True)
    STATS["miss"] += 1
    val = make()
    _remember(mk, fresh(val))
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(pickle.dumps(val, protocol=pickle.HIGHEST_PROTOCOL))
        tmp.replace(f)
        _trim(f.parent)
    except Exception:
        pass  # a cache that cannot be written is only slower
    return val


def raster(stage: str, parts, make, suffix: str = ".png") -> Path:
    """A file (a relief image) made once for these inputs: `make(path)` writes it."""
    if not enabled():
        import tempfile
        p = Path(tempfile.mkdtemp(prefix=f"{stage}-", dir=paths.cache("render"))) / f"{stage}{suffix}"
        make(p)
        return p
    p = _dir(stage) / f"{key(stage, *parts)}{suffix}"
    if p.exists():
        STATS["disk"] += 1
        return p
    STATS["miss"] += 1
    p.parent.mkdir(parents=True, exist_ok=True)
    make(p)
    _trim(p.parent)
    return p


def fresh(val):
    """New lists and dicts around the same (unchanging) geometries: a build may annotate what it got
    from the cache (a state's label position) without changing the cached copy."""
    if isinstance(val, dict):
        return {k: fresh(v) for k, v in val.items()}
    if isinstance(val, list):
        return [fresh(v) for v in val]
    if isinstance(val, tuple):
        return tuple(fresh(v) for v in val)
    return val


def _remember(mk: str, val) -> None:
    _MEM[mk] = val
    _MEM.move_to_end(mk)
    while len(_MEM) > MEM_ITEMS:
        _MEM.popitem(last=False)


def _trim(d: Path) -> None:
    files = sorted(d.glob("*.*"), key=lambda p: p.stat().st_mtime)
    for f in files[:-DISK_ITEMS]:
        f.unlink(missing_ok=True)


def clear() -> int:
    """Empty the build cache (memory and disk); returns the bytes freed."""
    from . import labels
    _MEM.clear()
    labels.MEMO.clear()
    d = paths.cache_dir() / "build"
    size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.exists() else 0
    shutil.rmtree(d, ignore_errors=True)
    return size


class Stopwatch:
    """How long each stage of a build took (seconds), for the report and the map maker."""

    def __init__(self):
        self.t = time.perf_counter()
        self.times: dict[str, float] = {}

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        self.times[name] = round(self.times.get(name, 0) + now - self.t, 3)
        self.t = now
