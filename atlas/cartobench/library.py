"""Your data library: data types and datasets kept in ~/.local/share/cartobench (see docs/data-library.md).

A TYPE (config/types/<id>.yaml, or yours in <data>/types/) says what a kind of data is:

    id: battle
    names: {en: {one: Battle, many: Battles}, ro: {one: Bătălie, many: Bătălii}}
    geometry: point          # point | line | area | any
    time: event              # event: one date, shown in a window around the map's year
    window: {before: 10, after: 0}
    fields: {victor: text, sides: list, kind: {choice: [land, sea]}}
    style: {symbol: battle, color: "#9E2B1E"}

A DATASET (<data>/data/<type>/<dataset>.yaml) is a header and a list of items:

    title: Battles of Alexander      cite: Arrian, Anabasis      licence: CC0      author: …
    items:
      - id: issus
        names: {en: Issus, ro: Issos}
        pleiades: 658490             # or at: [lon, lat]; a line: through: [stops]; an area:
        date: -333                   #   outline: [[lon, lat], …] or around: [places]
        fields: {victor: Macedon}    # time: date (event) or from / to (exists)

The catalog lists the items of each type that lie in the region and pass the type's time rule for
the map's year; `show: {battle: main}` in map.yaml draws them as points / lines / polygons layers.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import re
import shutil
from pathlib import Path

import yaml

from . import paths

GEOMETRIES = ("point", "line", "area", "any")
TIMES = ("exists", "event")
FIELD_KINDS = ("text", "number", "list", "year")
EXAMPLES = paths.ROOT / "examples" / "data"
ORDER = ["battle", "siege", "campaign", "route", "site", "people", "region", "custom"]  # rows in the map maker
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


class LibraryError(ValueError):
    pass


# --------------------------------------------------------------------------- types

def validate_type(t: dict) -> list[str]:
    errs = []
    if not isinstance(t, dict):
        return ["a type is a mapping"]
    if not _ID.match(str(t.get("id", ""))):
        errs.append("id: lowercase letters, digits and dashes")
    names = t.get("names") or {}
    if not isinstance(names.get("en"), dict) or not names["en"].get("one") or not names["en"].get("many"):
        errs.append("names: {en: {one: …, many: …}} (ro too, if you like)")
    if t.get("geometry") not in GEOMETRIES:
        errs.append(f"geometry: one of {', '.join(GEOMETRIES)}")
    if t.get("time", "exists") not in TIMES:
        errs.append(f"time: one of {', '.join(TIMES)}")
    w = t.get("window")
    if w is not None and (not isinstance(w, dict) or any(not isinstance(w.get(k, 0), int) for k in ("before", "after"))):
        errs.append("window: {before: <years>, after: <years>}")
    for k, v in (t.get("fields") or {}).items():
        ok = v in FIELD_KINDS or (isinstance(v, dict) and isinstance(v.get("choice"), list))
        if not ok:
            errs.append(f"fields.{k}: one of {', '.join(FIELD_KINDS)} or {{choice: [...]}}")
    if t.get("style") is not None and not isinstance(t["style"], dict):
        errs.append("style: a mapping (colour, symbol, size …)")
    return errs


_TYPES: dict = {}
_SETS: dict = {}


def _stamp(dirs) -> tuple:
    out = []
    for d in dirs:
        if d.exists():
            out += [(str(f), f.stat().st_size, f.stat().st_mtime_ns) for f in sorted(d.rglob("*.yaml"))]
    return tuple(out)


def types() -> dict[str, dict]:
    """Every type (see _types); read again only when a type file changed."""
    import copy
    k = _stamp(paths.types_dirs())
    if k not in _TYPES:
        _TYPES.clear()
        _TYPES[k] = _types()
    return copy.deepcopy(_TYPES[k])


def _types() -> dict[str, dict]:
    """Every type, built-in first; one of yours with the same id replaces it. Broken files are skipped
    (`carto data validate` lists them)."""
    out: dict[str, dict] = {}
    for d in paths.types_dirs():
        for f in sorted(d.glob("*.yaml")) if d.exists() else []:
            try:
                t = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                continue
            if validate_type(t):
                continue
            t = {"time": "exists", "fields": {}, "style": {}, **t, "_file": str(f),
                 "_builtin": d == paths.types_dirs()[0]}
            out[t["id"]] = t
    order = {k: n for n, k in enumerate(ORDER)}
    return dict(sorted(out.items(), key=lambda kv: (order.get(kv[0], len(ORDER)), kv[0])))


def type_name(t: dict, lang: str = "en", many: bool = True) -> str:
    n = (t.get("names") or {}).get(lang) or t["names"]["en"]
    return n["many" if many else "one"]


def new_type(spec: dict) -> Path:
    """Write a type of yours to <data>/types/<id>.yaml."""
    spec = {k: v for k, v in spec.items() if not k.startswith("_") and v not in (None, "", {})}
    spec.setdefault("time", "exists")
    errs = validate_type(spec)
    if errs:
        raise LibraryError("; ".join(errs))
    d = paths.data_dir() / "types"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{spec['id']}.yaml"
    f.write_text(yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return f


# --------------------------------------------------------------------------- datasets

def ensure_seed() -> bool:
    """Copy the example datasets into an empty library, once. Returns True when it did."""
    lib = paths.library_dir()
    mark = paths.data_dir() / ".examples-copied"  # once only: emptying your library later keeps it empty
    if mark.exists():
        return False
    copied = False
    if not (lib.exists() and any(lib.rglob("*.yaml"))) and EXAMPLES.exists():
        for f in EXAMPLES.rglob("*.yaml"):
            dst = lib / f.relative_to(EXAMPLES)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
        copied = True
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text("The example datasets were offered once; delete this file to get them again.\n")
    return copied


def dataset_path(type_id: str, dataset: str) -> Path:
    if not _ID.match(type_id or "") or not _ID.match(dataset or ""):
        raise LibraryError("type and dataset names: lowercase letters, digits and dashes")
    return paths.library_dir() / type_id / f"{dataset}.yaml"


def load_dataset(path: Path) -> dict:
    d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if isinstance(d, list):  # a bare list of items is a dataset too
        d = {"items": d}
    d.setdefault("items", [])
    d["_type"], d["_id"], d["_path"] = path.parent.name, path.stem, str(path)
    return d


def datasets(type_id: str | None = None) -> list[dict]:
    """The datasets of a type (or all); read again only when a dataset file changed."""
    import copy
    ensure_seed()
    k = (type_id, _stamp([paths.library_dir()]))
    if k not in _SETS:
        if len(_SETS) > 32:
            _SETS.clear()
        _SETS[k] = _datasets(type_id)
    return copy.deepcopy(_SETS[k])


def _datasets(type_id: str | None = None) -> list[dict]:
    lib = paths.library_dir()
    if not lib.exists():
        return []
    out = []
    for f in sorted(lib.glob(f"{type_id or '*'}/*.yaml")):
        try:
            out.append(load_dataset(f))
        except yaml.YAMLError:
            continue
    return out


def save_dataset(ds: dict) -> Path:
    p = Path(ds["_path"])
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {k: v for k, v in ds.items() if not k.startswith("_")}
    head = {k: body.pop(k) for k in ("title", "cite", "licence", "author") if k in body}
    p.write_text(yaml.safe_dump({**head, **body}, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8")
    return p


def validate_dataset(ds: dict, t: dict | None) -> list[str]:
    errs = []
    if t is None:
        return [f"no type '{ds.get('_type')}' (config/types or <data>/types)"]
    seen = set()
    for n, it in enumerate(ds.get("items") or []):
        where = f"item {n + 1}" + (f" ({it.get('id')})" if isinstance(it, dict) and it.get("id") else "")
        if not isinstance(it, dict):
            errs.append(f"{where}: a mapping")
            continue
        if not _ID.match(str(it.get("id", ""))):
            errs.append(f"{where}: id (lowercase letters, digits and dashes)")
        elif it["id"] in seen:
            errs.append(f"{where}: the id is used twice")
        seen.add(it.get("id"))
        if not (it.get("names") or it.get("name")):
            errs.append(f"{where}: names: {{en: …, ro: …}} or name")
        shape = item_shape(it)
        if shape is None:
            errs.append(f"{where}: where it is: at / pleiades (point), through / stages (line), outline / around (area)")
        elif t["geometry"] != "any" and shape != t["geometry"]:
            errs.append(f"{where}: a {shape}, but {t['id']} items are {t['geometry']}s")
        if t.get("time") == "event" and it.get("date") is None:
            errs.append(f"{where}: date (a year; negative = BC)")
        for k in ("date", "from", "to"):
            if it.get(k) is not None and not isinstance(it[k], int):
                errs.append(f"{where}: {k} is a whole year")
        for k in (it.get("fields") or {}):
            if k not in (t.get("fields") or {}):
                errs.append(f"{where}: field '{k}' is not one of {t['id']}'s ({', '.join(t.get('fields') or {}) or 'none'})")
    return errs


def item_shape(it: dict) -> str | None:
    if it.get("at") or it.get("pleiades"):
        return "point"
    if it.get("through") or it.get("stages"):
        return "line"
    if it.get("outline") or it.get("around") or it.get("file"):
        return "area"
    return None


def item_name(it: dict, lang: str = "en") -> str:
    n = it.get("names") or {}
    if isinstance(n, str):
        return n
    return n.get(lang) or n.get("en") or it.get("name") or (next(iter(n.values())) if n else it.get("id", "?"))


def _text(v, lang):
    return v.get(lang) or v.get("en") if isinstance(v, dict) else v


# --------------------------------------------------------------------------- where and when

def _pleiades_xy(pid: int):
    from .gazetteers import _pleiades_index
    row = _pleiades_index()[1].get(int(pid))
    return (float(row["reprLong"]), float(row["reprLat"])) if row else None


def _stop_xy(s):
    if isinstance(s, dict):
        if s.get("at"):
            return tuple(s["at"])
        if s.get("pleiades"):
            return _pleiades_xy(s["pleiades"])
    return None  # a place name: placed by the map, not known here


def item_points(it: dict) -> list[tuple]:
    """The coordinates we know for an item (for 'is it in the region')."""
    if it.get("at"):
        return [tuple(it["at"])]
    if it.get("pleiades"):
        xy = _pleiades_xy(it["pleiades"])
        return [xy] if xy else []
    if it.get("outline"):
        return [tuple(p) for p in it["outline"]]
    stops = list(it.get("through") or []) + [s for st in it.get("stages") or [] for s in st.get("through") or []]
    return [xy for xy in (_stop_xy(s) for s in stops) if xy]


def in_region(it: dict, bbox) -> bool:
    pts = item_points(it)
    if not pts:
        return True  # only place names: the map decides
    return any(bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3] for x, y in pts)


def window_for(t: dict, override: dict | None = None) -> tuple[int, int]:
    w = {"before": 10, "after": 0, **(t.get("window") or {}), **(override or {})}
    return int(w["before"]), int(w["after"])


def in_time(t: dict, it: dict, year: int, window: dict | None = None) -> bool:
    """`exists`: from <= year <= to (a missing end is open). `event`: the date falls in the window
    around the year (by default the type's window: battles of the ten years up to it)."""
    if t.get("time") == "event":
        d = it.get("date")
        if d is None:
            return False
        before, after = window_for(t, window)
        return year - before <= int(d) <= year + after
    lo, hi = it.get("from"), it.get("to")
    return (lo is None or int(lo) <= year) and (hi is None or year <= int(hi))


# --------------------------------------------------------------------------- catalog rows

def catalog_items(t: dict, bbox, year: int, lang: str, window: dict | None = None) -> list[dict]:
    out, seen = [], set()
    for ds in datasets(t["id"]):
        for it in ds["items"]:
            if not isinstance(it, dict) or not it.get("id") or it["id"] in seen:
                continue
            if not in_time(t, it, year, window) or not in_region(it, bbox):
                continue
            seen.add(it["id"])
            nm = it.get("names") if isinstance(it.get("names"), dict) else {}
            row = {"id": it["id"], "name": item_name(it, lang), "main": bool(it.get("main", t.get("main", True))),
                   "dataset": ds["_id"], "translated": lang in nm,
                   "ids": {k: it[k] for k in ("pleiades", "wikidata", "geonames") if it.get(k)} | (it.get("ids") or {})}
            pts = item_points(it)
            if item_shape(it) == "point" and pts:
                row["at"] = [round(pts[0][0], 3), round(pts[0][1], 3)]
            out.append(row)
    return out


def find_items(type_id: str, ids) -> dict:
    """Items of a type by id, across its datasets: {id: (item, dataset)}."""
    want = {str(i) for i in ids}
    out = {}
    for ds in datasets(type_id):
        for it in ds["items"]:
            if isinstance(it, dict) and str(it.get("id")) in want and it["id"] not in out:
                out[it["id"]] = (it, ds)
    return out


# --------------------------------------------------------------------------- items -> map layers

def to_layers(t: dict, chosen: list[tuple[dict, dict]], lang: str, year: int) -> list[dict]:
    """Library items (item, dataset) of one type -> points / lines / polygons layers for map.yaml."""
    from .names import year_text
    st = dict(t.get("style") or {})
    many = type_name(t, lang)
    points, lines, areas, layers = [], [], [], []
    for it, ds in chosen:
        label = item_name(it, lang)
        cite = it.get("cite") or ds.get("cite")
        shape = item_shape(it)
        if shape == "point":
            p = {"label": label, "name": f"{label} [{t['id']}:{it['id']}]"}
            if it.get("at"):
                p["at"] = list(it["at"])
            else:
                p["pleiades"] = int(it["pleiades"])
            if t.get("label_date") and it.get("date") is not None:
                p["alt"] = year_text(int(it["date"]), lang)
            kind = (it.get("fields") or {}).get("kind")
            if kind and t["id"] == "site":
                p["symbol"] = kind
            if it.get("symbol"):  # chosen for this item (in the library, or on one map)
                p["symbol"] = it["symbol"]
            if it.get("alt"):
                p["alt"] = it["alt"]
            if it.get("at") and cite:
                p["cite"] = cite
            points.append(p)
        elif shape == "line" and it.get("stages"):  # a campaign: every stage its own line and legend line
            for k, stage in enumerate(it["stages"]):
                look = {**st, **({"color": stage["color"]} if stage.get("color") else {}),
                        **({"arrow_spacing": stage["arrow_spacing"]} if stage.get("arrow_spacing") else {})}
                layers.append({"type": "lines", "id": f"{t['id']}-{it['id']}-{k + 1}",
                               "name": _text(stage.get("names"), lang) or f"{label} {k + 1}",
                               "cite": cite or "the map's author",
                               "certainty": it.get("certainty", t.get("certainty", "reconstructed")), "style": look,
                               "items": [{"label": _text(stage.get("label"), lang) or label,
                                          "through": copy.deepcopy(stage["through"])}]})
        elif shape == "line":
            lines.append({"label": label, "through": copy.deepcopy(it["through"]),
                          "cite": cite or "the map's author",
                          "certainty": it.get("certainty", t.get("certainty", "reconstructed"))})
        elif shape == "area":
            a = {"label": label}
            for k in ("outline", "around", "file", "certainty", "label_at", "map_label"):
                if it.get(k) is not None:
                    a[k] = copy.deepcopy(it[k])
            if cite:
                a["cite"] = cite
            areas.append(a)
    if points:
        pst = {k: v for k, v in st.items() if k in ("color", "size", "shape", "symbol", "symbol_size", "outline",
                                                     "label_size", "label_color", "label_weight")}
        layers.insert(0, {"type": "points", "id": f"lib-{t['id']}", "name": many, "style": pst, "items": points})
    if lines:
        layers.append({"type": "lines", "id": f"lib-{t['id']}", "name": many, "style": st,
                       "cite": lines[0]["cite"], "items": lines})
    if areas:
        layers.insert(0, {"type": "polygons", "id": f"lib-{t['id']}", "name": many, "style": st,
                          "legend": "layer", "items": areas})
    return layers


# --------------------------------------------------------------------------- editing

def _dataset_for(type_id: str, dataset: str, header: dict | None = None) -> dict:
    ensure_seed()
    p = dataset_path(type_id, dataset)
    if p.exists():
        return load_dataset(p)
    return {**(header or {}), "items": [], "_type": type_id, "_id": dataset, "_path": str(p)}


def slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower().encode("ascii", "ignore").decode()).strip("-")
    return s[:60] or "item"


