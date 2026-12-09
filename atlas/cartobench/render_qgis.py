"""QGIS renderer: draws a MapModel with QGIS's own projection, label engine and print layout.

Cartobench still decides what goes on the map (data, polities, places, legend text, notes);
QGIS decides how it is drawn and where labels go. Needs QGIS with Python bindings
(`import qgis.core`), e.g. `sudo pacman -S qgis` on Arch.
"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qgis.core import (  # noqa: E402
    Qgis, QgsApplication, QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem, QgsFeature,
    QgsFillSymbol, QgsGeometry, QgsLayoutExporter, QgsLayoutItemLabel, QgsLayoutItemLegend,
    QgsLayoutItemMap, QgsLayoutItemMapGrid, QgsLayoutItemScaleBar, QgsLayoutItemShape, QgsLayoutMeasurement,
    QgsLayoutPoint, QgsLayoutSize, QgsLegendStyle, QgsLineSymbol, QgsMarkerSymbol, QgsPalLayerSettings,
    QgsPrintLayout, QgsProject, QgsProperty, QgsRectangle, QgsRendererCategory, QgsRuleBasedRenderer,
    QgsSymbolLayer, QgsTextBufferSettings, QgsTextFormat, QgsUnitTypes, QgsVectorLayer,
    QgsVectorLayerSimpleLabeling, QgsPalLayerSettings as PLS, QgsLabeling,
)
from qgis.PyQt.QtCore import QRectF  # noqa: E402
from qgis.PyQt.QtGui import QColor, QFont  # noqa: E402

from .build import CERTAINTY_DASH, MARGIN, PANEL_W, BAND_H, _source_lines  # noqa: E402
from .text import PT  # noqa: E402
from .i18n import T  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

_APP = None
MM = Qgis.RenderUnit.Millimeters


def _slp(name: str):
    """A symbol-layer property across QGIS versions (3.34: PropertyStrokeWidth; later: Property.StrokeWidth)."""
    prop = getattr(QgsSymbolLayer, "Property", None)
    return getattr(prop, name) if prop is not None and hasattr(prop, name) else getattr(QgsSymbolLayer, f"Property{name}")


def _marker(sy: dict) -> QgsMarkerSymbol:
    """A place mark (dot, ring, square, diamond, triangle) as a QGIS marker symbol."""
    shape = sy.get("shape", "dot")
    r = sy["radius"]
    if shape == "ring":  # capital: outlined circle with a dot inside
        sym = QgsMarkerSymbol.createSimple({"name": "circle", "size": str(r * 2), "size_unit": "MM",
                                            "color": sy.get("ring_fill", "#FFFFFF"), "outline_color": sy["fill"],
                                            "outline_width": str(sy.get("ring_width", 0.35)),
                                            "outline_width_unit": "MM"})
        inner = QgsMarkerSymbol.createSimple({"name": "circle", "size": str(r * 0.9),
                                              "size_unit": "MM", "color": sy["fill"], "outline_style": "no"})
        sym.appendSymbolLayer(inner.symbolLayer(0).clone())
        return sym
    name, size = {"square": ("square", r * 1.76), "diamond": ("diamond", r * 2.3),
                  "triangle": ("triangle", r * 2.3)}.get(shape, ("circle", r * 2))
    return QgsMarkerSymbol.createSimple({"name": name, "size": str(size), "size_unit": "MM",
                                         "color": sy["fill"], "outline_color": sy.get("stroke", "#FFFFFF"),
                                         "outline_width": str(sy.get("stroke_width", 0.3)), "outline_width_unit": "MM",
                                         "joinstyle": "round"})


def _app():
    global _APP
    if _APP is None:
        QgsApplication.setPrefixPath("/usr", True)
        _APP = QgsApplication([], False)
        _APP.initQgis()
    return _APP


def _layer(kind: str, name: str, fields: dict, rows: list[tuple[object, dict]], crs=None) -> QgsVectorLayer:
    spec = "&".join(f"field={k}:{v}" for k, v in fields.items())
    lyr = QgsVectorLayer(f"{kind}?crs=EPSG:4326&{spec}", name, "memory")
    if crs is not None:
        lyr.setCrs(crs)
    feats = []
    for geom, attrs in rows:
        if geom is None or geom.is_empty:
            continue
        f = QgsFeature(lyr.fields())
        if crs is None and geom.geom_type not in ("Point", "MultiPoint"):
            import shapely  # long lon/lat edges must bend with the projection, as QGIS draws them straight
            geom = shapely.segmentize(geom, 0.5)
        f.setGeometry(QgsGeometry.fromWkt(geom.wkt))
        for k, v in attrs.items():
            f[k] = v.item() if hasattr(v, "item") else v  # numpy numbers: plain Python for QGIS
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    lyr.updateExtents()
    return lyr


def _fmt(family, size_pt, color, weight="regular", spacing_mm=0.0, upper=False) -> QgsTextFormat:
    tf = QgsTextFormat()
    f = QFont(family)
    if weight == "semibold":
        f.setWeight(QFont.Weight.DemiBold)
    if weight == "italic":
        f.setItalic(True)
    if spacing_mm:
        # QFont spacing is in points
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing_mm / PT)
    tf.setFont(f)
    tf.setSize(size_pt)
    tf.setSizeUnit(Qgis.RenderUnit.Points)
    tf.setColor(QColor(color))
    if upper:
        tf.setCapitalization(Qgis.Capitalization.AllUppercase)
    return tf


def _halo(tf: QgsTextFormat, color: str, width_mm: float) -> QgsTextFormat:
    b = QgsTextBufferSettings()
    b.setEnabled(True)
    b.setColor(QColor(color))
    b.setSize(width_mm / 2)
    b.setSizeUnit(MM)
    tf.setBuffer(b)
    return tf


def _label(lyr, tf, field="label", placement=None, priority=5, **extra):
    s = QgsPalLayerSettings()
    s.fieldName = field
    s.setFormat(tf)
    if placement is not None:
        s.placement = placement
    s.priority = priority
    for k, v in extra.items():
        setattr(s, k, v)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(s))
    lyr.setLabelsEnabled(True)
    return s


def render(m, out: Path, formats, dpi: int, map_only: bool = False, coords: str = "none") -> list[str]:
    _app()
    st, fam = m.style, m.family
    lang = m.cfg["map"].get("language")
    ls = st["labels"]
    proj = QgsProject.instance()
    proj.clear()
    crs = QgsCoordinateReferenceSystem.fromProj(m.proj)
    proj.setCrs(crs)
    layers = []  # bottom first

    fr = m.frame

    def page_to_map(x, y):  # page mm -> projected map coordinates
        return ((x - fr.x - fr.w / 2) / fr.mm_per_m + fr.cx, -(y - fr.y - fr.h / 2) / fr.mm_per_m + fr.cy)

    def fixed_centre(lab_xy, size_pt):
        """Cartobench's centred label (first baseline) -> map point at the cap line."""
        if not lab_xy:
            return None, None
        return page_to_map(lab_xy[0], lab_xy[1] - 0.72 * size_pt * PT)

    def pin(settings, hali="Center", vali="Cap"):
        dd = settings.dataDefinedProperties()
        dd.setProperty(PLS.Property.PositionX, QgsProperty.fromField("lx"))
        dd.setProperty(PLS.Property.PositionY, QgsProperty.fromField("ly"))
        dd.setProperty(PLS.Property.Hali, QgsProperty.fromValue(hali))
        dd.setProperty(PLS.Property.Vali, QgsProperty.fromValue(vali))
        # Cartobench already checked these positions for collisions: QGIS must not drop them
        settings.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)

    modelled = "shoreline_modelled" in m.layers
    cs = st.get("coast")
    coast_ll = m.layers_ll["coast"]
    # shading skips islands that would be smaller than min_island_mm2 on the page
    shade_ll = m.layers_ll["coast_shade"]
    if m.layers_ll.get("lakes") is not None:
        coast_ll = coast_ll.union(m.layers_ll["lakes"].boundary)
    if cs:
        for i, (w, op) in enumerate(cs.get("shading", [])):
            sh = _layer("MultiLineString", f"Coast shading {i + 1}", {"id": "integer"}, [(shade_ll, {"id": 1})])
            sym = QgsLineSymbol.createSimple({"color": cs["shade_color"], "width": str(w), "width_unit": "MM",
                                              "joinstyle": "round"})
            sym.setOpacity(op)
            sh.renderer().setSymbol(sym)
            layers.append(sh)
    land = _layer("Polygon", "Land", {"id": "integer"}, [(m.layers_ll["land"], {"id": 1})])
    land.renderer().setSymbol(QgsFillSymbol.createSimple({"color": st["land"]["fill"], "outline_style": "no"}))
    layers.append(land)
    coastline = None
    if cs:
        coastline = _layer("MultiLineString", "Coastline", {"id": "integer"}, [(coast_ll, {"id": 1})])
        coastline.renderer().setSymbol(QgsLineSymbol.createSimple(
            {"color": cs["line"], "width": str(cs["line_width"]), "width_unit": "MM", "joinstyle": "round"}))
    if modelled and m.layers_ll.get("sea_today") is not None:
        today = _layer("Polygon", T(lang, "sea_today"), {"id": "integer"}, [(m.layers_ll["sea_today"], {"id": 1})])
        today.renderer().setSymbol(QgsFillSymbol.createSimple({"color": st["sea"]["fill"], "outline_style": "no"}))
        layers.insert(0, today)

    if m.polities:
        pst = ls["polity"]
        pol = _layer("MultiPolygon", T(lang, "states"), {"name": "string", "label": "string", "color": "string",
                                                   "focus": "integer", "lsize": "double",
                                                   "lx": "double", "ly": "double"},
                     [(p["geom_ll"], {"name": p["name"],
                                      "label": p.get("label_text") or p["label"].upper(),
                                      "color": p["color"], "focus": int(p["focus"]),
                                      "lsize": float(p.get("label_size") or
                                                     (pst["sizes"][-1] if p["focus"] else pst["context_sizes"][-1])),
                                      **dict(zip(("lx", "ly"), fixed_centre(p.get("label_xy"), p.get("label_size") or 0)))})
                      for p in m.polities])
        cats = []
        for p in m.polities:
            sym = QgsFillSymbol.createSimple({"color": p["color"], "outline_style": "no"})
            sym.setOpacity(st["polities"]["fill_opacity"])
            cats.append(QgsRendererCategory(p["name"], sym, p["label"], bool(p["focus"])))
        pol.setRenderer(QgsCategorizedSymbolRenderer("name", cats))
        tf = _fmt(fam, pst["sizes"][0], "#6E6558", "semibold", pst.get("letter_spacing", 0))
        s = _label(pol, tf, placement=Qgis.LabelPlacement.Horizontal, priority=8)
        # size and line breaks come from Cartobench, which shrinks and wraps each name until it fits
        s.dataDefinedProperties().setProperty(PLS.Property.Size, QgsProperty.fromField("lsize"))
        s.multilineAlign = Qgis.LabelMultiLineAlignment.Center
        pin(s)  # where Cartobench fitted the name
        # names Cartobench could not fit stay off the map (they are listed in the legend)
        s.dataDefinedProperties().setProperty(PLS.Property.Show, QgsProperty.fromExpression('"lx" IS NOT NULL'))
        s.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
        s.dataDefinedProperties().setProperty(
            PLS.Property.Color, QgsProperty.fromExpression(
                f"CASE WHEN \"focus\" = 1 THEN darker(color_hex_to_rgb(\"color\"), 220) "
                f"ELSE '{pst['context_color']}' END"))
        pol.setLabeling(QgsVectorLayerSimpleLabeling(s))
        layers.append(pol)

        if coastline is not None:
            layers.append(coastline)
            coastline = None
        bs = st["polities"]["border"]
        names = m.cfg.get("legend", {}) or {}
        single = len(m.layers_ll["borders"]) == 1
        for cert, geom in m.layers_ll["borders"].items():
            dash = CERTAINTY_DASH[cert]
            btxt = T(lang, "border", c=T(lang, cert))
            title = names.get(f"border_{cert}", names.get("border", btxt) if single else btxt)
            brd = _layer("MultiLineString", title, {"id": "integer"}, [(geom, {"id": 1})])
            props = {"color": bs["stroke"], "width": str(bs["width"]), "width_unit": "MM", "capstyle": "flat"}
            if dash:
                props.update(use_custom_dash="1", customdash=";".join(map(str, dash)), customdash_unit="MM")
            brd.renderer().setSymbol(QgsLineSymbol.createSimple(props))
            layers.append(brd)

    for a in m.areas:  # your own areas: one layer each, named after the area in the legend
        from .build import area_rings, _darken
        from shapely.ops import transform as _tf
        rows = [(_tf(lambda x, y, z=None: page_to_map(x, y), g), {"alpha": int(round(op * 255))})
                for g, op in area_rings(a) if not g.is_empty]
        al = _layer("MultiPolygon", a["label"], {"alpha": "integer"}, rows, crs=crs)
        sym = QgsFillSymbol.createSimple({"color": a["color"], "outline_style": "no"})
        sym.symbolLayer(0).setDataDefinedProperty(_slp("FillColor"), QgsProperty.fromExpression(
            f"set_color_part('{a['color']}', 'alpha', \"alpha\")"))
        sym.setOpacity(1.0)
        al.renderer().setSymbol(sym)
        layers.append(al)
        if a["edge"] == "line":
            ol = _layer("MultiLineString", "_" + a["label"], {"id": "integer"}, [(a["geom_ll"].boundary, {"id": 1})])
            ol.renderer().setSymbol(QgsLineSymbol.createSimple({
                "color": _darken(a["color"], 0.35), "width": "0.3", "width_unit": "MM",
                "use_custom_dash": "1", "customdash": "1.2;0.8", "customdash_unit": "MM"}))
            layers.append(ol)

    seen_line_layers = set()
    for r in m.routes:
        from .build import line_pattern
        rs = dict(st["routes"])
        lk = r.get("look")
        if lk:
            rs.update(stroke=lk["stroke"], width=lk["width"], opacity=lk["opacity"], casing=lk.get("casing"),
                      casing_width=lk["casing_width"], casing_opacity=lk["casing_opacity"])
        kind, size, gap = line_pattern(lk, r["certainty"], rs["width"])
        meta = (m.cfg.get("line_layers") or {}).get(r.get("layer"))
        if meta:  # a `lines` layer: named after the layer in the legend, once
            title = meta.get("name") or r["label"] or T(lang, "route_default")
            if r["layer"] in seen_line_layers:
                title = "_" + title
            seen_line_layers.add(r["layer"])
        else:
            title = T(lang, "route", label=r["label"] or T(lang, "route_default"), c=T(lang, r["certainty"]))
        rl = _layer("MultiLineString", title, {"name": "string"}, [(r["geom_ll"], {"name": str(r["name"])})])
        color = r.get("color") or rs["stroke"]
        if kind == "dotted":  # a row of round dots along the route
            from qgis.core import QgsMarkerLineSymbolLayer
            ml = QgsMarkerLineSymbolLayer(True, size + gap)
            ml.setIntervalUnit(MM)
            ml.setSubSymbol(QgsMarkerSymbol.createSimple({"name": "circle", "size": str(size), "size_unit": "MM",
                                                          "color": color, "outline_style": "no"}))
            sym = QgsLineSymbol()
            sym.changeSymbolLayer(0, ml)
        else:
            props = {"color": color, "width": str(rs["width"]), "width_unit": "MM",
                     "capstyle": "round", "joinstyle": "round"}
            if kind == "dashed":
                props.update(use_custom_dash="1", customdash=f"{size};{gap}", customdash_unit="MM")
            sym = QgsLineSymbol.createSimple(props)
        sym.setOpacity(rs.get("opacity", 1))
        if rs.get("casing"):  # pale halo under the route
            casing = QgsLineSymbol.createSimple({"color": rs["casing"], "width": str(rs["width"] + 2 * rs["casing_width"]),
                                                 "width_unit": "MM", "capstyle": "round", "joinstyle": "round"})
            cl = casing.symbolLayer(0).clone()
            c = cl.color()
            c.setAlphaF(rs.get("casing_opacity", 0.8))
            cl.setColor(c)
            sym.insertSymbolLayer(0, cl)
        rl.renderer().setSymbol(sym)
        layers.append(rl)
        if r.get("arrows"):  # arrowheads, drawn where Cartobench put them (page mm -> map)
            from .build import arrow_polygon
            from shapely.ops import transform as _tf
            polys = [_tf(lambda x, y, z=None: page_to_map(x, y), arrow_polygon(ax, ay, ang, rs["width"]))
                     for ax, ay, ang in r["arrows"]]
            al = _layer("MultiPolygon", "Arrows", {"id": "integer"}, [(unary_union(polys), {"id": 1})], crs=crs)
            asym = QgsFillSymbol.createSimple({"color": color, "outline_style": "no"})
            if rs.get("casing"):
                asym = QgsFillSymbol.createSimple({"color": color, "outline_color": rs["casing"],
                                                   "outline_width": str(rs["casing_width"] * 0.6), "outline_width_unit": "MM"})
            asym.setOpacity(rs.get("opacity", 1))
            al.renderer().setSymbol(asym)
            layers.append(al)

    if modelled:
        ac = st["ancient_shoreline"]
        names = m.cfg.get("legend", {}) or {}
        extra = m.layers_ll["sea"].difference(m.layers_ll["sea_today"])
        if not extra.is_empty:  # the modelled extra sea, so the legend shows its colour
            ex = _layer("MultiPolygon", names.get("shoreline", T(lang, "sea_model")), {"id": "integer"},
                        [(extra, {"id": 1})])
            ex.renderer().setSymbol(QgsFillSymbol.createSimple({"color": st["sea"]["ancient_fill"],
                                                                 "outline_style": "no"}))
            layers.insert(1, ex)
        sh = _layer("MultiLineString", T(lang, "shore_model"), {"id": "integer"},
                    [(m.layers_ll["shoreline_modelled"], {"id": 1})])
        sh.renderer().setSymbol(QgsLineSymbol.createSimple({
            "color": ac["stroke"], "width": str(ac["width"]), "width_unit": "MM", "capstyle": "flat",
            "use_custom_dash": "1", "customdash": ";".join(map(str, ac["dash"])), "customdash_unit": "MM"}))
        layers.append(sh)

    if m.layers.get("hillshade_png"):
        # georeference the page-pixel hillshade with a world file in the map's own CRS
        from qgis.core import QgsRasterLayer
        png = Path(m.layers["hillshade_png"])
        from PIL import Image as _Image
        wpx, hpx = _Image.open(png).size
        sx, sy = fr.w / wpx / fr.mm_per_m, fr.h / hpx / fr.mm_per_m
        x0, y0 = page_to_map(fr.x, fr.y)
        png.with_suffix(".pgw").write_text(f"{sx}\n0\n0\n{-sy}\n{x0 + sx / 2}\n{y0 - sy / 2}\n")
        hsl = QgsRasterLayer(str(png), "Hillshade")
        hsl.setCrs(crs)
        if hsl.isValid():
            layers.append(hsl)

    if m.layers_ll.get("lakes") is not None:
        lk = _layer("MultiPolygon", "Lakes", {"id": "integer"}, [(m.layers_ll["lakes"], {"id": 1})])
        lk.renderer().setSymbol(QgsFillSymbol.createSimple({"color": st["sea"]["fill"], "outline_style": "no"}))
        layers.append(lk)

    if m.rivers:
        rv = st["rivers"]
        riv = _layer("MultiLineString", (m.cfg.get("legend", {}) or {}).get("river", T(lang, "river")),
                     {"name": "string", "major": "integer"},
                     _merged_rivers(m.rivers))
        sym = QgsLineSymbol.createSimple({"color": rv["stroke"], "width": str(rv["width_major"]), "width_unit": "MM",
                                          "capstyle": "round", "joinstyle": "round"})
        sym.symbolLayer(0).setDataDefinedProperty(
            _slp("StrokeWidth"),
            QgsProperty.fromExpression(f"CASE WHEN \"major\" = 1 THEN {rv['width_major']} ELSE {rv['width_minor']} END"))
        riv.renderer().setSymbol(sym)
        wanted = set((m.cfg.get("layers", {}).get("rivers", {}) or {}).get("label", []) or [])
        wanted -= {lab_text for lab_text in wanted if m.river_hidden(lab_text)}
        rst = ls["river"]
        tf = _halo(_fmt(fam, rst["size"], rst["color"], "italic", rst.get("letter_spacing", 0)), ls["halo"], ls["halo_width"])
        s = _label(riv, tf, field="name", placement=Qgis.LabelPlacement.Curved, priority=7)
        # limit the bend between neighbouring letters so names follow the river gently
        s.maxCurvedCharAngleIn = 15.0
        s.maxCurvedCharAngleOut = -15.0
        flags = Qgis.LabelLinePlacementFlag.AboveLine | Qgis.LabelLinePlacementFlag.BelowLine
        try:
            s.lineSettings().setPlacementFlags(flags)
        except TypeError:  # QGIS 3.34: the combined flags come back as an int
            s.lineSettings().setPlacementFlags(Qgis.LabelLinePlacementFlags(flags))
        s.dist = 0.6
        s.distUnits = MM
        s.dataDefinedProperties().setProperty(
            PLS.Property.Show, QgsProperty.fromExpression(
                "\"name\" IN (" + ",".join(f"'{w}'" for w in wanted) + ")" if wanted else "false"))
        # names run along a simplified, smoothed copy of the river (the river itself is
        # drawn unchanged), so letters follow the general course, not every meander
        tol = 1.2 / fr.mm_per_m / 111_000  # about 1.2 mm on the page, in degrees
        s.geometryGeneratorEnabled = True
        s.geometryGeneratorType = Qgis.GeometryType.Line
        s.geometryGenerator = f"smooth(simplify($geometry, {tol:.4f}), 4)"
        s.mergeLines = True
        if hasattr(s.placementSettings(), "setMultiPartBehavior"):  # QGIS 3.38+
            s.placementSettings().setMultiPartBehavior(Qgis.MultiPartLabelingBehavior.LabelLargestPartOnly)
        else:
            s.labelPerPart = False
        riv.setLabeling(QgsVectorLayerSimpleLabeling(s))
        if coastline is not None:  # no polities: coastline goes under the rivers
            layers.append(coastline)
            coastline = None
        layers.append(riv)
        rb_ll = m.layers_ll.get("borders_river")
        if rb_ll is not None and not rb_ll.is_empty:
            rb = st["polities"]["river_border"]
            names = m.cfg.get("legend", {}) or {}
            rbl = _layer("MultiLineString", names.get("river_border", T(lang, "river_border")), {"id": "integer"},
                         [(rb_ll, {"id": 1})])
            from qgis.core import QgsMarkerLineSymbolLayer
            ml = QgsMarkerLineSymbolLayer(True, rb["spacing"])
            ml.setIntervalUnit(MM)
            ml.setSubSymbol(QgsMarkerSymbol.createSimple({"name": "circle", "size": str(rb["dot"]), "size_unit": "MM",
                                                          "color": rb["stroke"], "outline_style": "no"}))
            dots = QgsLineSymbol()
            dots.changeSymbolLayer(0, ml)
            rbl.renderer().setSymbol(dots)
            layers.append(rbl)

    if m.cfg.get("water_labels"):
        rows = []
        for wl in m.cfg["water_labels"]:
            lon, lat = wl.get("at", (None, None))
            if lon is None:  # no position given: use where Cartobench placed it
                t = wl["label"].replace("\\n", "\n")
                lab = next((l for l in m.labels if l.kind == "water" and l.text == t and l.status == "placed"), None)
                if lab is None:
                    continue
                lon, lat = (float(v) for v in fr.page_to_lonlat(lab.x, lab.y))
            from shapely.geometry import Point
            text = wl["label"].replace("\\n", "\n")
            lab = next((l for l in m.labels if l.kind == "water" and l.text == text and l.status == "placed"), None)
            size = float(lab.style["size"]) if lab else float(wl.get("size", ls["water"]["size"]))
            lx, ly = fixed_centre((lab.x, lab.y) if lab else None, size)
            rows.append((Point(lon, lat), {"label": text, "size": size, "lx": lx, "ly": ly}))
        wat = _layer("Point", "Water names", {"label": "string", "size": "double", "lx": "double", "ly": "double"}, rows)
        wat.renderer().setSymbol(QgsMarkerSymbol.createSimple({"size": "0", "outline_style": "no", "color": "0,0,0,0"}))
        wst = ls["water"]
        tf = _fmt(fam, wst["size"], wst["color"], "italic", wst.get("letter_spacing", 0))
        s = _label(wat, tf, placement=Qgis.LabelPlacement.OverPoint, priority=6)
        s.dataDefinedProperties().setProperty(PLS.Property.Size, QgsProperty.fromField("size"))
        s.multilineAlign = Qgis.LabelMultiLineAlignment.Center
        pin(s)
        wat.setLabeling(QgsVectorLayerSimpleLabeling(s))
        wat.setFlags(wat.flags())
        layers.append(wat)

    regions = [lab for lab in m.labels if lab.kind == "region" and lab.status == "placed"]
    if regions:
        from shapely.geometry import Point
        rst = ls["region"]
        rows = []
        for lab in regions:
            lx, ly = fixed_centre((lab.x, lab.y), lab.style["size"])
            rows.append((Point(lx, ly), {"label": lab.text, "lx": lx, "ly": ly, "color": lab.style["color"],
                                         "size": float(lab.style["size"])}))
        reg = _layer("Point", "Region names", {"label": "string", "lx": "double", "ly": "double", "color": "string",
                                               "size": "double"}, rows, crs=crs)
        reg.renderer().setSymbol(QgsMarkerSymbol.createSimple({"size": "0", "outline_style": "no", "color": "0,0,0,0"}))
        s = _label(reg, _fmt(fam, rst["size"], rst["color"], rst["weight"], rst.get("letter_spacing", 0)),
                   placement=Qgis.LabelPlacement.OverPoint, priority=4)
        pin(s)
        s.dataDefinedProperties().setProperty(PLS.Property.Color, QgsProperty.fromField("color"))
        s.dataDefinedProperties().setProperty(PLS.Property.Size, QgsProperty.fromField("size"))
        reg.setLabeling(QgsVectorLayerSimpleLabeling(s))
        layers.append(reg)

    pos = {lab.text: lab for lab in m.labels if lab.kind == "point" and lab.status in ("placed", "overlap")}
    loose = [p for p in m.places if not p.get("layer")]
    if loose:
        from shapely.geometry import Point
        rows = []
        for p in loose:
            lab = pos.get(p["label"])
            lx, ly = page_to_map(lab.x, lab.y) if lab else (None, None)
            px, py = page_to_map(p["x"], p["y"])
            alt_text, alt_size = (lab.alt, lab.alt_style["size"]) if lab and lab.alt else (None, None)
            rows.append((Point(px, py), {"label": p["label"], "rank": p["rank"], "pleiades": p["pleiades"],
                                         "lx": lx, "ly": ly, "alt": alt_text, "alt_size": alt_size,
                                         "symbol": p.get("symbol")}))
        pl = _layer("Point", T(lang, "places"), {"label": "string", "rank": "integer", "pleiades": "integer",
                                         "lx": "double", "ly": "double", "alt": "string", "alt_size": "double",
                                         "symbol": "string"},
                    rows, crs=crs)
        root = QgsRuleBasedRenderer.Rule(None)
        for r in sorted({p["rank"] for p in loose}):
            sy = st["places"][f"rank{r}"]
            if sy.get("shape") == "ring":  # capital: outlined circle with a dot inside
                sym = QgsMarkerSymbol.createSimple({"name": "circle", "size": str(sy["radius"] * 2), "size_unit": "MM",
                                                    "color": sy.get("ring_fill", "#FFFFFF"), "outline_color": sy["fill"],
                                                    "outline_width": str(sy.get("ring_width", 0.35)),
                                                    "outline_width_unit": "MM"})
                inner = QgsMarkerSymbol.createSimple({"name": "circle", "size": str(sy["radius"] * 0.9),
                                                      "size_unit": "MM", "color": sy["fill"], "outline_style": "no"})
                sym.appendSymbolLayer(inner.symbolLayer(0).clone())
            else:
                sym = QgsMarkerSymbol.createSimple({"name": "circle", "size": str(sy["radius"] * 2), "size_unit": "MM",
                                                    "color": sy["fill"], "outline_color": sy["stroke"],
                                                    "outline_width": str(sy["stroke_width"]), "outline_width_unit": "MM"})
            names = m.cfg.get("legend", {}) or {}
            if any(p["rank"] == r and not p.get("symbol") for p in loose):
                root.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, f"\"rank\" = {r} AND \"symbol\" IS NULL",
                                                           names.get(f"rank{r}", T(lang, f"rank{r}"))))
        # places drawn with an icon: one rule per symbol and rank
        from . import icons
        from qgis.core import QgsSvgMarkerSymbolLayer
        icon_dir = Path(out) / ".icons"
        sym_names = (m.cfg.get("legend", {}) or {}).get("symbols", {}) or {}
        for symbol in dict.fromkeys(p["symbol"] for p in loose if p.get("symbol")):
            # one legend row per symbol: drawn in its highest rank's colour, sized by rank
            ranks = sorted({p["rank"] for p in loose if p.get("symbol") == symbol})
            sy = st["places"][f"rank{ranks[0]}"]
            sizes = {r: st["places"][f"rank{r}"].get("symbol_size", 4.0 if r == 1 else 3.2) * 18 / 15 for r in ranks}
            svgfile = icons.colored_file(symbol, sy["fill"], icon_dir, ls.get("halo", "#FFFFFF"))
            lay_ = QgsSvgMarkerSymbolLayer(str(svgfile), sizes[ranks[0]])
            lay_.setSizeUnit(MM)
            if len(ranks) > 1:
                expr = "CASE " + " ".join(f'WHEN "rank" = {r} THEN {sizes[r]}' for r in ranks) + f" ELSE {sizes[ranks[0]]} END"
                lay_.setDataDefinedProperty(_slp("Size"), QgsProperty.fromExpression(expr))
            isym = QgsMarkerSymbol()
            isym.changeSymbolLayer(0, lay_)
            root.appendChild(QgsRuleBasedRenderer.Rule(isym, 0, 0, f"\"symbol\" = '{symbol}'",
                                                       sym_names.get(symbol, icons.label(symbol, lang))))
        pl.setRenderer(QgsRuleBasedRenderer(root))
        r1, r2 = ls["rank1"], ls["rank2"]
        if (m.cfg.get("labels", {}) or {}).get("places") == "uniform":
            r1 = r2
        tf = _halo(_fmt(fam, r2["size"], r2["color"]), ls["halo"], ls["halo_width"])
        s = _label(pl, tf, placement=Qgis.LabelPlacement.OrderedPositionsAroundPoint, priority=9)
        s.dataDefinedProperties().setProperty(
            PLS.Property.Size, QgsProperty.fromExpression(f"CASE WHEN \"rank\" = 1 THEN {r1['size']} ELSE {r2['size']} END"))
        s.dataDefinedProperties().setProperty(
            PLS.Property.Bold, QgsProperty.fromExpression("\"rank\" = 1" if r1 is not r2 else "false"))
        s.dataDefinedProperties().setProperty(
            PLS.Property.Priority, QgsProperty.fromExpression("CASE WHEN \"rank\" = 1 THEN 10 ELSE 8 END"))
        # positions from Cartobench's placer (baseline-left anchor); QGIS only draws them
        pin(s, hali="Left", vali="Base")
        if any(p.get("alt") for p in loose):
            # second line in a smaller italic: the alternative (e.g. ancient) name
            tf2 = s.format()
            tf2.setAllowHtmlFormatting(True)
            s.setFormat(tf2)
            s.isExpression = True
            s.fieldName = ("CASE WHEN \"alt\" IS NULL THEN \"label\" ELSE \"label\" || "
                           "'<br><span style=\"font-size:' || \"alt_size\" || 'pt; font-style:italic\">' "
                           "|| \"alt\" || '</span>' END")
            # the pin is the first line's baseline; QGIS anchors multi-line labels at the last one
            s.dataDefinedProperties().setProperty(
                PLS.Property.PositionY, QgsProperty.fromExpression(
                    f"CASE WHEN \"alt\" IS NULL THEN \"ly\" ELSE \"ly\" - \"alt_size\" * {PT * 1.15} / {fr.mm_per_m} END"))
        s.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
        pl.setLabeling(QgsVectorLayerSimpleLabeling(s))
        layers.append(pl)

    for lid, meta in (m.cfg.get("point_layers") or {}).items():
        mine = [p for p in m.places if p.get("layer") == lid]
        if mine:
            layers.append(_point_layer(m, meta, mine, pos, page_to_map, crs, out, pin))

    if coastline is not None:
        layers.insert(layers.index(land) + 1, coastline)
    for lyr in layers:
        proj.addMapLayer(lyr)

    # --- print layout --------------------------------------------------------
    pw, ph = m.page
    layout = QgsPrintLayout(proj)
    layout.initializeDefaults()
    page = layout.pageCollection().page(0)
    f = m.frame
    if map_only:  # the page is just the map
        pw, ph = f.w, f.h
    page.setPageSize(QgsLayoutSize(pw, ph, Qgis.LayoutUnit.Millimeters))
    page.setPageStyleSymbol(QgsFillSymbol.createSimple({"color": st["page"]["background"], "outline_style": "no"}))

    mp = QgsLayoutItemMap(layout)
    mp.attemptMove(QgsLayoutPoint(0 if map_only else f.x, 0 if map_only else f.y, Qgis.LayoutUnit.Millimeters))
    mp.attemptResize(QgsLayoutSize(f.w, f.h, Qgis.LayoutUnit.Millimeters))
    mp.setCrs(crs)
    hw, hh = f.w / 2 / f.mm_per_m, f.h / 2 / f.mm_per_m
    mp.setExtent(QgsRectangle(f.cx - hw, f.cy - hh, f.cx + hw, f.cy + hh))
    mp.setLayers(list(reversed(layers)))
    mp.setBackgroundColor(QColor(st["sea"]["ancient_fill"] if modelled else st["sea"]["fill"]))
    mp.setFrameEnabled(not map_only)
    mp.setFrameStrokeColor(QColor(st["page"]["frame"]))
    mp.setFrameStrokeWidth(QgsLayoutMeasurement(st["page"]["frame_width"], Qgis.LayoutUnit.Millimeters))
    gr = st["graticule"]
    span = max(m.vis[2] - m.vis[0], m.vis[3] - m.vis[1])
    step = 1 if span < 12 else 5 if span < 50 else 10
    grid = QgsLayoutItemMapGrid("Graticule", mp)
    grid.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
    grid.setIntervalX(step)
    grid.setIntervalY(step)
    gcol = QColor(gr["stroke"])
    gcol.setAlphaF(gr["opacity"])
    grid.setLineSymbol(QgsLineSymbol.createSimple({"color": f"{gcol.red()},{gcol.green()},{gcol.blue()},{gcol.alpha()}",
                                                    "width": str(gr["width"]), "width_unit": "MM"}))
    grid.setAnnotationEnabled(True)
    grid.setAnnotationTextFormat(_fmt(fam, gr["label_size"], gr["label_color"]))
    grid.setAnnotationFormat(QgsLayoutItemMapGrid.AnnotationFormat.DecimalWithSuffix)
    grid.setAnnotationPrecision(0)
    for side in (QgsLayoutItemMapGrid.BorderSide.Top, QgsLayoutItemMapGrid.BorderSide.Right):
        grid.setAnnotationDisplay(QgsLayoutItemMapGrid.DisplayMode.HideAll, side)
    grid.setAnnotationDisplay(QgsLayoutItemMapGrid.DisplayMode.LongitudeOnly, QgsLayoutItemMapGrid.BorderSide.Bottom)
    grid.setAnnotationDisplay(QgsLayoutItemMapGrid.DisplayMode.LatitudeOnly, QgsLayoutItemMapGrid.BorderSide.Left)
    if map_only:
        if coords == "inside":
            for side in (QgsLayoutItemMapGrid.BorderSide.Bottom, QgsLayoutItemMapGrid.BorderSide.Left):
                grid.setAnnotationPosition(QgsLayoutItemMapGrid.AnnotationPosition.InsideMapFrame, side)
            grid.setAnnotationTextFormat(_halo(_fmt(fam, gr["label_size"], gr["label_color"]), st["land"]["fill"], 0.5))
        else:
            grid.setAnnotationEnabled(False)
    mp.grids().addGrid(grid)
    layout.addLayoutItem(mp)
    if map_only:
        return _export(layout, out, formats, dpi)

    pn = st["panel"]

    def text_item(txt, x, y, w, h, size, color, weight="regular", spacing=0.0):
        it = QgsLayoutItemLabel(layout)
        it.setText(txt)
        it.setTextFormat(_fmt(fam, size, color, weight, spacing))
        it.attemptMove(QgsLayoutPoint(x, y, Qgis.LayoutUnit.Millimeters))
        it.attemptResize(QgsLayoutSize(w, h, Qgis.LayoutUnit.Millimeters))
        it.setMarginX(0)
        it.setMarginY(0)
        layout.addLayoutItem(it)
        return it

    if m.layout == "side":
        x0, w = pw - MARGIN - PANEL_W, PANEL_W
        title_y, legend_xy, notes_xy, scale_xy, src_xy = MARGIN, (x0, 52), (x0, 120), (x0, 105), (x0, ph - MARGIN - 16)
        notes_w, src_w = w, w
    else:
        top = f.y + f.h + 6
        inner = pw - 2 * MARGIN  # columns scale with the page (portrait or landscape)
        x0, w = MARGIN, inner * 0.29
        title_y, legend_xy, notes_xy = top, (MARGIN + inner * 0.30, top), (MARGIN + inner * 0.70, top)
        scale_xy, src_xy = (MARGIN, ph - MARGIN - 19), (MARGIN, ph - MARGIN - 9)
        notes_w, src_w = inner * 0.30, inner * 0.29
    from .text import wrap
    tsize = pn["title"]["size"] * (0.8 if m.layout == "band" else 1)
    n_title = len(wrap(m.cfg["map"]["title"], w, tsize, fam, "semibold"))
    title_h = n_title * tsize * PT * 1.25
    text_item(m.cfg["map"]["title"], x0, title_y, w, title_h + 2, tsize, pn["title"]["color"], "semibold")
    text_item(m.cfg["map"].get("subtitle", ""), x0, title_y + title_h + 2, w, 12, pn["subtitle"]["size"],
              pn["subtitle"]["color"])

    leg = QgsLayoutItemLegend(layout)
    leg.setLinkedMap(mp)
    leg.setTitle(T(lang, "legend").upper())
    leg.setAutoUpdateModel(False)
    model_root = leg.model().rootGroup()
    for child in list(model_root.children()):
        if child.name() in ("Land", "Water names", "Region names", "Lakes", "Coastline", "Hillshade", "Arrows") \
                or child.name().startswith("Coast shading") or child.name().startswith("_"):
            model_root.removeChildNode(child)
    # the same order as the SVG legend (layers as listed in map.yaml), not the drawing order
    want = [it.get("text") for it in m.legend]
    kids = list(model_root.children())
    rank = {id(c): (want.index(c.name()) if c.name() in want else len(want) + i) for i, c in enumerate(kids)}
    ordered = [c.clone() for c in sorted(kids, key=lambda c: rank[id(c)])]
    if [c.name() for c in ordered] != [c.name() for c in kids]:
        model_root.removeAllChildren()
        for c in ordered:
            model_root.addChildNode(c)
    # only the focus polities belong in the legend
    from qgis.core import QgsMapLayerLegendUtils
    for node in model_root.findLayers():
        if node.name() == T(lang, "states"):
            keep = [i for i, p in enumerate(m.polities) if p["focus"]]
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
            leg.model().refreshLayerLegend(node)
        keep = node.layer().customProperty("cartobench/legend_keep") if node.layer() else None
        if keep:  # a `points` layer: one line per distinct legend text
            QgsMapLayerLegendUtils.setLegendNodeOrder(node, [int(i) for i in keep])
            leg.model().refreshLayerLegend(node)
            if len(keep) == 1:  # one line, already named after the layer: no heading above it
                from qgis.core import QgsLegendRenderer
                QgsLegendRenderer.setNodeLegendStyle(node, QgsLegendStyle.Style.Hidden)
    # band layout: the legend gets the middle 40% of the page; three columns only for short entries
    widest = max((len(n.name()) for n in model_root.findLayers()), default=0)
    leg.setColumnCount(((3 if widest < 26 else 2) if pw > ph else 2) if m.layout == "band" else 1)
    leg.setSymbolHeight(3.2)
    leg.setSymbolWidth(5)
    leg.setColumnSpace(3)
    for role in (QgsLegendStyle.Style.Symbol, QgsLegendStyle.Style.SymbolLabel):
        leg.rstyle(role).setMargin(QgsLegendStyle.Side.Top, 1.2)
    leg.rstyle(QgsLegendStyle.Style.Group).setMargin(QgsLegendStyle.Side.Top, 2.0)
    leg.setSplitLayer(True)
    for role, size, weight, color in ((QgsLegendStyle.Style.Title, pn["heading"]["size"], "semibold", pn["heading"]["color"]),
                                      (QgsLegendStyle.Style.Group, pn["body"]["size"] * 0.85, "semibold", pn["body"]["color"]),
                                      (QgsLegendStyle.Style.Subgroup, pn["body"]["size"], "semibold", pn["body"]["color"]),
                                      (QgsLegendStyle.Style.SymbolLabel, pn["body"]["size"] * 0.85, "regular", pn["body"]["color"])):
        leg.rstyle(role).setTextFormat(_fmt(fam, size, color, weight))
    leg.setBackgroundEnabled(False)
    leg.setFrameEnabled(False)
    leg.attemptMove(QgsLayoutPoint(*legend_xy, Qgis.LayoutUnit.Millimeters))
    layout.addLayoutItem(leg)

    sb = QgsLayoutItemScaleBar(layout)
    sb.setStyle("Single Box")
    sb.setLinkedMap(mp)
    sb.setUnits(Qgis.DistanceUnit.Kilometers)
    sb.setUnitLabel("km")
    sb.setNumberOfSegments(2)
    sb.setNumberOfSegmentsLeft(0)
    km_per_mm = f.km_per_mm()
    nice = max(n for n in (10, 20, 25, 50, 100, 200, 250, 500, 1000) if n / km_per_mm <= 45)
    sb.setUnitsPerSegment(nice / 2)
    sb.setTextFormat(_fmt(fam, pn["note"]["size"], pn["body"]["color"]))
    sb.setHeight(1.3)
    sb.attemptMove(QgsLayoutPoint(*scale_xy, Qgis.LayoutUnit.Millimeters))
    layout.addLayoutItem(sb)

    notes = "\n".join(m.notes)
    text_item(T(lang, "about").upper(), notes_xy[0], notes_xy[1], notes_w, 5, pn["heading"]["size"], pn["heading"]["color"],
              "semibold", pn["heading"].get("letter_spacing", 0))
    text_item(notes, notes_xy[0], notes_xy[1] + 5, notes_w, 26, pn["note"]["size"], pn["body"]["color"])
    text_item("\n".join(_source_lines(m)), src_xy[0], src_xy[1], src_w, 14, pn["note"]["size"], pn["note"]["color"])

    return _export(layout, out, formats, dpi)


