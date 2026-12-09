"""Turn the web form (a JSON object) into a map.yaml, and a map.yaml back into the form."""

from __future__ import annotations

import re

import yaml

from .. import mapconfig, recipes

KIND_STYLE = {"political": "political", "city-states": "city_states", "routes": "routes", "blank": "modern_minimal"}
STYLE_KIND = {v: k for k, v in KIND_STYLE.items()}

# Natural Earth river names -> the name usually used on historical maps
RIVER_DISPLAY = {
    "Firat": "Euphrates", "Al Furat": "Euphrates", "Euphrates": "Euphrates",
    "Dicle": "Tigris", "Tigris": "Tigris", "Shatt al Arab": "Shatt al-Arab",
    "Nile": "Nile", "Rosetta Branch": "Nile", "Damietta Branch": "Nile",
    "Amu Darya": "Oxus", "Syr Darya": "Jaxartes", "Kizilirmak": "Halys", "Huang": "Yellow River",
    "Chang Jiang": "Yangtze", "Yangtze": "Yangtze", "Volga": "Volga", "Danube": "Danube", "Indus": "Indus",
}


def slug(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:60] or "new-map"


def form_to_config(f: dict) -> dict:
    kind = f.get("kind", "political")
    year = int(f.get("year", -300))
    span = int(f.get("span", 20 if abs(year) > 500 else 10))
    cfg: dict = {"map": {"title": f.get("title") or "Untitled map"}}
    if f.get("subtitle"):
        cfg["map"]["subtitle"] = f["subtitle"]
    cfg["map"]["page"] = f.get("page", "A4_landscape")
    cfg["map"]["style"] = f.get("style") or KIND_STYLE.get(kind, "political")
    cfg["map"]["layout"] = f.get("layout", "auto")
    if f.get("language") and f["language"] != "en":
        cfg["map"]["language"] = f["language"]

    area = f.get("area") or {}
    cfg["area"] = {"bbox": [round(float(v), 3) for v in area["bbox"]]} if area.get("bbox") else {"region": area.get("region", "middle-east")}
    cfg["area"]["projection"] = "auto"
    cfg["year"] = year
    per = f.get("period") or {}
    if per.get("from") is not None and f.get("period_year") == year:  # kept from the opened map.yaml
        cfg["period"] = {"from": int(per["from"]), "to": int(per["to"])}
    else:
        cfg["period"] = {"from": year - span, "to": year + span}
    bg = f.get("background") or {}
    cfg["background"] = {"relief": bool(bg.get("relief", f.get("hillshade", False))),
                         "water": bg.get("water", "auto")}
    if bg.get("coast"):
        cfg["background"]["coast"] = bg["coast"]

    layers: dict = {}
    pol = f.get("polities") or {}
    if kind in ("political", "routes") and pol.get("enabled", True):
        if pol.get("source") == "cliopatria":  # a border for every year: the map's year is used
            p = {"source": "cliopatria"}
        else:
            snap = recipes.nearest_snapshot(year)
            p = {"source": "historical_basemaps", "file": pol.get("file") or recipes.snapshot_file(snap),
                 "name_field": "NAME"}
        if pol.get("focus"):
            p["focus"] = list(pol["focus"])
        labels = {k: v for k, v in (pol.get("labels") or {}).items() if v and v != k}
        if labels:
            p["labels"] = labels
        if pol.get("colors"):
            p["colors"] = dict(pol["colors"])
        p["smooth"] = 3 if p["source"] == "historical_basemaps" else 2
        if p["source"] == "historical_basemaps":
            p["snap_to_rivers_km"] = 40
        layers["polities"] = p
    rv = f.get("rivers") or {}
    if rv.get("show"):
        layers["rivers"] = {"show": {k: list(v) for k, v in rv["show"].items()}}
        if rv.get("label"):
            layers["rivers"]["label"] = list(rv["label"])
    lk = f.get("lakes") or {}
    if lk.get("show") or lk.get("historic"):
        layers["lakes"] = {k: list(v) for k, v in lk.items() if v}
    if cfg["background"]["relief"] and (f.get("layer_style") or {}).get("relief"):
        layers["hillshade"] = {"auto": True}  # the relief comes from the background; this layer carries its look
    if layers:
        cfg["layers"] = layers

    labels_opts = {}
    if f.get("uniform_labels"):
        labels_opts["places"] = "uniform"
    if f.get("alt_names"):
        labels_opts["alt"] = "gazetteer"

    cfg["places_source"] = f.get("places_source", "pleiades" if year < 600 else "natural_earth")
    point_layers = {pl["id"]: pl for pl in f.get("point_layers", []) or [] if pl.get("id")}
    places, grouped = [], {k: [] for k in point_layers}
    for p in f.get("places", []) or []:
        if p.get("layer") in point_layers:
            src = point_layers[p["layer"]].get("source") or cfg["places_source"]
            grouped[p["layer"]].append(_place_entry(p, src))
        else:
            places.append(_place_entry(p, cfg["places_source"]))
    if places:
        cfg["places"] = places
    generic = []
    for lid, pl in point_layers.items():
        L = {"type": "points", "id": lid, "name": pl.get("name") or "Places"}
        if pl.get("visible") is False:
            L["visible"] = False
        if pl.get("source"):
            L["source"] = pl["source"]
        for k in ("cite", "legend"):
            if pl.get(k) not in (None, ""):
                L[k] = pl[k]
        st = {k: v for k, v in (pl.get("style") or {}).items() if v not in (None, "")}
        if st:
            L["style"] = st
        L["items"] = grouped[lid]
        generic.append(L)

    lines: dict = {}  # routes that share a layer id are one `lines` layer
    for i, r in enumerate(f.get("routes", []) or []):
        paths = [list(pth) for pth in r.get("paths", []) if len(pth) >= 2]
        if not paths:
            continue
        lid = r.get("layer") or f"route-{i + 1}"
        L = lines.setdefault(lid, {"type": "lines", "id": lid, "name": r.get("layer_name") or r.get("label") or "Route",
                                   "cite": r.get("cite") or "Stops chosen by the mapmaker",
                                   "certainty": r.get("certainty", "reconstructed"), "items": []})
        if r.get("visible") is False:
            L["visible"] = False
        st = {k: v for k, v in (r.get("style") or {}).items() if v not in (None, "", "none")}
        if st and "style" not in L:
            L["style"] = st
        item = {"label": r.get("label") or "Route"}
        if len(paths) == 1:
            item["through"] = paths[0]
        else:
            item["paths"] = paths
        item.update({k: v for k, v in (r.get("extra") or {}).items() if k not in item})
        L["items"].append(item)
    generic.extend(lines.values())
    for L in generic:  # ids the form made up itself are not worth writing down
        if re.match(r"^(points|lines|route|layer)-\d+$", L["id"]):
            del L["id"]
    if generic:
        cfg["_generic"] = generic
    regs = [{"label": g["label"], "places": list(g["places"])} for g in f.get("regions", []) or []
            if g.get("label") and g.get("places")]
    if regs:
        cfg["regions"] = regs
    if labels_opts:
        cfg["labels"] = labels_opts
    leg = {k: v for k, v in (f.get("legend") or {}).items() if v}
    if leg:
        cfg["legend"] = leg
    water = []
    for w in f.get("water_labels", []) or []:
        if not w.get("label"):
            continue
        e = {k: v for k, v in w.items() if k not in ("at", "from")}
        if w.get("at"):
            e["at"] = [round(float(w["at"][0]), 2), round(float(w["at"][1]), 2)]
        water.append(e)
    if water:
        cfg["water_labels"] = water
    ex = f.get("export") or {}
    if ex.get("map_only"):
        cfg["export"] = {"map_only": True, "map_only_formats": ex.get("formats") or ["png", "jpg", "svg", "pdf"],
                         "coordinates": ex.get("coordinates", "none")}
    for k, v in (f.get("keep") or {}).items():
        if k not in MANAGED_TOP and k not in cfg:
            cfg[k] = v
    notes = [n for n in (f.get("notes") or []) if n.strip()]
    if notes:
        cfg["notes"] = notes
    return cfg


