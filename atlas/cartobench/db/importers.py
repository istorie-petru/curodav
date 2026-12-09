"""Importers: each turns one local, checksum-pinned data pack into LPF records (lpf.py), with every value's
source and id. Nothing here is typed by hand: a value that is not in the source is not in the record.

    pleiades        places and their names with periods (pleiades-places / -names dumps)
    natural_earth   today's towns (with population, capital flag, Wikidata id), lakes, seas, mountains,
                    deserts (geometry stays in the pack; the record keeps a point, the extent and the key)
    cliopatria      polities with the years their shapes cover and their Wikidata / Seshat ids
    wikidata        see wikidata.py (online, cached and pinned)
"""

from __future__ import annotations

import csv
import gzip
import json
import re
import zipfile
from pathlib import Path

from shapely.geometry import shape

from . import lpf

PLEIADES_URL = "https://pleiades.stoa.org/places/{}"
SETTLEMENT = {"settlement", "urban", "city", "town", "polis", "port", "fortified-settlement", "colony", "village"}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _years(lo, hi):
    lo, hi = _num(lo), _num(hi)
    return (int(lo) if lo is not None else None), (int(hi) if hi is not None else None)


def pleiades(places_csv_gz: Path, names_csv_gz: Path | None = None, retrieved: str = "") -> list[dict]:
    """Every located Pleiades place: title, types, point, the years of its attestations, its names (with
    language and period) and its connections count."""
    names: dict[str, list] = {}
    if names_csv_gz and Path(names_csv_gz).exists():
        with gzip.open(names_csv_gz, "rt", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                m = re.match(r"/places/(\d+)", r.get("pid") or "")
                t = (r.get("title") or "").strip()
                if m and t:
                    lo, hi = _years(r.get("minDate"), r.get("maxDate"))
                    names.setdefault(m.group(1), []).append(
                        lpf.name(t, r.get("nameLanguage") or "", lo, hi, "Pleiades", PLEIADES_URL.format(m.group(1))))
    out = []
    with gzip.open(places_csv_gz, "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if not r.get("reprLat") or not r.get("reprLong"):
                continue
            pid = r["id"]
            lo, hi = _years(r.get("minDate"), r.get("maxDate"))
            types = [t.strip() for t in (r.get("featureTypes") or "").split(",") if t.strip()]
            title = (r.get("title") or "").split("/")[0].strip() or r.get("title") or pid
            links = len([c for c in ((r.get("connectsWith") or "") + "," + (r.get("hasConnectionsWith") or "")).split(",")
                         if c.strip()])
            cb_type = "place" if set(types) & SETTLEMENT else (
                "water" if set(types) & {"river", "lake", "water-open", "bay", "sea"} else
                "mountain" if set(types) & {"mountain", "hill", "mountain-range"} else "site")
            out.append(lpf.feature(
                "pleiades", pid, title, cb_type,
                geometry={"type": "Point", "coordinates": [round(float(r["reprLong"]), 6), round(float(r["reprLat"]), 6)]},
                start=lo, end=hi, names=names.get(pid) or [lpf.name(title, "", lo, hi, "Pleiades", PLEIADES_URL.format(pid))],
                types=[{"label": t} for t in types],
                cb={"connections": links, "precision": r.get("locationPrecision"), "full_title": r.get("title")},
                url=PLEIADES_URL.format(pid), retrieved=retrieved))
    return out


NE_CLASSES = {"Range/mtn": "mountain", "Foothills": "mountain", "Desert": "desert", "Plain": "desert",
              "Plateau": "desert", "Lowland": "desert", "Basin": "desert", "Depression": "desert",
              "Delta": "desert", "Valley": "desert", "Wetlands": "desert", "Tundra": "desert", "Geoarea": "region"}


def _point_and_extent(g):
    p = g.representative_point()
    return ({"type": "Point", "coordinates": [round(p.x, 5), round(p.y, 5)]},
            [round(v, 4) for v in g.bounds])


def natural_earth(pack_dir: Path, retrieved: str = "") -> list[dict]:
    """Natural Earth towns, lakes, seas and physical regions as records (their shapes stay in the pack)."""
    from ..names import clean_ne
    out = []

    def feats(fname):
        f = Path(pack_dir) / fname
        return json.loads(f.read_text())["features"] if f.exists() else []

    for f in feats("ne_10m_populated_places.geojson"):
        p, g = f["properties"], f.get("geometry")
        if not g:
            continue
        ne_id = p.get("NE_ID")
        nm = p.get("NAME") or p.get("NAMEASCII")
        names = [lpf.name(p[k], lang, source="Natural Earth")
                 for k, lang in (("NAME_EN", "en"), ("NAME", ""), ("NAME_DE", "de"), ("NAME_FR", "fr"))
                 if p.get(k)]
        links = [{"type": "closeMatch", "identifier": f"wd:{p['WIKIDATAID']}"}] if p.get("WIKIDATAID") else []
        pop = [{"value": int(p["POP_MAX"]), "source": "Natural Earth (POP_MAX)"}] if p.get("POP_MAX") else []
        out.append(lpf.feature("ne", ne_id, nm, "place", geometry=g, names=names, links=links,
                               types=[{"label": p.get("FEATURECLA") or "populated place"}],
                               cb={"population": pop, "capital_now": bool(p.get("ADM0CAP")), "country_now": p.get("ADM0NAME"),
                                   "scalerank": p.get("SCALERANK"), "pack": "natural_earth/ne_10m_populated_places.geojson"},
                               url="https://www.naturalearthdata.com/", retrieved=retrieved))
    for fname, kind in (("ne_10m_lakes.geojson", "water"), ("ne_10m_lakes_historic.geojson", "water"),
                        ("ne_10m_geography_marine_polys.geojson", "water"),
                        ("ne_10m_geography_regions_polys.geojson", None),
                        ("ne_10m_geography_regions_elevation_points.geojson", "mountain")):
        for f in feats(fname):
            p, gj = f["properties"], f.get("geometry")
            if not gj:
                continue
            cla = p.get("FEATURECLA") or p.get("featurecla") or ""
            t = kind or NE_CLASSES.get(cla)
            if not t:
                continue
            raw = p.get("NAME") or p.get("name") or ""
            nm = clean_ne(raw) if fname.startswith("ne_10m_geography_regions") else " ".join(raw.split())
            if not nm:
                continue
            ne_id = p.get("NE_ID") or p.get("ne_id")
            if not ne_id:
                continue
            g = shape(gj)
            pt, ext = _point_and_extent(g)
            qid = p.get("WIKIDATAID") or p.get("wikidataid")
            names = [lpf.name(nm, "en" if not raw.isupper() else "", source="Natural Earth")]
            for k, lang in (("NAME_DE", "de"), ("NAME_FR", "fr"), ("name_de", "de"), ("name_fr", "fr")):
                if p.get(k):
                    names.append(lpf.name(p[k], lang, source="Natural Earth"))
            out.append(lpf.feature("ne", ne_id, nm, t, geometry=pt, names=names,
                                   links=[{"type": "closeMatch", "identifier": f"wd:{qid}"}] if qid else [],
                                   types=[{"label": cla or t}],
                                   cb={"extent": ext, "pack": f"natural_earth/{fname}", "historic": "historic" in fname,
                                       "scalerank": p.get("SCALERANK") or p.get("scalerank"),
                                       **({"elevation": p.get("elevation")} if p.get("elevation") else {})},
                                   url="https://www.naturalearthdata.com/", retrieved=retrieved))
    return out


def cliopatria(zip_path: Path, retrieved: str = "") -> list[dict]:
    """One record per polity: its name, the years its shapes cover and its Wikidata / Seshat ids."""
    with zipfile.ZipFile(zip_path) as z:
        name = next(n for n in z.namelist() if n.endswith(".geojson"))
        data = json.loads(z.read(name))
    by: dict[str, dict] = {}
    for f in data["features"]:
        p = f.get("properties") or {}
        n = p.get("Name")
        if not n or str(n).startswith("("):
            continue
        r = by.setdefault(n, {"from": p["FromYear"], "to": p["ToYear"], "wd": p.get("Wikidata"), "seshat": p.get("SeshatID"),
                              "bbox": None, "wiki": p.get("Wikipedia")})
        r["from"], r["to"] = min(r["from"], p["FromYear"]), max(r["to"], p["ToYear"])
        g = f.get("geometry")
        if g:
            b = shape(g).bounds
            r["bbox"] = b if r["bbox"] is None else (min(r["bbox"][0], b[0]), min(r["bbox"][1], b[1]),
                                                     max(r["bbox"][2], b[2]), max(r["bbox"][3], b[3]))
    out = []
    for n, r in by.items():
        sid = re.sub(r"[^A-Za-z0-9]+", "_", n).strip("_")  # one record per Cliopatria name (several share a Seshat id)
        links = [{"type": "closeMatch", "identifier": f"wd:{r['wd']}"}] if r["wd"] else []
        if r["seshat"]:
            links.append({"type": "closeMatch", "identifier": f"seshat:{r['seshat']}"})
        b = r["bbox"]
        out.append(lpf.feature("clio", sid, n, "polity",
                               geometry={"type": "Point", "coordinates": [round((b[0] + b[2]) / 2, 4),
                                                                          round((b[1] + b[3]) / 2, 4)]} if b else None,
                               start=r["from"], end=r["to"], names=[lpf.name(n, "en", r["from"], r["to"], "Cliopatria")],
                               links=links, cb={"extent": [round(v, 4) for v in b] if b else None,
                                                "pack": "cliopatria/cliopatria.geojson.zip"},
                               url="https://github.com/Seshat-Global-History-Databank/cliopatria", retrieved=retrieved))
    return out