def _export(layout, out: Path, formats, dpi: int) -> list[str]:
    exporter = QgsLayoutExporter(layout)
    written = []
    if "svg" in formats:
        ss = QgsLayoutExporter.SvgExportSettings()
        ss.exportAsLayers = True
        ss.forceVectorOutput = True
        ss.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
        _check(exporter.exportToSvg(str(out / "map.svg"), ss), "SVG")
        written.append("map.svg")
    if "pdf" in formats:
        ps = QgsLayoutExporter.PdfExportSettings()
        ps.forceVectorOutput = True
        ps.textRenderFormat = Qgis.TextRenderFormat.AlwaysText
        _check(exporter.exportToPdf(str(out / "map.pdf"), ps), "PDF")
        written.append("map.pdf")
    if "png" in formats:
        isx = QgsLayoutExporter.ImageExportSettings()
        isx.dpi = dpi
        _check(exporter.exportToImage(str(out / "map.png"), isx), "PNG")
        written.append("map.png")
    if "jpg" in formats or "jpeg" in formats:
        isx = QgsLayoutExporter.ImageExportSettings()
        isx.dpi = dpi
        _check(exporter.exportToImage(str(out / "map.jpg"), isx), "JPEG")
        written.append("map.jpg")
    return written


def _merged_rivers(rivers):
    """One feature per river and width class, with touching segments joined, so QGIS
    sees each river as one long line to label (not many short ones)."""
    from shapely.ops import linemerge, unary_union
    groups = {}
    for name, _, major, g_ll in rivers:
        groups.setdefault((name, major), []).append(g_ll)
    rows = []
    for (name, major), gs in groups.items():
        u = unary_union(gs)
        if u.geom_type == "MultiLineString":
            u = linemerge(u)
        rows.append((u, {"name": name, "major": int(major)}))
    return rows


