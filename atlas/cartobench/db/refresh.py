"""Ask a record's original source for its current version: `carto db refresh <id | dataset>`.

    pleiades:<id>   Pleiades' JSON API (title, point, names with their languages and years)
    wd:Q<id>        Wikidata's entity API (referenced statements only, as in the build)
    wikidata-<region> / wikidata    every Wikidata answer of that region (or of all regions) asked again

The new version replaces the old one in the source layer (sources/<dataset>.lpf.json), the change is shown
as a diff, and the index is made again. Your edits (overlay.json) are never touched: they still apply.
Natural Earth and Cliopatria come as whole files: refresh them with `carto fetch` and `carto db build`.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import date

from . import lpf, store, wikidata

PLEIADES_JSON = "https://pleiades.stoa.org/places/{}/json"


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": wikidata.USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def pleiades_record(answer: dict, old: dict | None, retrieved: str) -> dict:
    """Pleiades' JSON for one place -> its record (the types and connections stay from the dump)."""
    pid = str(answer.get("id") or (old or {}).get("properties", {}).get("src_id"))
    url = f"https://pleiades.stoa.org/places/{pid}"
    pt = answer.get("reprPoint")
    names = []
    for n in answer.get("names") or []:
        t = (n.get("romanized") or n.get("attested") or "").split(",")[0].strip()
        if t:
            names.append(lpf.name(t, n.get("language") or "", n.get("start"), n.get("end"), "Pleiades", url))
    starts = [n["when"]["timespans"][0].get("start", {}).get("in") for n in names if n.get("when")]
    ends = [n["when"]["timespans"][0].get("end", {}).get("in") for n in names if n.get("when")]
    lo = min((lpf.year(s) for s in starts if s is not None), default=None)
    hi = max((lpf.year(e) for e in ends if e is not None), default=None)
    old = old or {}
    if lo is None and hi is None:
        lo, hi = lpf.span(old.get("when"))
    return lpf.feature(
        "pleiades", pid, (answer.get("title") or old.get("properties", {}).get("title") or pid).split("/")[0].strip(),
        old.get("properties", {}).get("cb_type") or "place",
        geometry={"type": "Point", "coordinates": [round(pt[0], 6), round(pt[1], 6)]} if pt else old.get("geometry"),
        start=lo, end=hi, names=names or old.get("names"), types=old.get("types"),
        cb={k: v for k, v in (old.get("cb") or {}).items() if k not in ("sources", "_dataset")}
        | {"modified": answer.get("modified")}, url=url, retrieved=retrieved)


def diff(old: dict | None, new: dict) -> list[str]:
    """What changed, line by line."""
    if old is None:
        return [f"+ new record {new['@id']}"]
    out = []
    o_t, n_t = old["properties"]["title"], new["properties"]["title"]
    if o_t != n_t:
        out.append(f"  title: {o_t} → {n_t}")
    og, ng = (old.get("geometry") or {}).get("coordinates"), (new.get("geometry") or {}).get("coordinates")
    if og != ng:
        out.append(f"  point: {og} → {ng}")
    if lpf.span(old.get("when")) != lpf.span(new.get("when")):
        out.append(f"  years: {lpf.span(old.get('when'))} → {lpf.span(new.get('when'))}")
    key = lambda n: (n.get("lang") or "", n["toponym"])
    on, nn = {key(n) for n in old.get("names") or []}, {key(n) for n in new.get("names") or []}
    out += [f"  + name {t} ({lang or '?'})" for lang, t in sorted(nn - on)]
    out += [f"  - name {t} ({lang or '?'})" for lang, t in sorted(on - nn)]
    for k in ("population", "inception", "dissolved", "sitelinks"):
        if (old.get("cb") or {}).get(k) != (new.get("cb") or {}).get(k):
            out.append(f"  {k}: {(old.get('cb') or {}).get(k)} → {(new.get('cb') or {}).get(k)}")
    ol = {r.get("relationTo") for r in old.get("relations") or []}
    nl = {r.get("relationTo") for r in new.get("relations") or []}
    if ol != nl:
        out.append(f"  capital of: {sorted(ol)} → {sorted(nl)}")
    return out


def _find(record_id: str):
    """(dataset file, collection, index) of a record in the source layer."""
    for f in store.source_files():
        col = lpf.read(f)
        for i, feat in enumerate(col["features"]):
            if feat["@id"] == record_id:
                return f, col, i
    return None, None, None


def refresh(target: str, fetch=None, log=print, rebuild: bool = True) -> dict:
    """Refresh one record (pleiades:…, wd:Q…) or a Wikidata dataset; returns {id: [changes]}."""
    today = date.today().isoformat()
    changes: dict = {}
    if target.startswith("pleiades:"):
        pid = target.split(":", 1)[1]
        f, col, i = _find(target)
        old = col["features"][i] if f else None
        new = pleiades_record((fetch or _get_json)(PLEIADES_JSON.format(pid)), old, today)
        changes[target] = diff(old, new)
        if f is None:
            f = store.db_dir() / "sources" / "pleiades.lpf.json"
            col = lpf.read(f) if f.exists() else lpf.collection([], {"source": "Pleiades"})
            col["features"].append(new)
        else:
            col["features"][i] = new
        lpf.write(f, col["features"], col.get("cb") or {})
    elif target.startswith("wd:"):
        q = target.split(":", 1)[1]
        facts = wikidata.entities([q], refresh=True, fetch=fetch)
        new = (wikidata.records(facts, today) or [None])[0]
        if new is None:
            raise KeyError(f"Wikidata has no item {q}")
        f, col, i = _find(target)
        old = col["features"][i] if f else None
        changes[target] = diff(old, new)
        if f is None:
            f = store.db_dir() / "sources" / "wikidata-edits.lpf.json"
            col = lpf.read(f) if f.exists() else lpf.collection([], {"source": "Wikidata", "licence": "CC0"})
            col["features"].append(new)
        else:
            col["features"][i] = new
        lpf.write(f, col["features"], col.get("cb") or {})
    elif target.startswith("wikidata"):
        from . import build
        regions = [lpf.read(f)["cb"].get("region") for f in store.source_files()
                   if f.name.startswith("wikidata-") and (target == "wikidata" or f.name == f"{target}.lpf.json")]
        regions = [r for r in regions if r]
        if not regions:
            raise KeyError(f"no Wikidata dataset '{target}' (carto db status lists them)")
        before = {feat["@id"]: feat for r in regions
                  for feat in lpf.read(store.db_dir() / "sources" / f"wikidata-{r}.lpf.json")["features"]}
        build(regions, refresh_wikidata=True, sources=(), log=log)
        after = {feat["@id"]: feat for r in regions
                 for feat in lpf.read(store.db_dir() / "sources" / f"wikidata-{r}.lpf.json")["features"]}
        for k, v in after.items():
            d = diff(before.get(k), v)
            if d:
                changes[k] = d
        changes.update({k: ["- gone from the source"] for k in set(before) - set(after)})
        return changes
    else:
        raise KeyError(f"'{target}': a record id (pleiades:<id>, wd:Q<id>) or a Wikidata dataset (wikidata, wikidata-<region>)")
    if rebuild:
        store.build_index(log)
    return changes
