"""The blank map of a worksheet: the map frame without the names of its places, and where each place sits on it.

`carto quiz <map>` writes build/quiz/map.png (and map.svg) with every place drawn as its dot but no name, and build/quiz/places.json:
the image size and, for each place, its name and its position as a share of the image's width and height. Curodav's Teaching numbers
a different set of these places on each worksheet variant and lists the answers on the answer sheet.
"""

from __future__ import annotations

import json
from pathlib import Path


def build_quiz(project: Path, dpi: int = 200, log=print) -> dict:
    import cairosvg

    from .build import assemble, render_svg

    m = assemble(project, log)
    for lab in m.labels:
        if lab.kind == "point":
            lab.status = "hidden"
    out = project / "build" / "quiz"
    out.mkdir(parents=True, exist_ok=True)
    svg_path = out / "map.svg"
    svg_path.write_text(render_svg(m, map_only=True), encoding="utf-8")
    fx, fy, fw, fh = m.frame.x, m.frame.y, m.frame.w, m.frame.h
    width, height = round(fw / 25.4 * dpi), round(fh / 25.4 * dpi)
    cairosvg.svg2png(url=str(svg_path), write_to=str(out / "map.png"), output_width=width, output_height=height,
                     background_color=m.style["sea"]["fill"])
    places = []
    for p in m.places:
        x, y = (p["x"] - fx) / fw, (p["y"] - fy) / fh
        if 0 <= x <= 1 and 0 <= y <= 1:
            places.append({"name": p["label"], "alt": p.get("alt"), "x": round(x, 5), "y": round(y, 5),
                           "rank": p.get("rank", 2), "pleiades": p.get("pleiades")})
    info = {"title": m.cfg["map"]["title"], "width_mm": round(fw, 2), "height_mm": round(fh, 2),
            "image": "map.png", "pixels": [width, height], "places": places}
    (out / "places.json").write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return info
