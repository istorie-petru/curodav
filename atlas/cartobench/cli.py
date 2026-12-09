"""Command line.

  carto new <folder>           start a map from a recipe (asks less the more you use it)
  carto build [folder]         SVG, PDF, PNG, sources.bib, report.json in <folder>/build
  carto preview [folder] -w    quick PNG; with --watch, rebuilt every time you save
  carto resolve [folder]       look up place names; unclear ones go to needs-you.yaml
  carto pick [folder]          answer needs-you.yaml interactively
  carto fetch [folder]         download the data a map needs (once)
  carto token set|list|remove  API tokens for online gazetteers, stored locally
  carto config contact <text>  contact sent to online gazetteers that ask for one
  carto web                    the map maker: make map.yaml files in your browser
  carto paths                  where Cartobench keeps settings, your data, packs and caches
  carto cache clear            empty the build cache (stages kept between builds)
  carto data list|validate     your data library (types and datasets)
  carto data new-type <id>     a data type of your own
  carto data import <file> --type T --dataset D [--map col=key …]
  carto data export T/D [--format geojson|csv]
  carto data migrate           move data packs and caches out of the repository (pre-0.8 layout)
  carto data refresh T/D/ID    ask an item's source (Pleiades) for its current record
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import yaml

from . import packs, userdata


class UserError(Exception):
    def __init__(self, msg: str, hint: str = ""):
        super().__init__(msg)
        self.hint = hint


def _project(arg: str | None) -> Path:
    p = Path(arg or ".")
    if not (p / "map.yaml").exists():
        raise UserError(f"No map.yaml in {p.resolve()}.",
                        "Run this inside a map folder, give the folder (`carto build maps/sumer`), "
                        "or start one with `carto new <name>`.")
    return p


def _bbox(cfg) -> list:
    from .recipes import regions
    a = cfg.get("area", {})
    return a.get("bbox") or regions()[a["region"]]["bbox"]


# --------------------------------------------------------------------------- commands

def cmd_new(args) -> int:
    from . import recipes
    area = args.area
    if area and "," in area:
        area = [float(v) for v in area.split(",")]
    yml = recipes.create(Path(args.folder), args.recipe, args.title, area, args.year, args.page)
    print(f"Created {yml}")
    print(f"Next: add places to it, then `carto preview {args.folder} --watch` while you edit.")
    userdata.hint("new-flags", "`carto new <name> --recipe city-states --area sumer --year -2500` "
                               "skips the questions entirely.")
    return 0


def _fetch_for(project: Path, quiet=False) -> None:
    log = (lambda m: None) if quiet else print
    packs.fetch_files(log=log)
    from . import mapconfig
    cfg = mapconfig.load(project / "map.yaml")[0]
    pol = (cfg.get("layers") or {}).get("polities") or {}
    if pol.get("source") and pol.get("file"):
        packs.fetch_pattern(pol["source"], pol["file"], log=log)
    sea = (cfg.get("layers") or {}).get("ancient_sea") or {}
    if sea.get("method") == "bathtub":
        if "region" in sea:
            bbox = tuple(sea["region"])
        else:
            b = _bbox(cfg)
            bbox = (b[0] - 3, b[1] - 1.5, b[2] + 3, b[3] + 1.5)
        packs.fetch_tiles(bbox, int(sea.get("zoom", 8)), log=log)


def cmd_fetch(args) -> int:
    print("Fetching data packs into data/packs/ …")
    if args.project:
        _fetch_for(_project(args.project))
    else:
        packs.fetch_files()
    print(f"Done. Checksums written to {packs.LOCK_FILE.name}.")
    return 0


def cmd_resolve(args) -> int:
    from . import resolve
    project = _project(args.project)
    print(f"Resolving place names for {project} …")
    _, needs = resolve.run(project, refresh=args.refresh)
    if needs:
        print(f"\n{len(needs)} name(s) need you: {', '.join(needs)}")
        print(f"Run `carto pick {args.project or '.'}` to choose, or edit needs-you.yaml.")
    return 0


def cmd_pick(args) -> int:
    from . import resolve
    project = _project(args.project)
    if not (project / "needs-you.yaml").exists():
        print("Nothing to decide: every place is resolved.")
        return 0
    n = resolve.pick(project)
    print(f"\n{n} decided; Cartobench will remember them on your next maps.")
    return 0


def _build(project: Path, formats, dpi, renderer, quiet=False, style=None, map_only=False):
    from .build import build
    _fetch_for(project, quiet=True)  # no-op when everything is already local
    t = time.time()
    res = build(project, formats=formats, dpi=dpi, renderer=renderer, log=(lambda m: None) if quiet else print,
                style=style, map_only=map_only)
    return res, time.time() - t


def _print_warnings(ws):
    if ws:
        print(f"\n{len(ws)} note(s):")
        for w in ws:
            print(f"  • {w}")


def cmd_cache(args) -> int:
    from . import paths, stagecache
    if args.action == "clear":
        freed = stagecache.clear()
        print(f"Emptied {paths.cache_dir() / 'build'} ({_size(freed)}).")
    return 0


def cmd_build(args) -> int:
    if args.no_cache:
        from . import stagecache
        stagecache.disable()
    project = _project(args.project)
    print(f"Building {project} …")
    res, dt = _build(project, args.formats.split(","), args.dpi, args.renderer, style=args.style,
                     map_only=args.map_only)
    print(f"Wrote {', '.join(res['written'])} to {res['out']} in {dt:.1f}s")
    _print_warnings(res["warnings"])
    userdata.hint("preview", "`carto preview --watch` rebuilds a quick PNG every time you save map.yaml.")
    return 0


WATCHED = ("map.yaml", "overrides.yaml", "needs-you.yaml", "resolved.yaml")


def _stamp(project: Path) -> float:
    files = [project / f for f in WATCHED] + list((project / "my-data").glob("*"))
    return max((f.stat().st_mtime for f in files if f.exists()), default=0)


def cmd_quiz(args) -> int:
    from .quiz import build_quiz
    project = _project(args.project)
    _fetch_for(project, quiet=True)
    info = build_quiz(project, dpi=args.dpi, log=lambda m: None)
    print(f"Wrote build/quiz/map.png and places.json ({len(info['places'])} places)")
    return 0


def cmd_preview(args) -> int:
    project = _project(args.project)
    renderer = args.renderer or "svg"  # the fast one, unless asked otherwise
    opened, last = False, None
    while True:
        stamp = _stamp(project)
        if stamp != last:
            last = stamp
            try:
                fmts = ["png"] if renderer == "qgis" else ["svg", "png"]
                res, dt = _build(project, fmts, 110, renderer, quiet=True)
                png = res["out"] / "map.png"
                print(f"[{time.strftime('%H:%M:%S')}] preview updated in {dt:.1f}s: {png}"
                      + (f" ({len(res['warnings'])} notes)" if res["warnings"] else ""))
                if not opened and not args.no_open:
                    subprocess.Popen(["xdg-open", str(png)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    opened = True
            except Exception as e:  # keep watching through mistakes in map.yaml
                if not args.watch:
                    raise
                msg, hint = _friendly(e)
                print(f"[{time.strftime('%H:%M:%S')}] ✗ {msg}" + (f"\n  {hint}" if hint else ""))
        if not args.watch:
            return 0
        time.sleep(1.0)


def cmd_token(args) -> int:
    from . import secrets
    if args.action == "list":
        print(f"Stored in: {secrets.backend_name()}")
        for name, desc, state in secrets.status():
            print(f"  {name:9} {state:12} {desc}")
        return 0
    if not args.name:
        raise UserError("Which service?", f"One of: {', '.join(secrets.KNOWN)}")
    if args.action == "set":
        print(secrets.KNOWN.get(args.name, args.name))
        value = getpass.getpass("Paste it here (nothing is shown while you type): ").strip()
        if not value:
            print("Nothing entered; unchanged.")
            return 1
        print(f"Saved in {secrets.set_(args.name, value)}.")
        return 0
    print("Removed." if secrets.remove(args.name) else "There was nothing saved.")
    return 0


def cmd_web(args) -> int:
    from .web.server import serve
    serve(port=args.port, open_browser=not args.no_open)
    return 0


def cmd_config(args) -> int:
    data = userdata.load()
    data[args.key] = args.value
    userdata.save(data)
    print("Saved.")
    return 0


# --------------------------------------------------------------------------- errors

def _friendly(e: Exception) -> tuple[str, str]:
    from . import gazetteers, secrets
    from .library import LibraryError
    if isinstance(e, LibraryError):
        return str(e), "See docs/data-library.md, or run `carto data validate`."
    if isinstance(e, UserError):
        return str(e), e.hint
    if isinstance(e, secrets.MissingToken):
        return str(e), ""
    if isinstance(e, gazetteers.OnlineError):
        return f"Online lookup failed: {e}", "Check the connection or token; builds still work from saved answers."
    if isinstance(e, yaml.YAMLError):
        mark = getattr(e, "problem_mark", None)
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        return (f"map.yaml could not be read{where}: {getattr(e, 'problem', e)}",
                "Common causes: no space after ':', tabs instead of spaces, or an unclosed [ or {.")
    if isinstance(e, FileNotFoundError):
        return str(e), "Run `carto fetch <folder>` to download missing data."
    if isinstance(e, KeyError):
        return f"map.yaml is missing the setting {e}", "Compare with a fresh recipe: `carto new test`."
    if isinstance(e, FileExistsError):
        return str(e), ""
    return f"{type(e).__name__}: {e}", "Run again with --debug to see the full error."


def _size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def _du(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


def cmd_paths(args) -> int:
    from . import paths
    for what, where, note in paths.describe():
        print(f"  {what:<15} {where}  ({_size(_du(where))}; {note})")
    if paths.LEGACY_PACKS.exists() and any(paths.LEGACY_PACKS.iterdir()) and paths.packs_dir() != paths.LEGACY_PACKS:
        print(f"  note: {paths.LEGACY_PACKS} still holds files ({_size(_du(paths.LEGACY_PACKS))}); "
              "`carto data migrate` moves what is not in the new place yet.")
    return 0


def cmd_data(args) -> int:
    from . import library, paths
    act = args.action
    if act == "migrate":
        before_p, before_c = _du(paths.LEGACY_PACKS), _du(paths.LEGACY_CACHE)
        print(f"Moving {_size(before_p)} of data packs to {paths.data_dir() / 'packs'}")
        print(f"   and {_size(before_c)} of caches to {paths.cache_dir()} …")
        res = paths.migrate()
        # every pack file must still match sources.lock after the move
        bad = []
        lock = packs.read_lock()
        for pack_id, files in lock.items():
            for name, meta in files.items():
                f = paths.data_dir() / "packs" / pack_id / name
                if f.exists() and meta.get("sha256") and packs.sha256(f) != meta["sha256"]:
                    bad.append(f"{pack_id}/{name}")
        print(f"Moved {_size(res['packs'])} of packs and {_size(res['cache'])} of caches.")
        if res["kept"]:
            print(f"  {len(res['kept'])} file(s) were already in the new place and were left where they were, "
                  f"e.g. {res['kept'][0]}")
        if bad:
            raise UserError(f"{len(bad)} moved file(s) differ from sources.lock: {', '.join(bad[:5])}",
                            "Run `carto fetch` to download them again.")
        print("Checksums match sources.lock. Cartobench now reads the packs from the new place.")
        return 0
    if act == "list":
        types = library.types()
        sets = library.datasets()
        print(f"Library: {paths.library_dir()}")
        for tid, t in types.items():
            mine = [d for d in sets if d["_type"] == tid]
            where = "built-in" if t["_builtin"] else "yours"
            print(f"  {tid:<10} {library.type_name(t):<22} {t['geometry']:<5} {t.get('time', 'exists'):<6} ({where})"
                  + "".join(f"\n      {d['_id']}: {len(d['items'])} item(s) — {d.get('title', '')}" for d in mine))
        for d in sets:
            if d["_type"] not in types:
                print(f"  ! {d['_type']}/{d['_id']}: no type '{d['_type']}'")
        return 0
    if act == "validate":
        types, n = library.types(), 0
        for d in paths.types_dirs():
            for f in sorted(d.glob("*.yaml")) if d.exists() else []:
                errs = library.validate_type(yaml.safe_load(f.read_text()) or {})
                for e in errs:
                    print(f"  {f}: {e}")
                n += len(errs)
        for d in library.datasets():
            for e in library.validate_dataset(d, types.get(d["_type"])):
                print(f"  {d['_path']}: {e}")
                n += 1
        print("Everything is in order." if not n else f"{n} problem(s).")
        return 1 if n else 0
    if act == "new-type":
        if not args.target:
            raise UserError("carto data new-type <id> --name 'Treaty' --plural 'Treaties' --geometry point")
        spec = {"id": args.target, "names": {"en": {"one": args.name or args.target.capitalize(),
                                                     "many": args.plural or (args.name or args.target.capitalize()) + "s"}},
                "geometry": args.geometry, "time": args.time, "fields": {}}
        f = library.new_type(spec)
        print(f"Wrote {f}. Add fields and a style there; datasets go in {paths.library_dir() / args.target}/.")
        return 0
    if act == "import":
        if not (args.target and args.type and args.dataset):
            raise UserError("carto data import <file> --type battle --dataset my-battles [--map name=Battle lon=x …]")
        text = Path(args.target).read_text(encoding="utf-8")
        rows = library.read_rows(text, Path(args.target).suffix.lstrip("."))
        mapping = dict(m.split("=", 1) for m in args.map or [])
        if not mapping:  # columns with the usual names map themselves
            cols = {c.lower(): c for c in (rows[0] if rows else {})}
            for key, alts in {"id": ["id"], "name": ["name", "name_en", "title"], "name_ro": ["name_ro"],
                              "lon": ["lon", "lng", "longitude", "x"], "lat": ["lat", "latitude", "y"],
                              "pleiades": ["pleiades"], "date": ["date", "year"], "from": ["from", "start"],
                              "to": ["to", "end"], "through": ["through", "stops"], "cite": ["cite", "source"]}.items():
                c = next((cols[a] for a in alts if a in cols), None)
                if c:
                    mapping[key] = c
            if "name_ro" in mapping:
                mapping["name_en"] = mapping.get("name")
        n = library.import_rows(args.type, args.dataset, rows, mapping, {"title": args.title or args.dataset})
        print(f"Imported {n} item(s) into {library.dataset_path(args.type, args.dataset)}.")
        return 0
    if act == "export":
        if not args.target or "/" not in args.target:
            raise UserError("carto data export <type>/<dataset> [--format geojson|csv]")
        tid, ds = args.target.split("/", 1)
        print(library.export(tid, ds, args.format), end="")
        return 0
    if act == "refresh":
        if not args.target or args.target.count("/") != 2:
            raise UserError("carto data refresh <type>/<dataset>/<item id> [--apply]")
        tid, ds, iid = args.target.split("/")
        changes = library.refresh_item(tid, ds, iid, apply=args.apply)
        if not changes:
            print(f"{args.target}: as the source has it.")
        for k, (old, new) in changes.items():
            print(f"  {k}: {old!r} -> {new!r}")
        print("Kept under `source:` in the item." + ("" if args.apply else " (--apply also moves `at` to the source's point.)"))
        return 0
    raise UserError(f"unknown action {act}")


def cmd_db(args) -> int:
    from . import db
    from .db import gaps as gaps_mod, refresh as refresh_mod, store
    if args.action == "build":
        r = db.build(args.region or None, wikidata_on=not args.no_wikidata, refresh_wikidata=args.refresh_wikidata,
                     min_sitelinks=args.min_sitelinks, discover=not args.no_discover)
        print(f"\n✓ {r['records']} records ({r['source_records']} from the sources), {r['review']} matches to review, "
              f"{r['bytes'] / 1e6:.0f} MB, {r['seconds']} s")
        for k, v in r.items():
            if k not in ("records", "source_records", "review", "bytes", "seconds", "wikidata"):
                print(f"  {k}: {v}")
        for reg, nt in (r.get("wikidata") or {}).items():
            print(f"  wikidata {reg}: {nt.get('items')} items, {nt.get('dropped_unreferenced')} statements left out "
                  f"(no reference); discovery: {nt.get('discovery')}")
        return 0
    if args.action == "status":
        st = db.status()
        if not st.get("built"):
            print("The database has not been built yet: carto db build [--region …]")
            return 0
        print(f"Built {st['built']}: {st['records']} records, {st['review']} matches to review, {st['bytes'] / 1e6:.0f} MB")
        print("  " + ", ".join(f"{k} {v}" for k, v in sorted(st["types"].items())))
        for name, size in st["datasets"].items():
            print(f"  {name}  {size / 1e6:.1f} MB")
        print(f"  in {store.db_dir()}")
        return 0
    if args.action == "gaps":
        if not args.region or args.year is None:
            print("carto db gaps --region <region> --year <year> [--lang ro] [--json]")
            return 2
        g = gaps_mod.gaps(args.region[0], args.year, args.lang)
        print(json.dumps(g, ensure_ascii=False, indent=1) if args.json else gaps_mod.text(g))
        return 0
    if args.action == "refresh":
        if not args.target:
            print("carto db refresh <pleiades:id | wd:Qid | wikidata | wikidata-<region>>")
            return 2
        ch = refresh_mod.refresh(args.target)
        for rid, lines in ch.items():
            if lines:
                print(rid)
                print("\n".join(lines))
        print(f"\n✓ {sum(1 for v in ch.values() if v)} records changed; your edits are kept")
        return 0
    if args.action == "edit":
        if not args.target or not args.cite:
            print('carto db edit <record id> --cite "where it comes from" [--name ro=… en=…] [--start Y] [--end Y]')
            return 2
        names = dict(kv.split("=", 1) for kv in args.name or [])
        fields = {k: v for k, v in (("start", args.start), ("end", args.end)) if v is not None}
        store.edit(args.target, args.cite, names, fields)
        store.build_index(lambda m: None)
        print(f"✓ {args.target}: your edit is kept in {store.db_dir() / 'overlay.json'}")
        return 0
    if args.action == "review":
        m = store.db_dir() / "matches.json"
        for q in (json.loads(m.read_text(encoding="utf-8"))["review"] if m.exists() else []):
            print(f"{q['record']} ~ {', '.join(q['candidates'])}: {q['reason']}")
        return 0
    return 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="carto", description="Sourced, publication-ready historical maps.")
    ap.add_argument("--debug", action="store_true", help="show full errors")
    sub = ap.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new", help="start a map from a recipe")
    n.add_argument("folder")
    n.add_argument("--recipe", choices=["political", "city-states", "blank"])
    n.add_argument("--title")
    n.add_argument("--area", help="a named region (config/regions.yaml) or w,s,e,n")
    n.add_argument("--year", type=int, help="negative for BC")
    n.add_argument("--page", choices=["A4_landscape", "A4_portrait", "A3_landscape", "A3_portrait"])
    n.set_defaults(func=cmd_new)

    b = sub.add_parser("build", help="build SVG, PDF, PNG, sources.bib and report.json")
    b.add_argument("project", nargs="?")
    b.add_argument("--formats", default="svg,pdf,png")
    b.add_argument("--dpi", type=int, default=300)
    b.add_argument("--renderer", choices=["svg", "qgis"], default=None,
                   help="qgis (default when QGIS is installed; writes build/) or svg (writes build/svg/)")
    b.add_argument("--style", help="build once in another style, e.g. monochrome (goes to build/<style>/)")
    b.add_argument("--map-only", action="store_true",
                   help="also export just the map (no title, legend or notes) as SVG, PNG, JPEG and PDF in build/map-only/")
    b.add_argument("--no-cache", action="store_true",
                   help="compute every stage again (the build cache in ~/.cache/cartobench/build is not used)")
    b.set_defaults(func=cmd_build)

    qz = sub.add_parser("quiz", help="the blank map of a worksheet: no place names, and where each place is")
    qz.add_argument("project", nargs="?")
    qz.add_argument("--dpi", type=int, default=200)
    qz.set_defaults(func=cmd_quiz)

    pv = sub.add_parser("preview", help="quick PNG; --watch rebuilds on every save")
    pv.add_argument("project", nargs="?")
    pv.add_argument("-w", "--watch", action="store_true")
    pv.add_argument("--renderer", choices=["svg", "qgis"], default=None, help="default: svg (fast)")
    pv.add_argument("--no-open", action="store_true", help="do not open the image viewer")
    pv.set_defaults(func=cmd_preview)

    r = sub.add_parser("resolve", help="look up place names; unclear ones go to needs-you.yaml")
    r.add_argument("project", nargs="?")
    r.add_argument("--refresh", action="store_true", help="look everything up again")
    r.set_defaults(func=cmd_resolve)

    pk = sub.add_parser("pick", help="answer needs-you.yaml interactively")
    pk.add_argument("project", nargs="?")
    pk.set_defaults(func=cmd_pick)

    f = sub.add_parser("fetch", help="download the data packs (and what a map needs)")
    f.add_argument("project", nargs="?")
    f.set_defaults(func=cmd_fetch)

    t = sub.add_parser("token", help="API tokens for online gazetteers (stored locally, never shown)")
    t.add_argument("action", choices=["set", "list", "remove"])
    t.add_argument("name", nargs="?", help="whg or geonames")
    t.set_defaults(func=cmd_token)

    wb = sub.add_parser("web", help="the map maker: make map.yaml files in your browser")
    wb.add_argument("--port", type=int, default=8765)
    wb.add_argument("--no-open", action="store_true", help="do not open the browser")
    wb.set_defaults(func=cmd_web)

    ca = sub.add_parser("cache", help="the build cache: carto cache clear")
    ca.add_argument("action", choices=["clear"])
    ca.set_defaults(func=cmd_cache)

    pa = sub.add_parser("paths", help="where settings, your data, packs and caches are kept")
    pa.set_defaults(func=cmd_paths)

    dt = sub.add_parser("data", help="your data library: list, validate, new-type, import, export, migrate")
    dt.add_argument("action", choices=["list", "validate", "new-type", "import", "export", "migrate", "refresh"])
    dt.add_argument("--apply", action="store_true", help="refresh: also take the source's point")
    dt.add_argument("target", nargs="?", help="new-type: the id; import: the file; export: type/dataset")
    dt.add_argument("--type")
    dt.add_argument("--dataset")
    dt.add_argument("--title")
    dt.add_argument("--map", nargs="*", help="import: key=column, e.g. name=Battle lon=X lat=Y date=Year")
    dt.add_argument("--format", default="geojson", choices=["geojson", "csv", "lpf"])
    dt.add_argument("--name", help="new-type: the name of one item, e.g. Treaty")
    dt.add_argument("--plural", help="new-type: the name of many, e.g. Treaties")
    dt.add_argument("--geometry", default="point", choices=["point", "line", "area", "any"])
    dt.add_argument("--time", default="exists", choices=["exists", "event"])
    dt.set_defaults(func=cmd_data)

    d = sub.add_parser("db", help="the local database: build, status, gaps, refresh, edit, review")
    d.add_argument("action", choices=["build", "status", "gaps", "refresh", "edit", "review"])
    d.add_argument("target", nargs="?", help="refresh / edit: a record id (pleiades:…, wd:Q…) or a dataset")
    d.add_argument("--region", action="append", help="build: regions to ask Wikidata about; gaps: the region")
    d.add_argument("--year", type=int)
    d.add_argument("--lang", default="ro")
    d.add_argument("--json", action="store_true")
    d.add_argument("--no-wikidata", action="store_true", help="build from the local packs only")
    d.add_argument("--no-discover", action="store_true", help="no Wikidata query service (only the items linked)")
    d.add_argument("--refresh-wikidata", action="store_true", help="ask Wikidata again (else its pinned answers)")
    d.add_argument("--min-sitelinks", type=int, default=5)
    d.add_argument("--cite", help="edit: where the change comes from (required)")
    d.add_argument("--name", nargs="*", help="edit: lang=name, e.g. ro=Colonia")
    d.add_argument("--start", type=int)
    d.add_argument("--end", type=int)
    d.set_defaults(func=cmd_db)

    c = sub.add_parser("config", help="personal settings")
    c.add_argument("key", choices=["contact"])
    c.add_argument("value")
    c.set_defaults(func=cmd_config)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        if args.debug or os.environ.get("CARTOBENCH_DEBUG"):
            raise
        msg, hint = _friendly(e)
        print(f"\n✗ {msg}", file=sys.stderr)
        if hint:
            print(f"  {hint}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