def _place_entry(p: dict, default_source: str) -> dict:
    e: dict = {}
    if p.get("source") == "pleiades" and p.get("id"):
        e["pleiades"] = int(p["id"])
    elif p.get("at"):
        e["name"] = p.get("name") or p.get("label")
        e["at"] = [round(float(v), 4) for v in p["at"]]
        if p.get("cite"):
            e["cite"] = p["cite"]
    else:
        e["name"] = p["name"]
        if p.get("source") and p["source"] != default_source:
            e["source"] = p["source"]
    label = p.get("label") or p.get("name")
    if label and label != e.get("name"):
        e["label"] = label
    if int(p.get("rank", 2)) != 2:
        e["rank"] = int(p["rank"])
    if p.get("alt"):
        e["alt"] = p["alt"]
    if p.get("symbol"):
        e["symbol"] = p["symbol"]
    for k, v in (p.get("extra") or {}).items():  # settings the form has no field for
        e.setdefault(k, v)
    return e


class _Flow(dict):
    pass


class _FlowList(list):
    pass


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(_Flow, lambda d, v: d.represent_mapping("tag:yaml.org,2002:map", v, flow_style=True))
_Dumper.add_representer(_FlowList, lambda d, v: d.represent_sequence("tag:yaml.org,2002:seq", v, flow_style=True))


