# Third-party notices

Curodav is AGPL-3.0 (see `LICENSE`). It ships or uses the following under their own licences. Vendored front-end files have their own
`NOTICE.md` next to them (`webapp/src/static/notebook/vendor`, `webapp/src/static/foliate`, `webapp/src/static/pineart/LICENSE.pineart`).

## GeoNames place names

`webapp/src/data/captures_places.tsv.gz`: the names, regions, positions and populations of towns of 1,000 people or more, used by Curodav
Captures to say where a picture was taken. From GeoNames (https://www.geonames.org), https://download.geonames.org/export/dump/,
licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The list is a modified copy (columns left out, codes resolved to
names), made by `webapp/scripts/build_captures_places.py`. Place names from GeoNames; positions never leave the server.

## pillow-heif (optional)

Reads HEIC and HEIF pictures for Curodav Captures (`src/captures_heic.py`; the app runs without it). BSD-3-Clause. Its wheels bundle
libheif (LGPL-3.0), libde265 (LGPL-3.0) and x265 (GPL-2.0-or-later); their sources and licences are listed at
https://github.com/bigcat88/pillow_heif and in each wheel's `licenses` folder.

## Captures' local AI (optional)

Only on a server where `curodav-ctl apps captures ai install` was run; neither the packages nor the models ship with Curodav.
The models are downloaded from Hugging Face at a pinned revision and checked against their published hashes
(`webapp/src/apps/captures/ai/models.py`), into Captures' own data folder; they run on the server and send nothing anywhere.

- Smart search and look-alikes: [immich-app/ViT-B-16-SigLIP2__webli](https://huggingface.co/immich-app/ViT-B-16-SigLIP2__webli), Immich's ONNX
  export of Google's SigLIP 2 (ViT-B/16, WebLI), Apache-2.0.
- Faces: [immich-app/buffalo_l](https://huggingface.co/immich-app/buffalo_l), Immich's ONNX export of InsightFace's buffalo_l (SCRFD
  detection, ArcFace recognition). **Non-commercial research use only**, under InsightFace's model licence
  (https://github.com/deepinsight/insightface#license). A server that is run commercially must not install the `faces` model.
- Python packages (the `ai` extra): onnxruntime (MIT), numpy (BSD-3-Clause), tokenizers (Apache-2.0), onnx (Apache-2.0) and what they bring in.

## Latin letters for Sound

`src/music_latin.py` reads Japanese with cutlet (MIT) and fugashi (MIT, BSD-3-Clause) over the UniDic dictionary in unidic-lite
(dictionary BSD, by the UniDic Consortium), Korean with koroman (MIT) and Chinese with pypinyin (MIT).

