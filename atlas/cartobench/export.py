"""One export of a map, as the map maker's Export panel asks for it.

    what        sheet (the whole page) | map (the map frame alone) | blank (the map without place names, for a worksheet)
                | legend (the title, legend and notes alone)
    format      png | jpg | svg | pdf
    page        a key of build.PAGES; the map is laid out again for it
    dpi         for png and jpg
    background  page (the style's) | white | transparent (png, svg and pdf; a jpg gets white)
    colours     full | grey
    coords      none | inside: the graticule's degrees inside the frame (map and blank)

The file is written to `out` as map.<format>; the return value names it with its size in pixels or millimetres.
"""

from __future__ import annotations

import base64
import io
import re
import xml.etree.ElementTree as ET
from pathlib import Path

WHAT = ("sheet", "map", "blank", "legend")
FORMATS = ("png", "jpg", "svg", "pdf")
SVG_NS = "http://www.w3.org/2000/svg"
_HEX = re.compile(r"#([0-9A-Fa-f]{6})\b")
_DATA_PNG = re.compile(r"data:image/png;base64,([A-Za-z0-9+/=]+)")


def _grey_hex(m: re.Match) -> str:
    h = m.group(1)
    r, g, b = (int(h[k:k + 2], 16) for k in (0, 2, 4))
    y = round(0.299 * r + 0.587 * g + 0.114 * b)
    return f"#{y:02X}{y:02X}{y:02X}"


def _grey_png(m: re.Match) -> str:
    from PIL import Image

    im = Image.open(io.BytesIO(base64.b64decode(m.group(1))))
    alpha = im.getchannel("A") if im.mode in ("RGBA", "LA") else None
    grey = im.convert("L")
    if alpha is not None:
        grey = Image.merge("LA", (grey, alpha))
    buf = io.BytesIO()
    grey.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def greyscale(svg: str) -> str:
    """Every colour of the drawing, and every picture in it, as its grey of the same lightness."""
    return _DATA_PNG.sub(_grey_png, _HEX.sub(_grey_hex, svg))


def _background(svg: str, colour: str | None) -> str:
    """The page layer's fill: another colour, or none at all."""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")
    root = ET.fromstring(svg)
    for g in root.iter(f"{{{SVG_NS}}}g"):
        if g.get("id") == "page":
            for r in g.iter(f"{{{SVG_NS}}}rect"):
                r.set("fill", colour or "none")
    return ET.tostring(root, encoding="unicode")


def _only_panel(svg: str, box: tuple[float, float, float, float]) -> str:
    """The title, legend and notes alone: every other layer goes, and the page is cut to the panel."""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("inkscape", "http://www.inkscape.org/namespaces/inkscape")
    root = ET.fromstring(svg)
    for g in list(root):
        if g.tag == f"{{{SVG_NS}}}g" and g.get("id") not in ("page", "panel"):
            root.remove(g)
    x, y, w, h = box
    root.set("viewBox", f"{x:.2f} {y:.2f} {w:.2f} {h:.2f}")
    root.set("width", f"{w:.2f}mm")
    root.set("height", f"{h:.2f}mm")
    return ET.tostring(root, encoding="unicode")


def panel_box(m) -> tuple[float, float, float, float]:
    """Where the title, legend and notes sit: beside the map frame or under it."""
    from .build import MARGIN
    pw, ph = m.page
    f = m.frame
    right, below = pw - (f.x + f.w), ph - (f.y + f.h)
    if right >= below:
        x = f.x + f.w + 2.0
        return (x, MARGIN - 2.0, pw - x - MARGIN + 4.0, ph - 2 * MARGIN + 4.0)
    y = f.y + f.h + 2.0
    return (MARGIN - 2.0, y, pw - 2 * MARGIN + 4.0, ph - y - MARGIN + 4.0)


def export(project: Path, out: Path, what: str = "sheet", fmt: str = "png", page: str | None = None, dpi: int = 300,
           background: str = "page", colours: str = "full", coords: str = "none", log=print) -> dict:
    import cairosvg
    import yaml

    from .build import PAGES, assemble, render_svg

    if what not in WHAT:
        raise ValueError(f"what: {what} (one of {', '.join(WHAT)})")
    if fmt not in FORMATS:
        raise ValueError(f"format: {fmt} (one of {', '.join(FORMATS)})")
    dpi = max(36, min(int(dpi or 300), 1200))
    if page:
        if page not in PAGES:
            raise ValueError(f"page: {page} (one of {', '.join(PAGES)})")
        cfg_path = project / "map.yaml"
        cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        cfg.setdefault("map", {})["page"] = page
        cfg_path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")

    m = assemble(project, log)
    if what == "blank":
        for lab in m.labels:
            if lab.kind == "point":
                lab.status = "hidden"
    if what in ("map", "blank"):
        svg = render_svg(m, map_only=True, coords=coords)
        size_mm = (m.frame.w, m.frame.h)
        fill = m.style["sea"]["fill"]
    else:
        svg = render_svg(m)
        size_mm = tuple(m.page)
        fill = m.style["page"]["background"]
        if what == "legend":
            box = panel_box(m)
            svg = _only_panel(svg, box)
            size_mm = box[2:]
    if background == "transparent" and fmt != "jpg":
        svg, fill = _background(svg, None), None
    elif background == "white" or (background == "transparent" and fmt == "jpg"):
        svg, fill = _background(svg, "#FFFFFF"), "#FFFFFF"
    if colours == "grey":
        svg = greyscale(svg)
        if fill:
            fill = _HEX.sub(_grey_hex, fill)

    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("map.*"):
        old.unlink()
    target = out / f"map.{fmt}"
    px = (round(size_mm[0] / 25.4 * dpi), round(size_mm[1] / 25.4 * dpi))
    if fmt == "svg":
        target.write_text(svg, encoding="utf-8")
    elif fmt == "pdf":
        cairosvg.svg2pdf(bytestring=svg.encode("utf-8"), write_to=str(target))
    else:
        png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=px[0], output_height=px[1], background_color=fill)
        if fmt == "png":
            target.write_bytes(png)
        else:
            from PIL import Image

            im = Image.open(io.BytesIO(png))
            if im.mode in ("RGBA", "LA", "P"):
                flat = Image.new("RGB", im.size, fill or "#FFFFFF")
                flat.paste(im, mask=im.convert("RGBA").getchannel("A"))
                im = flat
            im.convert("RGB").save(target, "JPEG", quality=92, dpi=(dpi, dpi))
    return {"file": target.name, "bytes": target.stat().st_size, "pixels": list(px) if fmt in ("png", "jpg") else None,
            "mm": [round(size_mm[0], 1), round(size_mm[1], 1)], "title": m.cfg["map"].get("title", ""), "warnings": m.warnings}
