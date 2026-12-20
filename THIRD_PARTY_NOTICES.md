# Third-party notices

Curodav is AGPL-3.0 (see `LICENSE`). It ships or uses the following under their own licences. Vendored front-end files have their own
`NOTICE.md` next to them (`webapp/src/static/notebook/vendor`, `webapp/src/static/foliate`, `tools/pineart-web/LICENSE.pineart`).

## GeoNames place names

`webapp/src/data/captures_places.tsv.gz`: the names, regions, positions and populations of towns of 1,000 people or more, used by Curodav
Captures to say where a picture was taken. From GeoNames (https://www.geonames.org), https://download.geonames.org/export/dump/,
licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The list is a modified copy (columns left out, codes resolved to
names), made by `webapp/scripts/build_captures_places.py`. Place names from GeoNames; positions never leave the server.

## pillow-heif (optional)

Reads HEIC and HEIF pictures for Curodav Captures (`src/captures_heic.py`; the app runs without it). BSD-3-Clause. Its wheels bundle
libheif (LGPL-3.0), libde265 (LGPL-3.0) and x265 (GPL-2.0-or-later); their sources and licences are listed at
https://github.com/bigcat88/pillow_heif and in each wheel's `licenses` folder.

## Latin letters for Sound

`src/music_latin.py` reads Japanese with cutlet (MIT) and fugashi (MIT, BSD-3-Clause) over the UniDic dictionary in unidic-lite
(dictionary BSD, by the UniDic Consortium), Korean with koroman (MIT) and Chinese with pypinyin (MIT).

