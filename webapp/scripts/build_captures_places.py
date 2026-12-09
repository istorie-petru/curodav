"""Builds the place-name list Curodav Captures ships (`src/data/captures_places.tsv.gz`) from GeoNames.

Usage: python scripts/build_captures_places.py <folder holding cities1000.txt, countryInfo.txt and admin1CodesASCII.txt>

The files come from https://download.geonames.org/export/dump/ (cities1000.zip holds cities1000.txt). GeoNames data is licensed
CC BY 4.0; see THIRD_PARTY_NOTICES. Only the columns needed to name a place are kept: name, country, first-level region,
latitude, longitude and population, one tab-separated line per town of 1,000 people or more, biggest first.
"""

from __future__ import annotations

import gzip
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "data" / "captures_places.tsv.gz"


def _read(path: Path) -> list[list[str]]:
    return [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]


def build(source: Path, out: Path = OUT) -> int:
    countries = {row[0]: row[4] for row in _read(source / "countryInfo.txt") if len(row) > 4}
    regions = {row[0]: row[1] for row in _read(source / "admin1CodesASCII.txt") if len(row) > 1}
    rows = []
    for cells in _read(source / "cities1000.txt"):
        try:
            name, lat, lon, code, region, population = cells[1], float(cells[4]), float(cells[5]), cells[8], cells[10], int(cells[14] or 0)
        except (IndexError, ValueError):
            continue
        rows.append((population, name, countries.get(code, code), regions.get(f"{code}.{region}", ""), lat, lon))
    rows.sort(key=lambda r: (-r[0], r[1]))
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8", compresslevel=9) as handle:
        for population, name, country, region, lat, lon in rows:
            handle.write(f"{name}\t{country}\t{region}\t{lat:.4f}\t{lon:.4f}\t{population}\n")
    return len(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    print(f"{build(Path(sys.argv[1]))} places written to {OUT}")