def add_item(type_id: str, dataset: str, item: dict, header: dict | None = None) -> dict:
    """Add an item to a dataset of your library (made if new); returns the item as stored."""
    t = types().get(type_id)
    if t is None:
        raise LibraryError(f"no type '{type_id}'")
    ds = _dataset_for(type_id, dataset, header or {"title": f"My {type_name(t, 'en').lower()}",
                                                    "author": "me", "licence": "own work"})
    item = {k: v for k, v in item.items() if v not in (None, "", [], {})}
    base = item.get("id") or slug(item_name(item, "en"))
    ids = {i.get("id") for i in ds["items"] if isinstance(i, dict)}
    new_id, n = base, 2
    while new_id in ids:
        new_id, n = f"{base}-{n}", n + 1
    item = {"id": new_id, **{k: v for k, v in item.items() if k != "id"}}
    ds["items"].append(item)
    errs = validate_dataset({**ds, "items": [item]}, t)
    if errs:
        raise LibraryError("; ".join(errs))
    save_dataset(ds)
    return item


def update_item(type_id: str, dataset: str, item_id: str, item: dict) -> dict:
    t = types().get(type_id)
    p = dataset_path(type_id, dataset)
    if t is None or not p.exists():
        raise LibraryError("no such type or dataset")
    ds = load_dataset(p)
    for k, it in enumerate(ds["items"]):
        if isinstance(it, dict) and it.get("id") == item_id:
            new = {k2: v for k2, v in {**it, **item, "id": item_id}.items() if v not in (None, "", [], {})}
            errs = validate_dataset({**ds, "items": [new]}, t)
            if errs:
                raise LibraryError("; ".join(errs))
            ds["items"][k] = new
            save_dataset(ds)
            return new
    raise LibraryError(f"no item '{item_id}' in {type_id}/{dataset}")


