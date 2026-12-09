Data files shipped with Curodav.

| file | what | source and licence |
|------|------|--------------------|
| captures_places.tsv.gz | every town of 1,000 people or more, with country, first-level region, position and population, used by Curodav Captures to name where a picture was taken | GeoNames, https://download.geonames.org/export/dump/ (cities1000.zip, countryInfo.txt, admin1CodesASCII.txt), licensed CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Reduced to the columns named here by `scripts/build_captures_places.py`. |

Attribution: place names come from GeoNames (https://www.geonames.org), CC BY 4.0. The list is a modified copy: columns left out, names and codes resolved to text. The data was downloaded on 2026-12-07; GeoNames updates it often, and rebuilding is one command (the script's docstring says how).
