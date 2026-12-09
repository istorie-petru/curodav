"""Minimal SVG writer: Inkscape-compatible layers, real text, page units in millimetres."""

from __future__ import annotations

from xml.sax.saxutils import escape, quoteattr

from .text import PT


def _generic(family: str) -> str:
    return "serif" if "serif" in family.lower() and "sans" not in family.lower() else "sans-serif"


def fmt(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


_PATHS: dict = {}


def path_d(geom) -> str:
    """SVG path data for any shapely geometry (polygons use even-odd rings). Large geometries (coast,
    land, borders) are the same from one preview to the next: their text is kept by content."""
    if len(geom.wkb) > 4000:
        import hashlib
        k = hashlib.sha1(geom.wkb).hexdigest()
        if k not in _PATHS:
            if len(_PATHS) > 400:
                _PATHS.clear()
            _PATHS[k] = _path_d(geom)
        return _PATHS[k]
    return _path_d(geom)


def _path_d(geom) -> str:
    t = geom.geom_type
    if t in ("Polygon",):
        rings = [geom.exterior, *geom.interiors]
        return " ".join("M" + " L".join(f"{fmt(x)} {fmt(y)}" for x, y in r.coords[:-1]) + " Z" for r in rings)
    if t in ("LineString", "LinearRing"):
        return "M" + " L".join(f"{fmt(x)} {fmt(y)}" for x, y in geom.coords)
    if hasattr(geom, "geoms"):
        return " ".join(_path_d(g) for g in geom.geoms if not g.is_empty and g.geom_type != "Point")
    return ""


def attrs(**kw) -> str:
    out = []
    for k, v in kw.items():
        if v is None:
            continue
        out.append(f"{k.rstrip('_').replace('__', ':').replace('_', '-')}={quoteattr(str(v))}")
    return " ".join(out)


class Svg:
    def __init__(self, width_mm: float, height_mm: float, title: str):
        self.w, self.h = width_mm, height_mm
        self.parts: list[str] = []
        self.defs: list[str] = []
        self.title = title
        self._depth = 0

    def add(self, s: str):
        self.parts.append("  " * self._depth + s)

    def layer(self, layer_id: str, label: str, clip: str | None = None, **kw):
        extra = f' clip-path="url(#{clip})"' if clip else ""
        self.add(f'<g id="{layer_id}" inkscape:groupmode="layer" inkscape:label={quoteattr(label)}{extra} {attrs(**kw)}>'.replace(" >", ">"))
        self._depth += 1

    def group(self, group_id: str | None = None, **kw):
        idattr = f'id="{group_id}" ' if group_id else ""
        self.add(f"<g {idattr}{attrs(**kw)}>".replace(" >", ">"))
        self._depth += 1

    def end(self):
        self._depth -= 1
        self.add("</g>")

    def path(self, geom, **kw):
        d = path_d(geom)
        if d:
            self.add(f'<path d="{d}" {attrs(**kw)}/>')

    def rect(self, x, y, w, h, **kw):
        self.add(f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" {attrs(**kw)}/>')

    def circle(self, x, y, r, **kw):
        self.add(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(r)}" {attrs(**kw)}/>')

    def line(self, x1, y1, x2, y2, **kw):
        self.add(f'<line x1="{fmt(x1)}" y1="{fmt(y1)}" x2="{fmt(x2)}" y2="{fmt(y2)}" {attrs(**kw)}/>')

    def text(self, x, y, s: str, style: dict, family: str, anchor: str = "start",
             halo: tuple[str, float] | None = None, text_id: str | None = None):
        size = fmt(style["size"] * PT)
        weight = {"semibold": "600", "regular": "400", "italic": "400"}[style.get("weight", "regular")]
        fstyle = "italic" if style.get("weight") == "italic" else "normal"
        ls = style.get("letter_spacing")
        family = style.get("family") or family
        kw = dict(x=fmt(x), y=fmt(y), font_family=f"'{family}', {_generic(family)}", font_size=size,
                  font_weight=weight, font_style=fstyle, fill=style["color"],
                  text_anchor=anchor if anchor != "start" else None,
                  letter_spacing=fmt(ls) if ls else None, id=text_id)
        lines = s.split("\n")
        if len(lines) == 1:
            body = escape(s)
        else:  # one <text>, one <tspan> per line: still a single editable object
            lh = fmt(style["size"] * PT * 1.2)
            body = "".join(f'<tspan x="{fmt(x)}"{"" if i == 0 else f" dy=\"{lh}\""}>{escape(l)}</tspan>'
                           for i, l in enumerate(lines))
        if halo:
            # halo as a separate stroked copy underneath: renders the same everywhere
            # (CairoSVG and some PDF tools ignore paint-order)
            hk = dict(kw, id=f"{text_id}-halo" if text_id else None, fill="none", stroke=halo[0],
                      stroke_width=fmt(halo[1]), stroke_linejoin="round")
            self.add(f"<g>")
            self.add(f"  <text {attrs(**hk)}>{body}</text>")
            self.add(f"  <text {attrs(**kw)}>{body}</text>")
            self.add("</g>")
        else:
            self.add(f"<text {attrs(**kw)}>{body}</text>")

    def text_on_path(self, path_id: str, line, s: str, style: dict, family: str,
                     halo: tuple[str, float] | None = None):
        self.defs.append(f'<path id="{path_id}" d="{path_d(line)}"/>')
        weight = {"semibold": "600", "regular": "400", "italic": "400"}[style.get("weight", "regular")]
        fstyle = "italic" if style.get("weight") == "italic" else "normal"
        ls = style.get("letter_spacing")
        family = style.get("family") or family
        kw = dict(font_family=f"'{family}', {_generic(family)}", font_size=fmt(style["size"] * PT),
                  font_weight=weight, font_style=fstyle, fill=style["color"],
                  letter_spacing=fmt(ls) if ls else None)
        tp = (f'<textPath href="#{path_id}" xlink:href="#{path_id}" '
              f'startOffset="50%" text-anchor="middle">{escape(s)}</textPath>')
        if halo:
            hk = dict(kw, fill="none", stroke=halo[0], stroke_width=fmt(halo[1]), stroke_linejoin="round")
            self.add("<g>")
            self.add(f"  <text {attrs(**hk)}>{tp}</text>")
            self.add(f"  <text {attrs(**kw)}>{tp}</text>")
            self.add("</g>")
        else:
            self.add(f"<text {attrs(**kw)}>{tp}</text>")

    def clip_rect(self, clip_id: str, x, y, w, h):
        self.defs.append(f'<clipPath id="{clip_id}"><rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}"/></clipPath>')

    def render(self) -> str:
        vb = getattr(self, "viewbox", None) or (0, 0, self.w, self.h)
        head = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
            f'width="{fmt(vb[2])}mm" height="{fmt(vb[3])}mm" viewBox="{" ".join(fmt(v) for v in vb)}">\n'
            f"  <title>{escape(self.title)}</title>\n"
            "  <defs>\n" + "".join(f"    {d}\n" for d in self.defs) + "  </defs>\n"
        )
        return head + "".join(f"  {p}\n" for p in self.parts) + "</svg>\n"
