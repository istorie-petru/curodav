"""`carto build`: map.yaml -> build/map.svg, map.pdf, map.png, sources.bib, report.json.

Two halves:
  assemble()  reads the project and data packs, projects, frames, places labels, and
              returns a renderer-neutral MapModel;
  render_*()  draws a MapModel (SVG here, QGIS in render_qgis.py).
"""

from __future__ import annotations

import copy
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import yaml
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, Point, box
from shapely.ops import transform as shp_transform, unary_union

from . import __version__, packs, resolve, stagecache, terrain
from .geo import Frame, auto_projection
from .labels import _smooth, Label, Placer, water_anchor
from .sources_io import pleiades_places, read_geojson, union_of
from .svg import Svg, fmt
from .text import PT, width_mm, wrap
from .i18n import T, number, projection_name

PAGES = {"A4_landscape": (297.0, 210.0), "A4_portrait": (210.0, 297.0),
         "A3_landscape": (420.0, 297.0), "A3_portrait": (297.0, 420.0),
         "A2_landscape": (594.0, 420.0), "A2_portrait": (420.0, 594.0),
         "A5_landscape": (210.0, 148.0), "A5_portrait": (148.0, 210.0),
         "Letter_landscape": (279.4, 215.9), "Letter_portrait": (215.9, 279.4),
         "Square": (250.0, 250.0), "Wide": (320.0, 180.0)}
MARGIN, PANEL_W, GUTTER, BAND_H = 10.0, 78.0, 9.0, 44.0
def route_pattern(certainty: str, width: float) -> tuple[str, float, float]:
    """How a route is drawn: (kind, dot or dash size, gap). Roads read as dotted lines; the
    surer the route, the denser the dots (attested routes are solid)."""
    if certainty == "attested":
        return "solid", 0.0, 0.0
    if certainty == "approximate":
        return "dashed", width * 2.6, width * 1.6
    if certainty == "uncertain":
        return "dotted", width, width * 3.4
    return "dotted", width, width * 1.4  # reconstructed


CERTAINTY_DASH = {"attested": None, "approximate": [1.8, 0.9], "reconstructed": [3.0, 1.2], "uncertain": [0.4, 0.9]}