def _flowify(v):
    """Short things on one line (a place, a bbox, a list of names); everything else as blocks."""
    if isinstance(v, dict):
        if all(not isinstance(x, (dict, list)) or (isinstance(x, list) and all(not isinstance(i, (dict, list)) for i in x))
               for x in v.values()) and len(v) <= 6 and sum(len(str(x)) for x in v.values()) < 90:
            return _Flow({k: _flowify(x) for k, x in v.items()})
        return {k: _flowify(x) for k, x in v.items()}
    if isinstance(v, list):
        if all(not isinstance(i, (dict, list)) for i in v) and sum(len(str(i)) for i in v) < 100:
            return _FlowList(v)
        return [_flowify(i) for i in v]
    return v


def dump(cfg: dict, title: str = "") -> str:
    head = (f"# {title or (cfg.get('map') or {}).get('title') or 'Map'} — made with the Cartobench map maker (carto web).\n"
            "# Build:  carto build .     Edit by hand any time; every setting: docs/map-yaml.md\n\n")
    blocks = []
    order = ["map", "region", "area", "year", "language", "style", "show", "period", "background", "export", "labels", "legend", "notes", "layers", "places_source", "places", "routes",
             "regions", "water_labels"]
    for key in order + [k for k in cfg if k not in order]:
        if key in cfg and not key.startswith("_"):
            val = cfg[key]
            if key == "layers" and isinstance(val, list):  # each layer as a block, its contents compact
                val = [{k: _flowify(v) for k, v in L.items()} for L in val]
            else:
                val = {k: _flowify(v) for k, v in val.items()} if isinstance(val, dict) else _flowify(val)
            blocks.append(yaml.dump({key: val}, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                                    default_flow_style=False, width=110))
    return head + "\n".join(blocks)


