# Atlas

Curodav's map engine. It began as Cartobench (0.10, the map maker and the database editor) and is maintained here; the standalone
Cartobench is archived. Curodav runs it in its own virtual environment and worker:

- `sudo curodav-ctl atlas install` makes the environment (`requirements.txt`) and downloads the base data packs (pinned in `sources.lock`).
- Maps are folders in C: > Maps (`CARTOBENCH_MAPS`); data packs, your data library and the place database live in the Atlas folder
  next to the library (`XDG_DATA_HOME`), the lock of downloaded packs too (`CARTOBENCH_LOCK`).
- The map maker runs on 127.0.0.1 and Curodav shows it under /atlas/maker (`CARTOBENCH_BASE`). Builds use the SVG renderer; QGIS is
  not used on the server.
- `python -m cartobench.cli quiz <map>` writes the blank map of a worksheet (build/quiz/).

The commands, the map.yaml settings and the styles are those of Cartobench: `python -m cartobench.cli --help`.
