"""map.yaml: a list of layers, each with its own attributes.

    layers:
      - type: states            # what the layer is
        name: Kingdoms          # optional: how it is called in the legend and the SVG
        visible: true           # false keeps it in the file but off the map
        file: world_bc300.geojson
        focus: [Seleucid Kingdom]
        style: {fill_opacity: 0.5, border_width: 0.4}   # this layer's own look

Layer types and the attributes their `style:` takes (everything is optional):

  states       fill_opacity, border_color, border_width, label_size, label_spacing, palette, other_fill
  rivers       color, width, label_color, label_size
  lakes        color
  sea          color, ancient_color, coast_color, shading (true/false)
  relief       strength, exaggeration, color
  places       capital_color, capital_size, town_color, town_size, capital_label_size,
               town_label_size, label_color
  routes       color, width, opacity, casing (true/false)
  regions      color, size, spacing
  water_names  color, size
  import       (your GeoJSON: kind polities|routes|water, file, cite, certainty, color, label)

Any attribute may also be written as a dotted style path, e.g. `"labels.rank1.size": 8`.

The older format (a `layers:` mapping plus top-level `places:`, `routes:` …) is still read.
`to_layers()` turns either format into the list; `normalize()` turns the list into the form the
build uses, plus the style overrides it implies.
"""

from __future__ import annotations

import copy

LAYER_TYPES = ["sea", "relief", "states", "lakes", "rivers", "routes", "places", "regions", "water_names", "import",
               "points", "lines", "polygons", "mountains"]

# Generic layers (0.7): any number of each, every one with its own look and its own legend line.
#   points    places (cities, sites, battles …): source, items, style {color, size, shape, symbol, label_size …}
#   lines     lines through places (campaigns, roads, trade routes): items [{label, through: […]}]
#   polygons  states for the map's year (source: cliopatria | historical_basemaps) or your own areas
#             (items: [{label, file: …}] or [{label, around: [places]}] for a diffuse area)
GENERIC = ("points", "lines", "polygons")

# layer attribute -> style path(s); a callable maps the value first
_STYLE_MAP: dict[str, dict[str, list]] = {
    "states": {"fill_opacity": ["polities.fill_opacity"], "border_color": ["polities.border.stroke",
               "polities.river_border.stroke"], "border_width": ["polities.border.width"],
               "label_spacing": ["labels.polity.letter_spacing"], "palette": ["polities.palette"],
               "other_fill": ["polities.other_fill"]},
    "rivers": {"color": ["rivers.stroke"], "label_color": ["labels.river.color"], "label_size": ["labels.river.size"]},
    "lakes": {"color": ["lakes.fill"]},
    "sea": {"color": ["sea.fill"], "ancient_color": ["sea.ancient_fill"], "coast_color": ["coast.line"]},
    "relief": {"color": ["hillshade.color"], "strength": ["hillshade.strength"],
               "exaggeration": ["hillshade.exaggeration"]},
    "places": {"capital_color": ["places.rank1.fill"], "town_color": ["places.rank2.fill"],
               "capital_label_size": ["labels.rank1.size"], "town_label_size": ["labels.rank2.size"],
               "label_color": ["labels.rank1.color", "labels.rank2.color"]},
    "routes": {"color": ["routes.stroke"], "width": ["routes.width"], "opacity": ["routes.opacity"]},
    "regions": {"color": ["labels.region.color"], "size": ["labels.region.size"], "spacing": ["labels.region.letter_spacing"]},
    "water_names": {"color": ["labels.water.color"], "size": ["labels.water.size"]},
}


