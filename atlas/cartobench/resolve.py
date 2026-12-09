"""`carto resolve`: give every place in map.yaml coordinates from a gazetteer.

  resolved.yaml   one record per place (source, id, title, lat, lon, how it was decided).
                  Builds read only this file, so they stay offline and reproducible.
  needs-you.yaml  names Cartobench could not decide alone, as numbered options with a
                  default. Change `choice:` (or run `carto pick`), then build again.

Decisions you make are also remembered in your personal memory (userdata.py), so the
same name is not asked again on your next map.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from . import gazetteers as gz
from . import userdata
from .gazetteers import norm  # noqa: F401  (re-exported for older callers)

HEADER_NEEDS = ("# Names Cartobench could not decide alone. For each, set `choice:` to the option you\n"
                "# mean (a default is already picked) or run `carto pick`, then build again.\n")
HEADER_RESOLVED = ("# Written by `carto resolve`: where each place comes from. Builds read only this file.\n"
                   "# how: given (you gave the ID or coordinates), auto (one clear match),\n"
                   "#      chosen (you picked it), remembered (you picked it on an earlier map).\n")


def place_key(p: dict) -> str:
    base = p.get("name") or p.get("label")
    return f"{base} ({p['country']})" if p.get("country") else base


def _source(p: dict, cfg: dict) -> str:
    if "pleiades" in p:
        return "pleiades"
    if "at" in p:
        return "given"
    return p.get("source") or cfg.get("places_source", "pleiades")


def _map(project: Path) -> dict:
    from . import mapconfig
    return mapconfig.load(project / "map.yaml")[0]


def _read(path: Path) -> dict:
    return (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}


def _option_line(r: dict) -> str:
    desc = f" [{r['description']}]" if r.get("description") else ""
    return f"{r['title']} ({r['lat']:.2f}°N, {r['lon']:.2f}°E){desc} {r['uri']}"


def _clear(cands: list[dict]) -> bool:
    return len(cands) == 1 or (len(cands) > 1 and cands[0]["score"] - cands[1]["score"] >= 2.0)


def run(project: Path, refresh: bool = False, log=print) -> tuple[dict, dict]:
    cfg = _map(project)
    from .build import area_bbox
    bbox = area_bbox(cfg)
    per = cfg.get("period")
    period = (per["from"], per["to"]) if per else None
    rpath, npath = project / "resolved.yaml", project / "needs-you.yaml"
    old = {} if refresh else _read(rpath)
    old_needs = _read(npath)
    resolved: dict[str, dict] = {}
    needs: dict[str, dict] = {}
    todo: dict[str, list[tuple[str, dict]]] = {}  # source -> [(key, place)]
    errors: list[str] = []

    for p in cfg.get("places", []) or []:
        key, src = place_key(p), _source(p, cfg)
        if src == "pleiades" and "pleiades" in p:
            rec = gz.pleiades_by_id(p["pleiades"])
            if rec:
                resolved[key] = {**rec, "how": "given"}
            else:
                errors.append(f"{key}: Pleiades {p['pleiades']} not found in the local dump")
            continue
        if src == "given":
            lon, lat = p["at"]
            resolved[key] = {"source": "given", "id": None, "title": p.get("name"), "lat": float(lat),
                             "lon": float(lon), "precision": p.get("precision", "given"),
                             "uri": p.get("cite", ""), "description": p.get("cite", ""), "how": "given"}
            continue
        if isinstance(old.get(key), dict) and old[key].get("source") == src:
            resolved[key] = old[key]
            continue
        e = old_needs.get(key)
        if e and e.get("candidates") and e.get("choice") in e["candidates"] and e["choice"] != e.get("default"):
            rec = e["candidates"][e["choice"]]  # the person picked another option: decided
            resolved[key] = {**rec, "how": "chosen"}
            userdata.remember_choice(src, p.get("name"), rec["id"])
            continue
        todo.setdefault(src, []).append((key, p))

    for src, items in todo.items():
        try:
            if src == "whg":
                found = gz.whg_search_many([p.get("name") for _, p in items], bbox, period)
                results = {k: found.get(p.get("name"), []) for k, p in items}
            else:
                results = {k: gz.SEARCH[src](p.get("name"), bbox, period, p.get("country")) for k, p in items}
        except (gz.OnlineError, gz.secrets.MissingToken) as ex:
            for k, _ in items:
                errors.append(f"{k}: {src} lookup failed: {ex}")
            continue
        for key, p in items:
            cands = [c for c in results[key] if gz._in(bbox, c["lon"], c["lat"], pad=2.0)] or results[key]
            remembered = userdata.remembered_choice(src, p.get("name"))
            hit = next((c for c in cands if remembered is not None and c["id"] == remembered), None)
            if hit:
                resolved[key] = {**hit, "how": "remembered"}
            elif not cands:
                close = gz.pleiades_close_names(p.get("name")) if src == "pleiades" else []
                needs[key] = {"problem": f"no match in {src}", "choice": None,
                              "hint": ("similar names: " + ", ".join(close)) if close else
                                      "check the spelling, try another source:, or give at: [lon, lat]"}
            elif _clear(cands):
                resolved[key] = {**cands[0], "how": "auto"}
            else:
                opts = cands[:6]
                prev = old_needs.get(key, {})
                choice = prev.get("choice") if prev.get("choice") in range(1, len(opts) + 1) else 1
                needs[key] = {"problem": f"{len(cands)} places in {src} match this name", "default": 1,
                              "choice": choice,
                              "options": {i + 1: _option_line(r) for i, r in enumerate(opts)},
                              "candidates": {i + 1: r for i, r in enumerate(opts)}}

    rpath.write_text(HEADER_RESOLVED + yaml.safe_dump(resolved, sort_keys=True, allow_unicode=True, width=200),
                     encoding="utf-8")
    if needs:
        npath.write_text(HEADER_NEEDS + yaml.safe_dump(needs, sort_keys=True, allow_unicode=True, width=200),
                         encoding="utf-8")
    elif npath.exists():
        npath.unlink()
    for e in errors:
        log(f"  ! {e}")
    hows = [r["how"] for r in resolved.values()]
    log(f"  {len(resolved)} places resolved ({hows.count('auto')} automatically, {hows.count('remembered')} "
        f"remembered from earlier maps), {len(needs)} need you")
    return resolved, needs


def pick(project: Path, ask=input, out=print) -> int:
    """Go through needs-you.yaml interactively; Enter keeps the default."""
    npath = project / "needs-you.yaml"
    needs = _read(npath)
    cfg = _map(project)
    by_key = {place_key(p): p for p in cfg.get("places", []) or []}
    rpath = project / "resolved.yaml"
    resolved = _read(rpath)
    decided = 0
    for key, e in list(needs.items()):
        out(f"\n{key}: {e['problem']}")
        if not e.get("options"):
            out(f"  {e.get('hint', '')}")
            continue
        for i, line in e["options"].items():
            out(f"  {i}. {line}{'   (default)' if i == e.get('default') else ''}")
        a = ask(f"  Which one? [Enter = {e.get('choice') or 1}, s = skip] ").strip().lower()
        if a == "s":
            continue
        n = int(a) if a.isdigit() and int(a) in e["candidates"] else (e.get("choice") or 1)
        rec = e["candidates"][n]
        resolved[key] = {**rec, "how": "chosen"}
        p = by_key.get(key, {})
        userdata.remember_choice(_source(p, cfg), p.get("name", key), rec["id"])
        del needs[key]
        decided += 1
    rpath.write_text(HEADER_RESOLVED + yaml.safe_dump(resolved, sort_keys=True, allow_unicode=True, width=200),
                     encoding="utf-8")
    if needs:
        npath.write_text(HEADER_NEEDS + yaml.safe_dump(needs, sort_keys=True, allow_unicode=True, width=200),
                         encoding="utf-8")
    elif npath.exists():
        npath.unlink()
    return decided


def lookup(project: Path) -> tuple[dict[str, dict], list[str], list[str]]:
    """key -> record; keys with no usable answer; keys still on their default choice."""
    resolved = _read(project / "resolved.yaml")
    unresolved, defaulted = [], []
    for key, e in _read(project / "needs-you.yaml").items():
        ch = e.get("choice")
        if ch is None or ch not in (e.get("candidates") or {}):
            unresolved.append(key)
        else:
            resolved[key] = {**e["candidates"][ch], "how": "default"}
            defaulted.append(key)
    return resolved, unresolved, defaulted
