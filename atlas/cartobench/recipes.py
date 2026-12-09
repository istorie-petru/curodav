"""`carto new`: start a map project from a recipe, with short, commented map.yaml files."""

from __future__ import annotations

from pathlib import Path

import yaml

from . import packs, userdata

RECIPES = {
    "political": "states at a date: coloured kingdoms, capitals and towns",
    "city-states": "cities are the subject: big city names, regions, no state colours",
    "blank": "just land, sea and rivers, to add your own layers to",
}

BORDER_SNAPSHOTS = [-3000, -2000, -1000, -400, -323, -300, -200, -100, -1, 100, 200, 300, 400, 500, 600, 700, 800, 900, 1000, 1100,
                    1200, 1279, 1300, 1400, 1492, 1500, 1530, 1600, 1650, 1700, 1715, 1783, 1800, 1815, 1880,
                    1900, 1914, 1920, 1930, 1938, 1945]


# Snapshots whose content does not match their date in historical-basemaps (checked 2026-11-15)
KNOWN_BAD_SNAPSHOTS = {
    "world_bc1500.geojson": "historical-basemaps' 1500 BC file holds nearly the same states as its 1000 BC file "
                            "(Urartu, Phrygians, Kingdom of David and Solomon), so it does not show 1500 BC",
}


def regions() -> dict:
    return yaml.safe_load((packs.ROOT / "config" / "regions.yaml").read_text())


def nearest_snapshot(year: int) -> int:
    return min(BORDER_SNAPSHOTS, key=lambda y: abs(y - year))


def snapshot_file(year: int) -> str:
    return f"world_bc{-year}.geojson" if year < 0 else f"world_{year}.geojson"


def year_text(y: int) -> str:
    return f"{-y} BC" if y < 0 else (f"AD {y}" if y < 500 else str(y))


def render(recipe: str, title: str, area: str | list, year: int, page: str) -> str:
    reg = regions()
    if isinstance(area, str):
        bbox = reg[area]["bbox"]
        area_line = f"  region: {area}            # one of config/regions.yaml, or replace with bbox: [w, s, e, n]"
    else:
        bbox = area
        area_line = ""
    bbox_line = f"  bbox: {list(bbox)}"
    span = 20 if abs(year) > 500 else 10
    gazetteer = "pleiades" if year < 600 else "natural_earth"
    lines = [
        f"# {title} — made with `carto new --recipe {recipe}`.",
        "# Build:   carto build .        Preview while editing:   carto preview --watch",
        "",
        "map:",
        f"  title: {title}",
        f"  subtitle: {year_text(year)}",
        f"  page: {page}",
        f"  style: {'city_states' if recipe == 'city-states' else 'political'}",
        "",
        "area:",
        bbox_line,
    ] + ([area_line] if area_line else []) + [
        "  projection: auto",
        "",
        f"period: {{from: {year - span}, to: {year + span}}}",
        "",
        "layers:",
    ]
    if recipe == "political":
        snap = nearest_snapshot(year)
        lines += [
            "  polities:",
            "    source: historical_basemaps",
            f"    file: {snapshot_file(snap)}    # nearest snapshot to your date: {year_text(snap)}",
            "    name_field: NAME",
            "    smooth: 3",
            "    snap_to_rivers_km: 40",
            "    # focus: [Kingdom A, Kingdom B]   # colour only these; others are neutral",
            "    # labels: {Source name: Name to show}",
            "    # Your own, better borders: put a GeoJSON in my-data/ and add it under imports:",
        ]
    lines += [
        "  rivers:",
        "    show:",
        "      Nile: [Nile, Rosetta Branch, Damietta Branch]",
        "      Euphrates: [Euphrates, Firat, Al Furat]",
        "      Tigris: [Tigris, Dicle]",
        "    label: [Nile, Euphrates, Tigris]",
        "",
        "# Places: list names; `carto resolve` finds them. Add rank: 1 for capitals or major cities.",
        f"places_source: {gazetteer}     # pleiades (ancient), natural_earth (modern towns), whg, geonames",
        "places:",
        "  # - {name: Babylon, rank: 1}",
        "",
        "# Your own data (borders, routes, water), each with a citation and a certainty level:",
        "# imports:",
        "#   - {file: my-data/borders.geojson, kind: polities, name_field: name,",
        "#      cite: 'Author, Title (Year), p. 12', certainty: approximate}",
        "",
        "notes: []",
    ]
    return "\n".join(lines) + "\n"


def create(target: Path, recipe: str, title: str | None, area: str | list | None, year: int | None,
           page: str | None, ask=None, out=print) -> Path:
    d = userdata.defaults()
    first_time = not d
    ask = ask or (lambda q, default: input(f"{q} [{default}] ").strip() or default)
    recipe = recipe or (ask("What kind of map? " + " / ".join(RECIPES), d.get("recipe", "political"))
                        if first_time else d.get("recipe", "political"))
    title = title or ask("Title?", target.name.replace("-", " ").title())
    if area is None:
        reg = regions()
        if first_time:
            out("Areas: " + ", ".join(reg))
        area = ask("Area (a name above, or w,s,e,n)?", d.get("area", "middle-east"))
        if "," in str(area):
            area = [float(v) for v in str(area).split(",")]
    if year is None:
        y = ask("Year (negative = BC)?", str(d.get("year", -300)))
        year = int(y)
    page = page or d.get("page", "A4_landscape")
    target.mkdir(parents=True, exist_ok=True)
    (target / "my-data").mkdir(exist_ok=True)
    yml = target / "map.yaml"
    if yml.exists():
        raise FileExistsError(f"{yml} already exists; pick another name")
    yml.write_text(render(recipe, title, area, year, page), encoding="utf-8")
    userdata.remember_defaults(recipe=recipe, area=area if isinstance(area, str) else None, year=year, page=page)
    return yml
