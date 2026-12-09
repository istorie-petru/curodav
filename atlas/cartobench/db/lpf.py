"""Linked Places Format (LPF, GeoJSON-LD; the World Historical Gazetteer's exchange format) for
Cartobench's local database: building records, checking them, reading and writing dataset files.

A record (one GeoJSON Feature):

    {"@id": "pleiades:579885", "type": "Feature",
     "properties": {"title": "Athenae", "cb_type": "place", "src": "pleiades", "src_id": "579885"},
     "when": {"timespans": [{"start": {"in": "-750"}, "end": {"in": "2100"}}]},
     "names": [{"toponym": "Athēnai", "lang": "grc", "when": {...}, "citations": [{"label": "Pleiades", "@id": "…"}]}],
     "types": [{"label": "settlement"}],
     "geometry": {"type": "Point", "coordinates": [23.72, 37.97]},
     "links": [{"type": "closeMatch", "identifier": "wd:Q1524"}],
     "relations": [{"relationType": "gvp:capitalOf", "relationTo": "wd:Q…", "when": {...}, "citations": [...]}],
     "cb": {"population": [...], "inception": …, "sources": [{"source", "id", "retrieved", "url"}], …}}

Everything in a record comes from a named source with its id (`cb.sources`), or from a user edit with
a citation (the overlay, overlay.py). Dates are EDTF years: "-334" is 334 BC.
"""

from __future__ import annotations

import json
from pathlib import Path

CONTEXT = "https://raw.githubusercontent.com/LinkedPasts/linked-places-format/main/linkedplaces-context-v1.1.jsonld"
CB_TYPES = ("place", "polity", "water", "mountain", "desert", "people", "event", "route", "region", "site", "other")
LINK_SCHEMES = ("pleiades", "wd", "geonames", "whg", "ne", "clio", "seshat", "cb", "lib", "imp")


def year(v) -> int | None:
    """An EDTF year ("-334", "1421", "1421-05") as an int; None when unknown."""
    if v is None or v == "":
        return None
    s = str(v).strip()
    neg = s.startswith("-")
    s = s.lstrip("-")
    digits = s.split("-")[0].split("T")[0]
    try:
        y = int(float(digits))
    except ValueError:
        return None
    return -y if neg else y


def when(start=None, end=None) -> dict | None:
    """{"timespans": [{"start": {"in": "-750"}, "end": {"in": "640"}}]} from two years (either may be None)."""
    if start is None and end is None:
        return None
    span = {}
    if start is not None:
        span["start"] = {"in": str(int(start))}
    if end is not None:
        span["end"] = {"in": str(int(end))}
    return {"timespans": [span]}


def span(w: dict | None) -> tuple:
    """(start, end) years of a `when` (the widest of its timespans); None for an open end."""
    if not w:
        return None, None
    starts, ends = [], []
    for t in w.get("timespans") or []:
        s = year(((t.get("start") or {}).get("in")) or ((t.get("start") or {}).get("earliest")))
        e = year(((t.get("end") or {}).get("in")) or ((t.get("end") or {}).get("latest")))
        starts.append(s)
        ends.append(e)
    st = None if not starts or None in starts else min(starts)
    en = None if not ends or None in ends else max(ends)
    return st, en


def covers(w: dict | None, y: int) -> bool | None:
    """True / False when the `when` says whether year y is inside; None when it does not say."""
    if not w:
        return None
    s, e = span(w)
    if s is None and e is None:
        return None
    return (s is None or s <= y) and (e is None or y <= e)


def feature(src: str, src_id, title: str, cb_type: str, geometry=None, start=None, end=None,
            names=None, types=None, links=None, relations=None, cb=None, url: str | None = None,
            retrieved: str | None = None) -> dict:
    f = {"@id": f"{src}:{src_id}", "type": "Feature",
         "properties": {"title": title, "cb_type": cb_type, "src": src, "src_id": str(src_id)},
         "geometry": geometry,
         "names": names or [],
         "types": types or [],
         "links": links or [],
         "relations": relations or []}
    w = when(start, end)
    if w:
        f["when"] = w
    f["cb"] = {**(cb or {}), "sources": [{"source": src, "id": str(src_id),
                                          **({"url": url} if url else {}), **({"retrieved": retrieved} if retrieved else {})}]}
    return f


def name(toponym: str, lang: str = "", start=None, end=None, source: str = "", url: str = "") -> dict:
    n = {"toponym": toponym, "lang": lang or ""}
    w = when(start, end)
    if w:
        n["when"] = w
    if source:
        n["citations"] = [{"label": source, **({"@id": url} if url else {})}]
    return n


def validate(f: dict) -> list[str]:
    """What is wrong with a record (empty when it is a valid Cartobench LPF feature)."""
    errs = []
    if f.get("type") != "Feature":
        errs.append("type: Feature")
    rid = f.get("@id") or ""
    if ":" not in rid or rid.split(":", 1)[0] not in LINK_SCHEMES:
        errs.append(f"@id: <scheme>:<id> with a known scheme ({', '.join(LINK_SCHEMES)})")
    p = f.get("properties") or {}
    if not p.get("title"):
        errs.append("properties.title")
    if p.get("cb_type") not in CB_TYPES:
        errs.append(f"properties.cb_type: one of {', '.join(CB_TYPES)}")
    g = f.get("geometry")
    if g is not None and g.get("type") not in ("Point", "MultiPoint", "LineString", "MultiLineString", "Polygon",
                                               "MultiPolygon", "GeometryCollection"):
        errs.append("geometry.type")
    for n in f.get("names") or []:
        if not n.get("toponym"):
            errs.append("names[].toponym")
            break
    for link in f.get("links") or []:
        if link.get("type") not in ("closeMatch", "exactMatch", "primaryTopicOf", "subjectOf", "seeAlso") \
                or ":" not in str(link.get("identifier", "")):
            errs.append(f"links[]: {link}")
            break
    srcs = (f.get("cb") or {}).get("sources") or []
    if not srcs or not all(s.get("source") and s.get("id") for s in srcs):
        errs.append("cb.sources: every record names its source and the id it has there")
    return errs


def collection(features: list, meta: dict) -> dict:
    return {"@context": CONTEXT, "type": "FeatureCollection", "cb": meta, "features": features}


def write(path: Path, features: list, meta: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(collection(features, meta), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)
    return path


def read(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