def remove_item(type_id: str, dataset: str, item_id: str) -> None:
    p = dataset_path(type_id, dataset)
    ds = load_dataset(p)
    ds["items"] = [i for i in ds["items"] if not (isinstance(i, dict) and i.get("id") == item_id)]
    save_dataset(ds)


# --------------------------------------------------------------------------- import and export

def read_rows(text: str, fmt: str | None = None) -> list[dict]:
    """CSV (comma, semicolon or tab) or GeoJSON -> rows of strings; GeoJSON points give lon / lat,
    lines and polygons their coordinates as `_geometry`."""
    s = text.lstrip()
    if (fmt or "").lower() in ("geojson", "json") or s.startswith("{"):
        data = json.loads(text)
        rows = []
        for f in data.get("features", []):
            r = dict(f.get("properties") or {})
            g = f.get("geometry") or {}
            if g.get("type") == "Point":
                r["lon"], r["lat"] = g["coordinates"][:2]
            elif g:
                r["_geometry"] = g
            rows.append(r)
        return rows
    dialect = csv.Sniffer().sniff(s[:4096], delimiters=",;\t") if s else csv.excel
    return list(csv.DictReader(io.StringIO(s), dialect=dialect))


def _year(v):
    v = str(v or "").strip()
    if not v:
        return None
    m = re.match(r"^(-?\d+)\s*(bc|bce|î\.?\s*hr\.?)?$", v.lower())
    if not m:
        raise LibraryError(f"'{v}' is not a year (e.g. -334 or 334 BC)")
    y = int(m.group(1))
    return -abs(y) if m.group(2) else y


