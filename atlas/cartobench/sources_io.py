"""Readers for local data packs."""

from __future__ import annotations

import csv
import gzip
import json

from shapely import make_valid
from shapely.geometry import box, shape
from shapely.ops import unary_union

from . import packs


def read_geojson(pack_id: str, name: str, bbox) -> list[tuple[dict, object]]:
    """Features intersecting bbox, clipped to it: [(properties, geometry), ...]."""
    clip = box(*bbox)
    data = json.loads(packs.pack_path(pack_id, name).read_text())
    out = []
    for f in data["features"]:
        if not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        if not g.is_valid:
            g = make_valid(g)
        if g.intersects(clip):
            g = g.intersection(clip)
            if not g.is_empty:
                out.append((f.get("properties") or {}, g))
    return out


def union_of(features) -> object:
    return unary_union([g for _, g in features])


def pleiades_places(ids: list[int]) -> dict[int, dict]:
    """Look up Pleiades places by ID in the local dump."""
    wanted = {str(i) for i in ids}
    found = {}
    with gzip.open(packs.pack_path("pleiades", "pleiades-places-latest.csv.gz"), "rt", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["id"] in wanted:
                found[int(row["id"])] = {
                    "id": int(row["id"]),
                    "title": row["title"],
                    "lat": float(row["reprLat"]) if row["reprLat"] else None,
                    "lon": float(row["reprLong"]) if row["reprLong"] else None,
                    "precision": row["locationPrecision"],
                    "uri": f"https://pleiades.stoa.org/places/{row['id']}",
                    "periods": row["timePeriodsKeys"],
                    "modified": row["modified"],
                }
    return found


def cliopatria_year(year: int, bbox) -> list[tuple[dict, object]]:
    """Polities of one year from Cliopatria, clipped to bbox: [(properties, geometry), ...].

    The pinned zip holds every polity with the years its shape is valid (FromYear..ToYear).
    The first build for a year writes ~/.cache/cartobench/cliopatria/<year>.geojson (only that year's
    rows), so later builds read a small file. Group rows such as "(Macedonian Empire)",
    which repeat their members, are left out."""
    import zipfile
    zpath = packs.pack_path("cliopatria", "cliopatria.geojson.zip")
    from .paths import cache as cache_folder
    cache = cache_folder("cliopatria") / f"{packs.sha256(zpath)[:12]}-{year}.geojson"
    if not cache.exists():
        with zipfile.ZipFile(zpath) as z:
            name = next(n for n in z.namelist() if n.endswith(".geojson"))
            data = json.loads(z.read(name))
        feats = [f for f in data["features"] if f.get("geometry")
                 and f["properties"]["FromYear"] <= year <= f["properties"]["ToYear"]
                 and not str(f["properties"].get("Name", "")).startswith("(")]
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))
    clip = box(*bbox)
    out = []
    for f in json.loads(cache.read_text())["features"]:
        g = shape(f["geometry"])
        if not g.is_valid:
            g = make_valid(g)
        if g.intersects(clip):
            g = g.intersection(clip)
            if not g.is_empty:
                out.append((f["properties"], g))
    return out
