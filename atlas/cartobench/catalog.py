"""What existed in a region in one year, kind by kind: the map maker's lists and `show:` in map.yaml.

    catalog("anatolia", -334, "ro") -> {"kinds": {"states": [...], "cities": [...], ...}}

Every item has an `id` (what map.yaml stores), a `name` (for the year and the map's language)
and `main` (part of the default set for the map's scale). With `geometry=True` items also carry
a small simplified shape (`geojson`) or a point (`at`).

  states     Cliopatria polities of that exact year
  cities     Pleiades settlements whose dates include the year, named as they were then
  rivers     Natural Earth rivers (modern courses), grouped and named per config/names.yaml
  lakes      lakes and seas; before 1960 the historic Aral Sea replaces today's
  mountains  Natural Earth ranges (and peaks, never in the default set)
  deserts    Natural Earth deserts, plains, plateaus, basins
  points     Pleiades sanctuaries, forts, mines, tombs … of that year (none by default)

and one row per type of your data library (battle, siege, route, campaign, people, site … see
library.py): the items of your datasets that lie in the region and pass the type's time rule.
"""

from __future__ import annotations

import json
import math
import re
from functools import lru_cache

from shapely.geometry import box, mapping, shape
from shapely import make_valid

from . import names, packs, recipes

KINDS = ["states", "cities", "rivers", "lakes", "mountains", "deserts", "points"]  # from the data packs
KIND_LABELS = {
    "states": {"en": "States", "ro": "State"},
    "cities": {"en": "Cities", "ro": "Orașe"},
    "rivers": {"en": "Rivers", "ro": "Râuri"},
    "lakes": {"en": "Lakes and seas", "ro": "Lacuri și mări"},
    "mountains": {"en": "Mountains", "ro": "Munți"},
    "deserts": {"en": "Deserts and plains", "ro": "Deșerturi și câmpii"},
    "points": {"en": "Sanctuaries, forts and other places", "ro": "Sanctuare, cetăți și alte locuri"},
}
DEFAULT_SHOW = {"states": "main", "cities": "main", "rivers": "main", "lakes": "main", "mountains": "main",
                "deserts": "main", "points": "none"}
LIBRARY_DEFAULT = "main"  # rows of your library: their main items are on unless show: says otherwise

CITY_TYPES = {"settlement", "urban", "city", "town", "polis", "port", "fortified-settlement", "colony"}
POINT_SYMBOLS = {"temple": "temple", "temple-2": "temple", "sanctuary": "temple", "shrine": "temple",
                 "oracle": "temple", "fort": "fortress", "fort-2": "fortress", "fortlet": "fortress",
                 "tower-defensive": "tower", "mine": "mine", "mine-2": "mine", "tumulus": "tumulus",
                 "tomb": "necropolis", "cemetery": "necropolis", "monument": "monument", "palace": "palace",
                 "spring": "spring", "battlefield": "battle"}
DESERT_CLASSES = {"Desert", "Plain", "Plateau", "Lowland", "Basin", "Depression", "Tundra", "Wetlands", "Delta",
                  "Valley", "Geoarea"}
DESERT_MAIN = {"Desert", "Plain", "Plateau", "Lowland", "Basin", "Depression"}


# --------------------------------------------------------------------------- area and scale

def resolve_area(area) -> tuple[str | None, tuple, str]:
    """A region key (config/regions.yaml), a bbox list or 'w,s,e,n' -> (key, bbox, label)."""
    if isinstance(area, str) and "," not in area:
        reg = recipes.regions()
        if area not in reg:
            raise KeyError(f"region '{area}' (one of config/regions.yaml)")
        return area, tuple(float(v) for v in reg[area]["bbox"]), reg[area]["label"]
    vals = [float(v) for v in (area.split(",") if isinstance(area, str) else area)]
    if len(vals) != 4 or vals[0] >= vals[2] or vals[1] >= vals[3]:
        raise ValueError("bbox: west, south, east, north")
    return None, tuple(vals), f"{vals[1]:.1f}–{vals[3]:.1f}°N, {vals[0]:.1f}–{vals[2]:.1f}°E"


def km_per_mm(bbox) -> float:
    """About how many km one mm of an A4 map of this area stands for."""
    lat = math.radians((bbox[1] + bbox[3]) / 2)
    w_km = (bbox[2] - bbox[0]) * 111.3 * math.cos(lat)
    h_km = (bbox[3] - bbox[1]) * 111.3
    return max(w_km / 200.0, h_km / 185.0)


def _page_mm2(g, bbox) -> float:
    """Area on the page (mm²) of a lon/lat geometry, roughly."""
    lat = math.radians((g.bounds[1] + g.bounds[3]) / 2)
    return g.area * 111.3 ** 2 * math.cos(lat) / km_per_mm(bbox) ** 2


# --------------------------------------------------------------------------- data, cached

@lru_cache(maxsize=16)
def _ne(name: str) -> list:
    data = json.loads(packs.pack_path("natural_earth", name).read_text())
    out = []
    for f in data["features"]:
        if not f.get("geometry"):
            continue
        g = shape(f["geometry"])
        if not g.is_valid:
            g = make_valid(g)
        out.append((f.get("properties") or {}, g))
    return out


def _in_area(feats, bbox):
    clip = box(*bbox)
    for props, g in feats:
        b = g.bounds
        if b[2] < bbox[0] or b[0] > bbox[2] or b[3] < bbox[1] or b[1] > bbox[3]:
            continue
        if g.intersects(clip):
            c = g.intersection(clip)
            if not c.is_empty:
                yield props, g, c


def _num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=1)
def _pleiades_rows() -> list:
    from .gazetteers import _pleiades_index
    _, by_id = _pleiades_index()
    rows = []
    for pid, r in by_id.items():
        lo, hi = _num(r["minDate"]), _num(r["maxDate"])
        if lo is None or hi is None:
            continue  # undated: we cannot say it existed in the year
        types = {t.strip() for t in r["featureTypes"].split(",") if t.strip()}
        links = len([c for c in (r["connectsWith"] + "," + r["hasConnectionsWith"]).split(",") if c.strip()])
        rows.append((pid, float(r["reprLong"]), float(r["reprLat"]), lo, hi, types, r["title"],
                     r["locationPrecision"], links))
    return rows