def _set(d: dict, path: str, value) -> None:
    keys = path.split(".")
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def style_overrides(layer: dict) -> dict:
    """The style changes one layer asks for, as a nested dict to merge over the style file."""
    out: dict = {}
    t = layer.get("type")
    st = layer.get("style") or {}
    for k, v in st.items():
        if "." in k:
            _set(out, k, v)
        elif k in _STYLE_MAP.get(t, {}):
            for path in _STYLE_MAP[t][k]:
                _set(out, path, v)
        elif t == "states" and k == "label_size":
            _set(out, "labels.polity.sizes", [v, round(v * 0.85, 1), round(v * 0.72, 1), round(v * 0.6, 1)])
        elif t == "rivers" and k == "width":
            _set(out, "rivers.width_major", v)
            _set(out, "rivers.width_minor", round(v * 0.5, 2))
        elif t == "places" and k in ("capital_size", "town_size"):
            _set(out, f"places.{'rank1' if k == 'capital_size' else 'rank2'}.radius", v)
        elif t == "routes" and k == "casing":
            if v is False:
                _set(out, "routes.casing", None)
            elif isinstance(v, str):
                _set(out, "routes.casing", v)
        elif t == "sea" and k == "shading" and v is False:
            _set(out, "coast.shading", [])
    return out


def to_layers(cfg: dict) -> list[dict]:
    """Either format -> the list of layers (the older mapping format is converted)."""
    lay = cfg.get("layers")
    if isinstance(lay, list):
        return copy.deepcopy(lay)
    lay = lay or {}
    out: list[dict] = []
    if lay.get("ancient_sea"):
        out.append({"type": "sea", **lay["ancient_sea"]})
    if lay.get("hillshade"):
        out.append({"type": "relief", **lay["hillshade"]})
    if lay.get("polities"):
        out.append({"type": "states", **lay["polities"]})
    if lay.get("lakes"):
        out.append({"type": "lakes", **lay["lakes"]})
    if lay.get("rivers"):
        out.append({"type": "rivers", **lay["rivers"]})
    for imp in cfg.get("imports", []) or []:
        out.append({"type": "import", **imp})
    if cfg.get("routes"):
        out.append({"type": "routes", "items": cfg["routes"]})
    if cfg.get("places"):
        p = {"type": "places", "items": cfg["places"]}
        if cfg.get("places_source"):
            p["source"] = cfg["places_source"]
        out.append(p)
    if cfg.get("regions"):
        out.append({"type": "regions", "items": cfg["regions"]})
    if cfg.get("water_labels"):
        out.append({"type": "water_names", "items": cfg["water_labels"]})
    return out