def config_to_form(raw: dict, name: str) -> dict:
    """Best-effort reverse, so existing maps can be opened in the web app."""
    layer_list = mapconfig.to_layers(raw)
    legacy = [L for L in layer_list if L.get("type") not in mapconfig.GENERIC + ("import", "mountains")]
    layer_style = {L["type"]: L.get("style") or {} for L in legacy}
    layer_visible = {L["type"]: L.get("visible", True) for L in legacy}
    # hidden layers are dropped by normalize; read their content too. Background presets stay as written.
    shown = {**raw, "layers": [{**L, "visible": True} for L in raw["layers"]]} if isinstance(raw.get("layers"), list) else raw
    cfg, _ = mapconfig.normalize(shown, background=False)
    m = cfg.get("map", {})
    per = cfg.get("period") or {}
    year = mapconfig.map_year(cfg)
    year = -300 if year is None else year
    area = cfg.get("area", {})
    layers = cfg.get("layers", {}) or {}
    pol = layers.get("polities") or {}
    style = m.get("style", "political")
    bg = raw.get("background")
    if bg is None or bg is True:  # older maps: the background was listed layer by layer
        bg = {"relief": bool(layers.get("hillshade")), "water": "auto" if bg else "listed"}
    hs = layers.get("hillshade") or {}
    if hs and not raw.get("background"):  # keep an older map's relief as it was
        layer_style["relief"] = {**{k: hs[k] for k in ("strength", "exaggeration") if k in hs},
                                 **(layer_style.get("relief") or {})}
    route_look = {k: v for k, v in (layer_style.get("routes") or {}).items() if k in ("color", "width", "opacity", "casing")}
    states_layer = next((L for L in layer_list if L.get("type") == "polygons" and L.get("source")), None)
    if states_layer:
        layer_style["states"] = states_layer.get("style") or {}
        layer_visible["states"] = states_layer.get("visible", True)
    f = {"name": name, "title": m.get("title", ""), "subtitle": m.get("subtitle", ""),
         "kind": STYLE_KIND.get(style, "political" if pol else "blank"), "style": style,
         "page": m.get("page", "A4_landscape"), "layout": m.get("layout", "auto"), "language": m.get("language", "en"),
         "area": {"bbox": area.get("bbox"), "region": area.get("region")}, "year": year,
         "period": per or None, "period_year": year,
         "background": {"relief": bool(bg.get("relief")), "water": bg.get("water", "auto"),
                        **({"coast": bg["coast"]} if bg.get("coast") else {})},
         "polities": {"enabled": bool(pol), "source": pol.get("source", "historical_basemaps"), "file": pol.get("file"),
                      "layer_name": (states_layer or {}).get("name") or "",
                      "focus": pol.get("focus", []), "labels": pol.get("labels", {}), "colors": pol.get("colors") or {}},
         # settings the form has no field for, written back as they were (also when saved under a new name)
         "keep": {k: v for k, v in raw.items() if k not in MANAGED_TOP and k not in ("imports",)},
         "places_source": cfg.get("places_source", "pleiades"), "places": [],
         "rivers": {"show": (layers.get("rivers") or {}).get("show") or {},
                    "label": (layers.get("rivers") or {}).get("label") or []},
         "lakes": {k: v for k, v in (layers.get("lakes") or {}).items() if k in ("show", "historic")},
         "uniform_labels": (cfg.get("labels") or {}).get("places") == "uniform",
         "alt_names": (cfg.get("labels") or {}).get("alt") == "gazetteer",
         "routes": [], "regions": cfg.get("regions", []), "point_layers": [],
         "legend": cfg.get("legend", {}), "water_labels": cfg.get("water_labels", []),
         "notes": cfg.get("notes", []), "layer_style": layer_style, "layer_visible": layer_visible,
         "export": {"map_only": bool((cfg.get("export") or {}).get("map_only")),
                    "coordinates": (cfg.get("export") or {}).get("coordinates", "none"),
                    "formats": (cfg.get("export") or {}).get("map_only_formats")},
         "imports": [{"file": L.get("file"), "kind": L.get("kind"), "label": L.get("label"), "cite": L.get("cite"),
                      "visible": L.get("visible", True)} for L in layer_list if L.get("type") == "import"]}
    if isinstance(f["rivers"]["show"], list):
        f["rivers"]["show"] = {r: [r] for r in f["rivers"]["show"]}
    raw_layers = raw["layers"] if isinstance(raw.get("layers"), list) else []
    for i, L in enumerate(raw_layers):  # one form entry per points layer, its look kept whole
        if isinstance(L, dict) and L.get("type") == "points":
            lid = L.get("id") or f"points-{i + 1}"
            f["point_layers"].append({"id": lid, "name": L.get("name") or "Places", "source": L.get("source"),
                                      "style": dict(L.get("style") or {}), "visible": L.get("visible", True),
                                      "cite": L.get("cite"), "legend": L.get("legend")})
    known = {"name", "label", "rank", "source", "pleiades", "at", "alt", "symbol", "cite", "_layer"}
    for p in cfg.get("places", []) or []:
        lay = p.get("_layer")
        src_default = next((pl["source"] for pl in f["point_layers"] if pl["id"] == lay), None) or f["places_source"]
        f["places"].append({"name": p.get("name") or p.get("label"), "label": p.get("label") or p.get("name"),
                            "rank": p.get("rank", 2),
                            "source": "pleiades" if "pleiades" in p else (None if p.get("at") else p.get("source", src_default)),
                            "id": p.get("pleiades"), "at": p.get("at"), "alt": p.get("alt"), "cite": p.get("cite"),
                            "symbol": p.get("symbol"), "layer": lay or "",
                            "extra": {k: v for k, v in p.items() if k not in known}})
    line_meta = {}
    for i, L in enumerate(raw_layers):
        if isinstance(L, dict) and L.get("type") == "lines":
            line_meta[L.get("id") or f"lines-{i + 1}"] = L
    for r in cfg.get("routes", []) or []:
        lay = r.get("_layer")
        L = line_meta.get(lay, {})
        st = dict(L.get("style") or ({} if lay else route_look))
        if r.get("color") and not lay:
            st["color"] = r["color"]
        f["routes"].append({"label": r.get("label", "Route"), "certainty": r.get("certainty") or "reconstructed",
                            "cite": r.get("cite") or "", "paths": [list(p) for p in r.get("paths", [])],
                            "style": st, "layer": lay or "", "layer_name": L.get("name") or "",
                            "visible": L.get("visible", True) if lay else layer_visible.get("routes", True),
                            "extra": {k: v for k, v in r.items()
                                      if k not in ("label", "certainty", "cite", "paths", "color", "_layer")}})
    return f


MANAGED_TOP = {"map", "area", "year", "period", "background", "layers", "places_source", "places", "routes", "regions",
               "labels", "legend", "water_labels", "notes", "export",
               # built from the generic layers: those are carried over by to_layer_file
               "point_layers", "line_layers", "area_layers", "areas"}
MANAGED_LAYERS = {"polities", "rivers", "lakes", "hillshade"}