@lru_cache(maxsize=1)
def _pleiades_names() -> dict:
    """Pleiades id -> [(name, language, from, to)] from the names dump (when downloaded)."""
    import csv
    import gzip
    out: dict[int, list] = {}
    try:
        p = packs.pack_path("pleiades", "pleiades-names-latest.csv.gz")
    except FileNotFoundError:
        return out
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            m = re.match(r"/places/(\d+)", r["pid"] or "")
            if not m:
                continue
            t = (r["title"] or "").strip()
            if t:
                out.setdefault(int(m.group(1)), []).append((t, r["nameLanguage"] or "", _num(r["minDate"]),
                                                            _num(r["maxDate"])))
    return out


def pleiades_local_name(pid: int, lang: str, year: int | None = None) -> str | None:
    """A name of the place in the map's language from the Pleiades names dump (e.g. Romanian), if any."""
    for t, lg, lo, hi in _pleiades_names().get(pid, []):
        if lg == lang and (year is None or lo is None or hi is None or lo - 50 <= year <= hi + 50):
            return t.split(",")[0].strip()
    return None


def flag(item: dict, translated: bool, lang: str) -> dict:
    """Mark an item whose name is not in the map's language (English names are the data's own)."""
    if lang != "en" and not translated:
        item["untranslated"] = True
    return item


def _title(title: str) -> str:
    first = re.sub(r"\(.*?\)", "", (title or "").split("/")[0]).strip().strip("[]?").strip()
    return first or title


def city_name(pid: int, title: str, year: int) -> str:
    """The name a place had in `year`: the usual Pleiades title when it was in use then (give or take
    50 years), else a Latin, Greek or English name of that year, else the title."""
    from .gazetteers import norm
    t = _title(title)
    if names.lookup("cities", t, year, "en") is not None:
        return t  # a city with a usual name in the map's language (Thebes, Teba): that name
    cands = _pleiades_names().get(pid, [])
    near = [c for c in cands if c[2] is not None and c[3] is not None and c[2] - 50 <= year <= c[3] + 50]
    if not cands or any(norm(c[0]) == norm(t) for c in near):
        return t
    pref = {"en": 0, "la": 1, "grc": 2, "": 3}
    exact = [c for c in near if c[2] <= year <= c[3] and c[1] in pref]
    if exact:
        return min(exact, key=lambda c: pref[c[1]])[0].split(",")[0].strip()
    return t


# --------------------------------------------------------------------------- the catalog

def _simple(g, tol):
    return mapping(g.simplify(tol, preserve_topology=False) if tol else g)


_CATALOGS: dict = {}


def _library_stamp() -> tuple:
    """Changes whenever a dataset or a type of the library changes (file names, sizes, times)."""
    from . import paths
    out = []
    for d in [paths.library_dir(), *paths.types_dirs()]:
        if d.exists():
            out += [(str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in sorted(d.rglob("*.yaml"))]
    return tuple(out)


def catalog(area, year: int, lang: str = "en", kinds=None, geometry: bool = True, windows: dict | None = None) -> dict:
    """`kinds`: the kinds and library types to list (default: all). `windows`: per event type, the years
    around the map's year to show ({battle: {before: 0, after: 11}}); the type's own by default.
    Remembered in the process for the same question and the same library (a quick preview asks often)."""
    import copy
    from . import stagecache
    k = json.dumps([area, int(year), lang, sorted(kinds) if kinds else None, geometry, windows,
                    _library_stamp(), stagecache.packs_version(), _db_stamp()], sort_keys=True, default=str)
    if stagecache.enabled() and k in _CATALOGS:
        return copy.deepcopy(_CATALOGS[k])
    out = _catalog(area, year, lang, kinds, geometry, windows)
    if stagecache.enabled():
        if len(_CATALOGS) > 64:
            _CATALOGS.clear()
        _CATALOGS[k] = copy.deepcopy(out)
    return out


def _catalog(area, year: int, lang: str = "en", kinds=None, geometry: bool = True, windows: dict | None = None) -> dict:
    from . import library
    key, bbox, label = resolve_area(area)
    year = int(year)
    lang = lang if lang in ("en", "ro") else "en"
    k = km_per_mm(bbox)
    tol = max(bbox[2] - bbox[0], bbox[3] - bbox[1]) / 250 if geometry else 0
    types = library.types()
    out = {}
    for kind in kinds or KINDS + list(types):
        if kind in KINDS:
            out[kind] = globals()[f"_{kind}"](bbox, year, lang, k, tol, geometry)
        elif kind in types:
            out[kind] = library.catalog_items(types[kind], bbox, year, lang, (windows or {}).get(kind))
        _mark_names(kind, out.get(kind) or [], year, lang)
    labels = {kd: KIND_LABELS[kd][lang] for kd in KINDS}
    labels.update({tid: library.type_name(t, lang) for tid, t in types.items()})
    return {"area": {"region": key, "bbox": list(bbox), "label": label}, "year": year, "lang": lang,
            "year_text": names.year_text(year, lang), "km_per_mm": round(k, 2),
            "order": KINDS + list(types), "labels": labels, "kinds": out,
            "map_types": {k: {"name": v["names"][lang], "about": v["about"][lang], "allows": v["allows"],
                              "main_only": v.get("main_only", [])} for k, v in MAP_TYPES.items()},
            "types": {tid: {"names": t["names"], "geometry": t["geometry"], "time": t.get("time", "exists"),
                            "fields": t.get("fields") or {}, "builtin": t["_builtin"]} for tid, t in types.items()}}


NAME_TABLE = {"rivers": "rivers", "lakes": "seas", "mountains": "mountains", "deserts": "deserts"}


def _mark_names(kind: str, items: list, year: int, lang: str) -> None:
    """Every item says where it comes from (`ids`: the id in its source, so it can be refreshed from that
    source's own API later) and, on a map not in English, whether its name has a translation."""
    for it in items:
        if kind in NAME_TABLE:
            keys = list(it.get("src") or []) if kind == "rivers" else [it["id"]]
            it.setdefault("ids", {"natural_earth": keys[0]} if keys else {})
            flag(it, any(names.lookup(NAME_TABLE[kind], k, year, lang) for k in keys), lang)
        elif kind == "points":
            it.setdefault("ids", {"pleiades": it["id"]})
            flag(it, bool(names.lookup("cities", it["name"], year, "en")) and
                 names.lookup("cities", it["name"], year, lang) == it["name"]
                 or pleiades_local_name(it["id"], lang, year) is not None, lang)
        elif kind not in ("states", "cities"):  # your data library: a name in this language, or not
            if it.get("translated") is False:
                flag(it, False, lang)
            it.pop("translated", None)


def _states(bbox, year, lang, k, tol, geometry):
    from shapely.ops import unary_union
    from .sources_io import cliopatria_year
    try:
        feats = cliopatria_year(year, bbox)
    except FileNotFoundError:
        return []
    groups: dict[str, list] = {}
    ids: dict[str, dict] = {}
    for props, g in feats:
        n = props.get("Name")
        if n and n not in ("?", "None"):
            groups.setdefault(n, []).append(g)
            ids.setdefault(n, {k2: v2 for k2, v2 in (("cliopatria", props.get("SeshatID")),
                                                   ("wikidata", props.get("Wikidata"))) if v2})
    total = box(*bbox).area
    rows = sorted(((n, unary_union(gs)) for n, gs in groups.items()), key=lambda t: -t[1].area)
    items = []
    for i, (n, g) in enumerate(rows):
        share = g.area / total
        if share < 0.002:
            continue
        it = flag({"id": n, "name": names.display("states", n, year, lang), "main": share >= 0.015 or i < 6,
                   "ids": ids.get(n, {})}, names.lookup("states", n, year, lang) is not None, lang)
        if geometry:
            it["geojson"] = _simple(g, tol)
        items.append(it)
    return items


MODERN_FROM = 1950  # from this year on, today's towns (Natural Earth, with population) are on the list too


@lru_cache(maxsize=1)
def founding() -> dict:
    """config/founding.yaml: Pleiades id (or ne:<name>) -> the year the city was founded (sourced)."""
    import yaml
    f = packs.ROOT / "config" / "founding.yaml"
    raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {} if f.exists() else {}
    return {(int(k) if str(k).isdigit() else str(k)): int(v["founded"]) for k, v in raw.items() if "founded" in v}


@lru_cache(maxsize=1)
def ending() -> dict:
    """config/founding.yaml `ended:`: the year a city was destroyed or abandoned (sourced)."""
    import yaml
    f = packs.ROOT / "config" / "founding.yaml"
    raw = yaml.safe_load(f.read_text(encoding="utf-8")) or {} if f.exists() else {}
    return {(int(k) if str(k).isdigit() else str(k)): int(v["ended"]) for k, v in raw.items() if "ended" in v}


@lru_cache(maxsize=1)
def capitals_table() -> dict:
    """config/capitals.yaml: Cliopatria state name -> its capitals with their years (sourced)."""
    import yaml
    f = packs.ROOT / "config" / "capitals.yaml"
    return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}