def import_rows(type_id: str, dataset: str, rows: list[dict], mapping: dict, header: dict | None = None) -> int:
    """Rows -> items. `mapping`: item key -> column, keys: id, name, name_en, name_ro, lon, lat,
    pleiades, date, from, to, cite, certainty, through (stops separated by ';'), and field:<name>."""
    t = types().get(type_id)
    if t is None:
        raise LibraryError(f"no type '{type_id}'")
    ds = _dataset_for(type_id, dataset, header)
    ids = {i.get("id") for i in ds["items"] if isinstance(i, dict)}
    col = lambda r, k: (r.get(mapping[k]) if mapping.get(k) else None)
    new = []
    for n, r in enumerate(rows):
        names = {lg: col(r, f"name_{lg}") for lg in ("en", "ro") if col(r, f"name_{lg}")}
        if not names and col(r, "name"):
            names = {"en": col(r, "name")}
        it: dict = {"names": names}
        if col(r, "lon") not in (None, "") and col(r, "lat") not in (None, ""):
            it["at"] = [round(float(col(r, "lon")), 5), round(float(col(r, "lat")), 5)]
        elif col(r, "pleiades"):
            it["pleiades"] = int(col(r, "pleiades"))
        elif r.get("_geometry"):
            g = r["_geometry"]
            if g["type"] == "LineString":
                it["through"] = [{"at": [round(x, 5), round(y, 5)]} for x, y, *_ in g["coordinates"]]
            elif g["type"] == "Polygon":
                it["outline"] = [[round(x, 5), round(y, 5)] for x, y, *_ in g["coordinates"][0]]
        if col(r, "through"):
            it["through"] = [s.strip() for s in str(col(r, "through")).split(";") if s.strip()]
        for k in ("date", "from", "to"):
            if col(r, k) not in (None, ""):
                it[k] = _year(col(r, k))
        for k in ("cite", "certainty"):
            if col(r, k):
                it[k] = col(r, k)
        fields = {k.split(":", 1)[1]: r.get(c) for k, c in mapping.items() if k.startswith("field:") and r.get(c)}
        if fields:
            it["fields"] = fields
        base = slug(str(col(r, "id") or item_name(it, "en")))
        it["id"], m = base, 2
        while it["id"] in ids:
            it["id"], m = f"{base}-{m}", m + 1
        ids.add(it["id"])
        new.append(it)
    errs = validate_dataset({**ds, "items": new}, t)
    if errs:
        raise LibraryError("; ".join(errs[:8]) + (f" … and {len(errs) - 8} more" if len(errs) > 8 else ""))
    ds["items"].extend(new)
    save_dataset(ds)
    return len(new)