def normalize(cfg: dict, background: bool = True) -> tuple[dict, dict]:
    """Layer list -> (config in the build's internal form, style overrides). Idempotent.
    `background=False` leaves the `background:` presets unapplied (the map maker reads them as set)."""
    extra_over = {}
    if "show" in cfg or "region" in cfg:  # the compact form (region, year, show): expand it first
        from .catalog import expand
        cfg = expand(cfg)
        extra_over = cfg.pop("_style_over", None) or {}
    if not isinstance(cfg.get("layers"), list):
        return (apply_background(cfg) if background else cfg), {}
    base = {k: v for k, v in cfg.items() if k not in ("layers",)}
    layers: dict = {}
    over: dict = {}
    imports, routes, places, regions, water, areas = [], [], [], [], [], []
    point_layers, line_layers, area_layers = {}, {}, {}
    for i, L in enumerate(cfg["layers"]):
        if not isinstance(L, dict) or L.get("visible") is False:
            continue
        t = L.get("type")
        attrs = {k: v for k, v in L.items() if k not in ("type", "name", "visible", "style", "items", "id")}
        if t in GENERIC or t == "mountains":
            lid = L.get("id") or f"{t}-{i + 1}"
            meta = {"id": lid, "name": L.get("name"), "style": dict(L.get("style") or {}),
                    "legend": L.get("legend", True), "cite": L.get("cite")}
            if t == "points":
                point_layers[lid] = meta
                for it in L.get("items", []) or []:
                    it = dict(it)
                    if L.get("source") and "pleiades" not in it and "at" not in it:
                        it.setdefault("source", L["source"])
                    it["_layer"] = lid
                    places.append(it)
            elif t == "lines":
                line_layers[lid] = meta
                for it in L.get("items", []) or []:
                    it = dict(it)
                    if "through" in it and "paths" not in it:
                        it["paths"] = [it.pop("through")]
                    it.setdefault("cite", L.get("cite"))
                    it.setdefault("certainty", L.get("certainty", "reconstructed"))
                    it["_layer"] = lid
                    routes.append(it)
            elif t == "polygons":
                if L.get("source"):  # the states of the map's year, from a borders dataset
                    pol = {k: v for k, v in attrs.items() if k not in ("legend", "cite")}
                    pol["_layer"] = lid
                    layers["polities"] = pol
                    over = _merge(over, style_overrides({"type": "states", "style": L.get("style") or {}}))
                    area_layers[lid] = {**meta, "kind": "states"}
                else:  # your own areas: a GeoJSON file, or a soft area around some places
                    area_layers[lid] = {**meta, "kind": "areas"}
                    for it in L.get("items", []) or []:
                        areas.append({**it, "_layer": lid})
            elif t == "mountains":
                layers["mountains"] = {**attrs, "_layer": lid, "style": dict(L.get("style") or {}),
                                       "items": list(L.get("items") or [])}
            continue
        over = _merge(over, style_overrides(L))
        if t == "sea":
            layers["ancient_sea"] = attrs
        elif t == "relief":
            layers["hillshade"] = {**attrs, **{k: v for k, v in (L.get("style") or {}).items()
                                               if k in ("strength", "exaggeration")}}
        elif t == "states":
            layers["polities"] = attrs
        elif t == "lakes":
            layers["lakes"] = attrs
        elif t == "rivers":
            layers["rivers"] = attrs
        elif t == "import":
            imports.append(attrs)
        elif t == "routes":
            for r in L.get("items", []) or []:
                r = dict(r)
                st = L.get("style") or {}
                if "color" in st and "color" not in r:
                    r["color"] = st["color"]
                routes.append(r)
        elif t == "places":
            places.extend(L.get("items", []) or [])
            if L.get("source"):
                base["places_source"] = L["source"]
        elif t == "regions":
            regions.extend(L.get("items", []) or [])
        elif t == "water_names":
            water.extend(L.get("items", []) or [])
    base["layers"] = layers
    for key, val in (("imports", imports), ("routes", routes), ("places", places), ("regions", regions),
                     ("water_labels", water), ("areas", areas), ("point_layers", point_layers),
                     ("line_layers", line_layers), ("area_layers", area_layers)):
        if val:
            base[key] = val
    if background:
        base = apply_background(base)
    return base, _merge(over, extra_over)


def map_year(cfg: dict) -> int | None:
    """The one year a map shows: `year:`, else the middle of `period:`."""
    if cfg.get("year") is not None:
        return int(cfg["year"])
    per = cfg.get("period") or {}
    if per.get("from") is not None and per.get("to") is not None:
        return int(round((per["from"] + per["to"]) / 2))
    return None


def apply_background(cfg: dict) -> dict:
    """`background:` presets: everything behind the data follows the map's year and area.

        background:
          relief: true        # or {strength: 0.3}; soft relief tuned to the map's scale
          water: auto         # auto: rivers and lakes picked by size for the scale (default when
                              #   `background:` is given); none: only what your layers list
          coast: auto         # auto: modelled ancient shoreline where Cartobench has a model
    """
    bg = cfg.get("background")
    if bg is None:
        return cfg
    if bg is True:
        bg = {}
    cfg = dict(cfg)
    lay = dict(cfg.get("layers") or {})
    year = map_year(cfg)
    if year is not None and "period" not in cfg:
        cfg["period"] = {"from": year, "to": year}
    if lay.get("polities") and year is not None:
        lay["polities"].setdefault("year", year)
    water = bg.get("water", "auto")
    if water == "auto":
        rv = dict(lay.get("rivers") or {})
        rv.setdefault("auto", True)
        lay["rivers"] = rv
        lk = dict(lay.get("lakes") or {})
        lk.setdefault("auto", True)
        if year is not None and year < 1960:
            lk.setdefault("historic", ["Aral Sea"])
        lay["lakes"] = lk
    relief = bg.get("relief", False)
    if relief and "hillshade" not in lay:
        lay["hillshade"] = {"auto": True, **(relief if isinstance(relief, dict) else {})}
    cfg["layers"] = lay
    return cfg


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load(path) -> tuple[dict, dict]:
    """Read map.yaml in either format -> (internal config, style overrides)."""
    import yaml
    from pathlib import Path
    p = Path(path)
    cfg = (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}
    cfg, over = normalize(cfg)
    # Curodav passes its Language card's Atlas choice; a map's own `map: {language: ...}` still wins
    import os
    lang = os.environ.get("CARTOBENCH_LANGUAGE", "").strip()
    if lang and isinstance(cfg.get("map"), dict):
        cfg["map"].setdefault("language", lang)
    return cfg, over