@lru_cache(maxsize=1)
def _ne_places() -> list:
    out = []
    for props, g in _ne("ne_10m_populated_places.geojson"):
        out.append((props.get("NAME") or "", g.x, g.y, int(props.get("POP_MAX") or 0),
                    int(props.get("SCALERANK") or 10), bool(props.get("ADM0CAP")), props.get("NE_ID"),
                    props.get("WIKIDATAID")))
    return out


def capitals(year: int, bbox, states: list[str] | None = None) -> list[dict]:
    """The capitals, in that year, of the states of the region (by their Cliopatria names)."""
    if states is None:
        from .sources_io import cliopatria_year
        try:
            states = sorted({p.get("Name") for p, _ in cliopatria_year(year, bbox)} - {None})
        except FileNotFoundError:
            states = []
    out = []
    for st in states:
        for c in capitals_table().get(st, []) or []:
            if (c.get("from") is None or c["from"] <= year) and (c.get("to") is None or year <= c["to"]):
                out.append({**c, "state": st})
    return out


def _cities(bbox, year, lang, k, tol, geometry):
    """Cities of the year, the most important first: the capitals of the states shown (config/
    capitals.yaml), then (from 1950) today's towns by population (Natural Earth), and the places of the
    ancient world (Pleiades) by how well known they are. One city found twice is listed once."""
    w, s, e, n = bbox
    inside = lambda lon, lat: w <= lon <= e and s <= lat <= n
    found = {}  # id -> candidate
    caps = capitals(year, bbox)
    cap_ids = {c["pleiades"] for c in caps if c.get("pleiades")}
    from_db = _db_cities(bbox, year, lang)
    if from_db is not None:
        found = from_db
    for pid, lon, lat, lo, hi, types, title, prec, links in ([] if from_db is not None else _pleiades_rows()):
        lo = max(lo, founding().get(pid, lo))
        hi = min(hi, ending().get(pid, hi))
        if not inside(lon, lat) or not (lo <= year <= hi) or not (types & CITY_TYPES):
            continue
        if "settlement-modern" in types:
            continue  # a modern town: today's towns come from Natural Earth
        if prec == "related" and pid not in cap_ids and links < 100:
            continue  # a second record of a place listed already (Constantinopolis for Byzantium)
        nm = city_name(pid, title, year)
        famous = names.lookup("cities", nm, year, "en") is not None
        score = (2.0 if types & {"urban", "city", "polis"} else 0.0) + (0.5 if "port" in types else 0.0) \
            + 0.8 * math.log1p(links) + 1.2 * math.log1p(len(_pleiades_names().get(pid, []))) \
            + (3.0 if famous else 0.0) + (0.3 if prec == "precise" else 0.0)
        local = names.lookup("cities", nm, year, lang) or (pleiades_local_name(pid, lang, year) if lang != "en" else None)
        found[pid] = {"id": pid, "lon": lon, "lat": lat, "name": local or names.display("cities", nm, year, lang),
                      "translated": local is not None, "srcid": {"pleiades": pid},
                      "score": score, "capital": False, "src": "pleiades", "related": prec == "related"}
    if year >= MODERN_FROM and from_db is None:
        for nm, lon, lat, pop, rank, cap, ne_id, qid in _ne_places():
            if not inside(lon, lat) or founding().get(f"ne:{nm}", -10 ** 6) > year:
                continue
            score = 3.0 * math.log10(max(pop, 1000)) - 0.4 * rank + (4.0 if cap and year >= 1990 else 0.0)
            local = names.lookup("cities", nm, year, lang)
            found[f"ne:{ne_id}"] = {"id": f"ne:{ne_id}", "lon": lon, "lat": lat, "score": score, "capital": False,
                                    "name": local or nm, "src": "ne", "translated": local is not None or lang == "en",
                                    "srcid": {k: v for k, v in (("natural_earth", ne_id), ("wikidata", qid)) if v}}
    for c in caps:
        if c.get("pleiades") and c["pleiades"] in found:
            found[c["pleiades"]]["capital"] = True
            continue
        hit = next((f for f in found.values() if c.get("pleiades") and f.get("pleiades") == c["pleiades"]), None)
        if hit:
            hit["capital"] = True
            continue
        lon, lat = c["at"] if c.get("at") else (None, None)
        if lon is None or not inside(lon, lat):
            continue
        cid = f"cap:{slugify((c.get('names') or {}).get('en', ''))}"
        nm = (c.get("names") or {}).get(lang) or (c.get("names") or {}).get("en")
        found[cid] = {"id": cid, "lon": lon, "lat": lat, "name": nm, "score": 100.0, "capital": True, "src": "capitals",
                      "translated": lang in (c.get("names") or {}), "srcid": {"capitals": c["state"]}}
    for c in [c for c in found.values() if c.get("related") and not c["capital"]]:
        if any(o is not c and not o.get("related") and o.get("src") == "pleiades"
               and math.hypot(o["lon"] - c["lon"], o["lat"] - c["lat"]) < 0.05 for o in found.values()):
            del found[c["id"]]  # the same city recorded twice in Pleiades: keep the precise record
    order = sorted(found.values(), key=lambda c: (not c["capital"], -c["score"]))
    gap = max(e - w, n - s) / 30  # main cities keep apart: no cluster of names in one corner
    same = 0.15                   # one city in two sources (or a city and its harbour): listed once
    main, items, kept = [], [], []
    for c in order:
        # the same name close by is one city; a different name very close is the same city only when it
        # comes from another source (a capital or a modern town over an ancient record)
        if any(math.hypot(c["lon"] - a, c["lat"] - b) < (gap * 2 if nm == c["name"] else same if src != c["src"] else 0)
               for a, b, nm, src in kept):
            continue
        kept.append((c["lon"], c["lat"], c["name"], c["src"]))
        is_main = c["capital"] or (len(main) < 24 and all(math.hypot(c["lon"] - a, c["lat"] - b) > gap for a, b in main))
        if is_main:
            main.append((c["lon"], c["lat"]))
        items.append(flag({"id": c["id"], "name": c["name"], "main": is_main, "capital": c["capital"],
                           "at": [round(c["lon"], 3), round(c["lat"], 3)], "ids": c.get("srcid", {}),
                           "rank": 1 if c["capital"] or (is_main and len(main) <= 8) else 2},
                          c.get("translated", True), lang))
    return items


