"""Cartobench's local database (0.9): places, states, water and relief from named, free sources, in
Linked Places Format, with every value's source and id. See docs/database.md.

    build(regions)          import the packs (and Wikidata for the regions asked), match, index
    places(bbox, year, lang) the catalog's question: towns and cities there in that year, most important first
    gaps(region, year)       what is missing or disagrees
    refresh(id)              ask a record's source for its current version
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

from .. import packs, paths
from . import importers, lpf, store, wikidata

__all__ = ["build", "places", "gaps", "refresh", "status", "store", "lpf"]


def _write(name: str, feats: list, meta: dict) -> Path:
    return lpf.write(store.db_dir() / "sources" / f"{name}.lpf.json", feats, meta)


def build(regions: list[str] | None = None, wikidata_on: bool = True, refresh_wikidata: bool = False,
          min_sitelinks: int = 5, log=print, sources=("pleiades", "natural_earth", "cliopatria"),
          discover: bool = True) -> dict:
    """Import the local packs, then Wikidata for the regions asked (if any), then match and index."""
    import time
    from .. import catalog, recipes
    t0 = time.time()
    today = date.today().isoformat()
    counts = {}
    pk = packs.PACKS_DIR
    if "pleiades" in sources:
        f = importers.pleiades(pk / "pleiades" / "pleiades-places-latest.csv.gz",
                               pk / "pleiades" / "pleiades-names-latest.csv.gz", today)
        _write("pleiades", f, {"source": "Pleiades", "licence": "CC BY 3.0", "built": today})
        counts["pleiades"] = len(f)
        log(f"  pleiades: {len(f)} places")
    if "natural_earth" in sources:
        f = importers.natural_earth(pk / "natural_earth", today)
        _write("natural-earth", f, {"source": "Natural Earth", "licence": "public domain", "built": today})
        counts["natural_earth"] = len(f)
        log(f"  natural earth: {len(f)} records")
    clio = _load("cliopatria")  # the states as last imported (when only Wikidata is asked again)
    if "cliopatria" in sources:
        clio = importers.cliopatria(pk / "cliopatria" / "cliopatria.geojson.zip", today)
        _write("cliopatria", clio, {"source": "Cliopatria (Seshat)", "licence": "CC BY 4.0", "built": today})
        counts["cliopatria"] = len(clio)
        log(f"  cliopatria: {len(clio)} states")
    notes = {}
    if wikidata_on and regions:
        reg = recipes.regions()
        caps_all: list = []
        caps_file = store.db_dir() / "capitals.json"
        if caps_file.exists():
            caps_all = json.loads(caps_file.read_text(encoding="utf-8"))
        ne = _load("natural-earth")
        for r in regions:
            bbox = tuple(reg[r]["bbox"]) if r in reg else catalog.resolve_area(r)[1]
            qids = sorted({link["identifier"].split(":", 1)[1] for c in clio
                           for link in c.get("links") or [] if link["identifier"].startswith("wd:")
                           and _overlaps((c.get("cb") or {}).get("extent"), bbox)})
            towns = sorted({link["identifier"].split(":", 1)[1] for f in ne
                            if f["properties"]["cb_type"] == "place" and f.get("geometry")
                            and _inside(f["geometry"]["coordinates"], bbox)
                            for link in f.get("links") or [] if link["identifier"].startswith("wd:")})
            log(f"  wikidata for {r}: {len(towns)} towns, the capitals of {len(qids)} states")
            recs, caps, nt = wikidata.fetch_region(bbox, qids, towns, min_sitelinks, refresh_wikidata, log=log,
                                                   discover_on=discover)
            _write(f"wikidata-{_slug(r)}", recs, {"source": "Wikidata", "licence": "CC0", "built": today,
                                                  "region": r, "bbox": list(bbox), "referenced_only": True, **nt})
            counts[f"wikidata-{_slug(r)}"] = len(recs)
            notes[r] = nt
            keys = {(c["polity"], c["capital"], c.get("start"), c.get("end")) for c in caps}
            caps_all = [c for c in caps_all if (c["polity"], c["capital"], c.get("start"), c.get("end")) not in keys] + caps
        caps_file.parent.mkdir(parents=True, exist_ok=True)
        caps_file.write_text(json.dumps(caps_all, ensure_ascii=False), encoding="utf-8")
    idx = store.build_index(log)
    size = sum(f.stat().st_size for f in store.db_dir().rglob("*") if f.is_file())
    return {**counts, **idx, "wikidata": notes, "seconds": round(time.time() - t0, 1), "bytes": size}


def _load(name: str) -> list:
    f = store.db_dir() / "sources" / f"{name}.lpf.json"
    return lpf.read(f)["features"] if f.exists() else []


def _inside(c, bbox) -> bool:
    return bbox[0] <= c[0] <= bbox[2] and bbox[1] <= c[1] <= bbox[3]


def _overlaps(ext, bbox) -> bool:
    return bool(ext) and not (ext[2] < bbox[0] or ext[0] > bbox[2] or ext[3] < bbox[1] or ext[1] > bbox[3])


def _slug(s) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def status() -> dict:
    con = store.connect()
    if con is None:
        return {"built": None}
    meta = dict(con.execute("SELECT k, v FROM meta").fetchall())
    by_type = dict(con.execute("SELECT type, count(*) FROM records GROUP BY type").fetchall())
    files = {f.name: f.stat().st_size for f in store.source_files()}
    return {**meta, "types": by_type, "datasets": files, "bytes": sum(f.stat().st_size for f in store.db_dir().rglob("*") if f.is_file())}


# --------------------------------------------------------------------------- the catalog's question

def _exists(row, year: int, modern_from: int) -> bool:
    s, e = row["start"], row["end"]
    if s is not None and s > year:
        return False
    if e is not None and e < year:
        return False
    if s is None and e is None:
        return year >= modern_from  # no dates at all (a town of today): only on a modern map
    return True


def _pop_at(pops: list, year: int):
    """A sourced population count of about that year (taken between 30 years before and 10 after), the
    latest such; an undated count (Natural Earth's) only on a map of today. None when there is none: a
    count from another century says nothing about the town in this one."""
    dated = [p for p in pops if p.get("when") is not None and year - 30 <= p["when"] <= year + 10]
    if dated:
        return max(dated, key=lambda p: p["when"])["value"]
    if year >= 1990:
        undated = [p for p in pops if p.get("when") is None]
        if undated:
            return undated[0]["value"]
        recent = [p for p in pops if p.get("when") is not None and p["when"] >= 1990]
        return max(recent, key=lambda p: p["when"])["value"] if recent else None
    return None


def state_qids(con, state_titles: list[str]) -> dict:
    """{state title: {wd:Q…}} for states named as in Cliopatria (their Wikidata ids from Cliopatria)."""
    out: dict = {}
    for st in state_titles or []:
        # every id of the state: its Wikidata id (Wikidata's capitals) and its own ids (your edits)
        rows = con.execute("""SELECT DISTINCT l.id FROM names n JOIN records r ON r.cbid = n.cbid
                              JOIN links l ON l.cbid = r.cbid
                              WHERE r.type = 'polity' AND n.toponym = ?""", (st,)).fetchall()
        out[st] = {r["id"] for r in rows}
    return out


def capitals_of(state_titles: list[str], year: int, con=None) -> list[dict]:
    """Capitals in that year of states named as in Cliopatria, from Wikidata P36 (referenced statements),
    each with the place's cb id when the database has it. [{state, capital, cbid, start, end, source}]"""
    con = con or store.connect()
    if con is None:
        return []
    out = []
    for st, qids in state_qids(con, state_titles).items():
        for q in qids:
            for c in con.execute('SELECT * FROM capitals WHERE polity = ?', (q,)).fetchall():
                if (c["start"] is None or c["start"] <= year) and (c["end"] is None or year <= c["end"]):
                    row = con.execute("SELECT cbid FROM links WHERE id = ?", (c["capital"],)).fetchone()
                    out.append({"state": st, "capital": c["capital"], "cbid": row["cbid"] if row else None,
                                "start": c["start"], "end": c["end"], "source": c["source"]})
    return out


def _alive_polity_qids(con, year: int, bbox) -> set:
    w, s, e, n = bbox
    rows = con.execute("""SELECT DISTINCT x.id FROM records r JOIN links x ON x.cbid = r.cbid
                          WHERE r.type = 'polity' AND (r.start IS NULL OR r.start <= ?)
                          AND (r."end" IS NULL OR r."end" >= ?)""", (year, year)).fetchall()
    return {r["id"] for r in rows}


def places(bbox, year: int, lang: str = "en", modern_from: int = 1950, states: list[str] | None = None) -> list[dict] | None:
    """Towns and cities in bbox in that year from the index, with the name in `lang` when one exists
    (else none: the catalog flags it), their source ids, and what their rank rests on (capital in that
    year, a dated population count, how often Wikipedia writes about them, Pleiades' names and
    connections). None when the database has not been built: the catalog then reads the packs directly."""
    con = store.connect()
    if con is None:
        return None
    w, s, e, n = bbox
    rows = con.execute("""SELECT r.* FROM records r JOIN pos p ON p.id = r.rowid
                          WHERE p.minx <= ? AND p.maxx >= ? AND p.miny <= ? AND p.maxy >= ? AND r.type = 'place'
                          AND r.lon IS NOT NULL""", (e, w, n, s)).fetchall()
    if not rows:
        return None
    qids = {q for qs in state_qids(con, states or []).values() for q in qs} if states else _alive_polity_qids(con, year, bbox)
    capital_cb = {c["cbid"] for c in capitals_of(states or [], year, con) if c["cbid"]}
    out = []
    for r in rows:
        if not (w <= r["lon"] <= e and s <= r["lat"] <= n) or not _exists(r, year, modern_from):
            continue
        flags = json.loads(r["flags"] or "{}")
        if flags.get("pleiades_modern"):
            continue
        if flags.get("pleiades_modern_type") and r["start_source"] == "Pleiades" and year <= 640 \
                and not (flags.get("pleiades_first_name") is not None and flags["pleiades_first_name"] <= year
                         <= (flags.get("pleiades_last_name") or year)):
            continue  # a town of today in Pleiades, with no ancient name: not on a map of antiquity
        caps = [c for c in json.loads(r["capital_of"]) if (c["start"] is None or c["start"] <= year)
                and (c["end"] is None or year <= c["end"])]
        is_cap = r["cbid"] in capital_cb or any(c["of"] in qids for c in caps)
        nm = con.execute('SELECT toponym, source, start, "end" FROM names WHERE cbid = ? AND lang = ?',
                         (r["cbid"], lang)).fetchall()
        edited = [x for x in nm if str(x["source"]).startswith("your edit")]
        dated = [x for x in nm if x["start"] is not None or x["end"] is not None]
        valid = [x for x in dated if (x["start"] is None or x["start"] - 50 <= year) and (x["end"] is None or year <= x["end"] + 50)]
        undated = [x for x in nm if x["start"] is None and x["end"] is None]
        # a name with no dates (a Wikidata label, a Natural Earth name) is today's name: on an older map only
        # when the place has no older record (Pleiades) whose names the catalog can use instead
        last = flags.get("pleiades_last_name")
        modern_ok = year >= modern_from or not flags.get("pleiades") or (last is not None and year > last + 50)
        row = (edited or valid or (undated if modern_ok else []) or [None])[0]
        pop = _pop_at(json.loads(r["population"]), year)
        score = (1.5 * math.log10(pop) if pop else 0.0) + 2.5 * math.log1p(r["sitelinks"] or 0) \
            + 0.8 * math.log1p(r["connections"] or 0) + 1.2 * math.log1p(flags.get("pleiades_names") or 0)
        members = json.loads(r["members"])
        ids = {}
        for m in members:
            sch, v = m.split(":", 1)
            ids.setdefault({"pleiades": "pleiades", "ne": "natural_earth", "wd": "wikidata", "clio": "cliopatria"}.get(sch, sch), v)
        for x in con.execute("SELECT id FROM xlinks WHERE cbid = ?", (r["cbid"],)).fetchall():
            sch, v = x["id"].split(":", 1)
            ids.setdefault({"wd": "wikidata"}.get(sch, sch), v)
        # a Pleiades place whose names all ended long before, with no name for this year: its record
        # is kept, but a town of the same place from another source is preferred (Köln, not Ara Ubiorum)
        stale = row is None and flags.get("pleiades") and last is not None and year > last + 50
        out.append({"cbid": r["cbid"], "members": members, "stale": bool(stale), "ids": ids, "lon": r["lon"], "lat": r["lat"],
                    "title": r["title"], "name": row["toponym"] if row else None,
                    "name_source": row["source"] if row else None, "capital": is_cap,
                    "population": pop, "score": score, "start": r["start"], "end": r["end"],
                    "start_source": r["start_source"], "pleiades": flags.get("pleiades"),
                    "pleiades_title": flags.get("pleiades_title"),
                    "related": flags.get("pleiades_related", False)})
    return out