def export(type_id: str, dataset: str, fmt: str = "geojson") -> str:
    """A dataset as GeoJSON (points, lines from known stops, outlines) or CSV."""
    ds = load_dataset(dataset_path(type_id, dataset))
    if fmt == "csv":
        buf = io.StringIO()
        keys = ["id", "name_en", "name_ro", "lon", "lat", "pleiades", "date", "from", "to", "cite"]
        fkeys = sorted({k for it in ds["items"] for k in (it.get("fields") or {})})
        w = csv.DictWriter(buf, fieldnames=keys + fkeys)
        w.writeheader()
        for it in ds["items"]:
            pts = item_points(it)
            n = it.get("names") or {}
            w.writerow({"id": it["id"], "name_en": n.get("en") if isinstance(n, dict) else n,
                        "name_ro": n.get("ro") if isinstance(n, dict) else None,
                        "lon": pts[0][0] if item_shape(it) == "point" and pts else None,
                        "lat": pts[0][1] if item_shape(it) == "point" and pts else None,
                        "pleiades": it.get("pleiades"), "date": it.get("date"), "from": it.get("from"),
                        "to": it.get("to"), "cite": it.get("cite"),
                        **{k: (", ".join(map(str, v)) if isinstance(v, list) else v)
                           for k, v in (it.get("fields") or {}).items()}})
        return buf.getvalue()
    if fmt == "lpf":
        return json.dumps(to_lpf(type_id, dataset, ds), ensure_ascii=False, indent=1)
    feats = []
    for it in ds["items"]:
        pts, shape = item_points(it), item_shape(it)
        if not pts:
            continue
        geom = ({"type": "Point", "coordinates": list(pts[0])} if shape == "point" else
                {"type": "Polygon", "coordinates": [[list(p) for p in pts]]} if shape == "area" and it.get("outline") else
                {"type": "LineString", "coordinates": [list(p) for p in pts]})
        props = {k: v for k, v in it.items() if k not in ("at", "outline", "through", "stages")}
        feats.append({"type": "Feature", "geometry": geom, "properties": props})
    return json.dumps({"type": "FeatureCollection", "name": f"{type_id}/{dataset}", "features": feats},
                      ensure_ascii=False, indent=1)