def _db_stamp():
    """When the local database's index was last made (a new build gives new city lists)."""
    from .db import store
    p = store.index_path()
    return p.stat().st_mtime_ns if p.exists() else None


def _db_cities(bbox, year, lang):
    """The candidates from the local database (`carto db build`), or None when it has not been built.
    Existence comes from dated, sourced fields (Wikidata inception / dissolution, Pleiades' attestations,
    your edits); rank from a dated population, Wikipedia articles, Pleiades' names and connections and
    being a capital that year (Wikidata, referenced); the name from names.yaml, then the database in the
    map's language (a dated name, or today's name on a modern map), then Pleiades as before."""
    try:
        from . import db
        from .sources_io import cliopatria_year
        try:
            states = sorted({p.get("Name") for p, _ in cliopatria_year(year, bbox)} - {None})
        except FileNotFoundError:
            states = None
        rows = db.places(bbox, year, lang, MODERN_FROM, states)
    except Exception:  # an index from another version: fall back to the packs
        return None
    if rows is None:
        return None
    found = {}
    for r in rows:
        pid = r.get("pleiades")
        if pid:
            p = int(pid)
            lo = max(r["start"] if r["start"] is not None else -10 ** 6, founding().get(p, -10 ** 6))
            hi = min(r["end"] if r["end"] is not None else 10 ** 6, ending().get(p, 10 ** 6))
            if not (lo <= year <= hi):
                continue
        title = city_name(int(pid), r.get("pleiades_title") or r["title"], year) if pid else r["title"]
        mine = r["name"] if str(r.get("name_source") or "").startswith("your edit") else None  # your edit wins
        local = mine or names.lookup("cities", title, year, lang) or r["name"] \
            or (pleiades_local_name(int(pid), lang, year) if pid and lang != "en" else None)
        translated = local is not None or (lang == "en" and pid is not None)
        # a city names.yaml knows is one the maps have always put first (as the packs' catalog does)
        famous = names.lookup("cities", title, year, "en") is not None
        found[r["cbid"]] = {"id": r["cbid"], "lon": r["lon"], "lat": r["lat"],
                            "name": local or names.display("cities", title, year, lang), "translated": translated,
                            "srcid": r["ids"], "score": r["score"] - (12.0 if r.get("stale") else 0.0) + (6.0 if famous else 0.0), "capital": r["capital"],
                            "src": "pleiades" if pid else "db", "related": r["related"], "pleiades": int(pid) if pid else None}
    # one town recorded apart in Pleiades and in Natural Earth / Wikidata: keep the one with a name in the
    # map's language
    named = [c for c in found.values() if c["translated"]]
    for c in [c for c in found.values() if not c["translated"] and not c["capital"]]:
        if any(math.hypot(o["lon"] - c["lon"], o["lat"] - c["lat"]) < 0.1 for o in named if o is not c):
            del found[c["id"]]
    return found