def load_yaml(path: Path) -> dict:
    return (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def area_bbox(cfg: dict) -> tuple:
    """area: {bbox: [w, s, e, n]} or area: {region: <name in config/regions.yaml>}."""
    a = cfg.get("area") or {}
    if a.get("bbox"):
        return tuple(a["bbox"])
    regions = load_yaml(packs.ROOT / "config" / "regions.yaml")
    if a.get("region") in regions:
        return tuple(regions[a["region"]]["bbox"])
    raise KeyError("area: bbox (or area: region)")


def style_file(name: str) -> Path:
    """A style of your own (in the data folder) first, then the ones that ship with the engine."""
    from .paths import user_styles_dir
    own = user_styles_dir() / f"{name}.yaml"
    return own if own.exists() else packs.ROOT / "styles" / f"{name}.yaml"


def _load_style_raw(name: str) -> dict:
    f = style_file(name)
    if not f.exists():
        raise KeyError(f"style: {name} (one of {', '.join(sorted(p.stem for p in f.parent.glob('*.yaml')))})")
    st = load_yaml(f)
    parent = st.pop("extends", None)
    return _deep_merge(_load_style_raw(parent), st) if parent else st


def load_style(name: str) -> dict:
    """Load styles/<name>.yaml; `extends: <other>` inherits everything it does not override.
    `typefaces:` gives each role its family: labels (place and state names), water (seas, rivers),
    relief (mountains, deserts), title, text (legend, notes)."""
    return apply_typefaces(_load_style_raw(name))


def apply_typefaces(st: dict) -> dict:
    tf = st.get("typefaces") or {}
    if not tf:
        return st
    st = copy.deepcopy(st)
    if tf.get("labels"):
        st["font_family"] = tf["labels"]
    lab = st.setdefault("labels", {})
    for k in ("water", "river"):
        if tf.get("water") and k in lab:
            lab[k].setdefault("family", tf["water"])
    if tf.get("states") and "polity" in lab:
        lab["polity"].setdefault("family", tf["states"])
    pn = st.setdefault("panel", {})
    if tf.get("text"):
        pn.setdefault("family", tf["text"])
        for k in ("subtitle", "heading", "body", "note"):
            if k in pn:
                pn[k].setdefault("family", tf["text"])
    if tf.get("title") and "title" in pn:
        pn["title"].setdefault("family", tf["title"])
    if tf.get("relief"):
        rf = st.setdefault("relief_features", {})
        for k in ("range", "desert", "peak"):
            rf.setdefault(k, {}).setdefault("label", {})["family"] = tf["relief"]
    return st


@dataclass
class MapModel:
    cfg: dict
    style: dict
    family: str
    page: tuple
    layout: str
    frame: Frame
    proj: str
    proj_name: str
    vis: tuple
    layers: dict = field(default_factory=dict)      # page-mm geometries by layer id
    layers_ll: dict = field(default_factory=dict)   # lon/lat geometries (for QGIS)
    polities: list = field(default_factory=list)    # dicts: name, label, geom, geom_ll, color, certainty
    rivers: list = field(default_factory=list)      # (display, geom, major, geom_ll)
    river_width: float | None = None                # one width for every river (small-scale maps)
    places: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    grat: list = field(default_factory=list)
    ticks: list = field(default_factory=list)
    legend: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    routes: list = field(default_factory=list)
    overrides: dict = field(default_factory=dict)

    def river_hidden(self, name: str) -> bool:
        v = self.overrides.get(name)
        return v == "hide" or (isinstance(v, dict) and bool(v.get("hide")))
    imported_water: list = field(default_factory=list)
    imports: list = field(default_factory=list)
    areas: list = field(default_factory=list)       # your own areas: label, geom, geom_ll, color, opacity, edge
    relief: list = field(default_factory=list)      # mountain ranges, peaks, deserts and plains (Natural Earth)


# --------------------------------------------------------------------------- assemble

def _projected_aspect(bbox, proj) -> float:
    t = Transformer.from_crs("EPSG:4326", proj, always_xy=True)
    s = np.linspace(0, 1, 40)
    lons = np.concatenate([bbox[0] + (bbox[2] - bbox[0]) * s, np.full(40, bbox[2]),
                           bbox[0] + (bbox[2] - bbox[0]) * s, np.full(40, bbox[0])])
    lats = np.concatenate([np.full(40, bbox[1]), bbox[1] + (bbox[3] - bbox[1]) * s,
                           np.full(40, bbox[3]), bbox[1] + (bbox[3] - bbox[1]) * s])
    x, y = t.transform(lons, lats)
    return (x.max() - x.min()) / (y.max() - y.min())


def panel_width(cfg) -> float:
    """The side panel's width (mm): `map: panel_width:`; a narrower panel gives the map more room."""
    return float(cfg["map"].get("panel_width", PANEL_W))


def _frame_for(cfg, pw, ph, proj, bbox) -> tuple[str, tuple]:
    if cfg["map"].get("_frame"):  # an inset: its frame is set by the page it sits on
        return "inset", tuple(cfg["map"]["_frame"])
    layout = cfg["map"].get("layout", "auto")
    if layout == "band" and cfg["map"].get("band"):
        # a band of your own (legend, inset, title …): the map takes only the height it needs,
        # so the band under it gets the rest
        fw = pw - 2 * MARGIN
        fh = min(ph - 2 * MARGIN - BAND_H - 6, fw / _projected_aspect(bbox, proj))
        return layout, (MARGIN, MARGIN, fw, fh)
    if layout == "auto":
        side_aspect = (pw - 2 * MARGIN - panel_width(cfg) - GUTTER) / (ph - 2 * MARGIN)
        layout = "band" if _projected_aspect(bbox, proj) > side_aspect * 1.35 else "side"
    if layout == "side":
        return layout, (MARGIN, MARGIN, pw - 2 * MARGIN - panel_width(cfg) - GUTTER, ph - 2 * MARGIN)
    return layout, (MARGIN, MARGIN, pw - 2 * MARGIN, ph - 2 * MARGIN - BAND_H - 6)


def water_detail(km_per_mm: float) -> dict:
    """How much water a map of this scale shows when the background picks it (`water: auto`).

    Natural Earth ranks rivers and lakes by importance (scalerank 0 = most important). A wide
    map keeps only the great rivers; a regional map shows their tributaries too."""
    if km_per_mm < 3:          # about 1:3,000,000 or larger
        return {"river_rank": 9, "major_rank": 6, "lake_rank": 9, "lake_mm2": 1.5, "relief_exaggeration": 5}
    if km_per_mm < 8:
        return {"river_rank": 7, "major_rank": 5, "lake_rank": 7, "lake_mm2": 2.5, "relief_exaggeration": 8}
    if km_per_mm < 16:
        return {"river_rank": 6, "major_rank": 4, "lake_rank": 5, "lake_mm2": 4, "relief_exaggeration": 11}
    return {"river_rank": 4, "major_rank": 3, "lake_rank": 4, "lake_mm2": 6, "relief_exaggeration": 14}


def _places(project: Path, cfg, frame, warnings) -> list[dict]:
    """Places from resolved.yaml (resolving first if map.yaml lists new names)."""
    entries = cfg.get("places", []) or []
    if not entries:
        return []
    records, unresolved, defaulted = resolve.lookup(project)
    keys = [resolve.place_key(p) for p in entries]
    if any(k not in records and k not in unresolved for k in keys):
        resolve.run(project, log=lambda msg: None)
        records, unresolved, defaulted = resolve.lookup(project)
    if unresolved:
        warnings.append(f"Not on the map until you choose in needs-you.yaml (or run `carto pick`): "
                        f"{', '.join(unresolved)}.")
    if defaulted:
        warnings.append(f"Using the default choice for {', '.join(defaulted)}; check needs-you.yaml "
                        f"or run `carto pick`.")
    per = cfg.get("period")
    filt = cfg.get("filter_by_period", True)
    out = []
    for p, key in zip(entries, keys):
        rec = records.get(key)
        if not rec:
            if key not in unresolved:
                warnings.append(f"{key}: no coordinates; skipped.")
            continue
        label = p.get("label") or p.get("name")
        lo, hi = rec.get("from"), rec.get("to")
        if per and filt and lo is not None and hi is not None and (hi < per["from"] or lo > per["to"]):
            warnings.append(f"{label}: {rec['source']} dates it {lo:g} to {hi:g}, outside the map's period; "
                            "left off (set filter_by_period: false to keep it).")
            continue
        if rec.get("precision") not in ("precise", "modern town", "given", None) and rec["source"] == "pleiades":
            warnings.append(f"{label}: Pleiades location precision is '{rec['precision']}'.")
        x, y = (float(v) for v in frame.lonlat_to_page(rec["lon"], rec["lat"]))
        if not frame.rect.contains(Point(x, y)):
            warnings.append(f"{label} lies outside the map frame.")
            continue
        alt = p.get("alt")
        if alt is None and (cfg.get("labels", {}) or {}).get("alt") == "gazetteer" and rec["source"] == "pleiades":
            first = re.sub(r"\(.*?\)", "", (rec.get("title") or "").split("/")[0]).strip().strip("[]?").strip()
            alt = first if first and resolve.norm(first) != resolve.norm(label) else None
        out.append({**rec, "label": label, "pleiades": rec["id"] if rec["source"] == "pleiades" else None,
                    "rank": p.get("rank", 2), "x": x, "y": y, "alt": alt or None, "symbol": p.get("symbol"),
                    "layer": p.get("_layer"), "date": p.get("date")})
    return out


POINT_SHAPES = ("dot", "ring", "square", "diamond", "triangle")


def ink(style: dict, color):
    """A colour as the style prints it: a style with `greyscale: true` (black-and-white print) turns
    every colour a layer brings of its own into the grey of the same lightness."""
    if not color or not style.get("greyscale") or not str(color).startswith("#") or len(str(color)) != 7:
        return color
    r, g, b = (int(str(color)[k:k + 2], 16) for k in (1, 3, 5))
    y = round(0.299 * r + 0.587 * g + 0.114 * b)
    return f"#{y:02X}{y:02X}{y:02X}"


def point_layer_style(style: dict, layer: dict, rank: int) -> tuple[dict, dict, str | None]:
    """The mark, label style and symbol of one rank in a `points` layer.

    Layer `style:` keys: color, size (dot diameter, mm), shape (dot, ring, square, diamond,
    triangle), outline (colour), symbol (an icon for every item), symbol_size (mm), label_size (pt),
    label_color, label_weight. Items with `rank: 1` are drawn larger, with a semibold name."""
    ls = layer.get("style") or {}
    mark = dict(style["places"][f"rank{rank}"])
    lab = dict(style["labels"][f"rank{rank}"])
    if "color" in ls:
        mark["fill"] = ls["color"]
    if "size" in ls:
        mark["radius"] = float(ls["size"]) / 2 * (1.35 if rank == 1 else 1.0)
    if "shape" in ls:
        if ls["shape"] not in POINT_SHAPES:
            raise KeyError(f"shape (one of {', '.join(POINT_SHAPES)}) in layer {layer.get('name') or layer['id']}")
        mark["shape"] = ls["shape"]
    if "outline" in ls:
        mark["stroke"] = ls["outline"]
        mark.setdefault("stroke_width", 0.3)
    if "symbol_size" in ls:
        mark["symbol_size"] = float(ls["symbol_size"]) * (1.2 if rank == 1 else 1.0)
    mark.setdefault("stroke", "#FFFFFF")
    mark.setdefault("stroke_width", 0.3)
    if "label_size" in ls:
        lab["size"] = float(ls["label_size"]) + (1.5 if rank == 1 else 0.0)
    if "label_color" in ls:
        lab["color"] = ls["label_color"]
    if "label_weight" in ls:
        lab["weight"] = ls["label_weight"]
    for d, k in ((mark, "fill"), (mark, "stroke"), (lab, "color")):
        if k in d:
            d[k] = ink(style, d[k])
    return mark, lab, ls.get("symbol")


def _style_points(m: "MapModel") -> None:
    """Give every place of a `points` layer its layer's mark and label style."""
    layers = m.cfg.get("point_layers") or {}
    for pl in m.places:
        meta = layers.get(pl.get("layer"))
        if not meta:
            continue
        mark, lab, symbol = point_layer_style(m.style, meta, pl["rank"])
        pl["mark"], pl["lstyle"] = mark, lab
        if symbol and not pl.get("symbol"):
            pl["symbol"] = symbol


def neighbours(polys: list, gap: float = 0.3) -> list[set]:
    """Which polities touch (or nearly: `gap` degrees), as index sets."""
    grown = [p.buffer(gap) for p in polys]
    out = [set() for _ in polys]
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            if grown[i].intersects(polys[j]):
                out[i].add(j)
                out[j].add(i)
    return out


def _color_polities(polys: list, palette: list, names: list | None = None) -> list[str]:
    """Neighbouring polities never share a colour (greedy graph colouring, biggest first). With `names`,
    each state starts from a colour of its own (a hash of its name), so the same state keeps its colour
    from one year, map or area to the next whenever its neighbours allow."""
    import zlib
    n = len(palette)
    near = neighbours(polys)
    colors: list[str | None] = [None] * len(polys)
    for i in sorted(range(len(polys)), key=lambda i: -polys[i].area):
        taken = {colors[j] for j in near[i] if colors[j]}
        start = zlib.crc32(names[i].encode()) % n if names else 0
        ring = [palette[(start + k) % n] for k in range(n)]
        if not names:  # the older rule: a colour nobody uses yet first
            used = set(colors) - {None}
            ring = [c for c in ring if c not in used] + [c for c in ring if c in used]
        colors[i] = next((c for c in ring if c not in taken), ring[0])
    return colors


def _mix(hex_a: str, hex_b: str, t: float) -> str:
    a = [int(hex_a.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4)]
    b = [int(hex_b.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def _chaikin(coords: np.ndarray, rounds: int, closed: bool) -> np.ndarray:
    pts = coords
    for _ in range(rounds):
        if closed:
            p = pts[:-1]
            q = 0.75 * p + 0.25 * np.roll(p, -1, axis=0)
            r = 0.25 * p + 0.75 * np.roll(p, -1, axis=0)
            new = np.column_stack([q, r]).reshape(-1, 2)
            pts = np.vstack([new, new[:1]])
        else:  # keep both ends fixed so lines still meet at junctions
            q = 0.75 * pts[:-1] + 0.25 * pts[1:]
            r = 0.25 * pts[:-1] + 0.75 * pts[1:]
            pts = np.vstack([pts[:1], np.column_stack([q, r]).reshape(-1, 2)[1:-1], pts[-1:]])
    return pts


def smooth_partition(polys: list, rounds: int = 3) -> list:
    """Smooth a set of neighbouring polygons without opening gaps or overlaps.

    The shared border network is smoothed once, edge by edge with junctions fixed, and
    the polygons are rebuilt from the smoothed network, so neighbours keep identical
    edges. Smoothing changes the look, not the precision: it adds no information."""
    from shapely.geometry import LineString as LS
    from shapely.ops import linemerge, polygonize
    lines = unary_union([p.boundary for p in polys])
    merged = linemerge(lines) if lines.geom_type == "MultiLineString" else lines
    smooth_lines = []
    for ln in getattr(merged, "geoms", [merged]):
        c = np.asarray(ln.coords)
        if len(c) < 3:
            smooth_lines.append(ln)
            continue
        smooth_lines.append(LS(_chaikin(c, rounds, ln.is_ring)))
    faces = list(polygonize(unary_union(smooth_lines)))
    out = [[] for _ in polys]
    for f in faces:
        overlaps = [f.intersection(p).area for p in polys]
        best = int(np.argmax(overlaps))
        if overlaps[best] > 0.3 * f.area:
            out[best].append(f)
    return [unary_union(fs).buffer(0) if fs else p for fs, p in zip(out, polys)]


def _network_edges(polys):
    from shapely.ops import linemerge
    lines = unary_union([p.boundary for p in polys])
    merged = linemerge(lines) if lines.geom_type == "MultiLineString" else lines
    return list(getattr(merged, "geoms", [merged]))


def _rebuild(polys, lines):
    """Polygons from a (modified) border network; each face goes to the polygon it overlaps most."""
    from shapely.ops import polygonize
    faces = list(polygonize(unary_union(lines)))
    out = [[] for _ in polys]
    for f in faces:
        overlaps = [f.intersection(p).area for p in polys]
        best = int(np.argmax(overlaps))
        if overlaps[best] > 0.3 * f.area:
            out[best].append(f)
    return [unary_union(fs).buffer(0) if fs else p for fs, p in zip(out, polys)]


def snap_borders_to_rivers(polys: list, rivers, tol_deg: float, min_run_deg: float) -> tuple[list, float]:
    """Where a border runs alongside a river for a while, move it onto the river.

    A border stretch qualifies when every point of it lies within `tol_deg` of the same
    river for at least `min_run_deg`. Borders that merely cross a river are left alone.
    Returns the new polygons and the total length moved (degrees)."""
    import shapely
    from shapely.geometry import LineString as LS, Point as P
    from shapely.ops import linemerge, substring
    if rivers is None or rivers.is_empty:
        return polys, 0.0
    rv = linemerge(rivers) if rivers.geom_type == "MultiLineString" else rivers
    parts = [g for g in getattr(rv, "geoms", [rv]) if g.length > min_run_deg]
    if not parts:
        return polys, 0.0
    step = tol_deg / 4
    moved = 0.0
    new_lines = []
    for edge in _network_edges(polys):
        c = np.asarray(shapely.segmentize(edge, step).coords)
        pts = [P(x, y) for x, y in c]
        # nearest river part for each point, and whether it is close enough
        near = []
        for pt in pts:
            d = [part.distance(pt) for part in parts]
            k = int(np.argmin(d))
            near.append(k if d[k] <= tol_deg else -1)
        out, i = [], 0
        while i < len(pts):
            k = near[i]
            j = i
            while j + 1 < len(pts) and near[j + 1] == k:
                j += 1
            run_len = (j - i) * step
            if k >= 0 and run_len >= min_run_deg:
                part = parts[k]
                a, b = part.project(pts[i]), part.project(pts[j])
                seg = substring(part, min(a, b), max(a, b))
                sc = list(seg.coords) if seg.geom_type == "LineString" else [seg.coords[0]]
                if a > b:
                    sc = sc[::-1]
                # keep the original end points so the edge stays connected to its junctions
                if i == 0:
                    sc = [tuple(c[0])] + sc
                if j == len(pts) - 1:
                    sc = sc + [tuple(c[-1])]
                out.extend(sc)
                moved += run_len
            else:
                out.extend(tuple(p) for p in c[i:j + 1])
            i = j + 1
        if len(out) >= 2:
            new_lines.append(LS(out))
    if moved == 0:
        return polys, 0.0
    return _rebuild(polys, new_lines), moved


CERTAINTY_ORDER = ["uncertain", "reconstructed", "approximate", "attested"]  # least certain first


def _imports(project: Path, cfg: dict, kind: str, vis) -> list[dict]:
    """Your own data from map.yaml `imports:`. Every entry needs `cite:`; `certainty:` is
    attested, approximate, reconstructed or uncertain (a feature's own `certainty`
    property wins). Returns [{name, geom, certainty, cite, props, file}]."""
    from shapely import make_valid
    from shapely.geometry import shape
    import json as _json
    out = []
    for imp in cfg.get("imports", []) or []:
        if imp.get("kind") != kind:
            continue
        path = project / imp["file"]
        if not imp.get("cite"):
            raise KeyError(f"cite (a citation) for {imp['file']}")
        data = _json.loads(path.read_text())
        feats = data["features"] if data.get("type") == "FeatureCollection" else [data]
        clip = box(*vis)
        for f in feats:
            if not f.get("geometry"):
                continue
            g = shape(f["geometry"])
            g = g if g.is_valid else make_valid(g)
            if not g.intersects(clip):
                continue
            props = f.get("properties") or {}
            cert = props.get("certainty") or imp.get("certainty", "approximate")
            if cert not in CERTAINTY_ORDER:
                raise KeyError(f"certainty (one of {', '.join(CERTAINTY_ORDER)}) in {imp['file']}, not {cert!r}")
            out.append({"kind": kind, "name": props.get(imp.get("name_field", "name")) or imp.get("label") or path.stem,
                        "geom": g.intersection(clip), "certainty": cert, "cite": imp["cite"], "props": props,
                        "file": imp["file"], "label": imp.get("label"), "color": imp.get("color")})
    return out


def _through(pts: list, smooth: bool = True, bow: float = 0.07) -> LineString:
    """A smooth line through every stop, like a road drawn by hand.

    Centripetal Catmull-Rom (no loops or overshoot when stops are very close or very far
    apart), plus a gentle bow on each leg so even a single link is not ruler-straight. It
    passes exactly through each stop and shows their order, not a traced road."""
    if not smooth or len(pts) < 2:
        return LineString(pts)
    lat0 = float(np.mean([p[1] for p in pts]))
    k = np.cos(np.radians(lat0))  # work in a plane where a degree east = a degree north
    P = np.array([(x * k, y) for x, y in pts], dtype=float)
    # 1. bow: a midpoint pushed sideways on every leg, bending the same way as the route turns
    turns = []
    for i in range(1, len(P) - 1):
        a, b = P[i] - P[i - 1], P[i + 1] - P[i]
        turns.append(np.sign(a[0] * b[1] - a[1] * b[0]) or 1.0)
    pts2 = [P[0]]
    for i in range(len(P) - 1):
        a, b = P[i], P[i + 1]
        d = b - a
        L = float(np.hypot(*d))
        if L > 0:
            side = turns[min(i, len(turns) - 1)] if turns else 1.0
            normal = np.array([-d[1], d[0]]) / L
            amount = bow
            pts2.append((a + b) / 2 + normal * side * amount * L)
        pts2.append(b)
    out = _catmull_rom(np.array(pts2), 0.05)
    return LineString([(x / k, y) for x, y in out])


def _catmull_rom(Q, step: float) -> list:
    """Centripetal Catmull-Rom through all points of Q (no loops or overshoot), sampled every ~step."""
    Q = np.vstack([2 * Q[0] - Q[1], Q, 2 * Q[-1] - Q[-2]])
    out = []
    for i in range(1, len(Q) - 2):
        p0, p1, p2, p3 = Q[i - 1], Q[i], Q[i + 1], Q[i + 2]
        t0 = 0.0
        t1 = t0 + max(np.hypot(*(p1 - p0)), 1e-9) ** 0.5
        t2 = t1 + max(np.hypot(*(p2 - p1)), 1e-9) ** 0.5
        t3 = t2 + max(np.hypot(*(p3 - p2)), 1e-9) ** 0.5
        n = max(6, int(np.hypot(*(p2 - p1)) / step))
        for t in np.linspace(t1, t2, n, endpoint=False):
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2)
    out.append(Q[-2])
    return out


AREA_OUTLINES = ("solid", "dashed", "dotted", "none")
AREA_FILLS = ("flat", "hatch", "dots")


def _areas(project: Path, cfg: dict, frame, style: dict, places: list, vis, warnings: list,
           land_ll=None) -> list[dict]:
    """Areas from `polygons` layers without a `source`: coloured regions, spheres of influence,
    cultural areas, the lands of peoples. Each item is a GeoJSON `file:` (needs `cite:`),
    `around: [places]` (a soft area drawn around those places, `radius_km`, default 80) or
    `outline: [[lon, lat], …]` (a shape sketched by hand; clipped to the land unless `clip: false`).

    Layer (or item) `style:` keys: color, opacity (default 0.35), edge (soft: fades out, line: a
    thin dashed outline, none), edge_width (mm, for soft edges), outline (solid, dashed, dotted,
    none; an item with `certainty: uncertain` is dashed), outline_width (mm), fill (flat, hatch:
    diagonal lines, dots: a stipple), label (true/false), label_size (pt), label_weight
    (regular, semibold, italic), label_color, label_uppercase. An item's `map_label:` is the text
    on the map (may hold line breaks) when it differs from its legend name."""
    from shapely import make_valid
    from shapely.geometry import shape, Polygon as _Poly
    out = []
    layers = cfg.get("area_layers") or {}
    palette = style["polities"]["palette"]
    by_label = {p["label"]: p for p in places}
    for i, it in enumerate(cfg.get("areas", []) or []):
        meta = layers.get(it.get("_layer"), {})
        ls = {**(meta.get("style") or {}), **(it.get("style") or {})}
        label = it.get("label") or it.get("name") or f"Area {i + 1}"
        cite = it.get("cite") or meta.get("cite")
        if it.get("file"):
            if not cite:
                raise KeyError(f"cite (a citation) for the area {label} ({it['file']})")
            data = json.loads((project / it["file"]).read_text())
            feats = data["features"] if data.get("type") == "FeatureCollection" else [data]
            gs = [shape(f["geometry"]) for f in feats if f.get("geometry")]
            g_ll = unary_union([g if g.is_valid else make_valid(g) for g in gs]).intersection(box(*vis))
            geom = frame.project(g_ll)
        elif it.get("outline"):
            ring = [(float(x), float(y)) for x, y in it["outline"]]
            if len(ring) < 3:
                warnings.append(f"Area {label}: an outline needs at least three points; left off.")
                continue
            g_ll = _Poly(ring)
            g_ll = g_ll if g_ll.is_valid else make_valid(g_ll)
            if it.get("smooth", ls.get("smooth", True)):  # a hand-drawn look, no ruler corners
                g_ll = _Poly(_chaikin(np.asarray(g_ll.exterior.coords if g_ll.geom_type == "Polygon"
                                                 else max(g_ll.geoms, key=lambda g: g.area).exterior.coords),
                                      3, closed=True))
            if it.get("clip", ls.get("clip", True)) and land_ll is not None:
                g_ll = g_ll.intersection(land_ll)
            full = frame.project(g_ll, clip=False).area
            g_ll = g_ll.intersection(box(*vis))
            seen = frame.project(g_ll).area
            it = dict(it, _visible=(seen / full) if full else 1.0)
            geom = frame.project(g_ll)
        elif it.get("around"):
            pts = [by_label[n] for n in it["around"] if n in by_label]
            missing = [n for n in it["around"] if n not in by_label]
            if missing:
                warnings.append(f"Area {label}: places not on the map ({', '.join(missing)}); drawn without them.")
            if not pts:
                continue
            r_mm = float(it.get("radius_km", ls.get("radius_km", 80))) / frame.km_per_mm()
            from shapely.geometry import MultiPoint
            hull = MultiPoint([(p["x"], p["y"]) for p in pts]).convex_hull
            geom = hull.buffer(r_mm, quad_segs=24).intersection(frame.rect)
            from shapely.ops import transform as _tf
            g_ll = _tf(lambda x, y, z=None: frame.page_to_lonlat(x, y), geom)
        else:
            warnings.append(f"Area {label}: give `file:`, `outline:` or `around:`; left off.")
            continue
        if geom.is_empty:
            continue
        cert = it.get("certainty", meta.get("certainty", "approximate"))
        outline = ls.get("outline", "none")
        if outline not in AREA_OUTLINES:
            raise KeyError(f"outline (one of {', '.join(AREA_OUTLINES)}) in area {label}")
        if outline == "solid" and cert in ("uncertain", "reconstructed"):
            outline = "dashed"  # where the extent is uncertain, the outline says so
        fill = ls.get("fill", "flat")
        if fill not in AREA_FILLS:
            raise KeyError(f"fill (one of {', '.join(AREA_FILLS)}) in area {label}")
        out.append({"label": label, "geom": geom, "geom_ll": g_ll, "layer": it.get("_layer"),
                    "color": ink(style, it.get("color") or ls.get("color") or palette[(i + 3) % len(palette)]),
                    "opacity": float(ls.get("opacity", 0.35)), "edge": ls.get("edge", "soft"),
                    "edge_width": float(ls.get("edge_width", 4.0)), "show_label": ls.get("label", True),
                    "outline": outline, "outline_width": float(ls.get("outline_width", 0.25)), "fill": fill,
                    "label_style": {k[6:]: ls[k] for k in ("label_size", "label_weight", "label_color",
                                                            "label_uppercase") if k in ls},
                    "map_label": it.get("map_label"), "label_at": it.get("label_at"), "label_on": it.get("label_on"),
                    "visible": it.get("_visible", 1.0),
                    "cite": cite, "file": it.get("file"), "certainty": cert})
    return out


def area_rings(a: dict, n: int = 5) -> list[tuple[object, float]]:
    """A soft edge as rings that fade outwards: [(geometry, opacity)], drawn in order."""
    if a["edge"] != "soft":
        return [(a["geom"], a["opacity"])]
    w = a["edge_width"]
    core = a["geom"].buffer(-w / 2)
    rings = [(core if not core.is_empty else a["geom"], a["opacity"] * 0.55)]
    for k in range(n):
        rings.append((a["geom"].buffer(-w / 2 + w * (k + 1) / n), a["opacity"] * 0.45 / n))
    return rings


def area_texture(a: dict, spacing: float = 1.1):
    """The texture of a `fill: hatch` or `fill: dots` area as page geometry: diagonal lines,
    or a stipple of small dots, cut to the area. Drawn as plain paths, so it looks the same in
    every renderer and stays editable."""
    g = a["geom"]
    if a.get("fill") not in ("hatch", "dots") or g.is_empty:
        return None
    x0, y0, x1, y1 = g.bounds
    if a["fill"] == "hatch":
        span = (x1 - x0) + (y1 - y0)
        lines = [LineString([(x0 + t, y0), (x0 + t - (y1 - y0), y1)])
                 for t in np.arange(0, span + spacing, spacing)]
        return MultiLineString(lines).intersection(g)
    step = spacing * 1.25
    pts = [Point(x, y).buffer(0.13, quad_segs=3)
           for row, y in enumerate(np.arange(y0, y1 + step, step))
           for x in np.arange(x0 + (step / 2 if row % 2 else 0), x1 + step, step)]
    dots = unary_union(pts)
    return dots.intersection(g.buffer(-0.3)) if not g.buffer(-0.3).is_empty else None


LINE_PATTERNS = ("solid", "dashed", "dotted")


def line_layer_style(style: dict, layer: dict, item: dict | None = None) -> dict:
    """The look of a `lines` layer: the style's route look with the layer's `style:` on top.

    Keys: color, width (mm), pattern (solid, dashed, dotted; default: from the certainty),
    opacity, casing (true/false or a colour), arrows (true: one at the end; along: one every
    `arrow_spacing` mm, default 40). An item's own `color:` wins."""
    rs = dict(style["routes"])
    ls = (layer or {}).get("style") or {}
    look = {"stroke": rs["stroke"], "width": rs["width"], "opacity": rs.get("opacity", 1),
            "casing": rs.get("casing"), "casing_width": rs.get("casing_width", 0.35),
            "casing_opacity": rs.get("casing_opacity", 0.8), "pattern": None, "arrows": False,
            "arrow_spacing": 40.0}
    if "color" in ls:
        look["stroke"] = ls["color"]
    for k in ("width", "opacity", "arrow_spacing"):
        if k in ls:
            look[k] = float(ls[k])
    if "pattern" in ls:
        if ls["pattern"] not in LINE_PATTERNS:
            raise KeyError(f"pattern (one of {', '.join(LINE_PATTERNS)}) in layer {layer.get('name') or layer['id']}")
        look["pattern"] = ls["pattern"]
    if "casing" in ls:
        look["casing"] = (rs.get("casing") or "#FFFFFF") if ls["casing"] is True else (ls["casing"] or None)
    if "arrows" in ls:
        look["arrows"] = ls["arrows"]
    if item and item.get("color"):
        look["stroke"] = item["color"]
    look["stroke"] = ink(style, look["stroke"])
    return look


def line_pattern(look: dict | None, certainty: str, width: float) -> tuple[str, float, float]:
    """A layer's own pattern if it sets one, else the pattern for the certainty."""
    if look and look.get("pattern"):
        p = look["pattern"]
        if p == "solid":
            return "solid", 0.0, 0.0
        if p == "dashed":
            return "dashed", width * 2.6, width * 1.6
        return "dotted", width, width * 1.4
    return route_pattern(certainty, width)


def _arrows(geom, look) -> list[tuple[float, float, float]]:
    """Arrowheads along a projected line: (x, y, angle in degrees) at the tip of each.

    `arrows: true` puts one at the end of every path; `arrows: along` adds one every
    `arrow_spacing` mm, so a long march reads in the right direction anywhere on the map."""
    out = []
    size = max(look["width"], 0.7) * 4.0
    for ln in getattr(geom, "geoms", [geom]):
        if ln.length < size * 2:
            continue
        stops = [ln.length]
        if look.get("arrows") == "along":
            step = float(look.get("arrow_spacing", 40.0))
            d = step
            while d < ln.length - step * 0.5:
                stops.append(d)
                d += step
        for d in stops:
            tip = ln.interpolate(d)
            back = ln.interpolate(max(0.0, d - size))
            ang = math.degrees(math.atan2(tip.y - back.y, tip.x - back.x))
            out.append((tip.x, tip.y, ang))
    return out


def arrow_polygon(x: float, y: float, angle: float, width: float):
    """A slim arrowhead whose tip is at (x, y), pointing along `angle` (page degrees)."""
    from shapely.geometry import Polygon as _Poly
    width = max(width, 0.7)  # a thin line still gets an arrowhead you can see
    L, W = width * 4.6, width * 3.7
    a = math.radians(angle)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    bx, by = x - ux * L, y - uy * L
    return _Poly([(x, y), (bx + nx * W / 2, by + ny * W / 2), (x - ux * L * 0.72, y - uy * L * 0.72),
                  (bx - nx * W / 2, by - ny * W / 2)])


def bundle_lines(lines: list, spacing: float, merge_mm: float = 1.0, bow: float = 0.06, near_mm: float = 6.0):
    """Lines that travel the same stretch drawn side by side, in lanes, like a metro map.

    `lines`: for each line, its paths as lists of stops in page mm. Stops closer than `merge_mm`
    count as one. Each stretch between two stops gets one gentle arc; every time a line travels
    it (going there and coming back are two trips) takes the next lane beside it, `spacing` mm
    apart, centred on the arc. Joins at the stops are rounded off. Returns, for each line, its
    paths as lists of points; or None when no stretch is travelled twice (then lines keep
    their usual curves)."""
    nodes: list = []

    def node(p):
        for i, q in enumerate(nodes):
            if math.hypot(p[0] - q[0], p[1] - q[1]) < merge_mm:
                return i
        nodes.append(p)
        return len(nodes) - 1

    seqs = []
    for paths in lines:
        out = []
        for pts in paths:
            seq = []
            for p in pts:
                n = node(p)
                if not seq or seq[-1] != n:
                    seq.append(n)
            out.append(seq)
        seqs.append(out)
    trips: dict = {}  # stretch -> the trips along it, in the order they are drawn
    for li, paths in enumerate(seqs):
        for seq in paths:
            for a, b in zip(seq, seq[1:]):
                trips.setdefault((min(a, b), max(a, b)), []).append(li)
    # stretches leaving one stop for two stops close together (a battlefield beside a city) run
    # along the same corridor: they share its lanes too
    group = {key: key for key in trips}

    def root(k):
        while group[k] != k:
            k = group[k]
        return k
    keys = list(trips)
    for i, k1 in enumerate(keys):
        for k2 in keys[i + 1:]:
            shared = set(k1) & set(k2)
            if len(shared) != 1:
                continue
            o = shared.pop()
            e1, e2 = (k1[0] if k1[1] == o else k1[1]), (k2[0] if k2[1] == o else k2[1])
            gap = math.dist(nodes[e1], nodes[e2])
            if gap < near_mm and min(math.dist(nodes[o], nodes[e1]), math.dist(nodes[o], nodes[e2])) > 3 * gap:
                group[root(k2)] = root(k1)
    corridor: dict = {}
    for key, v in trips.items():
        corridor.setdefault(root(key), []).extend((v_li, key) for v_li in v)
    if all(len(v) < 2 for v in corridor.values()):
        return None
    # the lanes of a corridor, by line order, so lines keep the same order from stretch to stretch
    lane_slot: dict = {}  # (stretch, trip number) -> (lane, lanes in the corridor)
    for c, members in corridor.items():
        order = sorted(range(len(members)), key=lambda j: (members[j][0], j))
        count: dict = {}
        tagged = []
        for li, key in members:
            count[key] = count.get(key, 0) + 1
            tagged.append((key, count[key] - 1))
        for lane, j in enumerate(order):
            lane_slot[tagged[j]] = (lane, len(members))
    used: dict = {}

    def leg(a, b, offset):
        """Start, bowed middle and end of one trip along a stretch, shifted into its lane."""
        A, B = np.asarray(nodes[a]), np.asarray(nodes[b])
        d = B - A
        L = float(np.hypot(*d)) or 1e-9
        n = np.array([-d[1], d[0]]) / L
        return A + n * offset, (A + B) / 2 + n * (bow * L + offset), B + n * offset

    result = []
    for li, paths in enumerate(seqs):
        out = []
        for seq in paths:
            ctrl = []
            for a, b in zip(seq, seq[1:]):
                key = (min(a, b), max(a, b))
                j = used.get(key, 0)
                used[key] = j + 1
                lane, k = lane_slot[(key, j)]
                s0, mid, s1 = leg(key[0], key[1], (lane - (k - 1) / 2) * spacing)
                if (a, b) != key:
                    s0, s1 = s1, s0
                if ctrl:  # at a stop, between the lane it arrives in and the one it leaves by
                    ctrl[-1] = (ctrl[-1] + s0) / 2
                else:
                    ctrl.append(s0)
                ctrl += [mid, s1]
            if len(ctrl) >= 2:
                out.append([tuple(p) for p in _catmull_rom(np.array(ctrl), 0.4)])
        result.append(out)
    return result


def _stop(stop, by_name: dict):
    """A stop on a line: a place on the map by its name, or a waypoint that is not drawn
    as a place: {at: [lon, lat]} or {pleiades: id}. Returns (lon, lat) or None."""
    if isinstance(stop, dict):
        if stop.get("at"):
            return float(stop["at"][0]), float(stop["at"][1])
        if stop.get("pleiades"):
            rec = _pleiades_cached(int(stop["pleiades"]))
            if rec and rec.get("lon") is not None:
                return rec["lon"], rec["lat"]
        if stop.get("name") in by_name:
            return by_name[stop["name"]]["lon"], by_name[stop["name"]]["lat"]
        return None
    if stop in by_name:
        return by_name[stop]["lon"], by_name[stop]["lat"]
    return None


_PLEIADES_CACHE: dict = {}


def _pleiades_cached(pid: int):
    if pid not in _PLEIADES_CACHE:
        _PLEIADES_CACHE.update(pleiades_places([pid]))
        _PLEIADES_CACHE.setdefault(pid, None)
    return _PLEIADES_CACHE[pid]


def _polities(cfg, land_ll, vis, frame, style, warnings, rivers_ll=None, imported=None):
    pc = cfg.get("layers", {}).get("polities") or {}
    imported = imported or []
    if imported:  # several features of one state (islands, exclaves) become one state
        merged: dict[str, dict] = {}
        for i in imported:
            if i["name"] in merged:
                m = merged[i["name"]]
                m["geom"] = m["geom"].union(i["geom"])
                if CERTAINTY_ORDER.index(i["certainty"]) < CERTAINTY_ORDER.index(m["certainty"]):
                    m["certainty"] = i["certainty"]
            else:
                merged[i["name"]] = dict(i)
        imported = list(merged.values())
    if not pc and not imported:
        return [], {}
    from .recipes import KNOWN_BAD_SNAPSHOTS, snapshot_file, nearest_snapshot
    if pc.get("source") == "cliopatria":  # a shape for every year: the map's year exactly
        if pc.get("year") is None:
            raise KeyError("year (the map's year, e.g. year: -334) for borders from cliopatria")
        from .sources_io import cliopatria_year
        feats = cliopatria_year(int(pc["year"]), vis)
        pc = {"name_field": "Name", "certainty": "approximate", **pc}
    else:
        if pc.get("source") == "historical_basemaps" and not pc.get("file") and pc.get("year") is not None:
            pc = {**pc, "file": snapshot_file(nearest_snapshot(int(pc["year"])))}
        feats = read_geojson(pc["source"], pc["file"], vis) if pc.get("source") else []
    if pc.get("file") in KNOWN_BAD_SNAPSHOTS:
        warnings.append(f"Check the borders: {KNOWN_BAD_SNAPSHOTS[pc['file']]}.")
    name_field = pc.get("name_field", "NAME")
    skip = set(pc.get("exclude", [])) | {None, "", "?", "None"}
    groups: dict[str, list] = {}
    precision: dict[str, int] = {}
    for props, g in feats:
        n = props.get(name_field)
        if n in skip:
            continue
        groups.setdefault(n, []).append(g)
        precision[n] = min(precision.get(n, 9), int(props.get("BORDERPRECISION") or 1))
    names = list(groups)
    raw = [unary_union(groups[n]).buffer(0) for n in names]
    if pc.get("smooth", 0):
        raw = smooth_partition(raw, int(pc["smooth"]))
    if pc.get("snap_to_rivers_km") and rivers_ll is not None:
        tol = float(pc["snap_to_rivers_km"]) / 111.0
        raw, moved = snap_borders_to_rivers(raw, rivers_ll, tol, 3 * tol)
        if moved:
            warnings.append(f"Moved {moved * 111:,.0f} km of border onto rivers it runs alongside "
                            f"(within {pc['snap_to_rivers_km']} km).")
    # Your own borders win: cut them out of the dataset's polities (they are not smoothed
    # or snapped: your data is drawn as you gave it, only clipped to the coast).
    imp_union = unary_union([i["geom"] for i in imported]) if imported else None
    if imp_union is not None:
        raw = [r.difference(imp_union) for r in raw]
    # The source's coastlines are coarse: clip to Natural Earth land, and let each polity
    # claim unassigned coastal slivers within `grow_deg` of it.
    grow = float(pc.get("grow_deg", 0.25))
    claimed = unary_union(raw + ([imp_union] if imp_union is not None else []))
    shapes = []
    taken = None
    for n, r in sorted(zip(names, raw), key=lambda t: -t[1].area):
        others = unary_union([x for x in raw if x is not r])
        g = r.union(r.buffer(grow).difference(claimed)).intersection(land_ll).difference(others)
        if taken is not None:
            g = g.difference(taken)
        taken = g if taken is None else taken.union(g)
        shapes.append((n, g))
    for i in imported:
        names.append(i["name"])
        precision[i["name"]] = i["certainty"]
        shapes.append((i["name"], i["geom"].intersection(land_ll)))
    # snap to a fine grid so shared edges are exactly identical (one border line, not two)
    import shapely
    shapes = [(n, shapely.set_precision(g, 1e-5)) for n, g in shapes]
    shapes = [(n, g) for n, g in shapes if not g.is_empty and g.area > 0.05]
    focus = set(pc.get("focus", []) or [n for n, _ in shapes]) | {i["name"] for i in imported}
    focus_shapes = [(n, g) for n, g in shapes if n in focus]
    ps = style["polities"]
    if ps.get("colouring") == "stable":  # every state its own colour, the same in every map; the
        # states outside the focus get it too, washed out towards the land
        allc = _color_polities([g for _, g in shapes], ps["palette"], [n for n, _ in shapes])
        mute = float(ps.get("others_mute", 0.65))
        colors = [c if n in focus else _mix(c, style["land"]["fill"], mute) for (n, _), c in zip(shapes, allc)]
    else:
        palette_colors = dict(zip([n for n, _ in focus_shapes],
                                  _color_polities([g for _, g in focus_shapes], ps["palette"])))
        colors = [palette_colors.get(n, ps["other_fill"]) for n, _ in shapes]
    override_colors = {**(pc.get("colors", {}) or {}), **{i["name"]: i["color"] for i in imported if i["color"]}}
    display = {**(pc.get("labels", {}) or {}), **{i["name"]: i["label"] for i in imported if i["label"]}}
    imp_cite = {i["name"]: i["cite"] for i in imported}
    cert_map = {1: "approximate", 2: "attested", 3: "attested"}
    out = []
    for (n, g), col in zip(shapes, colors):
        pg = frame.project(g)
        if pg.is_empty or pg.area < 4:  # under 4 mm² on the page: not worth drawing
            continue
        out.append({"name": n, "label": display.get(n, n), "geom": pg, "geom_ll": g,
                    "color": ink(style, override_colors.get(n, col)), "focus": n in focus, "cite": imp_cite.get(n),
                    "certainty": precision[n] if isinstance(precision[n], str)
                    else (pc.get("certainty") or cert_map.get(precision[n], "approximate"))})
    # One line style per certainty. A border shared by two polities takes the less certain
    # of the two, so a guess is never drawn as fact.
    from shapely.ops import linemerge
    borders: dict[str, object] = {}
    done = None
    for c in CERTAINTY_ORDER:
        polys = [p["geom_ll"] for p in out if p["certainty"] == c]
        if not polys:
            continue
        lines = shapely.set_precision(unary_union([g.boundary for g in polys]), 1e-5)
        if done is not None:
            lines = lines.difference(done.buffer(1e-4))
        if lines.geom_type == "MultiLineString":
            lines = linemerge(lines)
        if not lines.is_empty:
            borders[c] = lines
        done = lines if done is None else done.union(lines)
    if pc.get("source") and any(p["certainty"] == "approximate" and not p.get("cite") for p in out):
        warnings.append(f"Borders come from {pc['source']} ({pc.get('file') or pc.get('year')}), "
                        "which marks them approximate.")
    return out, borders


RELIEF_STYLE = {
    "range": {"band": "#7A5A3A", "band_opacity": 0.075, "rings": 4, "ring_mm": 0.7,
              "label": {"size": 6.8, "weight": "italic", "color": "#6A5038", "letter_spacing": 1.1}},
    "desert": {"label": {"size": 7.6, "weight": "italic", "color": "#957650", "letter_spacing": 2.0}},
    "peak": {"mark": "#5A4632", "size": 1.5, "label": {"size": 6.0, "weight": "italic", "color": "#5A4632"}},
}
RANGE_CLASSES = {"Range/mtn", "Foothills"}


def relief_style(style: dict) -> dict:
    """The look of mountains, peaks and deserts: RELIEF_STYLE, overridden by a style's `relief_features:`."""
    return _deep_merge(RELIEF_STYLE, style.get("relief_features") or {})


def _relief(cfg: dict, frame, vis) -> list[dict]:
    """The `mountains` layer: Natural Earth ranges, peaks, deserts and plains named in its items
    ({id: <Natural Earth name>, label: <name on the map>}, or just the name)."""
    from shapely.geometry import Polygon, MultiPolygon
    from .names import clean_ne
    lay = (cfg.get("layers") or {}).get("mountains") or {}
    want = {}
    for it in lay.get("items") or []:
        it = {"id": it, "label": it} if isinstance(it, str) else dict(it)
        want[it["id"]] = it
    if not want:
        return []
    found: dict[str, dict] = {}
    for props, g in read_geojson("natural_earth", "ne_10m_geography_regions_polys.geojson", vis):
        nm = clean_ne(props.get("NAME") or props.get("NAME_EN") or "")
        it = want.get(nm)
        if not it or it.get("sub") == "peak" or not isinstance(g, (Polygon, MultiPolygon)):
            continue
        kind = "range" if props.get("FEATURECLA") in RANGE_CLASSES else "desert"
        if nm in found:
            found[nm]["geom_ll"] = found[nm]["geom_ll"].union(g)
        else:
            found[nm] = {"id": nm, "label": it.get("label") or nm, "kind": kind, "geom_ll": g}
    for props, g in read_geojson("natural_earth", "ne_10m_geography_regions_elevation_points.geojson", vis):
        nm = clean_ne(props.get("name") or "")
        it = want.get(nm)
        if not it or nm in found or it.get("sub") not in (None, "peak") or g.geom_type != "Point":
            continue
        x, y = (float(v) for v in frame.lonlat_to_page(g.x, g.y))
        if frame.rect.contains(Point(x, y)):
            found[nm] = {"id": nm, "label": it.get("label") or nm, "kind": "peak", "geom_ll": g, "x": x, "y": y,
                         "geom": Point(x, y)}
    out = []
    for f in found.values():
        if f["kind"] != "peak":
            pg = frame.project(f["geom_ll"])
            if pg.is_empty or pg.area < 2:
                continue
            f["geom"] = pg
        out.append(f)
    return out


def _relief_band(geom, rs: dict) -> list:
    """A soft band for a mountain range: the shape rounded off, then shrunk ring by ring, so the
    tone deepens towards the crest."""
    g = geom.buffer(1.5).buffer(-3.0).buffer(1.5)
    if g.is_empty:
        g = geom
    out = []
    for j in range(int(rs["rings"])):
        r = g.buffer(-j * rs["ring_mm"]) if j else g
        if r.is_empty or r.area < 0.5:
            break
        out.append(r)
    return out


def _stage_base(project: Path, cfg: dict, lay: dict, frame, vis, style: dict, detail: dict) -> dict:
    """Land, sea, lakes, coast and coast shading (and a modelled ancient shore), lon/lat and page."""
    m = MapModel(cfg, style, "", (0, 0), "", frame, "", "", vis)
    warnings: list = []
    used: list = []
    land_ll = union_of(read_geojson("natural_earth", "ne_10m_land.geojson", vis))
    modern_sea_ll = box(*vis).difference(land_ll)
    lakes_cfg = lay.get("lakes", {}) or {}
    lakes_ll = None
    detail = water_detail(frame.km_per_mm())
    if lakes_cfg.get("show") or lakes_cfg.get("auto"):
        wanted = set(lakes_cfg.get("show") or [])
        min_deg2 = detail["lake_mm2"] / (frame.mm_per_m * 111_000) ** 2
        hide = set(lakes_cfg.get("hide") or [])
        lakes = [g for p, g in read_geojson("natural_earth", "ne_10m_lakes.geojson", vis)
                 if p.get("name") not in hide and (p.get("name") in wanted or (
                     lakes_cfg.get("auto") and (p.get("scalerank") or 9) <= detail["lake_rank"]
                     and g.area >= min_deg2 and "Reservoir" not in str(p.get("featurecla"))))]
        lakes_ll = unary_union(lakes) if lakes else None
    if lakes_cfg.get("historic"):  # pre-modern extents (e.g. the Aral Sea before 1960)
        hist = [g for p, g in read_geojson("natural_earth", "ne_10m_lakes_historic.geojson", vis)
                if p.get("name") in set(lakes_cfg["historic"])]
        if hist:
            lakes_ll = unary_union(hist + ([lakes_ll] if lakes_ll is not None else []))

    sea_cfg = lay.get("ancient_sea", {}) or {}
    sea_ll = modern_sea_ll
    if sea_cfg.get("method") == "bathtub":
        z = int(sea_cfg.get("zoom", 8))
        region = tuple(sea_cfg.get("region", vis))  # model only this box (e.g. the head of the Gulf)
        ocean = union_of(read_geojson("natural_earth", "ne_10m_ocean.geojson", region))
        sea_ll = terrain.ancient_sea(region, ocean, float(sea_cfg["sea_level_offset_m"]), z=z).union(modern_sea_ll)
        used.append("terrain_tiles")
        warnings.append("Ancient shoreline is a terrain model (bathtub), not an attested coastline.")
    m.imported_water = _imports(project, cfg, "water", vis)
    for w in m.imported_water:  # your own historical water: lakes, marshes, older shorelines
        lakes_ll = w["geom"] if lakes_ll is None else lakes_ll.union(w["geom"])
    water_ll = sea_ll.union(lakes_ll) if lakes_ll is not None else sea_ll
    land_now_ll = land_ll.difference(water_ll)

    # real shorelines only: the edges where land was cut to the visible area are not coasts
    cut = box(*vis).exterior.buffer(0.02)
    coast_ll = land_now_ll.boundary.difference(cut)
    min_mm2 = float((style.get("coast") or {}).get("min_island_mm2", 0))
    min_deg2 = min_mm2 / (frame.mm_per_m * 111_000) ** 2
    shade_ll = unary_union([g.boundary for g in getattr(land_now_ll, "geoms", [land_now_ll])
                            if g.area >= min_deg2]).difference(cut)
    m.layers_ll.update(coast=coast_ll, coast_shade=shade_ll)
    m.layers["coast"] = frame.project(coast_ll)
    m.layers["coast_shade"] = frame.project(shade_ll)
    m.layers["sea"] = frame.project(sea_ll)
    m.layers["sea_today"] = frame.project(modern_sea_ll)
    m.layers["land"] = frame.project(land_now_ll)
    m.layers["lakes"] = frame.project(lakes_ll) if lakes_ll is not None else None
    m.layers_ll.update(sea=sea_ll, sea_today=modern_sea_ll, land=land_now_ll, lakes=lakes_ll)
    if sea_cfg.get("method") == "bathtub":
        line = m.layers["sea"].boundary.intersection(frame.rect.buffer(-0.01))
        if "region" in sea_cfg:  # only the modelled stretch, not every coast on the map
            line = line.intersection(frame.project(box(*sea_cfg["region"]), clip=False)).difference(
                m.layers["sea_today"].boundary.buffer(0.3))
        sl_ll = sea_ll.boundary.intersection(box(*vis).buffer(-0.01))
        if "region" in sea_cfg:
            sl_ll = sl_ll.intersection(box(*sea_cfg["region"])).difference(modern_sea_ll.boundary.buffer(0.03))
        m.layers_ll["shoreline_modelled"] = sl_ll
        m.layers["shoreline_modelled"] = unary_union(
            [g for g in getattr(line, "geoms", [line]) if g.length > 1.0]) if not line.is_empty else line

    return {"layers": m.layers, "layers_ll": m.layers_ll, "imported_water": m.imported_water,
            "land_now_ll": land_now_ll, "water_ll": water_ll, "warnings": warnings, "used": used}


def _stage_rivers(lay: dict, vis, frame, detail: dict, water_ll, style: dict):
    """The rivers of the map, projected: [(name, page geometry, major, lon/lat geometry)], one width."""
    m = MapModel({}, style, "", (0, 0), "", frame, "", "", vis)

    rc = lay.get("rivers", {}) or {}
    show = rc.get("show")
    no_rivers = "rivers" not in lay  # no rivers layer: no rivers (not every river in the area)
    alias: dict[str, str] = {}
    if isinstance(show, dict):
        for disp, srcs in show.items():
            for s in ([srcs] if isinstance(srcs, str) else srcs):
                alias[" ".join(s.split())] = disp
    elif show:
        alias = {" ".join(s.split()): s for s in show}
    auto = bool(rc.get("auto"))
    hide = {" ".join(h.split()) for h in rc.get("hide") or []}
    for props, g in ([] if no_rivers else read_geojson("natural_earth", "ne_10m_rivers_lake_centerlines.geojson", vis)):
        src = " ".join((props.get("name") or "").split())
        if src in hide or alias.get(src) in hide:
            continue
        if auto:  # every river big enough for the map's scale, plus the ones listed
            if src not in alias and (props.get("scalerank") or 9) > detail["river_rank"]:
                continue
            if "Lake Centerline" in str(props.get("featurecla")) or "canal" in str(props.get("featurecla")).lower() \
                    or src.lower().endswith(" canal"):
                continue
        elif alias and src not in alias:
            continue
        g_land = g.difference(water_ll)
        pg = frame.project(g_land)
        if not pg.is_empty:
            major = (props.get("scalerank") or 9) <= int(rc.get("major_rank", detail["major_rank"] if auto else 4))
            m.rivers.append((alias.get(src, src), pg, major, g_land))
    # one river, one width: Natural Earth ranks a river's stretches differently, which made one
    # river change thickness along its course; on a small-scale map every river gets the same width
    if m.rivers:
        one_width = auto and detail["river_rank"] <= 4
        big = {n for n, _, maj, _ in m.rivers if maj}
        m.rivers = [(n, g, True if one_width else n in big, gl) for n, g, _, gl in m.rivers]
        if one_width:
            m.river_width = round((style["rivers"]["width_major"] + style["rivers"]["width_minor"]) / 2, 2)

    return m.rivers, m.river_width


def _stage_political(project: Path, cfg: dict, land_now_ll, vis, frame, style: dict, rivers: list, water_ll) -> dict:
    """States and their borders (by certainty, and dotted along rivers), lon/lat and page."""
    m = MapModel(cfg, style, "", (0, 0), "", frame, "", "", vis)
    m.rivers = rivers
    warnings: list = []
    used: list = []

    imp_pol = _imports(project, cfg, "polities", vis)
    m.polities, borders_ll = _polities(cfg, land_now_ll, vis, frame, style, warnings,
                                       rivers_ll=unary_union([r[3] for r in m.rivers]) if m.rivers else None,
                                       imported=imp_pol)
    m.layers["borders"], m.layers_ll["borders"] = {}, {}
    if m.polities:
        if (cfg.get("layers", {}).get("polities") or {}).get("source"):
            used.append(cfg["layers"]["polities"]["source"])
        pcfg = cfg.get("layers", {}).get("polities") or {}
        # borders drawn as dots along a river only where they were moved onto it (snap_to_rivers_km)
        zone = unary_union([r[3] for r in m.rivers]).buffer(0.02) if m.rivers and pcfg.get("snap_to_rivers_km") else None
        along = []
        for c, b in borders_ll.items():
            b_ll = b.difference(water_ll.buffer(0.04))
            if zone is not None:  # where a border runs along a river it is drawn as dots on the river
                along.append(b_ll.intersection(zone))
                b_ll = b_ll.difference(zone)
            if not b_ll.is_empty:
                m.layers["borders"][c] = frame.project(b_ll)
                m.layers_ll["borders"][c] = b_ll
        along_ll = unary_union(along) if along else None
        m.layers["borders_river"] = frame.project(along_ll) if along_ll is not None else None
        m.layers_ll["borders_river"] = along_ll

    return {"polities": m.polities, "imported": imp_pol, "warnings": warnings, "used": used,
            "layers": {k: v for k, v in m.layers.items() if k in ("borders", "borders_river")},
            "layers_ll": {k: v for k, v in m.layers_ll.items() if k in ("borders", "borders_river")}}


def assemble(project: Path, log=print, style_name: str | None = None, inset: dict | None = None) -> MapModel:
    """The whole map, ready to draw. `inset`: {bbox, _frame} builds a detail map of the same
    layers in a smaller area, drawn in `_frame` (page mm) on the main map's page."""
    from . import mapconfig
    sw = stagecache.Stopwatch()
    cfg, layer_style = mapconfig.load(project / "map.yaml")
    sw.lap("read map.yaml (and the catalog)")
    if inset:
        cfg = dict(cfg, area={"bbox": list(inset["bbox"]), "projection": inset.get("projection", "auto")},
                   map=dict(cfg["map"], _frame=inset["_frame"]), insets=[])
        for key in ("water_labels", "areas", "routes", "places"):  # items meant for one map only
            if cfg.get(key):
                cfg[key] = [it for it in cfg[key] if it.get("only") in (None, "inset")]
    elif cfg.get("insets"):
        for key in ("water_labels", "areas", "routes", "places"):
            if cfg.get(key):
                cfg[key] = [it for it in cfg[key] if it.get("only") in (None, "main")]
    overrides = {**(cfg.get("label_overrides") or {}),  # set in the map maker, item by item
                 **(load_yaml(project / "overrides.yaml").get("labels", {}) or {})}
    style = _deep_merge(load_style(style_name or cfg["map"].get("style", "modern_minimal")), layer_style)
    family = style["font_family"]
    warnings: list[str] = []
    lay = cfg.get("layers", {}) or {}

    if "layout" not in cfg["map"] and (style.get("layout") or {}).get("panel"):
        cfg = dict(cfg, map=dict(cfg["map"], layout=style["layout"]["panel"]))  # side, band or auto
    pw, ph = PAGES[cfg["map"].get("page", "A4_landscape")]
    bbox = area_bbox(cfg)
    proj, proj_name = auto_projection(bbox) if cfg["area"].get("projection", "auto") == "auto" \
        else (cfg["area"]["projection"], cfg["area"]["projection"])
    layout, (fx, fy, fw, fh) = _frame_for(cfg, pw, ph, proj, bbox)
    frame = Frame(fx, fy, fw, fh, proj, bbox)
    vis = frame.visible_lonlat_bbox()
    log(f"  projection: {proj_name}; scale 1:{1 / frame.mm_per_m * 1000:,.0f}; layout: {layout}")
    m = MapModel(cfg, style, family, (pw, ph), layout, frame, proj, proj_name, vis, warnings=warnings)
    m.timings = sw.times
    used = ["natural_earth"]
    detail = water_detail(frame.km_per_mm())
    sw.lap("style, projection, frame")

    # --- physical base, rivers, states: cached stages (stagecache.py) ------
    fkey = [fx, fy, fw, fh, proj, list(bbox), list(vis)]
    files = lambda kind: [{**i, "_file": project / i["file"]} for i in cfg.get("imports", []) or []
                          if i.get("kind") == kind and i.get("file")]
    base_in = [fkey, lay.get("lakes"), lay.get("ancient_sea"), files("water"),
               (style.get("coast") or {}).get("min_island_mm2", 0), detail]
    base = stagecache.get("base", base_in, lambda: _stage_base(project, cfg, lay, frame, vis, style, detail))
    m.layers.update(base["layers"])
    m.layers_ll.update(base["layers_ll"])
    m.imported_water = base["imported_water"]
    warnings.extend(base["warnings"])
    used.extend(base["used"])
    land_now_ll, water_ll = base["land_now_ll"], base["water_ll"]
    sw.lap("base: land, sea, coast")

    rivers_in = base_in + [lay.get("rivers"), "rivers" in lay, style["rivers"]]
    m.rivers, m.river_width = stagecache.get(
        "rivers", rivers_in, lambda: _stage_rivers(lay, vis, frame, detail, water_ll, style))
    sw.lap("rivers")

    pol_in = rivers_in + [lay.get("polities"), files("polities"), style["polities"], style["land"]["fill"],
                          style.get("greyscale")]
    pol = stagecache.get("states", pol_in, lambda: _stage_political(project, cfg, land_now_ll, vis, frame, style,
                                                                     m.rivers, water_ll))
    m.polities, imp_pol = pol["polities"], pol["imported"]
    m.layers.update(pol["layers"])
    m.layers_ll.update(pol["layers_ll"])
    warnings.extend(pol["warnings"])
    used.extend(pol["used"])
    sw.lap("states and borders")

    # --- your routes -------------------------------------------------------
    m.routes = []
    for r in _imports(project, cfg, "routes", vis):
        g = r["geom"]
        pg = frame.project(g)
        if not pg.is_empty:
            m.routes.append({**r, "geom_ll": g, "geom": pg})
    m.imports = imp_pol + m.routes + m.imported_water

    # --- places ------------------------------------------------------------
    sw.lap("your routes")
    m.places = _places(project, cfg, frame, warnings)
    _style_points(m)
    m.areas = _areas(project, cfg, frame, style, m.places, vis, warnings, land_ll=land_now_ll)
    for a in m.areas:
        if a.get("cite"):
            m.imports.append({"cite": a["cite"], "file": a.get("file"), "kind": "areas"})

    # --- mountains, deserts and plains -------------------------------------
    sw.lap("places and areas")
    m.relief = stagecache.get("relief", [fkey, (cfg.get("layers") or {}).get("mountains")],
                              lambda: _relief(cfg, frame, vis))
    sw.lap("mountains and deserts")

    # --- routes drawn through places (stops come from the gazetteers) --------
    by_name = {}
    for pl in m.places:
        by_name[pl["label"]] = pl
    for e in cfg.get("places", []) or []:
        lab = e.get("label") or e.get("name")
        if lab in by_name and e.get("name"):
            by_name.setdefault(e["name"], by_name[lab])
    want = [int(n["pleiades"]) for rt in cfg.get("routes", []) or [] for path in rt.get("paths", [])
            for n in path if isinstance(n, dict) and n.get("pleiades") and int(n["pleiades"]) not in _PLEIADES_CACHE]
    if want:  # one pass over the dump for every waypoint
        found = pleiades_places(want)
        _PLEIADES_CACHE.update({i: found.get(i) for i in want})
    gathered = []  # (route, look, [stop lists in lon/lat])
    for rt in cfg.get("routes", []) or []:
        if not rt.get("cite"):
            raise KeyError(f"cite (a citation) for route {rt.get('label', '?')}")
        paths = []
        for path in rt.get("paths", []):
            pts, missing = [], []
            for n in path:
                xy = _stop(n, by_name)
                if xy is None:
                    missing.append(str(n))
                else:
                    pts.append(xy)
            if missing:
                warnings.append(f"Route {rt.get('label', '')}: stops not on the map ({', '.join(missing)}); "
                                "the route skips them.")
            if len(pts) >= 2:
                paths.append(pts)
        meta = (cfg.get("line_layers") or {}).get(rt.get("_layer"))
        look = line_layer_style(style, meta, rt) if meta else None
        if paths:
            gathered.append((rt, look, paths))
    # where lines share a stretch (the same two stops), they run side by side in lanes, like a
    # metro map, instead of crossing; a map whose lines never share a stretch keeps its curves
    page_paths = [[[tuple(frame.lonlat_to_page(*xy)) for xy in pts] for pts in paths] for _, _, paths in gathered]
    widths = [(lk or {}).get("width", style["routes"]["width"]) + ((lk or {}).get("casing_width", 0.35)
              if (lk or {}).get("casing") else 0.0) for _, lk, _ in gathered]
    bundled = bundle_lines(page_paths, spacing=max(widths, default=1.0) + 0.25) if gathered else None
    for k, (rt, look, paths) in enumerate(gathered):
        cert = rt.get("certainty", "reconstructed")
        if bundled is not None:
            pg = MultiLineString(bundled[k]).intersection(frame.rect)
            g_ll = shp_transform(lambda x, y, z=None: frame.page_to_lonlat(x, y), MultiLineString(bundled[k]))
        else:
            g_ll = MultiLineString([_through(pts, rt.get("smooth", True), float(rt.get("bow", 0.07)))
                                    for pts in paths])
            pg = frame.project(g_ll)
        m.routes.append({"name": rt.get("label", "Route"), "label": rt.get("label"), "certainty": cert,
                         "cite": rt["cite"], "color": (look or {}).get("stroke") or ink(style, rt.get("color")),
                         "file": None, "props": {}, "geom_ll": g_ll, "geom": pg,
                         "layer": rt.get("_layer"), "look": look,
                         "arrows": _arrows(pg, look) if look and look.get("arrows") else []})
        m.imports.append({"cite": rt["cite"], "file": None, "kind": "routes"})
    for src in ("pleiades", "whg", "geonames"):
        if any(p.get("source") == src for p in m.places):
            used.append(src)

    # --- graticule ---------------------------------------------------------
    span = max(vis[2] - vis[0], vis[3] - vis[1])
    step = 1 if span < 12 else 5 if span < 50 else 10
    for lon in range(math.ceil(vis[0] / step) * step, math.floor(vis[2]) + 1, step):
        ln = frame.project(LineString([(lon, la) for la in np.linspace(vis[1], vis[3], 60)]))
        if not ln.is_empty:
            m.grat.append(ln)
            bottom = max((c for g in getattr(ln, "geoms", [ln]) for c in g.coords), key=lambda c: c[1])
            m.ticks.append(("lon", lon, bottom))
    for lat in range(math.ceil(vis[1] / step) * step, math.floor(vis[3]) + 1, step):
        ln = frame.project(LineString([(lo, lat) for lo in np.linspace(vis[0], vis[2], 60)]))
        if not ln.is_empty:
            m.grat.append(ln)
            left = min((c for g in getattr(ln, "geoms", [ln]) for c in g.coords), key=lambda c: c[0])
            m.ticks.append(("lat", lat, left))

    sw.lap("routes through places, graticule")
    hs = lay.get("hillshade")
    if hs:  # relief images: made once per area, page, projection and look (stagecache.raster)
        st = style.get("hillshade", {})
        col = st.get("color", "#3C3832").lstrip("#")
        if hs.get("auto"):  # soft relief tuned to the scale: wide areas need more exaggeration
            hs = {"strength": 0.28, "exaggeration": detail["relief_exaggeration"], **hs}
        if st.get("hypsometric"):  # colours by height under the shading (school atlas)
            m.layers["hypsometric_png"] = stagecache.raster(
                "heights", [fkey, hs, st["hypsometric"], st.get("hypsometric_opacity", 0.75)],
                lambda p: terrain.hypsometric_png(frame, p, st["hypsometric"], px_per_mm=float(hs.get("px_per_mm", 2)),
                                                  z=hs.get("zoom"), opacity=float(st.get("hypsometric_opacity", 0.75))))
        m.layers["hillshade_png"] = stagecache.raster(
            "relief", [fkey, hs, st.get("color"), st.get("exaggeration"), st.get("strength")],
            lambda p: terrain.hillshade_png(frame, p, px_per_mm=float(hs.get("px_per_mm", 2)), z=hs.get("zoom"),
                                            exaggeration=float(hs.get("exaggeration", st.get("exaggeration", 6))),
                                            strength=float(hs.get("strength", st.get("strength", 0.4))),
                                            color=tuple(int(col[i:i + 2], 16) for i in (0, 2, 4))))
        if "terrain_tiles" not in used:
            used.append("terrain_tiles")

    m.overrides = overrides
    m.inset_boxes = []
    if not inset and cfg.get("insets"):
        # what an inset shows in detail is named there: on the main map only the marks stay
        for ins in cfg["insets"]:
            m.inset_boxes.append(frame.project(box(*ins["bbox"])))
        m.label_free_zone = unary_union(m.inset_boxes)
    m.is_inset = bool(inset)
    sw.lap("relief images")
    _place_labels(m, overrides)
    sw.lap("labels")
    _legend_and_notes(m, used)
    m.sources = used
    sw.lap("legend and notes")
    return m


_BUFFERS: dict = {}


def buffered(g, d: float, **kw):
    """g.buffer(d), remembered by the geometry's content: the coast, rivers and borders the label
    placer keeps clear of are the same from one preview to the next, and buffering them is slow."""
    if not stagecache.enabled():
        return g.buffer(d, **kw)
    import hashlib
    k = (hashlib.sha1(g.wkb).hexdigest(), d, tuple(sorted(kw.items())))
    if k not in _BUFFERS:
        if len(_BUFFERS) > 600:
            _BUFFERS.clear()
        _BUFFERS[k] = g.buffer(d, **kw)
    return _BUFFERS[k]


def _place_labels(m: MapModel, overrides: dict) -> None:
    cfg, style, family, frame = m.cfg, m.style, m.family, m.frame
    ls = style["labels"]
    placer = Placer(frame=frame.rect)
    route_zone = None
    for pl in m.places:
        placer.hard.append(Point(pl["x"], pl["y"]).buffer(place_radius(style, pl) + 0.25))
    rst = relief_style(style)
    for f in m.relief:
        if f["kind"] == "peak":
            placer.hard.append(Point(f["x"], f["y"]).buffer(rst["peak"]["size"] / 2 + 0.2))
    for _, g, major, _ in m.rivers:
        placer.soft.append((buffered(g, 0.2), 1.5 if major else 0.8))
    for b in (m.layers.get("borders") or {}).values():
        placer.soft.append((buffered(b, 0.2), 1.0))
    if m.routes:  # names keep off the route: it should never run under a label. Right next to
        # its own dot a name may touch the route (the route passes through the dot anyway).
        def _half(r):  # half the drawn width of a line, casing included
            lk = r.get("look") or {}
            w = lk.get("width", style.get("routes", {}).get("width", 0.7))
            return w / 2 + (lk.get("casing_width", 0.35) if lk.get("casing") else 0.0)
        band = unary_union([buffered(r["geom"], _half(r) + 0.25) for r in m.routes])
        heads = [arrow_polygon(x, y, a, (r.get("look") or {}).get("width", 0.7)).buffer(0.3)
                 for r in m.routes for x, y, a in r.get("arrows", [])]
        if heads:
            band = band.union(unary_union(heads))
        dots = unary_union([Point(p["x"], p["y"]).buffer(place_radius(style, p) + 1.2)
                            for p in m.places]) if m.places else None
        route_zone = band.difference(dots) if dots is not None else band
        placer.soft.append((route_zone, 25.0))
    sl = m.layers.get("shoreline_modelled")
    if sl is not None and not sl.is_empty:
        placer.soft.append((buffered(sl, 0.2), 2.0))
    land_edge = m.layers["land"].boundary
    placer.soft.append((buffered(land_edge, 0.15), 0.6))
    for ib in getattr(m, "inset_boxes", []):
        placer.soft.append((ib.boundary.buffer(0.3), 6.0))

    labels: list[Label] = []
    for pl in sorted(m.places, key=lambda p: p["rank"]):
        uniform = (cfg.get("labels", {}) or {}).get("places") == "uniform"
        st = pl.get("lstyle") or (ls["rank2"] if uniform else ls[f"rank{pl['rank']}"])
        ov = overrides.get(pl["label"], {}) or {}
        lab = Label(pl["label"], "point", st)
        free = getattr(m, "label_free_zone", None)
        if ov == "hide" or (isinstance(ov, dict) and ov.get("hide")) or \
                (free is not None and free.contains(Point(pl["x"], pl["y"]))):
            lab.status = "hidden"
        else:
            w = width_mm(pl["label"], st["size"], st.get("family", family), st["weight"])
            extra = 0.0
            alt = pl.get("alt")
            if alt:
                lab.alt = alt
                lab.alt_style = dict(ls.get("alt", {"size": 0.8 * st["size"], "weight": "italic",
                                                     "color": st["color"]}))
                lab.alt_style["size"] = min(lab.alt_style["size"], st["size"])
                w = max(w, width_mm(alt, lab.alt_style["size"], lab.alt_style.get("family", family), "italic"))
                extra = lab.alt_style["size"] * PT * 1.15
            r = place_radius(style, pl)
            placer.place_point(lab, pl["x"], pl["y"], r, w, force=ov.get("position"),
                               nudge=tuple(ov.get("nudge", (0, 0))), extra_below=extra)
        labels.append(lab)

    river_zone = buffered(unary_union([g for _, g, _, _ in m.rivers]), 0.6) if m.rivers else None
    if river_zone is not None:  # names crossing a river are allowed, but expensive
        placer.soft.append((river_zone, 4.0))
    # polity names: biggest first, shrink and wrap until they fit inside the polity
    pst = ls["polity"]
    def ov_for(*keys):
        for k in keys:
            v = overrides.get(k)
            if v is not None:
                return {"hide": True} if v == "hide" else v
        return {}

    def nudged(lab, ov):
        if lab.status == "placed" and ov.get("nudge"):
            dx, dy = ov["nudge"]
            lab.x += dx
            lab.y += dy
        return lab

    for p in sorted(m.polities, key=lambda p: -p["geom"].area):
        ov = ov_for(p["label"], p["name"])
        if ov.get("hide"):
            p["labelled"] = False
            continue
        text = p["label"].upper() if pst.get("uppercase") else p["label"]
        if ov.get("text"):
            text = ov["text"].replace("\\n", "\n")
        poly = p["geom"]
        biggest = max(getattr(poly, "geoms", [poly]), key=lambda g: g.area)
        cx, cy = water_anchor(biggest)
        placed = None
        words = text.split(" ")
        variants = [text] + ([" ".join(words[:k]) + "\n" + " ".join(words[k:]) for k in range(1, len(words))]
                             if len(words) > 1 and "\n" not in text else [])
        sizes = pst["sizes"] if p["focus"] else pst["context_sizes"]
        if p["focus"]:  # a coloured state is worth a smaller name rather than none
            sizes = list(sizes) + [x for x in (6.5, 5.8) if x < min(sizes)]
        if ov.get("size"):
            sizes = [ov["size"]]
        color = _darken(p["color"], pst.get("darken", 0.45)) if p["focus"] else pst["context_color"]
        one_line = text.replace("\n", " ")
        spacing0 = pst.get("letter_spacing", 0) or 0
        for size in sizes:  # straight at this size, then following the shape, then tighter, then smaller
            for spacing in dict.fromkeys((spacing0, spacing0 * 0.5, 0.0)):
                st = dict(pst, size=size, color=color, letter_spacing=spacing)
                for v in variants:
                    w = max(width_mm(line, size, st.get("family", family), st["weight"], spacing) for line in v.split("\n"))
                    lab = Label(v, "polity", st)
                    search = min(40.0, math.sqrt(biggest.area) / 2)
                    placer.place_area(lab, cx, cy, w, within=biggest, search_mm=search,
                                      n_lines=v.count("\n") + 1, step=1.5, quiet=True,
                                      pad=1.2, margin=0.6, strict=True)
                    if lab.status == "placed":
                        placed = lab
                        break
                if placed or ov.get("nudge"):
                    break
                w = width_mm(one_line, size, st.get("family", family), st["weight"], spacing)
                lab = Label(one_line, "polity", st)
                placer.place_curved(lab, biggest, w)
                if lab.status == "placed":
                    placed = lab
                    break
            if placed or ov.get("nudge"):
                break
        if placed:
            nudged(placed, ov)
            p["labelled"] = True
            p["label_text"], p["label_size"] = placed.text, placed.style["size"]
            p["label_xy"] = (placed.x, placed.y)
            labels.append(placed)
        else:
            p["labelled"] = False

    # water
    sea_frame = m.layers["sea"].intersection(frame.rect)
    if m.layers.get("lakes") is not None:
        sea_frame = sea_frame.union(m.layers["lakes"])
    for wl in cfg.get("water_labels", []) or []:
        ov = ov_for(wl["label"].replace("\\n", " "), wl["label"])
        if ov.get("hide"):
            continue
        st = dict(ls["water"], size=ov.get("size", wl.get("size", ls["water"]["size"])))
        text = wl["label"].replace("\\n", "\n")
        w = max(width_mm(t, st["size"], st.get("family", family), "italic", st.get("letter_spacing", 0)) for t in text.split("\n"))
        if "at" in wl:
            cx, cy = (float(v) for v in frame.lonlat_to_page(*wl["at"]))
        else:
            cx, cy = water_anchor(sea_frame)
        # too narrow a sea for the name: try it smaller and closer to the shore before giving up
        margin = float(wl.get("margin_mm", 2.0))
        words = text.split(" ")
        # a name of several words may also go on two lines ("Marea / Caspică")
        variants = [text] + ([" ".join(words[:len(words) // 2]) + "\n" + " ".join(words[len(words) // 2:])]
                             if len(words) > 1 and "\n" not in text and wl.get("wrap", True) else [])
        tries = [(v, scale, marg) for scale, marg in ((1.0, margin), (0.85, min(margin, 1.0)), (0.72, min(margin, 0.4)))
                 for v in variants]
        for k, (v, scale, marg) in enumerate(tries):
            st_k = dict(st, size=round(st["size"] * scale, 2))
            w_k = max(width_mm(t, st["size"], st.get("family", family), "italic", st.get("letter_spacing", 0)) for t in v.split("\n")) * scale
            lab = Label(v, "water", st_k)
            placer.place_area(lab, cx, cy, w_k, within=sea_frame, search_mm=wl.get("search_mm", 25),
                              n_lines=v.count("\n") + 1, step=1.0, pad=0.4, margin=marg, quiet=k < len(tries) - 1)
            if lab.status == "placed":
                break
        labels.append(nudged(lab, ov))

    # regions (cultural areas without borders)
    land_frame = m.layers["land"].intersection(frame.rect)
    for rg in cfg.get("regions", []) or []:
        st = ls["region"]
        text = rg["label"].upper() if st.get("uppercase") else rg["label"]
        members = [p for p in m.places if p["label"] in rg["places"]]
        if not members:
            continue
        cx = float(np.mean([p["x"] for p in members]))
        cy = float(np.mean([p["y"] for p in members]))
        w = width_mm(text, st["size"], st.get("family", family), st["weight"], st.get("letter_spacing", 0))
        ov = ov_for(rg["label"])
        if ov.get("hide"):
            continue
        lab = Label(text, "region", st)
        placer.place_area(lab, cx, cy, w, within=land_frame, search_mm=35)
        labels.append(nudged(lab, ov))

    # your own areas: name set inside, like a region; a name too long for a small area goes
    # just outside it, joined to it by a thin leader line
    hidden_zone = getattr(m, "label_free_zone", None)
    for a in sorted(m.areas, key=lambda a: a["geom"].area):
        if not a["show_label"] or ov_for(a["label"]).get("hide"):
            continue
        on_inset = getattr(m, "is_inset", False)
        if a.get("label_on") in ("main", "inset"):  # where the name goes, chosen by hand
            if (a["label_on"] == "inset") != on_inset:
                continue
        elif hidden_zone is not None and a["geom"].intersection(hidden_zone).area >= INSET_SHARE * a["geom"].area:
            continue  # named on the inset instead
        elif on_inset and a.get("visible", 1.0) < INSET_SHARE:
            continue  # mostly outside the inset: named on the main map
        hint = a.get("label_at")
        if isinstance(hint, dict):  # {main: [lon, lat], inset: [lon, lat]}
            hint = hint.get("inset" if on_inset else "main")
        own = a.get("label_style") or {}
        st = dict(ls["region"], color=_darken(a["color"], 0.45), size=ls["region"]["size"] * 0.8)
        if own:
            st.update(letter_spacing=0.1, uppercase=False)
            if "size" in own:
                st["size"] = float(own["size"])
            if "weight" in own:
                st["weight"] = own["weight"]
            if "color" in own:
                st["color"] = own["color"]
            if "uppercase" in own:
                st["uppercase"] = bool(own["uppercase"])
        ov = ov_for(a["label"])
        text = (ov.get("text") or a.get("map_label") or a["label"]).replace("\\n", "\n")
        text = text.upper() if st.get("uppercase") else text
        n_lines = text.count("\n") + 1
        w = max(width_mm(t, st["size"], st.get("family", family), st["weight"], st.get("letter_spacing", 0)) for t in text.split("\n"))
        biggest = max(getattr(a["geom"], "geoms", [a["geom"]]), key=lambda g: g.area)
        if hint:
            cx, cy = (float(v) for v in frame.lonlat_to_page(*hint))
        else:
            cx, cy = water_anchor(biggest)
        lab = Label(text, "region", st)
        outside_hint = bool(hint) and not biggest.contains(Point(cx, cy))
        if outside_hint:  # `label_at` outside the area: the name goes there, with a leader line
            lab.status = "dropped"
        else:
            placer.place_area(lab, cx, cy, w, within=biggest, search_mm=min(30.0, math.sqrt(biggest.area)),
                              n_lines=n_lines, step=0.5, pad=0.3, margin=0.2, quiet=True, strict=True)
        if lab.status != "placed":  # outside, as close as it will go, with a leader line
            inside = Point(cx, cy) if outside_hint else biggest.representative_point()
            lab = Label(text, "region", st)
            # not inside another area (it would read as that area's name): over the sea or empty land
            others = [(b["geom"], 8.0) for b in m.areas if b is not a and not b["geom"].is_empty]
            placer.soft.extend(others)
            placer.place_area(lab, inside.x, inside.y, w, search_mm=8.0 if outside_hint else 22.0, n_lines=n_lines,
                              step=0.5, pad=0.6, margin=0.0, avoid=[biggest.buffer(0.4)], strict=True,
                              quiet=outside_hint)
            if lab.status != "placed" and outside_hint:  # no room by the hint: anywhere near the area
                inside = biggest.representative_point()
                lab = Label(text, "region", st)
                placer.place_area(lab, inside.x, inside.y, w, search_mm=22.0, n_lines=n_lines, step=0.5,
                                  pad=0.6, margin=0.0, avoid=[biggest.buffer(0.4)], strict=True)
            del placer.soft[len(placer.soft) - len(others):]
            if lab.status == "placed":
                from shapely.ops import nearest_points
                tip = nearest_points(biggest.buffer(-0.3) if not biggest.buffer(-0.3).is_empty else biggest,
                                     lab.bbox)[0]
                start = nearest_points(lab.bbox.buffer(-0.25), tip)[0]
                lab.leader = LineString([(start.x, start.y), (tip.x, tip.y)])
                lab.halo = True
                placer.hard.append(lab.leader.buffer(0.2))
            else:
                placer.issues.append(f"no room for the name of the area '{a['label']}'")
        labels.append(nudged(lab, ov))

    # rivers
    for name in (cfg.get("layers", {}).get("rivers", {}) or {}).get("label", []) or []:
        if ov_for(name).get("hide"):
            continue
        geoms = [g for n, g, _, _ in m.rivers if n == name]
        if not geoms:
            m.warnings.append(f"River '{name}' not found in the visible area.")
            continue
        st = ls["river"]
        w = width_mm(name, st["size"], st.get("family", family), "italic", st.get("letter_spacing", 0))
        lab = Label(name, "river", st)
        placer.place_line(lab, unary_union(geoms), w)
        labels.append(lab)
    # mountains, deserts and plains: last, so they only take room nothing else needs; a name
    # that does not fit is left out, never drawn over another
    for f in sorted(m.relief, key=lambda f: (f["kind"] == "peak", -f["geom"].area)):
        ov = ov_for(f["label"], f["id"])
        if ov.get("hide"):
            continue
        lab = _place_relief_label(placer, f, rst, family, ov)
        if lab is not None:
            labels.append(nudged(lab, ov))
    # what the reader would see as clutter: a name drawn over a line or an arrow
    if route_zone is not None:
        for lab in labels:
            if lab.status == "placed" and lab.bbox is not None and lab.kind != "river":
                hit = lab.bbox.intersection(route_zone).area
                if hit > 0.15 * lab.bbox.area or hit > 2.0:
                    placer.issues.append(f"label '{lab.text.replace(chr(10), ' ')}' lies across a line")
    m.warnings.extend(placer.issues)
    m.labels = labels


def _place_relief_label(placer, f: dict, rst: dict, family: str, ov: dict):
    """A range's name spaced out along it, a desert's name spread wide across it, a peak's by its mark."""
    if f["kind"] == "peak":
        st = dict(rst["peak"]["label"])
        lab = Label(f["label"], "relief", st)
        w = width_mm(f["label"], st["size"], st.get("family", family), st["weight"])
        placer.place_point(lab, f["x"], f["y"], rst["peak"]["size"] / 2, w)
        if lab.status != "placed":  # never over another name
            if lab.bbox in placer.hard:
                placer.hard.remove(lab.bbox)
            if placer.issues and placer.issues[-1].startswith(f"label '{lab.text}'"):
                placer.issues.pop()
            return None
        return lab
    base = rst["range" if f["kind"] == "range" else "desert"]["label"]
    text = (ov.get("text") or f["label"]).replace("\\n", "\n").upper()
    biggest = max(getattr(f["geom"], "geoms", [f["geom"]]), key=lambda g: g.area).simplify(0.2)
    cx, cy = water_anchor(biggest)
    # shapes made once, so the placer's caches hold across sizes and spacings
    along = buffered(biggest, 1.5) if f["kind"] == "range" else biggest
    within = buffered(biggest, 1.0) if f["kind"] == "range" else biggest
    search = min(25.0, math.sqrt(biggest.area))
    sizes = [ov["size"]] if ov.get("size") else [base["size"], round(base["size"] * 0.88, 1), round(base["size"] * 0.76, 1)]
    sp0 = base.get("letter_spacing", 0)
    words = text.split(" ")
    variants = [text] + ([" ".join(words[:k]) + "\n" + " ".join(words[k:]) for k in range(1, len(words))]
                         if len(words) > 1 and "\n" not in text else [])
    # a shape too small for even the smallest name: no need to try every size
    rr = np.asarray(biggest.minimum_rotated_rectangle.exterior.coords)
    longest = max(np.hypot(*(rr[i + 1] - rr[i])) for i in range(len(rr) - 1))
    shortest_name = min(max(width_mm(line, min(sizes), base.get("family", family), base["weight"], round(sp0 * 0.55, 2))
                            for line in v.split("\n"))
                        for v in (variants if f["kind"] == "desert" else [text.replace("\n", " ")]))
    if longest + (3.0 if f["kind"] == "range" else 0.0) < shortest_name:
        return None
    for size in sizes:
        for sp in (sp0, round(sp0 * 0.55, 2)):
            st = dict(base, size=size, letter_spacing=sp)
            one = text.replace("\n", " ")
            w = width_mm(one, size, st.get("family", family), st["weight"], sp)
            if f["kind"] == "range":  # along the range, following its bend
                lab = Label(one, "relief", st)
                placer.place_curved(lab, along, w)
                if lab.status == "placed":
                    return lab
            for v in (variants if f["kind"] == "desert" else [one]):
                wv = max(width_mm(t, size, st.get("family", family), st["weight"], sp) for t in v.split("\n"))
                lab = Label(v, "relief", st)
                placer.place_area(lab, cx, cy, wv, within=within, search_mm=search, n_lines=v.count("\n") + 1,
                                  step=1.5, pad=0.5, margin=0.3, quiet=True, strict=True)
                if lab.status == "placed":
                    return lab
            if f["kind"] == "desert":
                lab = Label(one, "relief", st)
                placer.place_curved(lab, biggest, w)
                if lab.status == "placed":
                    return lab
    return None


def _year_words(year, lang) -> str:
    if year is None:
        return ""
    y = int(year)
    if lang == "ro":
        return f"anul {-y} î.Hr." if y < 0 else f"anul {y}"
    return f"{-y} BC" if y < 0 else f"AD {y}"


def _darken(hex_color: str, amount: float) -> str:
    c = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(v * (1 - amount)):02X}" for v in c)


def _legend_and_notes(m: MapModel, used: list) -> None:
    cfg, style = m.cfg, m.style
    names = cfg.get("legend", {}) or {}
    items = []
    lang = cfg["map"].get("language")
    loose = [p for p in m.places if not p.get("layer")]  # places of the older `places` layer
    ranks = sorted({p["rank"] for p in loose})
    default_names = {1: T(lang, "rank1"), 2: T(lang, "rank2")}
    from . import icons
    for r in ranks:  # dots (places without a symbol), by rank
        if any(p["rank"] == r and not p.get("symbol") for p in loose):
            items.append({"kind": "point", "rank": r, "text": names.get(f"rank{r}", default_names.get(r, f"Rank {r}"))})
    sym_names = names.get("symbols", {}) or {}
    for sym in dict.fromkeys(p["symbol"] for p in loose if p.get("symbol")):
        rank = min(p["rank"] for p in loose if p.get("symbol") == sym)
        items.append({"kind": "symbol", "symbol": sym, "rank": rank, "text": sym_names.get(sym, icons.label(sym, lang))})
    # `points` layers: one line each, named after the layer; a symbol used by only some of a
    # layer's places gets its own line
    for lid, meta in (cfg.get("point_layers") or {}).items():
        mine = [p for p in m.places if p.get("layer") == lid]
        if not mine or meta.get("legend") is False:
            continue
        layer_sym = (meta.get("style") or {}).get("symbol")
        plain = [p for p in mine if not p.get("symbol") or p.get("symbol") == layer_sym]
        ranks = sorted({p["rank"] for p in plain})
        if len(ranks) > 1 and not layer_sym and cfg.get("from_show"):  # capitals drawn larger: a line each
            for rank in ranks:
                mark, _, _ = point_layer_style(style, meta, rank)
                items.append({"kind": "layer_point", "mark": mark, "symbol": None, "rank": rank, "layer": lid,
                              "text": (meta.get("name") or lid) if rank == 1 else T(lang, "rank2_of")})
        elif plain:
            rank = max(p["rank"] for p in plain)
            mark, _, _ = point_layer_style(style, meta, rank)
            items.append({"kind": "layer_point", "mark": mark, "symbol": layer_sym, "rank": rank, "layer": lid,
                          "text": meta.get("name") or lid})
        for sym in dict.fromkeys(p["symbol"] for p in mine if p.get("symbol") and p["symbol"] != layer_sym):
            rank = min(p["rank"] for p in mine if p.get("symbol") == sym)
            mark, _, _ = point_layer_style(style, meta, rank)
            items.append({"kind": "layer_point", "mark": mark, "symbol": sym, "rank": rank, "layer": lid,
                          "text": sym_names.get(sym, icons.label(sym, lang))})
    seen_area_layers = set()
    for a in m.areas:
        meta = (cfg.get("area_layers") or {}).get(a.get("layer"), {})
        if meta.get("legend") is False:
            continue
        if meta.get("legend") == "layer":  # one line for the whole layer (a family of peoples …)
            if a["layer"] in seen_area_layers:
                continue
            seen_area_layers.add(a["layer"])
            mine = [b for b in m.areas if b.get("layer") == a["layer"]]
            outline = a["outline"] if all(b["outline"] == a["outline"] for b in mine) else \
                next((b["outline"] for b in mine if b["outline"] == "solid"), a["outline"])
            items.append({"kind": "area", "area": {**a, "outline": outline}, "text": meta.get("name") or a["label"],
                          "detail": meta.get("detail")})
            continue
        if a.get("outline", "none") != "none" or a.get("fill", "flat") != "flat":
            items.append({"kind": "area", "area": a, "text": a["label"]})
        else:
            items.append({"kind": "fill", "color": a["color"], "opacity": min(1.0, a["opacity"] * 1.6),
                          "text": a["label"]})
    if any(a.get("outline") == "dashed" and a.get("certainty") in ("uncertain", "reconstructed") for a in m.areas) \
            and any(a.get("outline") == "solid" or (a.get("certainty") not in ("uncertain", "reconstructed")
                                                     and a.get("outline") == "dashed") for a in m.areas):
        items.append({"kind": "area_uncertain", "text": names.get("area_uncertain", T(lang, "area_uncertain"))})
    focus = [p for p in m.polities if p["focus"]]
    every = len(focus) <= 12 and (style["polities"].get("colouring") == "stable" or cfg["map"].get("style_reason")
                                  or cfg.get("legend_states") == "all")
    for p in m.polities:  # the coloured states: all of them (12 at most), else those not named on the map
        if p["focus"] and (every or not p.get("labelled")):
            items.append({"kind": "fill", "color": p["color"], "opacity": style["polities"]["fill_opacity"],
                          "text": p["label"]})
    for cert in CERTAINTY_ORDER[::-1]:
        if cert in (m.layers.get("borders") or {}):
            items.append({"kind": "border", "certainty": cert,
                          "text": names.get(f"border_{cert}", names.get("border", T(lang, "border", c=T(lang, cert)))
                                            if len(m.layers["borders"]) == 1 else T(lang, "border", c=T(lang, cert)))})
    seen_routes = set()
    for r in m.routes:
        meta = (cfg.get("line_layers") or {}).get(r.get("layer"))
        if meta:  # a `lines` layer: one legend line, named after the layer
            if r["layer"] in seen_routes or meta.get("legend") is False:
                continue
            seen_routes.add(r["layer"])
            items.append({"kind": "route", "certainty": r["certainty"], "color": r.get("color"), "look": r["look"],
                          "text": meta.get("name") or r["label"] or T(lang, "route_default")})
            continue
        key = (r["label"] or r["file"], r["certainty"])
        if key not in seen_routes:
            seen_routes.add(key)
            items.append({"kind": "route", "certainty": r["certainty"], "color": r.get("color"),
                          "text": T(lang, "route", label=r["label"] or T(lang, "route_default"),
                                    c=T(lang, r["certainty"]))})
    if m.polities:
        br = m.layers.get("borders_river")
        if br is not None and not br.is_empty:
            items.append({"kind": "river_border", "text": names.get("river_border", T(lang, "river_border"))})
    if m.rivers:
        items.append({"kind": "river", "text": names.get("river", T(lang, "river"))})
    if m.layers.get("lakes") is not None and not m.layers["lakes"].is_empty:
        items.append({"kind": "fill", "color": style["lakes"]["fill"] if style.get("lakes") else style["sea"]["fill"],
                      "text": names.get("lake", T(lang, "lake"))})
    if m.layers.get("hypsometric_png"):
        items.append({"kind": "heights", "ramp": (style.get("hillshade") or {}).get("hypsometric") or [],
                      "text": names.get("heights", T(lang, "heights"))})
    elif m.layers.get("hillshade_png"):
        items.append({"kind": "relief", "text": names.get("relief", T(lang, "relief"))})
    if any(f["kind"] == "desert" for f in m.relief) and any(l.kind == "relief" and l.status == "placed"
                                                            for l in m.labels):
        items.append({"kind": "desert_name", "text": names.get("desert", T(lang, "desert"))})
    if any(f["kind"] == "range" for f in m.relief) and relief_style(style)["range"].get("band_opacity", 0) > 0:
        items.append({"kind": "range", "text": names.get("range", T(lang, "range"))})
    if any(f["kind"] == "peak" for f in m.relief):
        items.append({"kind": "peak", "text": names.get("peak", T(lang, "peak"))})
    if getattr(m, "inset_boxes", None):
        items.append({"kind": "inset_box", "text": names.get("inset", T(lang, "inset_legend"))})
    if "shoreline_modelled" in m.layers:
        items.append({"kind": "fill", "color": style["sea"]["fill"], "text": T(lang, "sea_today")})
        items.append({"kind": "fill", "color": style["sea"]["ancient_fill"],
                      "text": names.get("shoreline", T(lang, "sea_model"))})
        items.append({"kind": "shoreline", "text": T(lang, "shore_model")})
    m.legend = items

    notes = []
    sea_cfg = (cfg.get("layers", {}) or {}).get("ancient_sea", {}) or {}
    if sea_cfg.get("method") == "bathtub":
        notes.append(T(lang, "note_shore", off=float(sea_cfg["sea_level_offset_m"])))
    pc = (cfg.get("layers") or {}).get("polities") or {}
    if m.polities and pc.get("source"):
        own = T(lang, "note_own_borders") if any(p.get("cite") for p in m.polities) else ""
        notes.append(T(lang, "note_borders", title=packs.load_sources()[pc["source"]]["title"].split(":")[0],
                       file=pc["file"].split(".")[0] if pc.get("file") else _year_words(pc.get("year"), lang),
                       own=own))
    if len(m.layers.get("borders") or {}) > 1:
        notes.append(T(lang, "note_styles"))
    if m.polities:
        br = m.layers.get("borders_river")
        if pc.get("snap_to_rivers_km") and br is not None and not br.is_empty:
            notes.append(T(lang, "note_snap", km=pc["snap_to_rivers_km"]))
    cites = {}
    kind_of = {x["file"]: x.get("kind") for x in cfg.get("imports", []) or []}
    for i in m.imports:
        kind = i.get("kind") or kind_of.get(i["file"])
        cites.setdefault(i["cite"], set()).add({"polities": "kind_borders", "routes": "kind_routes",
                                                "water": "kind_water"}.get(kind, "kind_data"))
    for cite, kinds in ({} if cfg.get("cite_notes") is False else cites).items():
        words = T(lang, "and").join(T(lang, k) for k in sorted(kinds))
        notes.append(T(lang, "note_cite", kinds=words[:1].upper() + words[1:], cite=cite))
    if any(p.get("source") == "natural_earth" for p in m.places):
        notes.append(T(lang, "note_towns"))
    m.notes = notes + list(cfg.get("notes", []) or [])


# --------------------------------------------------------------------------- SVG renderer

def _dash(d):
    return " ".join(map(fmt, d)) if d else None


def render_svg(m: MapModel, map_only: bool = False, coords: str = "none") -> str:
    """The whole page, or with `map_only` just the map frame (no title, legend or notes);
    `coords`: "inside" puts the graticule labels inside the frame, "none" leaves them off."""
    style, family, frame = m.style, m.family, m.frame
    pw, ph = m.page
    fx, fy, fw, fh = frame.x, frame.y, frame.w, frame.h
    ls = style["labels"]
    svg = Svg(pw, ph, m.cfg["map"]["title"])
    svg.clip_rect("map-frame", fx, fy, fw, fh)
    pg = style["page"]
    if not getattr(m, "is_inset", False):
        svg.layer("page", "Page")
        svg.rect(0, 0, pw, ph, fill=pg["background"])
        svg.end()

    modelled = "shoreline_modelled" in m.layers
    svg.layer("sea", "Sea", clip="map-frame")
    if modelled:
        svg.group("sea-ancient", inkscape__label="Sea (modelled extent)")
        svg.rect(fx, fy, fw, fh, fill=style["sea"]["ancient_fill"])
        svg.end()
        svg.group("sea-modern", inkscape__label="Sea today")
        svg.path(m.layers["sea_today"], fill=style["sea"]["fill"], fill_rule="evenodd")
        svg.end()
    else:
        svg.rect(fx, fy, fw, fh, fill=style["sea"]["fill"])
    svg.end()
    cs = style.get("coast")
    coast = m.layers["coast"]
    shade_coast = m.layers["coast_shade"]
    if cs:
        # soft shading in the water along every shore: wide strokes, half hidden under land
        svg.layer("coast-shading", "Coast shading", clip="map-frame")
        for w, op in cs.get("shading", []):
            svg.path(shade_coast, fill="none", stroke=cs["shade_color"], stroke_width=w, stroke_opacity=op,
                     stroke_linejoin="round")
        if m.layers.get("lakes") is not None:
            for w, op in cs.get("shading", []):
                svg.path(m.layers["lakes"].boundary, fill="none", stroke=cs["shade_color"], stroke_width=w * 0.6,
                         stroke_opacity=op, stroke_linejoin="round")
        svg.end()
    svg.layer("land", "Land", clip="map-frame")
    svg.path(m.layers["land"], fill=style["land"]["fill"], fill_rule="evenodd")
    svg.end()

    if m.layers.get("hypsometric_png"):
        import base64
        data = base64.b64encode(Path(m.layers["hypsometric_png"]).read_bytes()).decode()
        svg.layer("hypsometric", "Height colours", clip="map-frame")
        svg.add(f'<image x="{fmt(fx)}" y="{fmt(fy)}" width="{fmt(fw)}" height="{fmt(fh)}" '
                f'preserveAspectRatio="none" href="data:image/png;base64,{data}" '
                f'xlink:href="data:image/png;base64,{data}"/>')
        svg.end()

    if m.polities:
        ps = style["polities"]
        svg.layer("polities", "Polities", clip="map-frame")
        for p in m.polities:
            svg.path(p["geom"], fill=p["color"], fill_opacity=ps["fill_opacity"], fill_rule="evenodd",
                     id=f"polity-{_slug(p['name'])}", inkscape__label=p["label"])
        svg.end()

    if m.areas:
        svg.layer("areas", "Areas", clip="map-frame")
        for a in m.areas:
            svg.group(f"area-{_slug(a['label'])}", inkscape__label=a["label"])
            _draw_area(svg, a)
            svg.end()
        svg.end()

    if m.layers.get("hillshade_png"):
        import base64
        data = base64.b64encode(Path(m.layers["hillshade_png"]).read_bytes()).decode()
        svg.layer("hillshade", "Hillshade", clip="map-frame")
        svg.add(f'<image x="{fmt(fx)}" y="{fmt(fy)}" width="{fmt(fw)}" height="{fmt(fh)}" '
                f'preserveAspectRatio="none" href="data:image/png;base64,{data}" '
                f'xlink:href="data:image/png;base64,{data}"/>')
        svg.end()

    rst = relief_style(style)
    ranges = [f for f in m.relief if f["kind"] == "range"]
    if ranges:
        svg.layer("mountains", "Mountain ranges", clip="map-frame")
        for f in ranges:
            svg.group(f"range-{_slug(f['id'])}", inkscape__label=f["label"])
            for ring in _relief_band(f["geom"], rst["range"]):
                svg.path(ring, fill=rst["range"]["band"], fill_opacity=rst["range"]["band_opacity"], stroke="none")
            svg.end()
        svg.end()

    gr = style["graticule"]
    svg.layer("graticule", "Graticule", clip="map-frame")
    for ln in m.grat:
        svg.path(ln, fill="none", stroke=gr["stroke"], stroke_opacity=gr["opacity"], stroke_width=gr["width"])
    svg.end()

    if m.layers.get("lakes") is not None:
        svg.layer("lakes", "Lakes", clip="map-frame")
        svg.path(m.layers["lakes"], fill=style["sea"]["fill"], fill_rule="evenodd")
        svg.end()

    if cs:
        svg.layer("coastline", "Coastline", clip="map-frame")
        svg.path(coast, fill="none", stroke=cs["line"], stroke_width=cs["line_width"], stroke_linejoin="round")
        svg.end()

    if m.layers.get("borders"):
        bs = style["polities"]["border"]
        svg.layer("borders", "Borders", clip="map-frame")
        for cert, geom in m.layers["borders"].items():
            svg.path(geom, fill="none", stroke=bs["stroke"], stroke_width=bs["width"],
                     stroke_dasharray=_dash(CERTAINTY_DASH[cert]), stroke_linejoin="round", stroke_linecap="butt",
                     inkscape__label=f"Borders ({cert})")
        svg.end()
    if modelled:
        ac = style["ancient_shoreline"]
        svg.layer("coastlines", "Shoreline (modelled)", clip="map-frame")
        svg.path(m.layers["shoreline_modelled"], fill="none", stroke=ac["stroke"], stroke_width=ac["width"],
                 stroke_dasharray=_dash(ac["dash"]), stroke_linecap="butt")
        svg.end()

    rv = style["rivers"]
    svg.layer("rivers", "Rivers (modern courses)", clip="map-frame")
    for name, g, major, _ in sorted(m.rivers, key=lambda r: r[2]):
        svg.path(g, fill="none", stroke=rv["stroke"],
                 stroke_width=m.river_width or (rv["width_major"] if major else rv["width_minor"]),
                 stroke_linecap="round", stroke_linejoin="round", inkscape__label=name or None)
    svg.end()

    br = m.layers.get("borders_river")
    if br is not None and not br.is_empty:
        rb = style["polities"]["river_border"]
        svg.layer("borders-river", "Borders along rivers", clip="map-frame")
        svg.path(br, fill="none", stroke=rb["stroke"], stroke_width=rb["dot"], stroke_linecap="round",
                 stroke_dasharray=f"0 {fmt(rb['spacing'])}")
        svg.end()

    # routes over rivers and borders, under the places and every name
    if m.routes:
        rs = style["routes"]
        svg.layer("routes", "Routes", clip="map-frame")
        for r in m.routes:
            lk = r.get("look") or {"width": rs["width"], "casing": rs.get("casing"),
                                   "casing_width": rs.get("casing_width", 0.35),
                                   "casing_opacity": rs.get("casing_opacity", 0.8), "opacity": rs.get("opacity", 1)}
            if lk.get("casing"):  # a pale halo so the route reads over any fill
                svg.path(r["geom"], fill="none", stroke=lk["casing"], stroke_width=lk["width"] + 2 * lk["casing_width"],
                         stroke_opacity=lk["casing_opacity"], stroke_linecap="round", stroke_linejoin="round")
            kind, size, gap = line_pattern(r.get("look"), r["certainty"], lk["width"])
            dash = f"0 {fmt(gap)}" if kind == "dotted" else (f"{fmt(size)} {fmt(gap)}" if kind == "dashed" else None)
            color = r.get("color") or rs["stroke"]
            svg.path(r["geom"], fill="none", stroke=color, stroke_width=lk["width"],
                     stroke_opacity=lk["opacity"], stroke_dasharray=dash,
                     stroke_linecap="round", stroke_linejoin="round", inkscape__label=str(r["name"]))
            for ax, ay, ang in r.get("arrows") or []:
                arrow = arrow_polygon(ax, ay, ang, lk["width"])
                if lk.get("casing"):
                    svg.path(arrow, fill=lk["casing"], stroke=lk["casing"], stroke_width=lk["casing_width"] * 1.2,
                             stroke_opacity=lk["casing_opacity"], stroke_linejoin="round")
                svg.path(arrow, fill=color, fill_opacity=lk["opacity"], stroke="none")
        svg.end()

    if getattr(m, "inset_boxes", None):
        svg.layer("inset-boxes", "Areas shown in detail", clip="map-frame")
        for ib in m.inset_boxes:
            svg.path(ib.boundary, fill="none", stroke=INSET_BOX["stroke"], stroke_width=INSET_BOX["width"],
                     stroke_linejoin="round")
        svg.end()

    peaks = [f for f in m.relief if f["kind"] == "peak"]
    if peaks:
        svg.layer("peaks", "Peaks", clip="map-frame")
        for f in peaks:
            svg.path(_peak_mark(f["x"], f["y"], rst["peak"]["size"]), fill=rst["peak"]["mark"], stroke="#FFFFFF",
                     stroke_width=0.15, inkscape__label=f["label"])
        svg.end()

    svg.layer("places", "Places")
    for pl in sorted(m.places, key=lambda p: -p["rank"]):
        _place_mark(svg, style, pl, pl["x"], pl["y"], id=f"place-{pl['pleiades'] or _slug(pl['label'])}",
                    inkscape__label=f"{pl['label']} ({'Pleiades ' + str(pl['pleiades']) if pl['pleiades'] else pl['title']})")
    svg.end()

    halo = (ls["halo"], ls["halo_width"])
    svg.layer("labels", "Labels")
    for kind, lid, lname in [("relief", "labels-relief", "Mountain and desert labels"),
                             ("polity", "labels-polities", "Polity labels"), ("region", "labels-regions", "Region labels"),
                             ("water", "labels-water", "Water labels"), ("river", "labels-rivers", "River labels"),
                             ("point", "labels-places", "Place labels")]:
        svg.group(lid, inkscape__label=lname)
        for lab in m.labels:
            if lab.kind != kind or lab.status in ("hidden", "dropped"):
                continue
            if kind == "river":
                svg.text_on_path(f"river-path-{_slug(lab.text)}", lab.path, lab.text, lab.style, family, halo=halo)
            elif kind == "relief" and lab.path is not None:
                svg.text_on_path(f"relief-path-{_slug(lab.text)}", lab.path, lab.text, lab.style, family,
                                 halo=(style["land"]["fill"], 0.5))
            elif kind == "relief" and lab.position in ("right", "left", "top-right", "top-left", "bottom-right",
                                                       "bottom-left", "top", "bottom"):
                svg.text(lab.x, lab.y, lab.text, lab.style, family, anchor=lab.anchor, halo=halo)
            elif kind == "relief":
                svg.text(lab.x, lab.y, lab.text, lab.style, family, anchor="middle", halo=(style["land"]["fill"], 0.5))
            elif kind == "polity" and lab.path is not None:  # a name that follows the shape of its state
                svg.text_on_path(f"polity-path-{_slug(lab.text)}", lab.path, lab.text, lab.style, family)
            elif kind == "region" and getattr(lab, "leader", None) is not None:
                svg.path(lab.leader, fill="none", stroke=lab.style["color"], stroke_width=0.18,
                         stroke_opacity=0.9, stroke_linecap="round")
                end = lab.leader.coords[-1]
                svg.circle(end[0], end[1], 0.22, fill=lab.style["color"])
                svg.text(lab.x, lab.y, lab.text, lab.style, family, anchor="middle", halo=halo)
            elif kind in ("water", "polity"):
                svg.text(lab.x, lab.y, lab.text, lab.style, family, anchor="middle")
            else:
                svg.text(lab.x, lab.y, lab.text, lab.style, family, anchor=lab.anchor, halo=halo,
                         text_id=f"label-{_slug(lab.text)}")
                if lab.alt:
                    svg.text(lab.x, lab.y + lab.alt_style["size"] * PT * 1.15, lab.alt, lab.alt_style, family,
                             anchor=lab.anchor, halo=halo, text_id=f"label-{_slug(lab.text)}-alt")
        svg.end()
    svg.end()

    svg.layer("frame", "Frame and graticule labels")
    if not map_only:
        svg.rect(fx, fy, fw, fh, fill="none", stroke=pg["frame"], stroke_width=pg["frame_width"])
        if pg.get("neatline") == "double":  # a second, finer line just outside, as on old atlas plates
            gap = float(pg.get("neatline_gap", 1.2))
            svg.rect(fx - gap, fy - gap, fw + 2 * gap, fh + 2 * gap, fill="none", stroke=pg["frame"],
                     stroke_width=pg["frame_width"] * 0.5)
    tick_style = {"size": gr["label_size"], "weight": "regular", "color": gr["label_color"]}

    def deg(v, kind):
        return f"{abs(v)}°{('E' if v >= 0 else 'W') if kind == 'lon' else ('N' if v >= 0 else 'S')}"
    for kind, val, (x, y) in m.ticks:
        if map_only and coords != "inside":
            break
        inside = map_only
        if kind == "lon" and fx + 4 < x < fx + fw - 4:
            svg.text(x, fy + fh - 1.6 if inside else fy + fh + 3.4, deg(val, kind), tick_style, family, anchor="middle",
                     halo=(style["land"]["fill"], 0.5) if inside else None)
        if kind == "lat" and fy + 4 < y < fy + fh - 4:
            svg.text(fx + 1.4 if inside else fx - 1.2, y + 0.7, deg(val, kind), tick_style, family,
                     anchor="start" if inside else "end", halo=(style["land"]["fill"], 0.5) if inside else None)
    svg.end()

    if map_only:
        svg.viewbox = (fx, fy, fw, fh)
        return svg.render()
    _panel(svg, m)
    return svg.render()


INSET_SHARE = 0.6  # an area this much inside an inset is named there; otherwise on the main map
INSET_BOX = {"stroke": "#4A4A4A", "width": 0.3}
AREA_DASH = {"solid": None, "dashed": "1.6 0.9", "dotted": "0 0.75"}


def _draw_area(svg: Svg, a: dict, geom=None) -> None:
    """One area: its fill (flat or fading), its texture (hatch, dots) and its outline.
    `geom` draws the same look in another shape (a legend swatch)."""
    b = dict(a, geom=geom) if geom is not None else a
    for g, op in area_rings(b):
        svg.path(g, fill=a["color"], fill_opacity=op, fill_rule="evenodd", stroke="none")
    tex = area_texture(b, spacing=0.9 if geom is not None else 1.1)
    ink = _darken(a["color"], 0.3)
    if tex is not None and not tex.is_empty:
        if a["fill"] == "hatch":
            svg.path(tex, fill="none", stroke=ink, stroke_width=0.14, stroke_opacity=0.55)
        else:
            svg.path(tex, fill=ink, fill_opacity=0.55, stroke="none")
    if a.get("edge") == "line":
        svg.path(b["geom"].boundary, fill="none", stroke=_darken(a["color"], 0.35), stroke_width=0.3,
                 stroke_dasharray="1.2 0.8")
    if a.get("outline", "none") != "none":
        w = a.get("outline_width", 0.25)
        dash = AREA_DASH[a["outline"]]
        if a["outline"] == "dotted":
            w *= 1.5
        svg.path(b["geom"].boundary, fill="none", stroke=ink, stroke_width=w, stroke_opacity=0.85,
                 stroke_dasharray=dash, stroke_linecap="round" if a["outline"] == "dotted" else "butt",
                 stroke_linejoin="round")


def _peak_mark(x: float, y: float, size: float):
    from shapely.geometry import Polygon
    h = size * 0.87
    return Polygon([(x - size / 2, y + h / 3), (x + size / 2, y + h / 3), (x, y - 2 * h / 3)])


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower().replace("\n", " ")).strip("-")


def _shade_coast(land, cs):
    """Shore line to shade: every land part except islands too small to carry shading."""
    if not cs:
        return None
    min_a = float(cs.get("min_island_mm2", 0))
    parts = [g for g in getattr(land, "geoms", [land]) if g.area >= min_a]
    return unary_union([g.boundary for g in parts]) if parts else land.boundary


def place_radius(style: dict, pl: dict) -> float:
    """How far a place's mark reaches from its point (dot radius, or half the icon)."""
    st = pl.get("mark") or style["places"][f"rank{pl['rank']}"]
    if pl.get("symbol"):
        return st.get("symbol_size", 4.0 if pl["rank"] == 1 else 3.2) / 2
    return st["radius"]


def _icon_def(svg: Svg, symbol: str, halo: str) -> str:
    """<symbol> for an icon, defined once per SVG; drawn with <use> in any colour."""
    from . import icons
    sid = f"icon-{symbol}"
    if not getattr(svg, "_icons", None):
        svg._icons = set()
    if sid not in svg._icons:
        inner = icons.shapes(symbol)
        svg.defs.append(f'<symbol id="{sid}" viewBox="-1.5 -1.5 18 18"><g fill="none" stroke="{halo}" '
                        f'stroke-width="2.4" stroke-linejoin="round">{inner}</g><g>{inner}</g></symbol>')
        svg._icons.add(sid)
    return sid


def _place_mark(svg: Svg, style: dict, pl: dict, x: float, y: float, **kw) -> None:
    st = pl.get("mark") or style["places"][f"rank{pl['rank']}"]
    if pl.get("symbol"):
        size = st.get("symbol_size", 4.0 if pl["rank"] == 1 else 3.2) * 18 / 15
        sid = _icon_def(svg, pl["symbol"], style["labels"].get("halo", "#FFFFFF"))
        from .svg import attrs as _attrs
        attrs_ = _attrs(**kw)
        svg.add(f'<use href="#{sid}" xlink:href="#{sid}" x="{fmt(x - size / 2)}" y="{fmt(y - size / 2)}" '
                f'width="{fmt(size)}" height="{fmt(size)}" fill="{st["fill"]}" {attrs_}/>')
    else:
        _place_symbol(svg, x, y, st, **kw)


def _place_symbol(svg: Svg, x, y, sym: dict, **kw) -> None:
    """dot: a filled circle. ring: an outlined circle with a dot inside (capital convention)."""
    shape = sym.get("shape", "dot")
    if shape == "ring":
        svg.group(kw.pop("id", None), **kw)
        svg.circle(x, y, sym["radius"], fill=sym.get("ring_fill", "#FFFFFF"), stroke=sym["fill"],
                   stroke_width=sym.get("ring_width", 0.35))
        svg.circle(x, y, sym["radius"] * 0.45, fill=sym["fill"])
        svg.end()
    elif shape in ("square", "diamond", "triangle"):
        r = sym["radius"]
        if shape == "square":
            pts = [(x - r * 0.88, y - r * 0.88), (x + r * 0.88, y - r * 0.88), (x + r * 0.88, y + r * 0.88),
                   (x - r * 0.88, y + r * 0.88)]
        elif shape == "diamond":
            pts = [(x, y - r * 1.15), (x + r * 1.15, y), (x, y + r * 1.15), (x - r * 1.15, y)]
        else:
            pts = [(x, y - r * 1.2), (x + r * 1.1, y + r * 0.75), (x - r * 1.1, y + r * 0.75)]
        from shapely.geometry import Polygon as _Poly
        svg.path(_Poly(pts), fill=sym["fill"], stroke=sym.get("stroke", "#FFFFFF"),
                 stroke_width=sym.get("stroke_width", 0.3), stroke_linejoin="round", **kw)
    else:
        svg.circle(x, y, sym["radius"], fill=sym["fill"], stroke=sym["stroke"], stroke_width=sym["stroke_width"], **kw)


def _legend_item(svg: Svg, m: MapModel, item: dict, x0: float, y: float, body: dict) -> None:
    style, family = m.style, m.family
    tx = x0 + 10
    k = item["kind"]
    if k == "layer_point":
        _place_mark(svg, style, {"rank": item["rank"], "symbol": item.get("symbol"), "mark": item["mark"]},
                    x0 + 3.5, y - 1.1)
    elif k == "symbol":
        _place_mark(svg, style, {"rank": item["rank"], "symbol": item["symbol"]}, x0 + 3.5, y - 1.1)
    elif k == "point":
        _place_symbol(svg, x0 + 3.5, y - 1.1, style["places"][f"rank{item['rank']}"])
    elif k == "fill":
        svg.rect(x0, y - 3.2, 7, 4.2, fill=item["color"], fill_opacity=item.get("opacity"))
    elif k == "area":
        a = item["area"]
        _draw_area(svg, {**a, "edge": "none", "opacity": min(1.0, a["opacity"] * 1.3)}, geom=box(x0, y - 3.2, x0 + 7, y + 1.0))
    elif k == "heights":  # the height colours as a small bar, with the heights under it
        ramp = [r for r in item["ramp"] if r[0] <= 3000] or item["ramp"]
        cw = 7.0 / max(1, len(ramp))
        for i, (h, col) in enumerate(ramp):
            svg.rect(x0 + i * cw, y - 3.2, cw + 0.05, 3.0, fill=col)
        small = dict(m.style["panel"]["note"], size=4.2)
        svg.text(x0, y + 1.6, "0", small, family)
        svg.text(x0 + 7, y + 1.6, f"{int(ramp[-1][0])} m", small, family, anchor="end")
    elif k == "relief":
        hs = (style.get("hillshade") or {}).get("color", "#3C3832")
        svg.rect(x0, y - 3.2, 7, 4.2, fill=style["land"]["fill"])
        svg.path(box(x0 + 3.5, y - 3.2, x0 + 7, y + 1.0), fill=hs, fill_opacity=0.25)
    elif k == "desert_name":
        st = dict(relief_style(style)["desert"]["label"], size=5.0, letter_spacing=0.6)
        svg.text(x0 + 3.5, y - 0.4, "AaA", st, family, anchor="middle")
    elif k == "range":
        rs = relief_style(style)["range"]
        for j, (w, h) in enumerate(((7, 4.2), (5.4, 2.8), (3.8, 1.6))):
            svg.rect(x0 + (7 - w) / 2, y - 3.2 + (4.2 - h) / 2, w, h, rx=fmt(h / 2), fill=rs["band"],
                     fill_opacity=rs["band_opacity"] * 1.6)
    elif k == "peak":
        rs = relief_style(style)["peak"]
        svg.path(_peak_mark(x0 + 3.5, y - 1.1, rs["size"] * 1.3), fill=rs["mark"], stroke="none")
    elif k == "inset_box":
        svg.rect(x0 + 0.5, y - 3.0, 6, 3.8, fill="none", stroke=INSET_BOX["stroke"], stroke_width=INSET_BOX["width"])
    elif k == "area_uncertain":
        svg.rect(x0, y - 3.2, 7, 4.2, fill="none", stroke="#6A6A6A", stroke_width=0.25,
                 stroke_dasharray=AREA_DASH["dashed"])
    elif k == "border":
        bs = style["polities"]["border"]
        svg.line(x0, y - 1.1, x0 + 7, y - 1.1, stroke=bs["stroke"], stroke_width=bs["width"],
                 stroke_dasharray=_dash(CERTAINTY_DASH[item["certainty"]]))
    elif k == "route":
        rs = style["routes"]
        lk = item.get("look") or {"width": rs["width"], "casing": rs.get("casing"),
                                  "casing_width": rs.get("casing_width", 0.35)}
        kind, size, gap = line_pattern(item.get("look"), item["certainty"], lk["width"])
        dash = f"0 {fmt(gap)}" if kind == "dotted" else (f"{fmt(size)} {fmt(gap)}" if kind == "dashed" else None)
        color = item.get("color") or rs["stroke"]
        if lk.get("casing"):
            svg.line(x0, y - 1.1, x0 + 7, y - 1.1, stroke=lk["casing"], stroke_width=lk["width"] + 2 * lk["casing_width"],
                     stroke_linecap="round")
        svg.line(x0, y - 1.1, x0 + (6 if lk.get("arrows") else 7), y - 1.1, stroke=color, stroke_width=lk["width"],
                 stroke_dasharray=dash, stroke_linecap="round")
        if lk.get("arrows"):
            svg.path(arrow_polygon(x0 + 7.6, y - 1.1, 0, min(lk["width"], 0.9)), fill=color, stroke="none")
    elif k == "river_border":
        rv, rb = style["rivers"], style["polities"]["river_border"]
        svg.line(x0, y - 1.1, x0 + 7, y - 1.1, stroke=rv["stroke"], stroke_width=m.river_width or rv["width_major"])
        svg.line(x0 + 0.5, y - 1.1, x0 + 7, y - 1.1, stroke=rb["stroke"], stroke_width=rb["dot"],
                 stroke_linecap="round", stroke_dasharray=f"0 {fmt(rb['spacing'])}")
    elif k == "river":
        rv = style["rivers"]
        svg.path(LineString([(x0, y - 0.6), (x0 + 2.3, y - 1.8), (x0 + 4.7, y - 0.6), (x0 + 7, y - 1.6)]),
                 fill="none", stroke=rv["stroke"], stroke_width=m.river_width or rv["width_major"], stroke_linecap="round",
                 stroke_linejoin="round")
    elif k == "shoreline":
        ac = style["ancient_shoreline"]
        svg.rect(x0, y - 3.2, 7, 4.2, fill=style["sea"]["ancient_fill"])
        svg.line(x0, y - 3.2, x0 + 7, y - 3.2, stroke=ac["stroke"], stroke_width=ac["width"], stroke_dasharray=_dash(ac["dash"]))
    svg.text(tx, y, item["text"], body, family)


def _scale_bar(svg: Svg, m: MapModel, x0: float, y: float, max_w: float, label: str | None = None) -> None:
    pn = m.style["panel"]
    if label:
        svg.text(x0, y - 2.6, label, dict(pn["note"], color=pn["body"]["color"]), m.family)
    km_per_mm = m.frame.km_per_mm()
    nice = max(n for n in (10, 20, 25, 50, 100, 200, 250, 500, 1000) if n / km_per_mm <= max_w)
    seg = nice / km_per_mm
    ink = pn["body"]["color"]
    for i in range(4):
        svg.rect(x0 + i * seg / 4, y - 1.5, seg / 4, 1.3, fill=ink if i % 2 == 0 else "#FFFFFF",
                 stroke=ink, stroke_width=0.2)
    small = dict(pn["note"], color=ink)
    for i, v in enumerate((0, nice / 2, nice)):
        svg.text(x0 + seg * i / 2, y + 3.2, f"{v:g}" + (" km" if i == 2 else ""), small, m.family, anchor="middle")


def _source_lines(m: MapModel) -> list[str]:
    meta = packs.load_sources()
    data = "; ".join(meta[s].get("credit") or f"{meta[s]['title'].split(':')[0]} ({meta[s]['license']})"
                     for s in m.sources)
    scale = round(1 / m.frame.mm_per_m * 1000, -3 if m.frame.mm_per_m * 1000 > 1e-6 else 0)
    lang = m.cfg["map"].get("language")
    return [T(lang, "src_projection", name=projection_name(m.proj_name, lang), scale=number(scale, lang),
              page=m.cfg["map"].get("page", "A4_landscape").split("_")[0]),
            T(lang, "src_data", data=data), T(lang, "src_made", v=__version__)]


def _panel(svg: Svg, m: MapModel) -> None:
    pn = m.style["panel"]
    family = pn.get("family", m.family)
    pw, ph = m.page
    note = pn["note"]
    nl = note["size"] * PT * 1.45
    svg.layer("panel", "Title, legend and notes")
    box = pn.get("box")
    if box:  # a framed block for the title, legend and notes
        pad = float(box.get("padding", 3.5))  # the box sits around the text, in the page margin
        if m.layout == "side":
            bx, by = pw - MARGIN - panel_width(m.cfg) - pad, MARGIN - pad
            bw, bh = panel_width(m.cfg) + 2 * pad, ph - 2 * MARGIN + 2 * pad
        else:
            fr = m.frame
            top = fr.y + fr.h + 5.5
            bx, by, bw, bh = MARGIN - pad, top, pw - 2 * MARGIN + 2 * pad, ph - MARGIN + pad - top
        svg.rect(bx, by, bw, bh, fill=box.get("fill", "none"), stroke=box.get("stroke", "none"),
                 stroke_width=box.get("width", 0.25), rx=fmt(box.get("radius", 0)))

    def heading(text, x, y):
        svg.text(x, y, text.upper(), pn["heading"], family)
        return y + 5.2

    def paragraph(text, x, y, w, st=None):
        st = st or dict(note, color=pn["body"]["color"])
        for line in wrap(text, w, st["size"], family, "regular"):
            svg.text(x, y, line, st, family)
            y += st["size"] * PT * 1.45
        return y + 1.6

    def title_block(x, y, w, size=None):
        ts = dict(pn["title"], size=size or pn["title"]["size"])
        y += ts["size"] * PT * 0.8
        title = m.cfg["map"]["title"].upper() if ts.get("uppercase") else m.cfg["map"]["title"]
        for line in wrap(title, w, ts["size"], ts.get("family", family), ts.get("weight", "semibold")):
            svg.text(x, y, line, ts, family)
            y += ts["size"] * PT * 1.15
        y += 0.5
        for line in wrap(m.cfg["map"].get("subtitle", ""), w, pn["subtitle"]["size"], family, "regular"):
            svg.text(x, y, line, pn["subtitle"], family)
            y += pn["subtitle"]["size"] * PT * 1.4
        return y

    if m.layout == "side":
        w = panel_width(m.cfg)
        x0 = pw - MARGIN - w
        y = title_block(x0, MARGIN, w) + 4
        svg.line(x0, y, x0 + w, y, stroke=pn["rule"], stroke_width=0.25)
        y = heading(T(m.cfg["map"].get("language"), "legend"), x0, y + 7)
        # one column if the legend leaves room for the scale, notes and sources; else two, smaller
        st = dict(note, color=pn["body"]["color"])
        notes_h = sum(len(wrap(t, w, st["size"], family, "regular")) * st["size"] * PT * 1.45 + 1.6 for t in m.notes)
        src_h = len([l for s_ in _source_lines(m) for l in wrap(s_, w, note["size"], family, "regular")]) * nl + 5
        room = ph - MARGIN - y - (3 + 5.2 + 11 + 5.2) - notes_h - src_h
        ncol, step, body = 1, 6.0, pn["body"]
        if len(m.legend) * step > room:
            ncol, step, body = 2, 5.2, dict(pn["body"], size=pn["body"]["size"] * 0.9)
        col_w = w / ncol
        rows = math.ceil(len(m.legend) / ncol)
        line_h = body["size"] * PT * 1.3
        y_end = y
        for c in range(ncol):
            yy = y
            for item in m.legend[c * rows:(c + 1) * rows]:
                lines = wrap(item["text"], col_w - 11, body["size"], family, "regular") if ncol > 1 else [item["text"]]
                _legend_item(svg, m, {**item, "text": lines[0]}, x0 + c * col_w, yy, body)
                for extra in lines[1:]:
                    yy += line_h
                    svg.text(x0 + c * col_w + 10, yy, extra, body, family)
                yy += step
            y_end = max(y_end, yy)
        y = y_end
        y = heading(T(m.cfg["map"].get("language"), "scale"), x0, y + 3)
        _scale_bar(svg, m, x0, y, w * 0.75)
        y = heading(T(m.cfg["map"].get("language"), "about"), x0, y + 11)
        for para in m.notes:
            y = paragraph(para, x0, y, w)
        lines = [l for s in _source_lines(m) for l in wrap(s, w, note["size"], family, "regular")]
        yb = ph - MARGIN - (len(lines) - 1) * nl
        svg.line(x0, yb - 5, x0 + w, yb - 5, stroke=pn["rule"], stroke_width=0.25)
        for line in lines:
            svg.text(x0, yb, line, note, family)
            yb += nl
    elif m.cfg["map"].get("band"):
        _band_panel(svg, m, heading, paragraph, title_block)
    else:  # band under the map: title | legend (2 columns) | scale, notes, sources
        top = m.frame.y + m.frame.h + 9
        inner = pw - 2 * MARGIN  # three columns that scale with the page (portrait or landscape)
        c1, c1w = MARGIN, inner * 0.28
        c2, c2w = MARGIN + inner * 0.31, inner * 0.33
        c3, c3w = MARGIN + inner * 0.67, inner * 0.33
        title_block(c1, top - 2, c1w, size=pn["title"]["size"] * 0.8)
        y = heading(T(m.cfg["map"].get("language"), "legend"), c2, top + 2)
        room = ph - MARGIN - y + 2  # height left under the heading
        # as few columns as fit the height, then a smaller type, then a wider legend (the notes give
        # up some room) with a fourth column; long entries wrap inside their column
        tries = [(shrink, 0.0) for shrink in (0.95, 0.86, 0.78)] + [(0.82, 0.09), (0.78, 0.12)]
        for shrink, more in tries:
            bsize = pn["body"]["size"] * shrink
            body = dict(pn["body"], size=bsize)
            line_h = bsize * PT * 1.3
            step = 5.6 * shrink / 0.95
            c2w, c3, c3w = inner * (0.33 + more), MARGIN + inner * (0.67 + more), inner * (0.33 - more)
            for ncol in ((1, 2, 3) if not more else (3, 4)):
                col_w = c2w / ncol
                wrapped = [wrap(it["text"], col_w - 11, bsize, family, "regular") for it in m.legend]
                heights = [step + (len(w) - 1) * line_h for w in wrapped]
                cols, h = [[]], 0.0
                for i, hh in enumerate(heights):
                    if h + hh > room and cols[-1]:
                        cols.append([])
                        h = 0.0
                    cols[-1].append(i)
                    h += hh
                if len(cols) <= ncol:
                    break
            if len(cols) <= ncol:
                break
        if len(cols) > ncol:
            m.warnings.append("The legend is too long for the band under the map; some entries are left out.")
            cols = cols[:ncol]
        for c, idx in enumerate(cols):
            yy = y
            for i in idx:
                lines = wrapped[i]
                _legend_item(svg, m, {**m.legend[i], "text": lines[0]}, c2 + c * col_w, yy, body)
                for extra in lines[1:]:
                    yy += line_h
                    svg.text(c2 + c * col_w + 10, yy, extra, body, family)
                yy += step
        y = heading(T(m.cfg["map"].get("language"), "about"), c3, top + 2)
        for para in m.notes:
            y = paragraph(para, c3, y, c3w)
        _scale_bar(svg, m, c1, ph - MARGIN - 15, c1w * 0.55)
        lines = [l for s in _source_lines(m) for l in wrap(s, c1w, note["size"], family, "regular")]
        yb = ph - MARGIN + 3 - (len(lines) - 1) * nl
        for line in lines:
            svg.text(c1, yb, line, note, family)
            yb += nl
    svg.end()


BAND_PARTS = ("legend", "inset", "title")


def band_columns(m: MapModel, inset_aspects=()) -> dict:
    """Where each part of a `map: band: [legend, inset, title]` band goes: {part: (x, y, w, h)}.
    The insets take the width their area needs at the band's height; legend and title share
    the rest (the legend a little more)."""
    order = list(m.cfg["map"]["band"])
    bad = [b for b in order if b not in BAND_PARTS]
    if bad:
        raise KeyError(f"map: band: parts (any of {', '.join(BAND_PARTS)}), not {', '.join(bad)}")
    pw, ph = m.page
    top = m.frame.y + m.frame.h + 9
    h = ph - MARGIN - top
    gap = 7.0
    inner = pw - 2 * MARGIN
    n_ins = order.count("inset")
    ins_w = [h * 0 for _ in range(n_ins)]
    for k in range(n_ins):
        a = inset_aspects[k] if k < len(inset_aspects) else 1.5
        ins_w[k] = (h - 5.0) * a
    rest = inner - sum(ins_w) - gap * (len(order) - 1)
    shares = {"legend": 0.5, "title": 0.5}
    total = sum(shares[o] for o in order if o in shares) or 1.0
    cols, x, k = {}, MARGIN, 0
    for part in order:
        if part == "inset":
            w = ins_w[k]
            cols[f"inset{k}"] = (x, top, w, h)
            k += 1
        else:
            w = rest * shares[part] / total
            cols[part] = (x, top, w, h)
        x += w + gap
    return cols


def _band_panel(svg: Svg, m: MapModel, heading, paragraph, title_block) -> None:
    pn = m.style["panel"]
    family = pn.get("family", m.family)
    lang = m.cfg["map"].get("language")
    note = pn["note"]
    nl = note["size"] * PT * 1.45
    ph = m.page[1]
    cols = band_columns(m, [im.frame.w / im.frame.h for im in getattr(m, "insets", [])])
    if "legend" in cols:  # as many columns as the width allows, as few as the height needs
        x0, top, w, h = cols["legend"]
        y = heading(T(lang, "legend"), x0, top + 2)
        room = ph - MARGIN - y + 2
        tries = [(shrink, minw) for shrink in (1.0, 0.92, 0.85, 0.78) for minw in (42, 36)]
        for shrink, minw in tries:  # smaller text first, then narrower columns, before leaving anything out
            bsize = pn["body"]["size"] * shrink
            body = dict(pn["body"], size=bsize)
            line_h = bsize * PT * 1.3
            step = 5.4 * shrink
            ncol = max(1, int(w // minw))
            col_w = w / ncol
            wrapped = [wrap(it["text"], col_w - 11, bsize, family, "regular") for it in m.legend]
            heights = [step + (len(t) - 1) * line_h for t in wrapped]
            colz, hh = [[]], 0.0
            for i, d in enumerate(heights):
                if hh + d > room and colz[-1]:
                    colz.append([])
                    hh = 0.0
                colz[-1].append(i)
                hh += d
            if len(colz) <= ncol:
                break
        if len(colz) > ncol:
            m.warnings.append("The legend is too long for its place in the band; some entries are left out.")
            colz = colz[:ncol]
        for c, idx in enumerate(colz):
            yy = y
            for i in idx:
                lines = wrapped[i]
                _legend_item(svg, m, {**m.legend[i], "text": lines[0]}, x0 + c * col_w, yy, body)
                for extra in lines[1:]:
                    yy += line_h
                    svg.text(x0 + c * col_w + 10, yy, extra, body, family)
                yy += step
    for k, im in enumerate(getattr(m, "insets", [])):
        x0, top, w, h = cols[f"inset{k}"]
        heading(f"{T(lang, 'inset')}: {im.inset_title}", x0, top + 2)
        _embed_inset(svg, im, k)
        svg.rect(im.frame.x, im.frame.y, im.frame.w, im.frame.h, fill="none", stroke=INSET_BOX["stroke"],
                 stroke_width=INSET_BOX["width"])
    if "title" in cols:
        x0, top, w, h = cols["title"]
        y = title_block(x0, top - 2, w, size=pn["title"]["size"] * 0.8) + 3
        for para in m.notes:
            y = paragraph(para, x0, y, w)
        lines = [l for s_ in _source_lines(m) for l in wrap(s_, w, note["size"], family, "regular")]
        yb = ph - MARGIN + 3 - (len(lines) - 1) * nl
        bars = [(m, T(lang, "main_map") if getattr(m, "insets", None) else None)] + \
               [(im, T(lang, "inset")) for im in getattr(m, "insets", [])]
        bw = (w - 6.0 * (len(bars) - 1)) / len(bars)  # side by side
        ys = y + 5.5
        for k, (mm, lab) in enumerate(bars):
            _scale_bar(svg, mm, x0 + k * (bw + 6.0), ys, bw * 0.8, label=lab)
        if ys + 4 > yb - nl:
            m.warnings.append("The title column is too full: notes, scale and sources overlap; shorten the notes.")
        for line in lines:
            svg.text(x0, yb, line, note, family)
            yb += nl


def _embed_inset(svg: Svg, im: MapModel, k: int) -> None:
    """Draw an inset map (rendered on its own, already in this page's coordinates) into `svg`,
    its ids prefixed so they cannot clash with the main map's."""
    body = render_svg(im, map_only=True)
    defs = re.search(r"<defs>(.*?)</defs>", body, re.S)
    inner = body[body.index("</defs>") + len("</defs>"):body.rindex("</svg>")]
    pre = f"inset{k}-"

    def fix(t):
        t = re.sub(r'\bid="', f'id="{pre}', t)
        t = t.replace("url(#", f"url(#{pre}").replace('href="#', f'href="#{pre}')
        return t.replace('inkscape:groupmode="layer"', "")
    if defs:
        svg.defs.append(fix(defs.group(1)))
    svg.add(f'<g id="{pre}map" inkscape:groupmode="layer" inkscape:label={quote(im.inset_title)}>')
    svg.add(fix(inner))
    svg.add("</g>")


def quote(s: str) -> str:
    from xml.sax.saxutils import quoteattr
    return quoteattr(s)


# --------------------------------------------------------------------------- outputs

def default_renderer() -> str:
    try:
        import qgis.core  # noqa: F401
        return "qgis"
    except ImportError:
        return "svg"


def build(project: Path, formats=("svg", "pdf", "png"), dpi: int = 300, renderer: str | None = None,
          log=print, style: str | None = None, map_only: bool = False) -> dict:
    """`style` overrides map.style for this build only (e.g. monochrome for print);
    its outputs go to build/<style>/ so the normal ones are kept."""
    renderer = renderer or default_renderer()
    m = assemble(project, log, style_name=style)
    m.insets = build_insets(project, m, log, style)
    lang = m.cfg["map"].get("language", "en")
    if lang != "en" and m.cfg.get("untranslated"):  # never English on a Romanian map without saying so
        todo = m.cfg["untranslated"]
        m.warnings.append(f"{len(todo)} name(s) have no translation into '{lang}' yet (shown as in the data): "
                          + ", ".join(todo[:12]) + (" …" if len(todo) > 12 else "")
                          + ". Add them to config/names.yaml or rename them in the map maker.")
    out = project / "build" / (style or "") / ("svg" if renderer == "svg" else "")
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if renderer == "qgis":
        from .render_qgis import render as render_qgis
        written += render_qgis(m, out, formats, dpi)
    else:
        svg_path = out / "map.svg"
        svg_path.write_text(render_svg(m), encoding="utf-8")
        written.append("map.svg")
        if "pdf" in formats or "png" in formats:
            import cairosvg
            if "pdf" in formats:
                cairosvg.svg2pdf(url=str(svg_path), write_to=str(out / "map.pdf"))
                written.append("map.pdf")
            if "png" in formats:
                pw, ph = m.page
                cairosvg.svg2png(url=str(svg_path), write_to=str(out / "map.png"),
                                 output_width=round(pw / 25.4 * dpi), output_height=round(ph / 25.4 * dpi),
                                 background_color=m.style["page"]["background"])
                written.append("map.png")

    exp = m.cfg.get("export") or {}
    if map_only or exp.get("map_only"):
        written += export_map_only(m, out / "map-only", renderer, exp.get("map_only_formats") or
                                   ["svg", "png", "jpg", "pdf"], dpi, exp.get("coordinates", "none"))

    (out / "sources.bib").write_text(_bib(m.sources, sorted({i["cite"] for i in m.imports})), encoding="utf-8")
    written.append("sources.bib")
    lock = packs.read_lock()
    report = {
        "cartobench_version": __version__,
        "renderer": renderer,
        "title": m.cfg["map"]["title"],
        "style": {"name": style or m.cfg["map"].get("style", "modern_minimal"),
                  "chosen_by": "--style" if style else ("auto" if m.cfg["map"].get("style_reason") else "map.yaml"),
                  "reason": None if style else m.cfg["map"].get("style_reason")},
        "page_mm": list(m.page),
        "layout": m.layout,
        "projection": {"name": m.proj_name, "proj": m.proj, "scale_denominator": round(1 / m.frame.mm_per_m * 1000)},
        "area_bbox": list(area_bbox(m.cfg)),
        "polities": [{"name": p["name"], "label": p["label"], "certainty": p["certainty"],
                      "labelled_on_map": p.get("labelled")} for p in m.polities],
        "places": [{k: p.get(k) for k in ("label", "pleiades", "title", "lat", "lon", "precision", "uri", "rank")}
                   for p in m.places],
        "labels": [{"text": l.text, "kind": l.kind, "status": l.status, "position": l.position} for l in m.labels],
        "sources_lock": {k: v for k, v in lock.items() if k in m.sources and k != "terrain_tiles"},
        "warnings": m.warnings,
        "untranslated": [n for n in m.cfg.get("untranslated") or [] if not m.cfg["map"].get("language", "en") == "en"],
        "timings": getattr(m, "timings", {}),
        "cache": "off" if not stagecache.enabled() else "on",
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    written.append("report.json")
    return {"written": written, "warnings": m.warnings, "out": out}


def build_insets(project: Path, m: MapModel, log=print, style: str | None = None) -> list:
    """Detail maps (`insets:`) for a `map: band:` with an `inset` part, each fitted to its place."""
    ins_cfg = m.cfg.get("insets") or []
    if not ins_cfg:
        return []
    if "inset" not in (m.cfg["map"].get("band") or []):
        m.warnings.append("insets: need a `map: band:` with an `inset` part; left off.")
        return []
    aspects = []
    for ins in ins_cfg:
        proj = auto_projection(tuple(ins["bbox"]))[0] if ins.get("projection", "auto") == "auto" else ins["projection"]
        aspects.append(_projected_aspect(tuple(ins["bbox"]), proj))
    cols = band_columns(m, aspects)
    out = []
    for k, ins in enumerate(ins_cfg):
        if f"inset{k}" not in cols:
            m.warnings.append(f"Inset {ins.get('title', k + 1)}: no `inset` place left in the band; left off.")
            continue
        x, top, w, h = cols[f"inset{k}"]
        log(f"  inset: {ins.get('title', '')}")
        im = assemble(project, lambda *a: None, style_name=style,
                      inset={**ins, "_frame": (x, top + 5.0, w, h - 5.0)})
        im.inset_title = ins.get("title") or T(m.cfg["map"].get("language"), "inset")
        quiet = ("lies outside the map frame", "not found in the visible area")
        m.warnings.extend(f"[{im.inset_title}] {w_}" for w_ in im.warnings if not any(q in w_ for q in quiet))
        out.append(im)
    return out


def export_map_only(m: MapModel, out: Path, renderer: str, formats, dpi: int, coords: str = "none") -> list[str]:
    """Just the map: no title, legend, notes or scale; coordinates inside the frame or none.
    PNG, JPEG, SVG and PDF, the size of the map frame."""
    out.mkdir(parents=True, exist_ok=True)
    written = []
    if renderer == "qgis":
        from .render_qgis import render as render_qgis
        written += [f"map-only/{w}" for w in render_qgis(m, out, formats, dpi, map_only=True, coords=coords)]
        return written
    import cairosvg
    svg_path = out / "map.svg"
    svg_path.write_text(render_svg(m, map_only=True, coords=coords), encoding="utf-8")
    written.append("map-only/map.svg")
    fw, fh = m.frame.w, m.frame.h
    if "pdf" in formats:
        cairosvg.svg2pdf(url=str(svg_path), write_to=str(out / "map.pdf"))
        written.append("map-only/map.pdf")
    if "png" in formats or "jpg" in formats or "jpeg" in formats:
        png = out / "map.png"
        cairosvg.svg2png(url=str(svg_path), write_to=str(png), output_width=round(fw / 25.4 * dpi),
                         output_height=round(fh / 25.4 * dpi), background_color=m.style["sea"]["fill"])
        if "png" in formats:
            written.append("map-only/map.png")
        if "jpg" in formats or "jpeg" in formats:
            from PIL import Image
            Image.open(png).convert("RGB").save(out / "map.jpg", quality=92, dpi=(dpi, dpi))
            written.append("map-only/map.jpg")
            if "png" not in formats:
                png.unlink()
    return written


def _bib_author(author: str) -> str:
    """People joined with "and" stay a list; a group or project ("Pleiades contributors") is one name, never split into first and last."""
    return author if " and " in author else "{" + author + "}"


def _bib(source_ids, own_cites=()) -> str:
    meta = packs.load_sources()
    entries = [f"@misc{{own{k + 1},\n  note = {{{c}}}\n}}\n" for k, c in enumerate(own_cites)]
    for sid in source_ids:
        m = meta[sid]
        entries.append(
            f"@misc{{{sid},\n  title = {{{m['title']}}},\n  author = {{{_bib_author(m['author'])}}},\n"
            f"  year = {{{m['year']}}},\n  howpublished = {{\\url{{{m['url']}}}}},\n"
            f"  note = {{Version: {m['version']}. License: {m['license']}}}\n}}\n")
    return "\n".join(entries)