LPF_TYPES = {"battle": "event", "siege": "event", "campaign": "route", "route": "route", "site": "site",
             "people": "people", "region": "region"}


def to_lpf(type_id: str, dataset: str, ds: dict) -> dict:
    """A dataset as Linked Places Format: battles and sieges are events, campaigns and routes are routes
    (a line through their stops), sites, peoples and regions keep their kind; a type of yours whose time
    rule is `event` is an event, any other is `other`. Each item's id is lib:<type>/<dataset>/<item>, its
    citation goes with it, and its Pleiades id becomes a link."""
    from .db import lpf
    t = types().get(type_id) or {}
    cb_type = LPF_TYPES.get(type_id) or ("event" if t.get("time") == "event" else "other")
    feats = []
    for it in ds["items"]:
        if not isinstance(it, dict) or not it.get("id"):
            continue
        pts, shape = item_points(it), item_shape(it)
        geom = None
        if pts:
            geom = ({"type": "Point", "coordinates": list(pts[0])} if shape == "point" else
                    {"type": "Polygon", "coordinates": [[list(p) for p in pts]]} if shape == "area" and it.get("outline") else
                    {"type": "LineString", "coordinates": [list(p) for p in pts]})
        n = it.get("names") or {}
        names = ([lpf.name(v, k, source=it.get("cite") or ds.get("cite") or "your library") for k, v in n.items() if v]
                 if isinstance(n, dict) else [lpf.name(n, "", source=it.get("cite") or ds.get("cite") or "your library")])
        start = it.get("date") if it.get("date") is not None else it.get("from")
        end = it.get("date") if it.get("date") is not None else it.get("to")
        links = [{"type": "closeMatch", "identifier": f"pleiades:{it['pleiades']}"}] if it.get("pleiades") else []
        links += [{"type": "closeMatch", "identifier": f"{k if k != 'wikidata' else 'wd'}:{v}"}
                  for k, v in (it.get("ids") or {}).items() if k in ("wikidata", "wd", "geonames", "whg") and v]
        f = lpf.feature("lib", f"{type_id}/{dataset}/{it['id']}", item_name(it), cb_type, geometry=geom,
                        start=start, end=end, names=names, types=[{"label": t.get("name") or type_id}], links=links,
                        cb={"fields": it.get("fields") or {}, "cite": it.get("cite") or ds.get("cite"),
                            "certainty": it.get("certainty")})
        feats.append(f)
    return lpf.collection(feats, {"source": "your library", "type": type_id, "dataset": dataset})