def slugify(s: str) -> str:
    import unicodedata
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _rivers(bbox, year, lang, k, tol, geometry):
    from shapely.ops import unary_union
    from .build import water_detail
    detail = water_detail(k)
    groups: dict[str, dict] = {}
    for props, g, c in _in_area(_ne("ne_10m_rivers_lake_centerlines.geojson"), bbox):
        src = " ".join((props.get("name") or "").split())
        rank = props.get("scalerank") or 9
        cla = str(props.get("featurecla"))
        if not src or rank > max(6, detail["river_rank"]) or "Lake Centerline" in cla or "canal" in cla.lower() \
                or src.lower().endswith(" canal"):
            continue
        rid = names.display("rivers", src, None, "en")
        gr = groups.setdefault(rid, {"src": set(), "rank": 9, "geoms": [], "first": src})
        gr["src"].add(src)
        gr["rank"] = min(gr["rank"], rank)
        gr["geoms"].append(c)
    items = []
    for rid, gr in groups.items():
        g = unary_union(gr["geoms"])
        it = {"id": rid, "name": names.display("rivers", gr["first"], year, lang), "main": gr["rank"] <= detail["river_rank"],
              "src": sorted(gr["src"]), "rank": gr["rank"], "length": g.length}
        if geometry:
            it["geojson"] = _simple(g, tol)
        items.append(it)
    items.sort(key=lambda r: (r["rank"], -r["length"]))
    for it in items:
        it.pop("length")
    return items


def _at(g):
    from shapely.ops import polylabel
    poly = max(getattr(g, "geoms", [g]), key=lambda x: x.area)
    try:
        p = polylabel(poly, tolerance=0.05)
    except Exception:
        p = poly.representative_point()
    return [round(p.x, 2), round(p.y, 2)]


def _lakes(bbox, year, lang, k, tol, geometry):
    from .build import water_detail
    detail = water_detail(k)
    items, seen = [], set()
    min_mm2 = detail["lake_mm2"]
    if year < 1960:  # the old extents (the Aral Sea before it shrank)
        for props, g, c in _in_area(_ne("ne_10m_lakes_historic.geojson"), bbox):
            n = props.get("name")
            if n and n not in seen and c.geom_type in ("Polygon", "MultiPolygon"):
                seen.add(n)
                it = {"id": n, "name": names.display("seas", n, year, lang), "sub": "historic", "at": _at(c),
                      "main": _page_mm2(c, bbox) >= min_mm2}
                if geometry:
                    it["geojson"] = _simple(c, tol)
                items.append(it)
    for props, g, c in _in_area(_ne("ne_10m_lakes.geojson"), bbox):
        n = props.get("name")
        if not n or n in seen or "Reservoir" in str(props.get("featurecla")) or c.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        seen.add(n)
        rank = props.get("scalerank") or 9
        it = {"id": n, "name": names.display("seas", n, year, lang), "sub": "lake", "at": _at(c),
              "main": rank <= detail["lake_rank"] and _page_mm2(c, bbox) >= min_mm2 * 4}
        if geometry:
            it["geojson"] = _simple(c, tol)
        items.append(it)
    sea_rank = 3 if k >= 16 else 4 if k >= 8 else 6
    for props, g, c in _in_area(_ne("ne_10m_geography_marine_polys.geojson"), bbox):
        n = props.get("name")
        if not n or n in seen or c.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        cla = str(props.get("featurecla"))
        if cla == "ocean" and k < 16:
            continue
        seen.add(n)
        mm2 = _page_mm2(c, bbox)
        if mm2 < 4:
            continue
        it = {"id": n, "name": names.display("seas", n, year, lang), "sub": "sea", "at": _at(c),
              "main": (props.get("scalerank") or 9) <= sea_rank and mm2 >= 150 and cla != "strait"}
        if geometry:
            it["geojson"] = _simple(c, tol)
        items.append(it)
    items.sort(key=lambda i: (not i["main"], i["sub"] != "sea", i["name"]))
    return items


def _physical(bbox, k, classes):
    for props, g, c in _in_area(_ne("ne_10m_geography_regions_polys.geojson"), bbox):
        if props.get("FEATURECLA") in classes and c.geom_type in ("Polygon", "MultiPolygon"):
            yield props, g, c, names.clean_ne(props.get("NAME") or props.get("NAME_EN") or "")


def _mountains(bbox, year, lang, k, tol, geometry):
    items, seen = [], set()
    for props, g, c, nm in _physical(bbox, k, {"Range/mtn", "Foothills"}):
        if not nm or nm in seen:
            continue
        seen.add(nm)
        mm2 = _page_mm2(c, bbox)
        share = c.area / g.area if g.area else 1
        main = (props.get("SCALERANK", 9) <= 3 or mm2 >= 40) and share >= 0.3 and mm2 >= 12
        it = {"id": nm, "name": names.display("mountains", nm, year, lang), "sub": "range", "main": main,
              "rank": props.get("SCALERANK", 9)}
        if geometry:
            it["geojson"] = _simple(c, tol)
        items.append(it)
    for props, g, c in _in_area(_ne("ne_10m_geography_regions_elevation_points.geojson"), bbox):
        nm = names.clean_ne(props.get("name") or "")
        if props.get("featurecla") != "mountain" or not nm or nm in seen:
            continue
        seen.add(nm)
        items.append({"id": nm, "name": names.display("mountains", nm, year, lang), "sub": "peak", "main": False,
                      "rank": props.get("scalerank", 9), "elevation": props.get("elevation"),
                      "at": [round(c.x, 3), round(c.y, 3)]})
    items.sort(key=lambda i: (not i["main"], i["sub"] != "range", i["rank"], i["name"]))
    return items


def _deserts(bbox, year, lang, k, tol, geometry):
    items, seen = [], set()
    for props, g, c, nm in _physical(bbox, k, DESERT_CLASSES):
        if not nm or nm in seen:
            continue
        seen.add(nm)
        mm2 = _page_mm2(c, bbox)
        cla = props.get("FEATURECLA")
        main = cla in DESERT_MAIN and (props.get("SCALERANK", 9) <= 3 or mm2 >= 150) and mm2 >= 60
        it = {"id": nm, "name": names.display("deserts", nm, year, lang), "sub": cla.lower(), "main": main,
              "rank": props.get("SCALERANK", 9)}
        if geometry:
            it["geojson"] = _simple(c, tol)
        items.append(it)
    items.sort(key=lambda i: (not i["main"], i["rank"], i["name"]))
    return items


