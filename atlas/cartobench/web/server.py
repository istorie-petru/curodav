"""Local HTTP server for the map maker. Standard library only; listens on 127.0.0.1."""

from __future__ import annotations

import json
import os
import re
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import yaml

from .. import gazetteers as gz
from .. import packs, recipes, secrets, userdata
from . import formyaml

STATIC = Path(__file__).parent / "static"
MAPS = Path(os.environ["CARTOBENCH_MAPS"]) if os.environ.get("CARTOBENCH_MAPS") else packs.ROOT / "maps"
# Behind Curodav the map maker is served under a path (CARTOBENCH_BASE, e.g. /atlas/maker/app): the pages learn it from
# <html data-base>, their absolute links and the URLs the API hands out get it in front.
BASE = os.environ.get("CARTOBENCH_BASE", "").rstrip("/")


def _mounted(body: bytes, html: bool = False) -> bytes:
    if not BASE:
        return body
    base = BASE.encode()
    if html:
        body = body.replace(b"<html", b'<html data-base="' + base + b'"', 1)
        body = body.replace(b'href="/', b'href="' + base + b"/").replace(b'src="/', b'src="' + base + b"/")
        return body
    return body.replace(b'"/api/', b'"' + base + b"/api/")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}(/[a-z0-9][a-z0-9-]{0,59})?$")  # one sub-folder allowed
_build_lock = threading.Lock()
_save_lock = threading.Lock()


class ApiError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def _map_dir(name: str) -> Path:
    if not NAME_RE.match(name or ""):
        raise ApiError("Map names use lowercase letters, digits and dashes, e.g. levant-200bc "
                       "(or one sub-folder: orient-1/egipt).")
    return MAPS / name


# --------------------------------------------------------------------------- API handlers

def api_options(_q, _body):
    d = userdata.defaults()
    return {
        "regions": recipes.regions(),
        "kinds": {"political": "States at a date: coloured kingdoms, capitals and towns",
                  "routes": "A route over light, transparent states",
                  "city-states": "Cities are the subject: big city names and regions",
                  "blank": "Land, sea and rivers only"},
        "styles": sorted(p.stem for p in (packs.ROOT / "styles").glob("*.yaml")),
        "pages": list(__import__("cartobench.build", fromlist=["PAGES"]).PAGES),
        "snapshots": recipes.BORDER_SNAPSHOTS,
        "gazetteers": {
            "pleiades": {"label": "Pleiades (ancient world)", "ready": True},
            "natural_earth": {"label": "Modern towns (Natural Earth)", "ready": True},
            "whg": {"label": "World Historical Gazetteer (all periods, online)", "ready": bool(secrets.get("whg"))},
            "geonames": {"label": "GeoNames (online)", "ready": bool(secrets.get("geonames"))},
        },
        "maps": sorted(str(p.parent.relative_to(MAPS)) for p in [*MAPS.glob("*/map.yaml"), *MAPS.glob("*/*/map.yaml")]),
        "defaults": d,
    }


def api_symbols(_q, _body):
    from .. import icons
    return {"symbols": [{"id": k, "en": v[2], "ro": v[3]} for k, v in icons.SYMBOLS.items()]}


def api_styles(_q, _body):
    """The styles the map maker offers, each with what its swatch needs."""
    from ..build import load_style
    from ..paths import user_styles_dir
    out = []
    own = {f.stem for f in user_styles_dir().glob("*.yaml")}
    for f in sorted([*(packs.ROOT / "styles").glob("*.yaml"), *user_styles_dir().glob("*.yaml")]):
        st = load_style(f.stem)
        if st.get("hidden"):
            continue
        pal = (st.get("polities") or {}).get("palette") or []
        out.append({"id": f.stem, "name": st.get("name") or {"en": f.stem}, "description": st.get("description", ""),
                    "page": st["page"]["background"], "land": st["land"]["fill"], "sea": st["sea"]["fill"],
                    "coast": st["coast"]["line"], "river": st["rivers"]["stroke"], "border": st["polities"]["border"]["stroke"],
                    "palette": pal[:5], "route": st["routes"]["stroke"], "neatline": st["page"].get("neatline", "single"),
                    "frame": st["page"]["frame"], "hypsometric": bool((st.get("hillshade") or {}).get("hypsometric")),
                    "title_font": (st["panel"]["title"].get("family") or st["font_family"]),
                    "label_font": st["font_family"], "ink": st["panel"]["title"]["color"], "own": f.stem in own})
    order = ["modern_minimal", "political", "routes", "school_atlas", "parchment", "print_bw"]
    out.sort(key=lambda s: (s["own"], order.index(s["id"]) if s["id"] in order else len(order)))
    return {"styles": out}


# What the style editor changes: (path in the style, kind). Everything else comes from the style it extends.
STYLE_FIELDS = [
    ("page.background", "colour"), ("page.frame", "colour"), ("land.fill", "colour"), ("sea.fill", "colour"),
    ("lakes.fill", "colour"), ("coast.line", "colour"), ("rivers.stroke", "colour"), ("polities.border.stroke", "colour"),
    ("routes.stroke", "colour"), ("places.rank1.fill", "colour"), ("labels.rank1.color", "colour"),
    ("labels.water.color", "colour"), ("labels.halo", "colour"), ("panel.title.color", "colour"), ("panel.rule", "colour"),
    ("polities.palette", "palette"), ("polities.fill_opacity", "number"), ("rivers.width_major", "number"),
    ("labels.rank1.size", "number"), ("labels.rank2.size", "number"), ("panel.title.size", "number"),
    ("page.neatline", "choice"), ("greyscale", "switch"),
    ("typefaces.title", "font"), ("typefaces.labels", "font"), ("typefaces.text", "font"), ("typefaces.water", "font"),
]
FONTS = ["Noto Sans", "Noto Serif", "Noto Serif Display", "Noto Sans Display", "EB Garamond", "Libertinus Serif",
         "Libertinus Sans", "Source Serif 4", "Source Sans 3", "Inter", "IBM Plex Sans", "IBM Plex Serif", "Lato",
         "Open Sans", "Merriweather", "Cormorant Garamond", "Crimson Pro", "Alegreya", "Alegreya Sans", "DejaVu Sans",
         "DejaVu Serif", "Liberation Serif", "Liberation Sans"]


def _get(d: dict, path: str):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def _put(d: dict, path: str, v) -> None:
    *head, last = path.split(".")
    for k in head:
        d = d.setdefault(k, {})
    d[last] = v


def api_fonts(_q, _body):
    """The typefaces offered: those of the styles and a short list of good ones, each only if the server has it."""
    import subprocess
    try:
        have = set(subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=10).stdout.replace(",", "\n").splitlines())
    except (OSError, subprocess.SubprocessError):
        have = set()
    have = {h.strip() for h in have if h.strip()}
    return {"fonts": [f for f in FONTS if not have or f in have]}