def keep_unmanaged(old: dict, new: dict) -> dict:
    """When the web app saves over an existing map.yaml, keep every setting it has no field for
    (imports, ancient_sea, polity colours, extra place fields, …), so nothing is lost."""
    out = dict(new)
    for k, v in old.items():
        if k not in MANAGED_TOP:
            out[k] = v
    old_layers, new_layers = old.get("layers") or {}, dict(out.get("layers") or {})
    for k, v in old_layers.items():
        if k not in MANAGED_LAYERS:
            new_layers[k] = v
        elif isinstance(v, dict) and isinstance(new_layers.get(k), dict):
            if k == "polities" and v.get("source") != new_layers[k].get("source"):  # borders source switched
                v = {kk: vv for kk, vv in v.items() if kk not in ("file", "name_field", "snap_to_rivers_km", "certainty")}
            new_layers[k] = {**{kk: vv for kk, vv in v.items() if kk not in new_layers[k]}, **new_layers[k]}
    if new_layers:
        out["layers"] = new_layers
    for k in ("map", "labels", "legend"):  # extra keys inside these sections
        if isinstance(old.get(k), dict):
            out[k] = {**{kk: vv for kk, vv in old[k].items() if kk not in (out.get(k) or {})}, **(out.get(k) or {})}
    old_places = {(p.get("pleiades"), p.get("name"), p.get("label")): p for p in old.get("places", []) or []}
    for p in out.get("places", []) or []:
        prev = old_places.get((p.get("pleiades"), p.get("name"), p.get("label")))
        if prev:
            for kk, vv in prev.items():
                p.setdefault(kk, vv)
    return out


def _clean(v):
    """Drop the build's own bookkeeping keys (`_layer` …) before writing a map.yaml."""
    if isinstance(v, dict):
        return {k: _clean(x) for k, x in v.items() if not str(k).startswith("_")}
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def to_layer_file(internal: dict, form: dict | None = None, old_raw: dict | None = None) -> dict:
    """Internal config -> map.yaml in the layer-list format, with each layer's own style and
    visibility (from the form; otherwise kept from the old file). The form's points and lines
    layers (`_generic`) go in as they are; generic layers the form does not edit (your own
    areas, mountains) are carried over from the old file."""
    form = form or {}
    old_list = mapconfig.to_layers(old_raw) if old_raw else []
    out = {k: v for k, v in internal.items()
           if k not in ("layers", "imports", "routes", "places", "places_source", "regions", "water_labels",
                        "point_layers", "line_layers", "area_layers", "areas") and not k.startswith("_")}
    old_states = next((o for o in old_list if o.get("type") == "polygons" and o.get("source")), None)
    layers = []
    for L in mapconfig.to_layers(internal):
        t = L["type"]
        if t == "states" and old_states:
            prev = old_states
        else:
            prev = next((o for o in old_list if o.get("type") == t and (t != "import" or o.get("file") == L.get("file"))), {})
        st = {**(prev.get("style") or {}), **((form.get("layer_style") or {}).get(t) or {})}
        st = {k: v for k, v in st.items() if v is not None and v != ""}
        as_polygons = t == "states" and (old_states or L.get("source") == "cliopatria")
        entry = {"type": "polygons" if as_polygons else t}
        for k in ("id", "name", "legend", "cite"):
            if prev.get(k) is not None and (k in ("id", "name") or entry["type"] == "polygons"):
                entry[k] = prev[k]
        if t == "states" and (form.get("polities") or {}).get("layer_name"):
            entry["name"] = form["polities"]["layer_name"]
        vis = (form.get("layer_visible") or {}).get(t, prev.get("visible", True))
        if vis is False:
            entry["visible"] = False
        attrs = {k: v for k, v in L.items() if k != "type"}
        if t == "states" and out.get("year") is not None:
            attrs.pop("year", None)  # the map's year is used
        entry.update({k: v for k, v in attrs.items() if k not in entry})
        if st:
            entry["style"] = st
        layers.append(entry)
    generic = list(internal.get("_generic") or [])
    keep = [o for o in old_list if (o.get("type") == "polygons" and not o.get("source")) or o.get("type") == "mountains"]
    # where each kind sits in the stack: areas and lines under the places, points on top of them
    types = [L["type"] for L in layers]
    at = types.index("places") if "places" in types else next(
        (i for i, t in enumerate(types) if t in ("regions", "water_names")), len(layers))
    under = keep + [g for g in generic if g["type"] == "lines"]
    over = [g for g in generic if g["type"] == "points"]
    after = at + 1 if "places" in types else at
    layers = layers[:at] + under + layers[at:after] + over + layers[after:]
    out["layers"] = _clean(layers)
    return out