def _points(bbox, year, lang, k, tol, geometry):
    w, s, e, n = bbox
    items = []
    for pid, lon, lat, lo, hi, types, title, prec, links in _pleiades_rows():
        if not (w <= lon <= e and s <= lat <= n) or not (lo <= year <= hi) or types & CITY_TYPES:
            continue
        sym = next((POINT_SYMBOLS[t] for t in sorted(types) if t in POINT_SYMBOLS), None)
        if not sym:
            continue
        nm = city_name(pid, title, year)
        items.append({"id": pid, "name": names.display("cities", nm, year, lang), "main": False, "symbol": sym,
                      "at": [round(lon, 3), round(lat, 3)], "_links": links})
    items.sort(key=lambda i: (-i["_links"], i["name"]))
    for i in items:
        i.pop("_links")
    return items


# --------------------------------------------------------------------------- show: -> selection

def pick(items: list, value) -> list:
    """The items a `show:` value keeps: all | main | none | {only: [ids]} |
    {except: [ids], also: [ids], from: main|all}. Ids match as given or as text."""
    def ids(v):
        return {str(x) for x in (v or [])}
    if value in (None, "main", True):
        return [i for i in items if i["main"]]
    if value == "all":
        return list(items)
    if value in ("none", False):
        return []
    if isinstance(value, list):
        value = {"only": value}
    if not isinstance(value, dict):
        raise ValueError(f"show: all, main, none, {{only: [...]}} or {{except: [...]}}, not {value!r}")
    if "only" in value:
        want = ids(value["only"])
        return [i for i in items if str(i["id"]) in want]
    base = value.get("from", "main")
    skip, also = ids(value.get("except")), ids(value.get("also"))
    return [i for i in items if (base == "all" or i["main"] or str(i["id"]) in also) and str(i["id"]) not in skip]


# --------------------------------------------------------------------------- map type

# What each type of map may show. "library": every type of your data library; "library:point" only its
# point and line types you add yourself (blank maps); a kind left out is switched off.
MAP_TYPES = {
    "political": {"names": {"en": "Political", "ro": "Politică"},
                  "about": {"en": "states, cities, peoples, routes and battles; no mountain or desert names",
                            "ro": "state, orașe, popoare, drumuri și bătălii; fără nume de munți sau deșerturi"},
                  "allows": ["states", "cities", "rivers", "lakes", "points", "library"], "style": "political"},
    "physical": {"names": {"en": "Physical", "ro": "Naturală"},
                 "about": {"en": "relief and heights, rivers, seas, mountains and deserts; main cities only, for reference",
                           "ro": "relief și altitudini, râuri, mări, munți și deșerturi; doar orașele principale, ca reper"},
                 "allows": ["rivers", "lakes", "mountains", "deserts", "cities"], "main_only": ["cities"],
                 "style": "school_atlas"},
    "blank": {"names": {"en": "Blank", "ro": "Blanc"},
              "about": {"en": "only land, sea and coast: a base for your own points and lines",
                        "ro": "doar uscat, mare și coastă: o bază pentru punctele și liniile tale"},
              "allows": ["library"], "library_default": "none", "relief": False, "style": "modern_minimal"},
    "mixed": {"names": {"en": "Mixed", "ro": "Mixtă"},
              "about": {"en": "everything: every kind of data can be switched on",
                        "ro": "tot: orice tip de date poate fi pornit"},
              "allows": "all"},
}
DATA_KINDS_WHY = {"en": "off in a {t} map", "ro": "oprit într-o hartă {t}"}


def type_allows(map_type: str, kind: str, is_library: bool) -> bool:
    t = MAP_TYPES.get(map_type or "mixed", MAP_TYPES["mixed"])
    if t["allows"] == "all":
        return True
    return kind in t["allows"] or (is_library and "library" in t["allows"])


# --------------------------------------------------------------------------- style: auto

STYLE_WHY = {
    "routes": {"en": "a campaign or route is the subject", "ro": "subiectul este o campanie sau un drum"},
    "political": {"en": "{n} coloured states", "ro": "{n} state colorate"},
    "school_atlas": {"en": "mostly physical features (mountains, deserts, rivers)",
                     "ro": "mai ales relief și ape (munți, deșerturi, râuri)"},
    "modern_minimal": {"en": "the house look for a map of cities and places",
                       "ro": "aspectul de bază, pentru o hartă de orașe și locuri"},
}


def choose_style(sel: dict, types: dict, lang: str = "en") -> tuple[str, str]:
    """`style: auto`: a campaign or route as the subject -> routes; three or more coloured states ->
    political atlas; mostly mountains, deserts and rivers -> school atlas; else modern minimal.
    Returns (style, reason in the map's language)."""
    lines = sum(len(sel.get(t) or []) for t, ty in types.items() if ty.get("geometry") == "line")
    states = len(sel.get("states") or [])
    physical = sum(len(sel.get(k) or []) for k in ("mountains", "deserts", "rivers"))
    places = sum(len(sel.get(k) or []) for k in ("cities", "points")) + \
        sum(len(sel.get(t) or []) for t, ty in types.items() if ty.get("geometry") != "line")
    lang = lang if lang in ("en", "ro") else "en"
    if lines:
        style = "routes"
    elif states >= 3:
        style = "political"
    elif physical and physical >= places and states < 3:
        style = "school_atlas"
    else:
        style = "modern_minimal"
    return style, STYLE_WHY[style][lang].format(n=states)


# --------------------------------------------------------------------------- map.yaml: region + year + show