def api_style_edit(q, _body):
    """A style's editable values (its own and what it inherits), for the style editor."""
    from ..build import load_style, style_file
    from ..paths import user_styles_dir
    name = q.get("name", [""])[0]
    if not re.match(r"^[a-z0-9_]+$", name) or not style_file(name).exists():
        raise ApiError("Unknown style.")
    st = load_style(name)
    raw = yaml.safe_load(style_file(name).read_text(encoding="utf-8")) or {}
    own = (user_styles_dir() / f"{name}.yaml").exists()
    values = {p: _get(st, p) for p, _k in STYLE_FIELDS}
    values["greyscale"] = bool(st.get("greyscale"))
    values["page.neatline"] = st["page"].get("neatline", "single")
    for k in ("title", "labels", "text", "water"):
        values[f"typefaces.{k}"] = _get(st, f"typefaces.{k}") or st.get("font_family")
    return {"id": name, "own": own, "name": (st.get("name") or {}), "description": st.get("description", ""),
            "extends": raw.get("extends") if own else name, "values": values,
            "fields": [{"path": p, "kind": k} for p, k in STYLE_FIELDS]}


def api_style_save(_q, body):
    """Save a style of your own: it extends a built-in one and keeps only what differs from it."""
    from ..build import load_style, style_file
    from ..paths import user_styles_dir
    base = body.get("extends") or "modern_minimal"
    if not re.match(r"^[a-z0-9_]+$", base) or not style_file(base).exists():
        raise ApiError("Unknown style to start from.")
    title = (body.get("name") or "").strip()
    if not title:
        raise ApiError("Give the style a name.")
    sid = body.get("id") or ""
    if sid and not (user_styles_dir() / f"{sid}.yaml").exists():
        sid = ""
    if not sid:
        stem = "own_" + (re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_") or "style")
        sid, n = stem, 2
        while style_file(sid).exists():
            sid, n = f"{stem}_{n}", n + 1
    parent = load_style(base)
    out: dict = {"name": {"en": title, "ro": title}, "description": (body.get("description") or "").strip() or f"Made from {base}.",
                 "extends": base}
    kinds = dict(STYLE_FIELDS)
    for path, v in (body.get("values") or {}).items():
        if path not in kinds or v is None or v == "":
            continue
        kind = kinds[path]
        if kind == "colour" and not re.match(r"^#[0-9A-Fa-f]{6}$", str(v)):
            continue
        if kind == "palette":
            v = [c for c in v if re.match(r"^#[0-9A-Fa-f]{6}$", str(c))][:16]
            if not v:
                continue
        if kind == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
        if kind == "switch":
            v = bool(v)
        if kind == "choice" and v not in ("single", "double"):
            continue
        if kind == "font" and v not in FONTS:
            continue
        if path.startswith("typefaces."):
            if v != (_get(parent, path) or parent.get("font_family")):
                _put(out, path, v)
            continue
        if v != _get(parent, path) and not (path == "greyscale" and not v and not parent.get("greyscale")):
            _put(out, path, v)
    tf = out.get("typefaces")
    if tf:  # a style that names some typefaces names them all, so the others stay the parent's
        out["typefaces"] = {**{k: (_get(parent, f"typefaces.{k}") or parent.get("font_family"))
                               for k in ("title", "labels", "text", "water", "relief")}, **tf}
    user_styles_dir().mkdir(parents=True, exist_ok=True)
    (user_styles_dir() / f"{sid}.yaml").write_text("# Made in the map maker.\n" + yaml.safe_dump(out, allow_unicode=True, sort_keys=False),
                                                   encoding="utf-8")
    return {"id": sid}


def api_style_delete(_q, body):
    from ..paths import user_styles_dir
    sid = body.get("id") or ""
    f = user_styles_dir() / f"{sid}.yaml"
    if not re.match(r"^[a-z0-9_]+$", sid) or not f.exists():
        raise ApiError("Only a style of your own can be removed.")
    f.unlink()
    return {"removed": sid}


def api_style(q, _body):
    from .. import mapconfig
    from ..build import load_style
    name = q.get("name", ["political"])[0]
    from ..build import style_file
    if not re.match(r"^[a-z0-9_]+$", name) or not style_file(name).exists():
        raise ApiError("Unknown style.")
    st = load_style(name)
    defaults = mapconfig.attr_defaults(st)
    defaults["relief"] = {"strength": (st.get("hillshade") or {}).get("strength", 0.3),
                          "exaggeration": (st.get("hillshade") or {}).get("exaggeration", 10)}
    schema = {t: [{"key": k, "label": lab, "kind": kind} for k, lab, kind, _ in attrs]
              for t, attrs in mapconfig.ATTRS.items()}
    return {"defaults": defaults, "schema": schema}


def api_state_search(q, _body):
    from .. import states
    query = q.get("q", [""])[0]
    year = int(q.get("year", ["0"])[0])
    res = states.search(query, year, log=lambda m: None)
    for r in res:
        from shapely.geometry import box
        r["where"] = where(box(*r["nearest"]["bbox"]))
        r["years_text"] = ", ".join(_yr(s["year"]) for s in r["snapshots"])
    return {"results": res}


def api_snapshot(q, _body):
    year = int(q.get("year", ["-300"])[0])
    snap = recipes.nearest_snapshot(year)
    return {"year": snap, "file": recipes.snapshot_file(snap), "text": recipes.year_text(snap)}


def api_polities(q, _body):
    from ..sources_io import read_geojson
    bbox = tuple(float(v) for v in q["bbox"][0].split(","))
    if q.get("source", [""])[0] == "cliopatria":  # the states of one exact year
        from ..sources_io import cliopatria_year
        try:
            packs.pack_path("cliopatria", "cliopatria.geojson.zip")
        except Exception:
            raise ApiError("The Cliopatria borders are not downloaded yet: run  carto fetch  once.")
        feats = [(props, g, props.get("Name")) for props, g in cliopatria_year(int(q["year"][0]), bbox)]
    else:
        file = q["file"][0]
        if not re.match(r"^world_(bc)?\d+\.geojson$", file):
            raise ApiError("Unknown border snapshot.")
        packs.fetch_pattern("historical_basemaps", file, log=lambda m: None)
        feats = [(props, g, props.get("NAME")) for props, g in read_geojson("historical_basemaps", file, bbox)]
    from shapely.geometry import mapping
    from shapely.ops import unary_union
    areas: dict[str, float] = {}
    geoms: dict[str, list] = {}
    for props, g, n in feats:
        if n and n not in ("?", "None"):
            areas[n] = areas.get(n, 0) + g.area
            geoms.setdefault(n, []).append(g)
    tol = max(bbox[2] - bbox[0], bbox[3] - bbox[1]) / 300
    out = []
    for n, a in sorted(areas.items(), key=lambda t: -t[1]):
        if a <= 0.2:
            continue
        g = unary_union(geoms[n]).simplify(tol)
        out.append({"name": n, "area": round(a, 1), "where": where(g), "geojson": mapping(g)})
    return {"polities": out}


_REGIONS = None


def where(geom) -> str:
    """The smallest named area that holds most of a feature: 'Mesopotamia', 'Anatolia' …"""
    global _REGIONS
    from shapely.geometry import box
    if _REGIONS is None:
        _REGIONS = sorted(((k, v["label"], box(*v["bbox"])) for k, v in recipes.regions().items()),
                          key=lambda t: t[2].area)
    c = geom.representative_point()
    for _, label, b in _REGIONS:
        if b.contains(c) and geom.intersection(b).area >= 0.5 * geom.area if geom.area > 0 else b.contains(c):
            return label
    for _, label, b in _REGIONS:
        if b.contains(c):
            return label
    return f"{c.y:.1f}°N {c.x:.1f}°E"


def api_water(q, _body):
    """Rivers, lakes and seas in the area, in one consistent list, each with where it lies."""
    from shapely.geometry import mapping
    from shapely.ops import polylabel, unary_union
    from ..sources_io import read_geojson
    from shapely.geometry import box as _box
    bbox = tuple(float(v) for v in q["bbox"][0].split(","))
    tol = max(bbox[2] - bbox[0], bbox[3] - bbox[1]) / 400
    # read a wider area so "where" describes the whole river or sea, not just the part in view
    wide = (bbox[0] - 12, bbox[1] - 8, bbox[2] + 12, bbox[3] + 8)
    clip = _box(*bbox)
    big: dict[str, list] = {}
    groups: dict[str, list] = {}
    names: dict[str, set] = {}
    rank: dict[str, int] = {}
    for props, gw in read_geojson("natural_earth", "ne_10m_rivers_lake_centerlines.geojson", wide):
        n = " ".join((props.get("name") or "").split())
        sr = props.get("scalerank") or 9
        g = gw.intersection(clip)
        if not n or sr > 6 or g.is_empty:
            continue
        disp = formyaml.RIVER_DISPLAY.get(n, n)
        groups.setdefault(disp, []).append(g)
        big.setdefault(disp, []).append(gw)
        names.setdefault(disp, set()).add(n)
        rank[disp] = min(rank.get(disp, 9), sr)
    rivers = []
    for d, gs in groups.items():
        g = unary_union(gs)
        rivers.append({"kind": "river", "name": d, "names": sorted(names[d]), "rank": rank[d],
                       "where": where(unary_union(big[d]).buffer(0.05)),
                       "length_km": round(g.length * 100), "geojson": mapping(g.simplify(tol))})
    rivers.sort(key=lambda r: (r["rank"], -r["length_km"]))
    lakes = []
    for fname, hist in (("ne_10m_lakes.geojson", False), ("ne_10m_lakes_historic.geojson", True)):
        for props, gw in read_geojson("natural_earth", fname, wide):
            n = props.get("name")
            g = gw.intersection(clip)
            if not n or g.is_empty or (not hist and (props.get("scalerank") or 9) > 6):
                continue
            lp = max(getattr(g, "geoms", [g]), key=lambda x: x.area).representative_point()
            lakes.append({"kind": "lake", "name": n, "historic": hist, "where": where(gw),
                          "at": [round(lp.x, 2), round(lp.y, 2)], "rank": props.get("scalerank") or 9,
                          "geojson": mapping(g.simplify(tol))})
    seas = []
    for props, gw in read_geojson("natural_earth", "ne_10m_geography_marine_polys.geojson", wide):
        n = props.get("name")
        g = gw.intersection(clip)
        if g.is_empty or g.area < 0.01:
            continue
        if not n or props.get("featurecla") in ("ocean",) and (bbox[2] - bbox[0]) < 40:
            continue
        poly = max(getattr(g, "geoms", [g]), key=lambda x: x.area)
        try:
            pt = polylabel(poly, tolerance=0.05)
        except Exception:
            pt = poly.representative_point()
        seas.append({"kind": "sea", "name": n, "type": props.get("featurecla"), "rank": props.get("scalerank") or 9,
                     "where": where(gw), "at": [round(pt.x, 2), round(pt.y, 2)], "geojson": mapping(g.simplify(tol))})
    seas.sort(key=lambda r: (r["rank"], r["name"]))
    lakes.sort(key=lambda r: (r["historic"] is False, r["rank"], r["name"]))
    return {"rivers": rivers, "lakes": lakes, "seas": seas}


def api_rivers(q, _body):
    from ..sources_io import read_geojson
    bbox = tuple(float(v) for v in q["bbox"][0].split(","))
    groups: dict[str, set] = {}
    rank: dict[str, int] = {}
    for props, g in read_geojson("natural_earth", "ne_10m_rivers_lake_centerlines.geojson", bbox):
        n = " ".join((props.get("name") or "").split())
        sr = props.get("scalerank") or 9
        if not n or sr > 6:
            continue
        disp = formyaml.RIVER_DISPLAY.get(n, n)
        groups.setdefault(disp, set()).add(n)
        rank[disp] = min(rank.get(disp, 9), sr)
    rivers = [{"display": d, "names": sorted(v), "rank": rank[d]} for d, v in groups.items()]
    lakes = sorted({p.get("name") for p, _ in read_geojson("natural_earth", "ne_10m_lakes.geojson", bbox)
                    if p.get("name") and (p.get("scalerank") or 9) <= 6})
    hist = sorted({p.get("name") for p, _ in read_geojson("natural_earth", "ne_10m_lakes_historic.geojson", bbox)
                   if p.get("name")})
    return {"rivers": sorted(rivers, key=lambda r: (r["rank"], r["display"])), "lakes": lakes, "historic_lakes": hist}


def api_search(_q, body):
    name, source = (body.get("name") or "").strip(), body.get("source", "pleiades")
    if not name:
        return {"results": []}
    bbox = tuple(body["bbox"]) if body.get("bbox") else None
    year = body.get("year")
    span = int(body.get("span", 50))
    period = (int(year) - span, int(year) + span) if year is not None else None
    if source not in gz.SEARCH:
        raise ApiError("Unknown gazetteer.")
    try:
        res = gz.SEARCH[source](name, bbox, period, body.get("country"))
    except secrets.MissingToken as e:
        raise ApiError(str(e))
    except gz.OnlineError as e:
        raise ApiError(f"{source}: {e}")
    for r in res:
        r["when"] = _when(r, period)
    if body.get("only_then") and period:
        res = [r for r in res if r["when"]["status"] in ("existed", "undated", "modern", "filtered")]
    if bbox:  # inside the map area first, then those that existed at the map's date
        order = {"existed": 0, "filtered": 1, "modern": 1, "undated": 2, "earlier": 3, "later": 3}
        res.sort(key=lambda r: (not gz._in(bbox, r["lon"], r["lat"], 1.0), order[r["when"]["status"]],
                                -r.get("score", 0)))
    return {"results": res[:15]}


def _yr(y) -> str:
    y = int(y)
    return f"{-y} BC" if y < 0 else f"AD {y}"


def _when(r: dict, period) -> dict:
    """How a place's dates relate to the map's date, in words."""
    if r["source"] in ("natural_earth", "geonames"):
        return {"status": "modern", "text": "modern location (no historical dates)"}
    if r["source"] == "whg":
        return {"status": "filtered", "text": "WHG matched it to your period" if period else "WHG place"}
    lo, hi = r.get("from"), r.get("to")
    if lo is None or hi is None:
        return {"status": "undated", "text": "no dates in Pleiades"}
    span = f"{_yr(lo)} – {_yr(hi)}"
    extra = f" · {r['periods']}" if r.get("periods") else ""
    if not period:
        return {"status": "undated", "text": span + extra}
    if hi < period[0]:
        return {"status": "earlier", "text": f"{span}: gone before your date{extra}"}
    if lo > period[1]:
        return {"status": "later", "text": f"{span}: not yet at your date{extra}"}
    return {"status": "existed", "text": f"{span}: existed at your date{extra}"}


def api_yaml(_q, body):
    cfg = formyaml.to_layer_file(formyaml.form_to_config(body), body)
    return {"yaml": formyaml.dump(cfg), "name": body.get("name") or formyaml.slug(body.get("title", ""))}


def api_save(_q, body):
    name = body.get("name") or formyaml.slug(body.get("title", ""))
    d = _map_dir(name)
    yml = d / "map.yaml"
    if yml.exists() and not body.get("overwrite"):
        raise ApiError(f"maps/{name} already exists. Tick 'replace' to overwrite it.", 409)
    from .. import mapconfig
    cfg = formyaml.form_to_config(body)
    old_raw = None
    if yml.exists():  # keep what the form does not edit (imports, modelled sea, extra settings)
        old_raw = yaml.safe_load(yml.read_text()) or {}
        cfg = formyaml.keep_unmanaged(mapconfig.normalize({**old_raw, "layers": [
            {**L, "visible": True} for L in old_raw["layers"]]} if isinstance(old_raw.get("layers"), list) else old_raw,
            background=False)[0], cfg)
    # imports switched on/off in the form
    cfg = formyaml.to_layer_file(cfg, body, old_raw)
    for L in cfg["layers"]:
        if L["type"] == "import":
            f = next((i for i in body.get("imports", []) or [] if i.get("file") == L.get("file")), None)
            if f is not None and f.get("visible") is False:
                L["visible"] = False
            elif f is not None:
                L.pop("visible", None)
    d.mkdir(parents=True, exist_ok=True)
    (d / "my-data").mkdir(exist_ok=True)
    yml.write_text(formyaml.dump(cfg), encoding="utf-8")
    # places picked from search results are decided: record them so `carto resolve` won't ask
    from .. import resolve
    rpath = d / "resolved.yaml"
    resolved = (yaml.safe_load(rpath.read_text()) or {}) if rpath.exists() else {}
    for p in body.get("places", []) or []:
        rec = p.get("record")
        if rec and rec.get("source") != "pleiades":
            entry = {"name": p.get("name"), "country": p.get("country")}
            resolved[resolve.place_key({k: v for k, v in entry.items() if v})] = {**rec, "how": "chosen"}
            userdata.remember_choice(rec["source"], p.get("name"), rec["id"])
    if resolved:
        rpath.write_text(resolve.HEADER_RESOLVED + yaml.safe_dump(resolved, sort_keys=True, allow_unicode=True,
                                                                  width=200), encoding="utf-8")
    year = int(body.get("year", -300))
    area = (body.get("area") or {}).get("region")
    userdata.remember_defaults(recipe=body.get("kind"), year=year, page=body.get("page"), area=area)
    return {"saved": f"maps/{name}/map.yaml", "name": name}


def api_open(q, _body):
    name = q["name"][0]
    yml = _map_dir(name) / "map.yaml"
    if not yml.exists():
        raise ApiError("No such map.", 404)
    from .. import resolve
    from .. import mapconfig
    raw = yaml.safe_load(yml.read_text())
    form = formyaml.config_to_form(raw, name)
    cfg = mapconfig.normalize({**raw, "layers": [{**L, "visible": True} for L in raw["layers"]]}
                              if isinstance(raw.get("layers"), list) else raw, background=False)[0]
    try:
        records, _, _ = resolve.lookup(yml.parent)
    except Exception:
        records = {}
    for p, src in zip(form["places"], cfg.get("places", []) or []):
        rec = records.get(resolve.place_key(src))
        if not rec and src.get("pleiades"):
            rec = gz.pleiades_by_id(src["pleiades"])
        if rec:
            p["record"] = rec
    return {"form": form, "yaml": yml.read_text()}


def api_preview(_q, body):
    name = body.get("name")
    d = _map_dir(name)
    if not (d / "map.yaml").exists():
        raise ApiError("Save the map first.")
    from ..build import build
    from ..cli import _fetch_for
    with _build_lock:
        _fetch_for(d, quiet=True)
        t = time.time()
        renderer = body.get("renderer") or "svg"
        res = build(d, formats=("png",) if renderer == "qgis" else ("svg", "png"), dpi=110, renderer=renderer,
                    log=lambda m: None, map_only=bool(body.get("map_only")))
    rel = res["out"].relative_to(d)
    out = {"png": f"/api/png?name={name}&path={rel}&t={int(time.time())}", "seconds": round(time.time() - t, 1),
           "notes": res["warnings"]}
    if (res["out"] / "map-only" / "map.png").exists() and body.get("map_only"):
        out["png_map_only"] = f"/api/png?name={name}&path={rel}/map-only&t={int(time.time())}"
    return out


# --------------------------------------------------------------------------- the one-screen map maker

def api_catalog(q, _body):
    """Everything of each kind in the area in that year: GET /api/catalog?region=anatolia&year=-334&lang=ro
    (or bbox=w,s,e,n)."""
    from .. import catalog
    area = q.get("region", [None])[0] or q.get("bbox", [None])[0]
    if not area:
        raise ApiError("region or bbox, please.")
    try:
        year = int(q.get("year", ["-300"])[0])
    except ValueError:
        raise ApiError("The year is a whole number (negative = BC).")
    kinds = [k for k in q.get("kinds", [""])[0].split(",") if k] or None
    try:
        return catalog.catalog(area, year, q.get("lang", ["en"])[0], kinds=kinds,
                               geometry=q.get("geometry", ["1"])[0] != "0")
    except (KeyError, ValueError) as e:
        raise ApiError(str(e).strip("'\""))
    except FileNotFoundError as e:
        raise ApiError(f"{e}. Run  carto fetch  once.")


from ..paths import cache_dir as _cache_dir


def _preview() -> Path:
    """The map maker's scratch map, in the cache."""
    return _cache_dir() / "maker" / "preview"
_render_seq = [0]


def _maker_config(body) -> dict:
    cfg = body.get("config")
    if not isinstance(cfg, dict) or "year" not in cfg or not (cfg.get("region") or cfg.get("area")):
        raise ApiError("The map needs a region and a year.")
    return cfg


_FETCHED: set = set()
_LAST_FRAME: list = [None]


def api_maker_lonlat(_q, body):
    """Points on the last preview (page millimetres) as longitude and latitude, for the drawing tools."""
    frame = _LAST_FRAME[0]
    if frame is None:
        raise ApiError("Draw the map first.")
    pts = body.get("points") or []
    out = []
    for x, y in pts[:500]:
        lon, lat = frame.page_to_lonlat(float(x), float(y))
        out.append([round(float(lon), 4), round(float(lat), 4)])
    return {"points": out}


_EXPORTS = {}


def api_maker_export(_q, body):
    """One file as the Export panel asks for it (cartobench/export.py), built from the map as it is on screen."""
    import secrets as _secrets
    from .. import export as ex
    from ..cli import _fetch_for
    cfg = _maker_config(body)
    token = _secrets.token_hex(8)
    d = _cache_dir() / "maker" / "export" / token
    d.mkdir(parents=True, exist_ok=True)
    (d / "map.yaml").write_text(formyaml.dump(cfg), encoding="utf-8")
    o = body.get("options") or {}
    with _build_lock:
        _fetch_for(d, quiet=True)
        try:
            res = ex.export(d, d / "out", what=o.get("what", "sheet"), fmt=o.get("format", "png"), page=o.get("page") or None,
                            dpi=int(o.get("dpi") or 300), background=o.get("background", "page"), colours=o.get("colours", "full"),
                            coords=o.get("coords", "none"), log=lambda m: None)
        except ValueError as e:
            raise ApiError(str(e))
    stem = formyaml.slug(res["title"]) or "map"
    kind = {"sheet": "", "map": "-map", "blank": "-blank", "legend": "-legend"}.get(o.get("what", "sheet"), "")
    name = f"{stem}{kind}.{res['file'].split('.')[-1]}"
    _EXPORTS[token] = (d / "out" / res["file"], name)
    for old in list(_EXPORTS)[:-40]:  # the newest forty stay downloadable
        _EXPORTS.pop(old, None)
    return {**res, "name": name, "url": f"/api/maker/export/file?id={token}"}


def api_maker_render(_q, body):
    """The map maker's quick preview: the current map (not saved yet) drawn with the SVG renderer and sent
    to the browser as SVG (no PNG step). Built from cached stages (stagecache.py) and remembered label
    places, so a change to one row redraws in a fraction of a second. Only the newest request is built:
    older ones waiting for the lock answer {stale: true}."""
    from ..build import assemble, render_svg
    from ..cli import _fetch_for
    from .. import stagecache
    cfg = _maker_config(body)
    _render_seq[0] += 1
    mine = _render_seq[0]
    with _build_lock:
        if mine != _render_seq[0]:
            return {"stale": True}
        PREVIEW = _preview()
        PREVIEW.mkdir(parents=True, exist_ok=True)
        text = formyaml.dump(cfg)
        (PREVIEW / "map.yaml").write_text(text, encoding="utf-8")
        t = time.perf_counter()
        before = dict(stagecache.STATS)
        if "packs" not in _FETCHED:  # the data packs: checked once per server, not on every preview
            _fetch_for(PREVIEW, quiet=True)
            _FETCHED.add("packs")
        from .. import labels
        labels.STICKY[0] = True   # the preview keeps names where they were while they still fit
        try:
            m = assemble(PREVIEW, log=lambda m: None)
        finally:
            labels.STICKY[0] = False
        svg = render_svg(m)
        (PREVIEW / "preview.svg").write_text(svg, encoding="utf-8")
        _LAST_FRAME[0] = m.frame
        seconds = time.perf_counter() - t
    used = {k: stagecache.STATS[k] - before.get(k, 0) for k in stagecache.STATS}
    return {"image": f"/api/maker/svg?t={int(time.time() * 1000)}", "png": f"/api/maker/svg?t={int(time.time() * 1000)}",
            "page": list(m.page), "frame": [m.frame.x, m.frame.y, m.frame.w, m.frame.h],
            "seconds": round(seconds, 2), "timings": m.timings, "cache": used, "notes": m.warnings,
            "style": {"name": m.cfg["map"].get("style"), "reason": m.cfg["map"].get("style_reason"),
                      "chosen_by": "auto" if m.cfg["map"].get("style_reason") else "map.yaml"},
            "yaml": text}


def api_maker_save(_q, body):
    cfg = _maker_config(body)
    name = body.get("name") or formyaml.slug((cfg.get("map") or {}).get("title", ""))
    d = _map_dir(name)
    yml = d / "map.yaml"
    if yml.exists() and not body.get("overwrite"):
        raise ApiError(f"maps/{name} already exists. Tick 'replace' to overwrite it.", 409)
    d.mkdir(parents=True, exist_ok=True)
    (d / "my-data").mkdir(exist_ok=True)
    yml.write_text(formyaml.dump(cfg), encoding="utf-8")
    userdata.remember_defaults(year=int(cfg["year"]), area=cfg.get("region") if isinstance(cfg.get("region"), str) else None)
    return {"saved": f"maps/{name}/map.yaml", "name": name}


# Maps this server may write: made or opened in this session. Any other folder is never written.
_OWNED: set[str] = set()


def fill_names(cfg: dict, counts: dict) -> dict:
    """Title, subtitle and description made from the region, year and what is shown, each until it is
    changed by hand (map: {title_auto: false} and so on)."""
    from .. import library, naming
    cfg = dict(cfg)
    mp = dict(cfg.get("map") or {})
    lang = cfg.get("language") or mp.get("language") or "en"
    region = cfg.get("region") if not isinstance(cfg.get("region"), list) else None
    types = library.types()
    made = {"title": lambda: naming.title(region, cfg["year"], lang),
            "subtitle": lambda: naming.subtitle(counts, lang, types),
            "description": lambda: naming.description(region, cfg["year"], counts, lang, types)}
    for key, make in made.items():
        auto = mp.get(f"{key}_auto", not mp.get(key))
        if auto:
            mp[key] = make()
        mp[f"{key}_auto"] = bool(auto)
        if not mp.get(key):
            mp.pop(key, None)
    cfg["map"] = mp
    return cfg


def maker_update(cfg: dict, counts: dict, folder: str | None, maps: Path, owned: set) -> dict:
    """Name the map and save it to maps/<folder>/map.yaml. A new map gets a folder made from its title
    (made unique); while the title is automatic, a folder holding nothing of yours follows it."""
    from .. import naming
    cfg = fill_names(cfg, counts)
    mp = cfg["map"]
    base = naming.slug(mp.get("title") or "map")
    renamed = None
    if not folder:
        name = naming.unique(base, maps)
    else:
        if folder not in owned:
            raise ApiError(f"maps/{folder} was not opened in this map maker; open it first.", 409)
        name = folder
        if mp.get("title_auto") and re.sub(r"-\d+$", "", folder) != base and folder != base \
                and (maps / folder).exists() and naming.movable(maps / folder):
            new = naming.unique(base, maps, keep=folder)
            if new != folder:
                (maps / folder).rename(maps / new)
                owned.discard(folder)
                renamed, name = folder, new
    if not NAME_RE.match(name):
        raise ApiError("That title gives no usable folder name.")
    d = maps / name
    d.mkdir(parents=True, exist_ok=True)
    text = formyaml.dump(cfg)
    yml = d / "map.yaml"
    saved = not yml.exists() or yml.read_text(encoding="utf-8") != text
    if saved:
        yml.write_text(text, encoding="utf-8")
    owned.add(name)
    return {"name": name, "config": cfg, "saved": saved, "renamed_from": renamed, "file": f"maps/{name}/map.yaml"}


def api_maker_update(_q, body):
    cfg = _maker_config(body)
    with _save_lock:
        res = maker_update(cfg, body.get("counts") or {}, body.get("folder"), MAPS, _OWNED)
    userdata.remember_defaults(year=int(cfg["year"]), area=cfg.get("region") if isinstance(cfg.get("region"), str) else None)
    return res


def api_maker_names(_q, body):
    """The automatic words without saving (the map maker shows them before anything is written)."""
    return {"map": fill_names(_maker_config(body), body.get("counts") or {})["map"]}


def api_maker_duplicate(_q, body):
    """A copy of a map in a new folder (name-2 …), which then becomes the one being edited."""
    import shutil
    from .. import naming
    src = _map_dir(body.get("folder") or "")
    if not (src / "map.yaml").exists():
        raise ApiError("Nothing to duplicate yet.")
    name = naming.unique(re.sub(r"-\d+$", "", src.name), MAPS)
    dst = MAPS / name
    dst.mkdir(parents=True)
    for f in ("map.yaml", "overrides.yaml", "resolved.yaml"):
        if (src / f).exists():
            shutil.copy2(src / f, dst / f)
    _OWNED.add(name)
    return {"name": name, "config": yaml.safe_load((dst / "map.yaml").read_text()) or {}}


# --------------------------------------------------------------------------- the map library

def _thumb(d: Path) -> Path | None:
    """The newest PNG a map has built, for its card in the map library."""
    pngs = [p for p in d.glob("build/**/map.png") if "map-only" not in p.parts]
    return max(pngs, key=lambda p: p.stat().st_mtime) if pngs else None


def api_maps(_q, _body):
    """Every map in maps/: title, region, year, when it was last changed, and whether the map maker can
    open it (maps made with region + year + show:) or only the classic form."""
    out = []
    for yml in sorted([*MAPS.glob("*/map.yaml"), *MAPS.glob("*/*/map.yaml")]):
        d = yml.parent
        name = str(d.relative_to(MAPS))
        if name.startswith(".trash"):
            continue
        try:
            raw = yaml.safe_load(yml.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            raw = {}
        mp = raw.get("map") or {}
        thumb = _thumb(d)
        out.append({"name": name, "title": mp.get("title") or name, "region": raw.get("region") or (raw.get("area") or {}).get("region"),
                    "year": raw.get("year"), "modified": int(max(p.stat().st_mtime for p in d.glob("*.yaml"))),
                    "maker": "show" in raw or "region" in raw, "language": raw.get("language") or mp.get("language"),
                    "thumb": f"/api/thumb?name={name}&t={int(thumb.stat().st_mtime)}" if thumb else None})
    out.sort(key=lambda m: -m["modified"])
    return {"maps": out}


def api_maker_rename(_q, body):
    """Give a map another folder name (only maps made or opened here)."""
    old, new = body.get("folder") or "", (body.get("name") or "").strip()
    src, dst = _map_dir(old), _map_dir(new)
    if old not in _OWNED and not body.get("from_library"):
        raise ApiError("Open the map first.", 409)
    if dst.exists():
        raise ApiError(f"maps/{new} already exists.", 409)
    dst.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dst)
    _OWNED.discard(old)
    _OWNED.add(new)
    return {"name": new}


def api_maker_trash(_q, body):
    """Move a map to maps/.trash/<name>-<time> (nothing is deleted; empty the trash yourself)."""
    name = body.get("folder") or ""
    src = _map_dir(name)
    if not (src / "map.yaml").exists():
        raise ApiError("No such map.", 404)
    trash = MAPS / ".trash"
    trash.mkdir(exist_ok=True)
    dst = trash / f"{name.replace('/', '--')}-{time.strftime('%Y%m%d-%H%M%S')}"
    src.rename(dst)
    _OWNED.discard(name)
    return {"trash": f"maps/.trash/{dst.name}"}


def api_maker_build(_q, body):
    """The full `carto build` of a saved map (SVG renderer unless told otherwise): SVG, PDF, PNG,
    sources.bib and report.json, with links to each."""
    from ..build import build
    from ..cli import _fetch_for
    name = body.get("folder") or ""
    d = _map_dir(name)
    if not (d / "map.yaml").exists():
        raise ApiError("The map is not saved yet: change something first.")
    t = time.time()
    with _build_lock:
        _fetch_for(d, quiet=True)
        res = build(d, renderer=body.get("renderer") or "svg", dpi=int(body.get("dpi") or 300), log=lambda m: None)
    rel = res["out"].relative_to(d)
    report = json.loads((res["out"] / "report.json").read_text(encoding="utf-8"))
    files = [{"name": f, "url": f"/api/file?name={name}&path={rel}/{f}"} for f in res["written"]
             if (res["out"] / f).exists()]
    return {"seconds": round(time.time() - t, 1), "warnings": res["warnings"], "files": files,
            "folder": f"maps/{name}/{rel}", "style": report.get("style"), "untranslated": report.get("untranslated", [])}


def api_maker_open(q, _body):
    name = q["name"][0]
    yml = _map_dir(name) / "map.yaml"
    if not yml.exists():
        raise ApiError("No such map.", 404)
    raw = yaml.safe_load(yml.read_text()) or {}
    if "show" not in raw and "region" not in raw:
        raise ApiError(f"maps/{name} was made with the classic form: open it at /classic.", 422)
    _OWNED.add(name)  # opened here: the map maker may save it from now on
    return {"config": raw, "name": name}


# --------------------------------------------------------------------------- the data library

def _lib(fn):
    def run(q, body):
        from .. import library
        try:
            return fn(library, q, body)
        except library.LibraryError as e:
            raise ApiError(str(e))
    return run


@_lib
def api_library(lib, _q, _body):
    from .. import paths
    types = lib.types()
    return {"types": {tid: {k: v for k, v in t.items() if not k.startswith("_")} | {"builtin": t["_builtin"]}
                      for tid, t in types.items()},
            "datasets": [{"type": d["_type"], "id": d["_id"], "title": d.get("title") or d["_id"],
                          "cite": d.get("cite"), "count": len(d["items"]), "file": d["_path"],
                          "problems": lib.validate_dataset(d, types.get(d["_type"]))} for d in lib.datasets()],
            "where": str(paths.library_dir())}


@_lib
def api_library_dataset(lib, q, _body):
    p = lib.dataset_path(q["type"][0], q["id"][0])
    if not p.exists():
        raise ApiError("No such dataset.", 404)
    d = lib.load_dataset(p)
    return {"header": {k: d.get(k) for k in ("title", "cite", "licence", "author")}, "items": d["items"]}


@_lib
def api_library_add(lib, _q, body):
    return {"item": lib.add_item(body["type"], body.get("dataset") or f"my-{body['type']}", body["item"],
                                 body.get("header"))}


@_lib
def api_library_update(lib, _q, body):
    return {"item": lib.update_item(body["type"], body["dataset"], body["id"], body["item"])}


@_lib
def api_library_remove(lib, _q, body):
    lib.remove_item(body["type"], body["dataset"], body["id"])
    return {"removed": body["id"]}


@_lib
def api_library_type(lib, _q, body):
    return {"file": str(lib.new_type(body["type"]))}


@_lib
def api_library_columns(lib, _q, body):
    rows = lib.read_rows(body.get("text") or "", body.get("format"))
    cols = list(dict.fromkeys(k for r in rows[:200] for k in r if not k.startswith("_")))
    return {"columns": cols, "rows": rows[:5], "count": len(rows),
            "geometry": any("_geometry" in r for r in rows[:50])}


@_lib
def api_library_import(lib, _q, body):
    rows = lib.read_rows(body.get("text") or "", body.get("format"))
    n = lib.import_rows(body["type"], body["dataset"], rows, body.get("mapping") or {}, body.get("header"))
    return {"imported": n}


# --------------------------------------------------------------------------- the database editor (0.10)

def _db(fn):
    def wrapped(q, body):
        from ..db import editor
        try:
            return fn(editor, q, body)
        except editor.EditorError as e:
            raise ApiError(str(e), 400)
        except KeyError as e:
            raise ApiError(f"missing: {e}", 400)
    return wrapped


def _one(q, k, default=None):
    v = q.get(k, [default])[0]
    return None if v in ("", None) else v


def _year(v):
    return int(v) if v not in (None, "", "null") else None


_GAPS: dict = {}


@_db
def api_db_search(E, q, _b):
    bbox = _one(q, "bbox")
    return E.search(_one(q, "q", ""), _one(q, "kind", "places"), region=_one(q, "region"),
                    bbox=bbox.split(",") if bbox else None, year=_year(_one(q, "year")), lang=_one(q, "lang", "ro"),
                    only=_one(q, "only"), limit=min(int(_one(q, "limit", 200)), 3000), offset=int(_one(q, "offset", 0)),
                    start=_year(_one(q, "from")), end=_year(_one(q, "to")))


@_db
def api_db_record(E, q, _b):
    return E.record(q["id"][0], _year(_one(q, "year")), _one(q, "lang", "ro"))


@_db
def api_db_review(E, q, _b):
    items = E.review()
    return {"items": items[:500], "total": len(items)}


@_db
def api_db_review_item(E, q, _b):
    return E.review_item(q["key"][0])


@_db
def api_db_gaps(E, q, _b):
    from ..catalog import _db_stamp
    k = json.dumps([_one(q, "map"), _one(q, "region"), _one(q, "year"), _one(q, "lang"), _db_stamp()])
    if k not in _GAPS:
        _GAPS.clear()
        _GAPS[k] = E.gaps_for(_one(q, "map"), _one(q, "region"), _year(_one(q, "year")), _one(q, "lang", "ro"))
    return _GAPS[k]


@_db
def api_db_context(E, q, _b):
    from .. import recipes
    reg = recipes.regions()
    out = {"regions": {k: v.get("label") for k, v in reg.items()}, "can": E.can(),
           "areas": {k: v.get("bbox") for k, v in reg.items() if v.get("bbox")}}
    if _one(q, "map"):
        out["map"] = E.map_context(q["map"][0])
    return out


@_db
def api_db_basemap(E, q, _b):
    return E.basemap(q["bbox"][0].split(","))


@_db
def api_db_sources(E, _q, _b):
    return E.sources()


@_db
def api_db_can(E, _q, _b):
    return E.can()


@_db
def api_db_places(E, q, _b):
    near = _one(q, "near")
    return {"items": E.places_for_capital(_one(q, "q", ""), tuple(float(v) for v in near.split(",")) if near else None)}


@_db
def api_db_edit(E, _q, b):
    return E.edit(b["id"], b["op"], b.get("data") or {}, b.get("cite") or "") | {"can": E.can()}


@_db
def api_db_create(E, _q, b):
    return E.create_place(b.get("name"), b.get("lang") or "", b.get("point"), b.get("start"), b.get("end"),
                          b.get("cite") or "") | {"can": E.can()}


@_db
def api_db_undo(E, _q, _b):
    return E.undo()


@_db
def api_db_redo(E, _q, _b):
    return E.redo()


@_db
def api_db_revert(E, _q, b):
    return E.revert(b["id"], b.get("to")) | {"can": E.can()}


@_db
def api_db_decide(E, _q, b):
    return (E.decide(b["key"], b["decision"], b.get("other"), b.get("cite") or "") or {}) | {"can": E.can()}


@_db
def api_db_refresh(E, _q, b):
    return E.refresh_source(b["source"])


@_db
def api_db_import(E, _q, b):
    return E.import_rows(b.get("text") or "", b.get("format"), b.get("name") or "import", b.get("cite") or "",
                         b.get("mapping"), b.get("lang") or "")


ROUTES_GET = {"/api/db/search": api_db_search, "/api/db/record": api_db_record, "/api/db/review": api_db_review,
              "/api/db/review/item": api_db_review_item, "/api/db/gaps": api_db_gaps, "/api/db/sources": api_db_sources,
              "/api/db/can": api_db_can, "/api/db/places": api_db_places, "/api/db/context": api_db_context, "/api/db/basemap": api_db_basemap,"/api/styles": api_styles, "/api/options": api_options, "/api/symbols": api_symbols, "/api/snapshot": api_snapshot, "/api/style": api_style,
              "/api/state_search": api_state_search, "/api/polities": api_polities,
              "/api/rivers": api_rivers, "/api/water": api_water, "/api/open": api_open,
              "/api/catalog": api_catalog, "/api/maker/open": api_maker_open,
              "/api/library": api_library, "/api/library/dataset": api_library_dataset,
              "/api/maps": api_maps, "/api/fonts": api_fonts, "/api/style/edit": api_style_edit}
ROUTES_POST = {"/api/search": api_search, "/api/yaml": api_yaml, "/api/save": api_save, "/api/preview": api_preview,
               "/api/maker/render": api_maker_render, "/api/maker/save": api_maker_save,
               "/api/maker/update": api_maker_update, "/api/maker/names": api_maker_names,
               "/api/maker/duplicate": api_maker_duplicate, "/api/maker/rename": api_maker_rename,
               "/api/maker/trash": api_maker_trash, "/api/maker/build": api_maker_build,
               "/api/library/add": api_library_add, "/api/library/update": api_library_update,
               "/api/library/remove": api_library_remove, "/api/library/type": api_library_type,
               "/api/library/columns": api_library_columns, "/api/library/import": api_library_import,
               "/api/db/edit": api_db_edit, "/api/db/create": api_db_create, "/api/db/undo": api_db_undo, "/api/db/redo": api_db_redo,
               "/api/db/revert": api_db_revert, "/api/db/decide": api_db_decide, "/api/db/refresh": api_db_refresh,
               "/api/db/import": api_db_import, "/api/maker/lonlat": api_maker_lonlat, "/api/maker/export": api_maker_export,
               "/api/style/save": api_style_save, "/api/style/delete": api_style_delete}


class Handler(BaseHTTPRequestHandler):
    server_version = "Cartobench"

    def log_message(self, fmt, *args):  # quiet console
        pass

    def _send(self, status, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, _mounted(json.dumps(obj, ensure_ascii=False).encode()), "application/json; charset=utf-8")

    def _api(self, fn, q, body):
        try:
            self._json(200, fn(q, body))
        except ApiError as e:
            self._json(e.status, {"error": str(e)})
        except Exception as e:  # report, never crash the server
            traceback.print_exc()
            self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ROUTES_GET:
            return self._api(ROUTES_GET[u.path], q, {})
        if u.path == "/api/icon":
            from .. import icons
            sym = q.get("symbol", [""])[0]
            if sym not in icons.SYMBOLS:
                return self._send(404, b"no such symbol", "text/plain")
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 15 15"><g fill="#2B3135">'
                   f'{icons.shapes(sym)}</g></svg>').encode()
            return self._send(200, svg, "image/svg+xml")
        if u.path in ("/api/thumb", "/api/file"):
            try:
                d = _map_dir(q["name"][0])
                p = _thumb(d) if u.path == "/api/thumb" else (d / q.get("path", [""])[0]).resolve()
                if p is None or not str(p).startswith(str((d / "build").resolve())) or not p.is_file():
                    raise ApiError("No such file.", 404)
                ctype = {".png": "image/png", ".pdf": "application/pdf", ".svg": "image/svg+xml",
                         ".jpg": "image/jpeg", ".json": "application/json", ".bib": "text/plain; charset=utf-8"
                         }.get(p.suffix, "application/octet-stream")
                return self._send(200, p.read_bytes(), ctype)
            except ApiError as e:
                return self._json(e.status, {"error": str(e)})
        if u.path == "/api/db/export":
            from ..db import editor
            try:
                bbox = _one(q, "bbox")
                text, mime = editor.export(_one(q, "format", "lpf"), _one(q, "kind", "places"), _one(q, "region"),
                                           bbox.split(",") if bbox else None)
            except editor.EditorError as e:
                return self._json(400, {"error": str(e)})
            ext = {"lpf": "lpf.json", "geojson": "geojson", "csv": "csv"}.get(_one(q, "format", "lpf"), "json")
            self.send_response(200)
            body = text.encode()
            self.send_header("Content-Type", mime)
            self.send_header("Content-Disposition", f'attachment; filename="cartobench-{_one(q, "region") or "all"}.{ext}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/api/maker/export/file":
            got = _EXPORTS.get(q.get("id", [""])[0])
            if not got or not got[0].is_file():
                return self._json(404, {"error": "That export is gone: export again."})
            path, name = got
            ctype = {".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".pdf": "application/pdf"}.get(path.suffix, "application/octet-stream")
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path == "/api/maker/svg":
            p = _preview() / "preview.svg"
            if not p.exists():
                return self._json(404, {"error": "No preview yet."})
            return self._send(200, p.read_bytes(), "image/svg+xml")
        if u.path == "/api/maker/png":
            p = _preview() / "build" / "svg" / "map.png"
            if not p.exists():
                return self._json(404, {"error": "No preview yet."})
            return self._send(200, p.read_bytes(), "image/png")
        if u.path == "/api/png":
            try:
                d = _map_dir(q["name"][0])
                p = (d / q.get("path", ["build/svg"])[0] / "map.png").resolve()
                if not str(p).startswith(str(d.resolve())) or not p.exists():
                    raise ApiError("No preview yet.", 404)
                return self._send(200, p.read_bytes(), "image/png")
            except ApiError as e:
                return self._json(e.status, {"error": str(e)})
        name = {"/": "index.html", "/index.html": "index.html", "/db": "db.html", "/maps": "index.html", "/library": "index.html",
                "/classic": "classic.html"}.get(u.path, u.path.lstrip("/"))
        f = (STATIC / name).resolve()
        if not str(f).startswith(str(STATIC.resolve())) or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8",
                 ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream")
        self._send(200, _mounted(f.read_bytes(), html=True) if f.suffix == ".html" else f.read_bytes(), ctype)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path not in ROUTES_POST:
            return self._send(404, b"not found", "text/plain")
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "bad JSON"})
        self._api(ROUTES_POST[u.path], parse_qs(u.query), body)


def serve(port: int = 8765, open_browser: bool = True) -> None:
    # load the heavy modules once, before requests come in on several threads at the same time
    # (two threads importing numpy at once can deadlock)
    from .. import build, catalog, library  # noqa: F401
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Cartobench map maker: {url}  (only this computer can open it; Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