# Attributes the map maker shows for each layer: (key, label, kind, style path for the default)
ATTRS = {
    "states": [("fill_opacity", "Fill opacity", "range:0:1:0.05", "polities.fill_opacity"),
               ("border_color", "Border colour", "color", "polities.border.stroke"),
               ("border_width", "Border width (mm)", "number:0.1:2:0.05", "polities.border.width"),
               ("label_size", "Name size (pt)", "number:5:20:0.5", "labels.polity.sizes.0"),
               ("label_spacing", "Letter spacing (mm)", "number:0:3:0.1", "labels.polity.letter_spacing"),
               ("other_fill", "Colour of other states", "color", "polities.other_fill")],
    "places": [("capital_color", "Capital colour", "color", "places.rank1.fill"),
               ("capital_size", "Capital dot (mm)", "number:0.3:3:0.05", "places.rank1.radius"),
               ("town_color", "Town colour", "color", "places.rank2.fill"),
               ("town_size", "Town dot (mm)", "number:0.2:2:0.05", "places.rank2.radius"),
               ("capital_label_size", "Capital name (pt)", "number:5:16:0.5", "labels.rank1.size"),
               ("town_label_size", "Town name (pt)", "number:4:14:0.5", "labels.rank2.size"),
               ("label_color", "Name colour", "color", "labels.rank2.color")],
    "rivers": [("color", "Colour", "color", "rivers.stroke"),
               ("width", "Width (mm)", "number:0.1:2:0.05", "rivers.width_major"),
               ("label_color", "Name colour", "color", "labels.river.color"),
               ("label_size", "Name size (pt)", "number:5:14:0.5", "labels.river.size")],
    "lakes": [("color", "Colour", "color", "lakes.fill")],
    "water_names": [("color", "Colour", "color", "labels.water.color"),
                    ("size", "Size (pt)", "number:5:16:0.5", "labels.water.size")],
    "routes": [("color", "Colour", "color", "routes.stroke"),
               ("width", "Width (mm)", "number:0.2:3:0.05", "routes.width"),
               ("opacity", "Opacity", "range:0:1:0.05", "routes.opacity"),
               ("casing", "Pale outline", "bool", "routes.casing")],
    "regions": [("color", "Colour", "color", "labels.region.color"),
                ("size", "Size (pt)", "number:6:24:0.5", "labels.region.size"),
                ("spacing", "Letter spacing (mm)", "number:0:4:0.1", "labels.region.letter_spacing")],
    "sea": [("color", "Sea colour", "color", "sea.fill"),
            ("coast_color", "Coastline colour", "color", "coast.line"),
            ("shading", "Shading along shores", "bool", "coast.shading")],
    "relief": [("strength", "Strength", "range:0:1:0.05", "hillshade.strength"),
               ("exaggeration", "Exaggeration", "number:1:30:1", "hillshade.exaggeration")],
}


def attr_defaults(style: dict) -> dict:
    """Current value of every attribute in a style, for the map maker's inputs."""
    out = {}
    for t, attrs in ATTRS.items():
        out[t] = {}
        for key, _, kind, path in attrs:
            v = style
            for k in path.split("."):
                if isinstance(v, list) and k.isdigit():
                    v = v[int(k)] if int(k) < len(v) else None
                elif isinstance(v, dict):
                    v = v.get(k)
                else:
                    v = None
            if kind == "bool":
                v = bool(v)
            out[t][key] = v
    return out