def expand(cfg: dict) -> dict:
    """The compact map.yaml the map maker writes -> the layer list the build reads.

        region: anatolia          # or area: {bbox: [w, s, e, n]}
        year: -334
        language: ro              # optional (or map: {language: ro})
        style: auto               # or a style name
        show:                     # per kind: all | main | none | {only: [...]} |
          cities: {except: [609393], also: [520985], add: [{label: Issos, at: [36.2, 36.8]}]}
          battle: {from: all, window: {before: 0, after: 11}}     # a type of your data library
          campaign: {only: [alexander-march]}
          route: {add: [{names: {en: March}, through: [Pella, Sardis, Gordion]}]}   # on this map only

    Kinds left out of `show:` take their default (main; none for `points`). Library types take `main`
    (every item of the region and year, unless an item says `main: false`).
    Layers you list under `layers:` are kept and drawn above the generated ones."""
    cfg = dict(cfg)
    region = cfg.pop("region", None)
    from . import library
    types = library.types()
    given = cfg.pop("show", None) or {}
    show = {**DEFAULT_SHOW, **{t: LIBRARY_DEFAULT for t in types}, **given}
    unknown = [k for k in show if k not in KINDS and k not in types]
    if unknown:
        raise KeyError(f"show: {', '.join(unknown)} (kinds: {', '.join(KINDS + list(types))})")
    mp = dict(cfg.get("map") or {})
    lang = cfg.pop("language", None) or mp.get("language") or "en"
    if region is not None:
        cfg["area"] = {"region": region, "projection": (cfg.get("area") or {}).get("projection", "auto")} \
            if isinstance(region, str) else {"bbox": list(region), "projection": "auto"}
    area = cfg.get("area") or {}
    where = area.get("bbox") or area.get("region")
    if where is None:
        raise KeyError("region (or area: bbox) for a map made with show:")
    if cfg.get("year") is None:
        raise KeyError("year (e.g. year: -334) for a map made with show:")
    year = int(cfg["year"])
    key, bbox, label = resolve_area(where)
    map_type = mp.get("type") or "mixed"
    if map_type not in MAP_TYPES:
        raise KeyError(f"map: type: {map_type} (one of {', '.join(MAP_TYPES)})")
    for k in KINDS + list(types):  # what this type of map does not show is off, whatever show: says
        if not type_allows(map_type, k, k in types):
            show[k] = "none"
        elif k in types and k not in given and MAP_TYPES[map_type].get("library_default"):
            show[k] = MAP_TYPES[map_type]["library_default"]  # a blank map starts empty
    for k in MAP_TYPES[map_type].get("main_only", []):  # e.g. a physical map: main cities as reference
        v = show.get(k)
        if v == "all" or (isinstance(v, dict) and v.get("from") == "all"):
            show[k] = "main" if v == "all" else {**v, "from": "main"}
    wanted = [k for k in KINDS + list(types) if show.get(k) not in ("none", False, None) or
              (isinstance(show.get(k), dict) and show[k].get("add"))]
    windows = {k: show[k]["window"] for k in wanted if isinstance(show.get(k), dict) and show[k].get("window")}
    cat = catalog(where, year, lang, kinds=wanted, geometry=False, windows=windows)["kinds"]
    sel = {k: pick(cat.get(k, []), show.get(k)) for k in wanted}

    def adds(k):
        v = show.get(k)
        return list(v.get("add") or []) if isinstance(v, dict) else []

    style = cfg.pop("style", None) or mp.get("style") or "auto"
    if style == "auto" and MAP_TYPES[map_type].get("style"):
        style = MAP_TYPES[map_type]["style"]
        mp["style_reason"] = {"en": f"a {MAP_TYPES[map_type]['names']['en'].lower()} map",
                              "ro": f"hartă {MAP_TYPES[map_type]['names']['ro'].lower()}"}[lang if lang in ("en", "ro") else "en"]
    elif style == "auto":
        style, reason = choose_style(sel, types, lang)
        mp["style_reason"] = reason
    else:
        mp.pop("style_reason", None)
    look = cfg.pop("look", None) or {}
    if look.get("legend") in ("side", "below"):  # where the legend goes: beside or under the map
        mp["layout"] = "side" if look["legend"] == "side" else "band"
    over = {}
    if isinstance(look.get("style"), dict):  # this map's own colours and sizes, over its style
        over = look["style"]
    if look.get("accent"):  # one colour for the lines, the title rule and the capitals' rings
        over = {**over, "routes": {**(over.get("routes") or {}), "stroke": look["accent"]},
                "panel": {**(over.get("panel") or {}), "rule": look["accent"]}}
    if look.get("greyscale"):
        over = {**over, "greyscale": True}
    if over:
        cfg["_style_over"] = over
    from .naming import title as _title
    if not mp.get("title"):
        mp["title"] = _title(region if isinstance(region, str) else None, year, lang)
    if mp.get("description"):  # the map's own sentence opens "About this map"
        cfg["notes"] = [mp["description"]] + [n for n in (cfg.get("notes") or []) if n != mp["description"]]
    mp["style"] = style
    if lang != "en":
        mp["language"] = lang
    cfg["map"] = mp
    cfg.setdefault("period", {"from": year, "to": year})
    cfg.setdefault("filter_by_period", False)  # the items are already those of the year
    bg = cfg.get("background")
    cfg["background"] = {"relief": MAP_TYPES[map_type].get("relief", True), **(bg if isinstance(bg, dict) else {}),
                         "water": "none"}

    # what you changed on this map, item by item: show: {cities: {rename: {id: …}, alt: {id: …},
    # rank: {id: 1}, nolabel: [id …], position: {id: left}, colors: {id: "#…"}, name: …, style: {…}}}
    label_over: dict = {}
    for k, items in sel.items():
        v = show.get(k) if isinstance(show.get(k), dict) else {}
        ren, alt, rank = v.get("rename") or {}, v.get("alt") or {}, v.get("rank") or {}
        nolab, pos = {str(x) for x in v.get("nolabel") or []}, v.get("position") or {}
        for n, it in enumerate(items):
            key = str(it["id"])
            it = dict(it)
            for d, field in ((ren, "name"), (alt, "alt"), (rank, "rank"), (v.get("symbol") or {}, "symbol")):
                hit = d.get(it["id"], d.get(key))
                if hit not in (None, ""):
                    it[field] = hit
            if key in nolab:
                label_over[it["name"]] = "hide"
                it["nolabel"] = True
            p = pos.get(it["id"], pos.get(key))
            if p in ("left", "right", "top", "bottom", "top-left", "top-right", "bottom-left", "bottom-right"):
                label_over[it["name"]] = {"position": p}
            items[n] = it
    cfg["from_show"] = True              # made from region + year + show: (the map maker's form)
    cfg["label_overrides"] = label_over  # filled below too (mountain names)
    # names that have no translation in the map's language: listed in the build report, never silent
    cfg["untranslated"] = sorted({i["name"] for k, items in sel.items() for i in items
                                  if i.get("untranslated")})

    def edits(k):
        return show.get(k) if isinstance(show.get(k), dict) else {}

    T = {kd: (edits(kd).get("name") or KIND_LABELS[kd][lang]) for kd in KINDS}
    gen: list[dict] = []
    if sel.get("states"):
        named = {i["id"]: i["name"] for i in cat["states"]} | {i["id"]: i["name"] for i in sel["states"]}
        gen.append({"type": "polygons", "id": "states", "name": T["states"], "source": "cliopatria",
                    "focus": [i["id"] for i in sel["states"]], "smooth": 2,
                    "labels": {k2: v2 for k2, v2 in named.items() if v2 != k2},
                    **({"colors": dict(edits("states")["colors"])} if edits("states").get("colors") else {}),
                    **({"style": dict(edits("states")["style"])} if edits("states").get("style") else {})})
    lakes = sel.get("lakes") or []
    if lakes:
        gen.append({"type": "lakes", "show": [i["id"] for i in lakes if i["sub"] == "lake"],
                    "historic": [i["id"] for i in lakes if i["sub"] == "historic"]})
    if sel.get("rivers"):
        gen.append({"type": "rivers", "show": {i["name"]: list(i["src"]) for i in sel["rivers"]},
                    "label": [i["name"] for i in sel["rivers"] if not i.get("nolabel")
                              and (i["main"] or show.get("rivers") != "all")],
                    **({"style": dict(edits("rivers")["style"])} if edits("rivers").get("style") else {})})
    relief = [{"id": i["id"], "label": i["name"], "kind": "mountains", "sub": i["sub"]} for i in sel.get("mountains", [])]
    for i in sel.get("mountains", []) + sel.get("deserts", []):
        if i.get("nolabel"):
            label_over[i["name"]] = "hide"
    relief += [{"id": i["id"], "label": i["name"], "kind": "deserts", "sub": i["sub"]} for i in sel.get("deserts", [])]
    if relief:
        gen.append({"type": "mountains", "id": "relief", "items": relief})
    # seas are named; a lake is drawn, and named only when it is a large one of old (Aral) — a name
    # inside a small lake would not fit
    water = [{"label": i["name"], "at": i["at"], **({"size": 6.5} if i["sub"] != "sea" else {})} for i in lakes
             if not i.get("nolabel") and (i["sub"] == "sea" or (i["sub"] == "historic" and i["main"]))]
    water += [{"label": a.get("label") or a.get("name"), "at": a["at"]} for a in adds("lakes") if a.get("at")]
    if water:
        gen.append({"type": "water_names", "items": water})
    for tid, t in types.items():  # your data library: each type as points / lines / polygons layers
        if not (sel.get(tid) or adds(tid)):
            continue
        found = library.find_items(tid, [i["id"] for i in sel.get(tid, [])])
        chosen = []
        for i in sel.get(tid, []):
            if i["id"] not in found:
                continue
            it, ds = found[i["id"]]
            if i.get("symbol"):  # a symbol chosen on this map
                it = {**it, "symbol": i["symbol"]}
            if i.get("alt"):
                it = {**it, "alt": i["alt"]}
            if i.get("name") and i["name"] != library.item_name(it, lang):  # renamed on this map
                it = {**it, "names": {**(it.get("names") if isinstance(it.get("names"), dict) else {}), lang: i["name"]}}
            chosen.append((it, ds))
        here = {"_id": "map", "cite": "the map's author"}
        chosen += [({"id": f"add-{n + 1}", **a}, here) for n, a in enumerate(adds(tid))]
        for L in library.to_layers(t, chosen, lang, year):
            if edits(tid).get("name") and L["id"] == f"lib-{tid}":
                L["name"] = edits(tid)["name"]
            if edits(tid).get("style"):
                L["style"] = {**(L.get("style") or {}), **edits(tid)["style"]}
            gen.append(L)
    if sel.get("points") or adds("points"):
        gen.append({"type": "points", "id": "points", "name": T["points"], "source": "pleiades",
                    "style": {"color": "#6B4A2E", "size": 1.2, **(edits("points").get("style") or {})},
                    "items": [{"pleiades": i["id"], "label": i["name"], "symbol": i.get("symbol"),
                               **({"alt": i["alt"]} if i.get("alt") else {})} for i in sel.get("points", [])]
                    + [{"name": a.get("label") or a.get("name"), **a} for a in adds("points")]})
    if sel.get("cities") or adds("cities"):
        gen.append({"type": "points", "id": "cities", "name": T["cities"], "source": "pleiades",
                    **({"style": dict(edits("cities")["style"])} if edits("cities").get("style") else {}),
                    "items": [({"pleiades": i["id"]} if isinstance(i["id"], int) else
                               {"name": f"{i['name']} [{i['id']}]", "at": i["at"]})
                              | {"label": i["name"], "rank": int(i.get("rank", 2))}
                              | ({"alt": i["alt"]} if i.get("alt") else {})
                              | ({"symbol": i["symbol"]} if i.get("symbol") else {}) for i in sel.get("cities", [])]
                    + [{"name": a.get("label") or a.get("name"), "rank": 2, **a} for a in adds("cities")]})
    seen: dict[str, int] = {}
    for L in gen:
        for it in L.get("items", []):
            if isinstance(it, dict) and it.get("symbol") is None:
                it.pop("symbol", None)
            if L["type"] == "points" and it.get("pleiades"):  # two places of one name (Alexandria …)
                key = it.get("name") or it.get("label")         # stay two places, not one looked up twice
                seen[key] = seen.get(key, 0) + 1
                if seen[key] > 1:
                    it["name"] = f"{key} [{it['pleiades']}]"
    cfg["layers"] = gen + list(cfg.get("layers") or [])
    return cfg