# --------------------------------------------------------------------------- refresh from the source

PLEIADES_JSON = "https://pleiades.stoa.org/places/{id}/json"


def _get_json(url: str) -> dict:
    import urllib.request
    from . import __version__
    req = urllib.request.Request(url, headers={"User-Agent": f"Cartobench/{__version__} (historical map builder)",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def refresh_item(type_id: str, dataset: str, item_id: str, apply: bool = False, fetch=_get_json) -> dict:
    """Ask the item's original source (today: Pleiades, by its id) for its current record. The answer is
    kept under `source:` in the item (title, point, last change, when it was asked); with `apply`, a
    point that moved also moves the item's `at`. Returns what changed."""
    import datetime
    p = dataset_path(type_id, dataset)
    ds = load_dataset(p)
    it = next((i for i in ds["items"] if isinstance(i, dict) and i.get("id") == item_id), None)
    if it is None:
        raise LibraryError(f"no item '{item_id}' in {type_id}/{dataset}")
    pid = it.get("pleiades") or (it.get("ids") or {}).get("pleiades")
    if not pid:
        raise LibraryError(f"{item_id}: no Pleiades id to refresh from (other sources come with the central database)")
    rec = fetch(PLEIADES_JSON.format(id=int(pid)))
    point = rec.get("reprPoint")
    snap = {"title": rec.get("title"), "point": [round(point[0], 5), round(point[1], 5)] if point else None,
            "modified": rec.get("modified"), "uri": rec.get("uri") or f"https://pleiades.stoa.org/places/{pid}",
            "asked": datetime.date.today().isoformat()}
    old = (it.get("source") or {}).get("pleiades") or {}
    changes = {k: (old.get(k), v) for k, v in snap.items() if k != "asked" and old.get(k) != v}
    it.setdefault("source", {})["pleiades"] = snap
    if apply and it.get("at") and snap["point"] and list(it["at"]) != snap["point"]:
        changes["at"] = (list(it["at"]), snap["point"])
        it["at"] = snap["point"]
    save_dataset(ds)
    return changes
