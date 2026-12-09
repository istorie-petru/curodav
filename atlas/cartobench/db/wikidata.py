"""Wikidata, for towns and cities and for the capitals of the states Cliopatria knows.

Facts come through Wikidata's entity API (wbgetentities), for the items the other sources already link
to (Natural Earth towns, Cliopatria states, Pleiades places) and for the capitals those states name.
The query service (SPARQL) is only used to *discover* further towns in a region, and only when it
answers: when it rate-limits (as it does during an outage) the build goes on without discovery and says so.

Only statements that carry a real reference are imported: a reference that only says "imported from
Wikipedia" (P143, P4656) or "based on heuristic" (P887) does not count. What is imported: coordinates
(P625), inception (P571), dissolution (P576), population with its date (P1082 / P585), "capital of" with
its years (P1376) and the capitals of states (P36). Identifiers (Pleiades P1584, GeoNames P1566) are links,
kept as they are. Labels in Romanian and English come as names (cited as Wikidata labels).

Every answer is kept, reduced to these facts, as a file in the data packs (packs/wikidata/<hash>.json) and
pinned by checksum in packs/wikidata/sources.lock with the question and the day it was asked, so a build
can be repeated offline. (That lock lives with your data, not in the repository's sources.lock: the
answers are yours, asked for your regions on your day.)
Nothing is fetched again unless you ask (`carto db build --refresh-wikidata`).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import date

from .. import packs
from . import lpf

SPARQL = "https://query.wikidata.org/sparql"
API = "https://www.wikidata.org/w/api.php"
USER_AGENT = "Cartobench/0.9 (historical map builder; local database build)"
# kinds of settlement discovery asks for (instances of these, not their subclasses: the service is slow with those)
SETTLEMENT_CLASSES = ["Q515", "Q3957", "Q1549591", "Q5119", "Q486972", "Q1637706", "Q200250", "Q15661340",
                      "Q15640612", "Q532", "Q7930989", "Q1093829", "Q15284", "Q747074", "Q3389680"]
FACTS = ("P625", "P571", "P576", "P1082", "P1376", "P36")
IDS = ("P1584", "P1566")
WEAK_REFS = {"P143", "P4656", "P887", "P813", "P3452"}  # imported from / import URL / heuristic / retrieved / inferred
BATCH = 50
SPARQL_PAUSE = float(os.environ.get("CARTOBENCH_WIKIDATA_PAUSE", "62"))  # the query service asks for 1 a minute today
API_PAUSE = 1.0


class WikidataError(RuntimeError):
    pass


def lock_file():
    return packs.PACKS_DIR / "wikidata" / "sources.lock"


def read_lock() -> dict:
    f = lock_file()
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _lock_entry(name: str, query: str, sha: str, endpoint: str) -> None:
    lock = read_lock()
    lock[name] = {"sha256": sha, "query": query, "asked": date.today().isoformat(), "endpoint": endpoint}
    f = lock_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(lock, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _cached(name: str, refresh: bool):
    path = packs.PACKS_DIR / "wikidata" / name
    if path.exists() and not refresh:
        locked = read_lock().get(name)
        if locked and locked["sha256"] != packs.sha256(path):
            raise WikidataError(f"{path} differs from sources.lock")
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def _pin(name: str, data, query: str, endpoint: str):
    path = packs.PACKS_DIR / "wikidata" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    _lock_entry(name, query, packs.sha256(path), endpoint)
    return data


def _get(url: str, accept: str = "application/json", tries: int = 4, timeout: int = 120) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                               "Accept-Encoding": "gzip"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return json.loads(raw.decode("utf-8"))
        except Exception as e:  # a rate limit or a slow answer: wait and try again
            if attempt == tries - 1:
                raise WikidataError(f"Wikidata did not answer: {e}")
            retry = getattr(e, "headers", None) and e.headers.get("Retry-After")
            time.sleep(float(retry) if retry and str(retry).isdigit() else 5 * (attempt + 1))
    raise WikidataError("unreachable")


# --------------------------------------------------------------------------- the entity API (facts)

def _value(dv: dict):
    v = (dv or {}).get("value")
    t = (dv or {}).get("type")
    if t == "globecoordinate":
        return [round(v["longitude"], 6), round(v["latitude"], 6)]
    if t == "time":
        return lpf.year(v["time"].lstrip("+"))
    if t == "quantity":
        return int(float(v["amount"]))
    if t == "wikibase-entityid":
        return v.get("id")
    return v


def _ref_label(refs: list) -> str | None:
    """A short label for the first real reference of a statement ('P248:Q…', 'P854:<url>'); None when it
    has none (only 'imported from Wikipedia' and the like)."""
    for r in refs or []:
        for p, snaks in (r.get("snaks") or {}).items():
            if p in WEAK_REFS:
                continue
            for s in snaks:
                if s.get("datavalue"):
                    return f"{p}:{_value(s['datavalue'])}"
    return None


def reduce(entity: dict) -> dict:
    """An entity from wbgetentities, kept to what Cartobench uses: labels, sitelink count, identifiers and
    the referenced statements (with the reference they rest on) of FACTS; `dropped` counts the rest."""
    out = {"id": entity.get("id"), "labels": {k: v["value"] for k, v in (entity.get("labels") or {}).items()},
           "sitelinks": len(entity.get("sitelinks") or {}), "ids": {}, "claims": {}, "dropped": 0}
    for p, sts in (entity.get("claims") or {}).items():
        if p in IDS:
            out["ids"][p] = sorted({s["mainsnak"]["datavalue"]["value"] for s in sts
                                    if s.get("mainsnak", {}).get("datavalue")})
        if p not in FACTS:
            continue
        for s in sts:
            ms = s.get("mainsnak") or {}
            if not ms.get("datavalue") or s.get("rank") == "deprecated":
                continue
            ref = _ref_label(s.get("references"))
            if not ref:
                out["dropped"] += 1
                continue
            q = {k: _value(v[0]["datavalue"]) for k, v in (s.get("qualifiers") or {}).items()
                 if k in ("P585", "P580", "P582") and v and v[0].get("datavalue")}
            out["claims"].setdefault(p, []).append({"value": _value(ms["datavalue"]), "ref": ref,
                                                    "rank": s.get("rank"), **q})
    return out


def entities(qids, refresh: bool = False, fetch=None, log=lambda m: None) -> dict:
    """{Q…: reduced entity} for the ids asked, 50 at a time, each batch pinned."""
    qids = sorted({q for q in qids if q and str(q).startswith("Q")}, key=lambda q: int(q[1:]))
    out: dict = {}
    for i in range(0, len(qids), BATCH):
        part = qids[i:i + BATCH]
        query = "wbgetentities props=labels|claims|sitelinks languages=en|ro ids=" + "|".join(part)
        name = "ent-" + hashlib.sha1(query.encode()).hexdigest()[:20] + ".json"
        data = _cached(name, refresh)
        if data is None:
            log(f"  wikidata items {i + 1}–{i + len(part)} of {len(qids)}")
            url = API + "?" + urllib.parse.urlencode({"action": "wbgetentities", "ids": "|".join(part),
                                                       "props": "labels|claims|sitelinks", "languages": "en|ro",
                                                       "format": "json", "maxlag": "5"})
            raw = (fetch or _get)(url)
            if "error" in raw:
                raise WikidataError(f"Wikidata: {raw['error'].get('info')}")
            data = _pin(name, {q: reduce(e) for q, e in (raw.get("entities") or {}).items() if "missing" not in e},
                        query, API)
            if fetch is None:
                time.sleep(API_PAUSE)
        out.update(data)
    return out


# --------------------------------------------------------------------------- the query service (discovery)

def discover_query(bbox, min_sitelinks: int = 5) -> str:
    w, s, e, n = bbox
    classes = " ".join(f"wd:{c}" for c in SETTLEMENT_CLASSES)
    return f"""SELECT DISTINCT ?item WHERE {{
  SERVICE wikibase:box {{ ?item wdt:P625 ?c .
    bd:serviceParam wikibase:cornerSouthWest "Point({w} {s})"^^geo:wktLiteral ;
                    wikibase:cornerNorthEast "Point({e} {n})"^^geo:wktLiteral . }}
  VALUES ?class {{ {classes} }}
  ?item wdt:P31 ?class ; wikibase:sitelinks ?sl .
  FILTER(?sl >= {min_sitelinks})
}}"""


def discover(bbox, min_sitelinks: int = 5, refresh: bool = False, fetch=None) -> list[str]:
    """Ids of settlements in a box with at least `min_sitelinks` Wikipedia articles (one query, pinned).
    Raises WikidataError when the service does not answer (the caller goes on without)."""
    query = discover_query(bbox, min_sitelinks)
    name = "sparql-" + hashlib.sha1(query.encode()).hexdigest()[:20] + ".json"
    data = _cached(name, refresh)
    if data is None:
        url = SPARQL + "?" + urllib.parse.urlencode({"query": query, "format": "json"})
        raw = (fetch or (lambda u: _get(u, "application/sparql-results+json", tries=2, timeout=180)))(url)
        ids = sorted({b["item"]["value"].rsplit("/", 1)[-1] for b in raw.get("results", {}).get("bindings", [])})
        data = _pin(name, ids, query, SPARQL)
        if fetch is None:
            time.sleep(SPARQL_PAUSE)
    return data


# --------------------------------------------------------------------------- facts -> records

def _claims(e: dict, p: str) -> list:
    sts = e.get("claims", {}).get(p) or []
    pref = [s for s in sts if s.get("rank") == "preferred"]
    return pref or sts


def records(facts: dict, retrieved: str, only=None) -> list[dict]:
    """Reduced entities -> LPF place records. A place without a referenced coordinate keeps no geometry
    (it is matched to its Pleiades / Natural Earth record through the links)."""
    out = []
    for q, e in sorted(facts.items()):
        if only is not None and q not in only:
            continue
        url = f"https://www.wikidata.org/wiki/{q}"
        coords = _claims(e, "P625")
        geom = {"type": "Point", "coordinates": coords[0]["value"]} if coords else None
        inc = [c["value"] for c in _claims(e, "P571") if c["value"] is not None]
        dis = [c["value"] for c in _claims(e, "P576") if c["value"] is not None]
        inception, dissolved = (min(inc) if inc else None), (max(dis) if dis else None)
        pops = [{"value": c["value"], "when": c.get("P585"), "source": f"Wikidata {q} P1082 ({c['ref']})"}
                for c in e.get("claims", {}).get("P1082") or [] if isinstance(c["value"], int)]
        names = [lpf.name(e["labels"][lang], lang, source="Wikidata label", url=url)
                 for lang in ("en", "ro") if e["labels"].get(lang)]
        links = [{"type": "closeMatch", "identifier": f"pleiades:{p}"} for p in e.get("ids", {}).get("P1584", [])]
        links += [{"type": "closeMatch", "identifier": f"geonames:{g}"} for g in e.get("ids", {}).get("P1566", [])]
        rel = [{"relationType": "gvp:capitalOf", "relationTo": f"wd:{c['value']}", "when": lpf.when(c.get("P580"), c.get("P582")),
                "citations": [{"label": f"Wikidata {q} P1376 ({c['ref']})", "@id": url}]}
               for c in e.get("claims", {}).get("P1376") or []]
        out.append(lpf.feature("wd", q, e["labels"].get("en") or e["labels"].get("ro") or q, "place", geometry=geom,
                               start=inception, end=dissolved, names=names, links=links, relations=rel,
                               cb={"sitelinks": e.get("sitelinks", 0), "population": pops, "inception": inception,
                                   "dissolved": dissolved, "coordinates_referenced": geom is not None,
                                   "unreferenced_dropped": e.get("dropped", 0)},
                               url=url, retrieved=retrieved))
    return out


def capital_relations(facts: dict, polities) -> list[dict]:
    """The capitals (P36, referenced) of the states asked: [{polity, capital, start, end, source}]."""
    out = []
    for q in polities:
        for c in (facts.get(q) or {}).get("claims", {}).get("P36") or []:
            out.append({"polity": f"wd:{q}", "capital": f"wd:{c['value']}", "start": c.get("P580"),
                        "end": c.get("P582"), "source": f"Wikidata {q} P36 ({c['ref']})"})
    return out


def tiles(bbox, step: float = 10.0):
    w, s, e, n = bbox
    x = w
    while x < e:
        y = s
        while y < n:
            yield (round(x, 3), round(y, 3), round(min(x + step, e), 3), round(min(y + step, n), 3))
            y += step
        x += step


def fetch_region(bbox, polity_qids, place_qids, min_sitelinks: int = 5, refresh: bool = False, log=print,
                 fetch=None, discover_on: bool = True) -> tuple[list[dict], list[dict], dict]:
    """Facts for the places the other sources link to in a region (plus, when the query service answers,
    the other towns it finds there) and for the capitals of its states: (records, capitals, notes)."""
    retrieved = date.today().isoformat()
    notes = {"discovered": 0, "discovery": "off" if not discover_on else "ok"}
    places = set(place_qids)
    if discover_on:
        for t in tiles(bbox):
            try:
                found = discover(t, min_sitelinks, refresh, fetch)
            except WikidataError as e:  # a rate limit stops discovery; a broken answer skips one tile
                notes.setdefault("tiles_skipped", []).append(list(t))
                notes["discovery"] = f"partly skipped: {e}"
                log(f"  wikidata discovery: tile {t} skipped ({e})")
                if "429" in str(e):
                    notes["discovery"] = f"stopped (rate limit): {e}"
                    break
                continue
            notes["discovered"] += len(set(found) - places)
            places |= set(found)
    facts = entities(sorted(places | set(polity_qids)), refresh, fetch, log)
    caps = capital_relations(facts, polity_qids)
    missing = {c["capital"].split(":", 1)[1] for c in caps} - set(facts)
    if missing:
        facts.update(entities(sorted(missing), refresh, fetch, log))
    place_ids = (places | {c["capital"].split(":", 1)[1] for c in caps}) - set(polity_qids)
    recs = records(facts, retrieved, only=place_ids)
    notes["dropped_unreferenced"] = sum(facts[q].get("dropped", 0) for q in place_ids if q in facts)
    notes["items"] = len(facts)
    return recs, caps, notes
