"""Search states (polities) by name across every historical-basemaps snapshot.

The first search downloads all snapshots once (about 40 MB) and writes a small index to
data/cache/states-index.json; later searches are instant and offline.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import packs, recipes
from .gazetteers import norm

from .paths import cache_dir as _cache_dir


def _index_file() -> Path:
    return _cache_dir() / "states-index.json"


def build_index(log=print) -> dict:
    from shapely import make_valid
    from shapely.geometry import shape
    index: dict[str, list] = {}
    years = recipes.BORDER_SNAPSHOTS
    for i, year in enumerate(years):
        file = recipes.snapshot_file(year)
        log(f"  reading {file} ({i + 1}/{len(years)})")
        path = packs.fetch_pattern("historical_basemaps", file, log=lambda m: None)
        data = json.loads(Path(path).read_text())
        acc: dict[str, list] = {}
        for f in data["features"]:
            n = (f.get("properties") or {}).get("NAME")
            if not n or n in ("?", "None") or not f.get("geometry"):
                continue
            g = shape(f["geometry"])
            g = g if g.is_valid else make_valid(g)
            acc.setdefault(n, []).append(g)
        for n, gs in acc.items():
            minx = min(g.bounds[0] for g in gs); miny = min(g.bounds[1] for g in gs)
            maxx = max(g.bounds[2] for g in gs); maxy = max(g.bounds[3] for g in gs)
            index.setdefault(n, []).append({"year": year, "file": file, "area": round(sum(g.area for g in gs), 1),
                                            "bbox": [round(minx, 2), round(miny, 2), round(maxx, 2), round(maxy, 2)]})
    f = _index_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(index, ensure_ascii=False))
    return index


def _index(log=print) -> dict:
    if _index_file().exists():
        return json.loads(_index_file().read_text())
    return build_index(log)


def search(q: str, year: int | None = None, limit: int = 12, log=print) -> list[dict]:
    """Name matches first (whole words beat parts), then by closeness of their snapshots to `year`."""
    idx = _index(log)
    want = norm(q)
    if not want:
        return []
    out = []
    for name, snaps in idx.items():
        n = norm(name)
        if want not in n:
            continue
        score = 3 if n == want else 2 if n.startswith(want) or f" {want}" in f" {n}" else 1
        near = min(snaps, key=lambda s: abs(s["year"] - year)) if year is not None else snaps[0]
        out.append({"name": name, "score": score, "snapshots": snaps, "nearest": near,
                    "distance": abs(near["year"] - year) if year is not None else 0})
    out.sort(key=lambda r: (-r["score"], r["distance"], -max(s["area"] for s in r["snapshots"])))
    return out[:limit]