def _check(result, what):
    if result != QgsLayoutExporter.ExportResult.Success:
        raise RuntimeError(f"QGIS {what} export failed: {result}")


def _point_layer(m, meta: dict, places: list, pos: dict, page_to_map, crs, out: Path, pin):
    """One QGIS layer for a `points` layer: its own marks and label look; named after the layer,
    so the legend shows one line for it (plus one per extra symbol)."""
    from shapely.geometry import Point
    from . import icons
    from qgis.core import QgsSvgMarkerSymbolLayer, QgsMapLayerLegendUtils  # noqa: F401
    st, fam = m.style, m.family
    ls = st["labels"]
    lang = m.cfg["map"].get("language")
    rows = []
    for p in places:
        lab = pos.get(p["label"])
        lx, ly = page_to_map(lab.x, lab.y) if lab else (None, None)
        px, py = page_to_map(p["x"], p["y"])
        alt_text, alt_size = (lab.alt, lab.alt_style["size"]) if lab and lab.alt else (None, None)
        lst = p["lstyle"]
        rows.append((Point(px, py), {"label": p["label"], "rank": p["rank"], "symbol": p.get("symbol"),
                                     "lx": lx, "ly": ly, "alt": alt_text, "alt_size": alt_size,
                                     "lsize": float(lst["size"]), "lcolor": lst["color"],
                                     "lbold": int(lst.get("weight") in ("semibold", "bold"))}))
    lyr = _layer("Point", meta.get("name") or meta["id"],
                 {"label": "string", "rank": "integer", "symbol": "string", "lx": "double", "ly": "double",
                  "alt": "string", "alt_size": "double", "lsize": "double", "lcolor": "string", "lbold": "integer"},
                 rows, crs=crs)
    root = QgsRuleBasedRenderer.Rule(None)
    sym_names = (m.cfg.get("legend", {}) or {}).get("symbols", {}) or {}
    layer_sym = (meta.get("style") or {}).get("symbol")
    order = []
    for r in sorted({p["rank"] for p in places}, reverse=True):
        for symbol in dict.fromkeys(p.get("symbol") for p in places if p["rank"] == r):
            mark = next(p["mark"] for p in places if p["rank"] == r and p.get("symbol") == symbol)
            if symbol:
                size = mark.get("symbol_size", 4.0 if r == 1 else 3.2) * 18 / 15
                svgfile = icons.colored_file(symbol, mark["fill"], Path(out) / ".icons", ls.get("halo", "#FFFFFF"))
                sl = QgsSvgMarkerSymbolLayer(str(svgfile), size)
                sl.setSizeUnit(MM)
                sym = QgsMarkerSymbol()
                sym.changeSymbolLayer(0, sl)
                cond = f"\"symbol\" = '{symbol}'"
            else:
                sym = _marker(mark)
                cond = "\"symbol\" IS NULL"
            text = meta.get("name") or meta["id"]
            if symbol and symbol != layer_sym:
                text = sym_names.get(symbol, icons.label(symbol, lang))
            root.appendChild(QgsRuleBasedRenderer.Rule(sym, 0, 0, f"\"rank\" = {r} AND {cond}", text))
            order.append(text)
    lyr.setRenderer(QgsRuleBasedRenderer(root))
    tf = _halo(_fmt(fam, ls["rank2"]["size"], ls["rank2"]["color"]), ls["halo"], ls["halo_width"])
    s = _label(lyr, tf, placement=Qgis.LabelPlacement.OrderedPositionsAroundPoint, priority=9)
    dd = s.dataDefinedProperties()
    dd.setProperty(PLS.Property.Size, QgsProperty.fromField("lsize"))
    dd.setProperty(PLS.Property.Color, QgsProperty.fromField("lcolor"))
    dd.setProperty(PLS.Property.Bold, QgsProperty.fromExpression("\"lbold\" = 1"))
    pin(s, hali="Left", vali="Base")
    if any(p.get("alt") for p in places):
        tf2 = s.format()
        tf2.setAllowHtmlFormatting(True)
        s.setFormat(tf2)
        s.isExpression = True
        s.fieldName = ("CASE WHEN \"alt\" IS NULL THEN \"label\" ELSE \"label\" || "
                       "'<br><span style=\"font-size:' || \"alt_size\" || 'pt; font-style:italic; font-weight:normal\">' "
                       "|| \"alt\" || '</span>' END")
        fr = m.frame
        dd.setProperty(PLS.Property.PositionY, QgsProperty.fromExpression(
            f"CASE WHEN \"alt\" IS NULL THEN \"ly\" ELSE \"ly\" - \"alt_size\" * {PT * 1.15} / {fr.mm_per_m} END"))
    s.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.AllowOverlapIfRequired)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(s))
    lyr.setCustomProperty("cartobench/legend_keep", [i for i, t in enumerate(order) if t not in order[:i]])
    return lyr
