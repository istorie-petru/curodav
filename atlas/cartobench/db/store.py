"""The local database on disk, matching across sources, your edits, and the index.

    ~/.local/share/cartobench/db/
        sources/<dataset>.lpf.json   one dataset per source (and per Wikidata region): the source layer
        capitals.json                states' capitals with their years (Wikidata P36, referenced)
        matches.json                 which records are the same place, and the review queue
        overlay.json                 your edits, each with a citation; never touched by a refresh
        index.sqlite                 made from all of the above (`carto db build`); never the source of truth

Matching: records that name each other's ids are one place (Natural Earth's Wikidata id, Wikidata's
Pleiades id P1584 and GeoNames id P1566). Then, carefully, one name and a short distance: exactly one
candidate with the same name within MATCH_KM is merged; more than one goes to the review queue.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import unicodedata
from datetime import date
from pathlib import Path

from .. import paths
from . import lpf

MATCH_KM = 3.0      # same name and this close: the same place
REVIEW_KM = 25.0    # same name and this close, but more than one candidate: ask
PRIORITY = ("wd", "pleiades", "ne", "clio", "geonames", "lib", "imp")


def db_dir() -> Path:
    return paths.data_dir() / "db"


def index_path() -> Path:
    return db_dir() / "index.sqlite"


def source_files() -> list[Path]:
    d = db_dir() / "sources"
    return sorted(d.glob("*.lpf.json")) if d.exists() else []


def load_sources() -> list[dict]:
    out = []
    for f in source_files():
        for feat in lpf.read(f)["features"]:
            feat.setdefault("cb", {})["_dataset"] = f.name
            out.append(feat)
    return out


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"\(.*?\)|[^a-z0-9 ]", " ", s)
    return " ".join(s.split())


def km(a, b) -> float:
    (x1, y1), (x2, y2) = a, b
    dx = (x2 - x1) * 111.32 * math.cos(math.radians((y1 + y2) / 2))
    return math.hypot(dx, (y2 - y1) * 110.57)


def _point(f):
    g = f.get("geometry")
    if g and g.get("type") == "Point":
        return tuple(g["coordinates"][:2])
    return None


# --------------------------------------------------------------------------- matching

def match(records: list[dict], same=(), different=()) -> dict:
    """{"clusters": {cb id: [member ids]}, "review": [...]}: by ids first, then your decisions (`same`,
    `different`: pairs of record ids), then one name close by."""
    ids = {r["@id"] for r in records}
    apart = {frozenset(p) for p in different}
    decided = {i for p in [*same, *different] for i in p}  # you decided these: no name match on top of it
    parent = {i: i for i in ids}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for r in records:  # 1. the ids the sources give each other
        for link in r.get("links") or []:
            other = link.get("identifier")
            if other in ids and frozenset((r["@id"], other)) not in apart:
                union(r["@id"], other)
    for a, b in same:  # your decisions
        if a in ids and b in ids:
            union(a, b)
    # 2. one name, close by, between places of different sources not linked yet
    places = [r for r in records if r["properties"]["cb_type"] == "place" and _point(r)]
    grid: dict = {}
    for r in places:
        x, y = _point(r)
        for n in {norm(nm["toponym"]) for nm in r.get("names") or []} | {norm(r["properties"]["title"])}:
            if n:
                grid.setdefault((n, int(x // 0.5), int(y // 0.5)), []).append(r)
    review = []
    near: dict = {}  # record id -> {source: [(km, other id)]}: who else has its name close by
    for r in places:
        src = r["properties"]["src"]
        if r["@id"] in decided:
            continue
        x, y = _point(r)
        cands = {}
        for n in {norm(nm["toponym"]) for nm in r.get("names") or []} | {norm(r["properties"]["title"])}:
            for gx in (int(x // 0.5) - 1, int(x // 0.5), int(x // 0.5) + 1):
                for gy in (int(y // 0.5) - 1, int(y // 0.5), int(y // 0.5) + 1):
                    for o in grid.get((n, gx, gy), []):
                        if o["properties"]["src"] != src and find(o["@id"]) != find(r["@id"]) and o["@id"] not in decided \
                                and frozenset((o["@id"], r["@id"])) not in apart:
                            d = km((x, y), _point(o))
                            if d <= REVIEW_KM:
                                cands[o["@id"]] = (o, d)
        by_src: dict = {}
        for oid, (o, d) in cands.items():
            by_src.setdefault(o["properties"]["src"], []).append((d, oid))
        near[r["@id"]] = {k: sorted(v) for k, v in by_src.items()}
    for r in places:  # merged only when each is the other's one candidate (both ways), and close
        rid, src = r["@id"], r["properties"]["src"]
        for s, lst in near.get(rid, {}).items():
            back = near.get(lst[0][1], {}).get(src, [])
            if len(lst) == 1 and lst[0][0] <= MATCH_KM and len(back) == 1 and back[0][1] == rid:
                union(rid, lst[0][1])
            else:
                pair = sorted([rid, lst[0][1]])
                review.append({"record": pair[0], "candidates": [i for _, i in lst] if pair[0] == rid else [rid],
                               "reason": "same name, more than one candidate" if len(lst) > 1 or len(back) > 1 else
                                         f"same name, {lst[0][0]:.1f} km apart",
                               "km": round(lst[0][0], 1)})
    clusters: dict = {}
    for i in ids:
        clusters.setdefault(find(i), []).append(i)
    out = {}
    for members in clusters.values():
        best = min(members, key=lambda m: (PRIORITY.index(m.split(":")[0]) if m.split(":")[0] in PRIORITY else 9, m))
        out["cb:" + best.replace(":", "-")] = sorted(members)
    seen, uniq = set(), []
    for q in review:
        k = (q["record"], tuple(q["candidates"]))
        if k not in seen:
            seen.add(k)
            uniq.append(q)
    return {"clusters": out, "review": uniq}


# --------------------------------------------------------------------------- your edits

def overlay() -> dict:
    """Your edits in force, folded (overlay.py)."""
    from . import overlay as ov
    return ov.state()


def edit(record_id: str, citation: str, names: dict | None = None, fields: dict | None = None) -> list:
    """Your change to a record (any member id or its cb id): names per language and fields such as
    start / end, with the citation that supports it. Kept apart from the sources (overlay.py)."""
    from . import overlay as ov
    if not citation or not citation.strip():
        raise ValueError("every edit needs a citation (where it comes from)")
    out = [ov.add(record_id, "name.add", {"lang": k, "toponym": v}, citation) for k, v in (names or {}).items() if v]
    out += [ov.add(record_id, "field.set", {"field": k, "value": v}, citation) for k, v in (fields or {}).items()]
    return out


# --------------------------------------------------------------------------- the index

SCHEMA = """
CREATE TABLE records (cbid TEXT PRIMARY KEY, type TEXT, title TEXT, lon REAL, lat REAL, start INTEGER, "end" INTEGER,
  sitelinks INTEGER, connections INTEGER, population TEXT, capital_of TEXT, members TEXT, sources TEXT, extent TEXT,
  start_source TEXT, end_source TEXT, edited INTEGER, flags TEXT);
CREATE TABLE names (cbid TEXT, lang TEXT, toponym TEXT, start INTEGER, "end" INTEGER, source TEXT);
CREATE INDEX names_cbid ON names(cbid);
CREATE TABLE links (cbid TEXT, id TEXT);
CREATE INDEX links_id ON links(id);
CREATE TABLE xlinks (cbid TEXT, id TEXT);
CREATE INDEX xlinks_cbid ON xlinks(cbid);
CREATE TABLE capitals (polity TEXT, capital TEXT, start INTEGER, "end" INTEGER, source TEXT);
CREATE INDEX capitals_polity ON capitals(polity);
CREATE VIRTUAL TABLE pos USING rtree(id, minx, maxx, miny, maxy);
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
"""


def _merged(members: list[dict]) -> dict:
    """One place from its records: geometry, existence and names, each from the best source that has it."""
    by = {m["@id"].split(":")[0]: m for m in members}
    pls = [m for m in members if m["@id"].startswith("pleiades:")]
    if len(pls) > 1:  # two Pleiades records of one place: the ancient one (not "settlement-modern"), best connected
        by["pleiades"] = min(pls, key=lambda m: ("settlement-modern" in {t.get("label") for t in m.get("types") or []},
                                                 -((m.get("cb") or {}).get("connections") or 0), m["@id"]))
    geom_from = next((by[s] for s in ("pleiades", "wd", "ne", "clio") if s in by and _point(by[s])), None)
    start = end = None
    start_src = end_src = None
    if "wd" in by and by["wd"]["cb"].get("inception") is not None:
        start, start_src = by["wd"]["cb"]["inception"], "Wikidata P571"
    elif "pleiades" in by:
        start, start_src = lpf.span(by["pleiades"].get("when"))[0], "Pleiades"
    elif "clio" in by:
        start, start_src = lpf.span(by["clio"].get("when"))[0], "Cliopatria"
    elif "imp" in by and by["imp"].get("when"):
        start, start_src = lpf.span(by["imp"]["when"])[0], "your import: " + str((by["imp"].get("cb") or {}).get("cite"))
    if "wd" in by and by["wd"]["cb"].get("dissolved") is not None:
        end, end_src = by["wd"]["cb"]["dissolved"], "Wikidata P576"
    elif "pleiades" in by:
        end, end_src = lpf.span(by["pleiades"].get("when"))[1], "Pleiades"
    elif "clio" in by:
        end, end_src = lpf.span(by["clio"].get("when"))[1], "Cliopatria"
    elif "imp" in by and by["imp"].get("when"):
        end, end_src = lpf.span(by["imp"]["when"])[1], "your import: " + str((by["imp"].get("cb") or {}).get("cite"))
    pops = [p for m in members for p in (m.get("cb") or {}).get("population") or []]
    caps = [{"of": r["relationTo"], "start": lpf.span(r.get("when"))[0], "end": lpf.span(r.get("when"))[1],
             "source": (r.get("citations") or [{}])[0].get("label")}
            for m in members for r in m.get("relations") or [] if r.get("relationType") == "gvp:capitalOf"]
    title = (by.get("wd") or by.get("pleiades") or by.get("ne") or members[0])["properties"]["title"]
    ext = next(((m.get("cb") or {}).get("extent") for m in members if (m.get("cb") or {}).get("extent")), None)
    pl = by.get("pleiades")
    flags = {}
    if pl:
        types = {t.get("label") for t in pl.get("types") or []}
        # names attested before 1500 (ancient, late antique, medieval); Pleiades' modern names are not counted
        old = [lpf.span(n.get("when")) for n in pl.get("names") or []
               if (lpf.span(n.get("when"))[0] is not None and lpf.span(n.get("when"))[0] < 1500)]
        ends = [e for _, e in old]
        flags = {"pleiades": pl["properties"]["src_id"], "pleiades_names": len(pl.get("names") or []),
                 "pleiades_title": pl["properties"]["title"],
                 # the last year a name of the place is attested in Pleiades (after it, today's name is fine)
                 "pleiades_last_name": max([e for e in ends if e is not None], default=None),
                 # a modern town recorded by Pleiades and by no other source: today's towns come from NE / Wikidata
                 "pleiades_modern": "settlement-modern" in types and len(by) == 1,
                 "pleiades_modern_type": "settlement-modern" in types,
                 "pleiades_first_name": min([b for b, _ in old], default=None),
                 "pleiades_related": (pl.get("cb") or {}).get("precision") == "related"}
    return {"type": next((m["properties"]["cb_type"] for m in members if m["properties"]["cb_type"] == "place"),
                         members[0]["properties"]["cb_type"]),
            "title": title, "point": _point(geom_from) if geom_from else None, "start": start, "end": end,
            "start_source": start_src, "end_source": end_src,
            "sitelinks": max([(m.get("cb") or {}).get("sitelinks") or 0 for m in members] or [0]),
            "connections": max([(m.get("cb") or {}).get("connections") or 0 for m in members] or [0]),
            "population": pops, "capital_of": caps, "extent": ext,
            "names": [(n.get("lang") or "", n["toponym"], *lpf.span(n.get("when")),
                       (n.get("citations") or [{}])[0].get("label") or m["properties"]["src"])
                      for m in members for n in m.get("names") or []],
            "sources": [s for m in members for s in (m.get("cb") or {}).get("sources") or []], "flags": flags}


def pending_files() -> list[Path]:
    d = db_dir() / "pending"
    return sorted(d.glob("*.lpf.json")) if d.exists() else []


def all_records(st: dict | None = None) -> list[dict]:
    """The source layer, plus the imported records you accepted."""
    recs = load_sources()
    st = st if st is not None else overlay()
    for f in pending_files():
        name = f.name[:-len(".lpf.json")]
        for feat in lpf.read(f)["features"]:
            d = st["imports"].get((name, feat["properties"]["src_id"]))
            if d and d["op"] == "import.accept":
                feat.setdefault("cb", {})["_dataset"] = f.name
                out_cite = (feat.get("cb") or {}).get("cite")
                feat["cb"]["accepted"] = d["cite"] or out_cite
                recs.append(feat)
    return recs


def _decisions(st: dict, by_id: dict) -> tuple[list, list]:
    same = list(st["same"])
    for (ds, iid), d in st["imports"].items():
        if d["op"] == "import.accept" and d.get("as"):
            same.append((f"imp:{ds}/{iid}", d["as"]))
    return same, list(st["different"])


def _apply(mm: dict, cbid: str, members: list, st: dict) -> list:
    """Your edits on a merged record (they win over the sources); returns the edit ids applied."""
    edits = [st["records"][k] for k in dict.fromkeys([cbid, *members]) if k in st["records"]]
    applied = []
    for e in edits:
        f = e["fields"]
        if "start" in f:
            mm["start"], mm["start_source"] = f["start"], "your edit"
        if "end" in f:
            mm["end"], mm["end_source"] = f["end"], "your edit"
        if "point" in f and f["point"]:
            mm["point"] = tuple(f["point"])
        if "title" in f and f["title"]:
            mm["title"] = f["title"]
        hidden = set(e["hidden"])
        if hidden:
            mm["names"] = [n for n in mm["names"] if (n[0], n[1]) not in hidden and ("", n[1]) not in hidden]
        mm["names"] = list(e["names"]) + mm["names"]
        applied += e["edits"]
    return applied


def _write_cluster(con, cbid: str, members: list, by_id: dict, st: dict) -> None:
    mm = _merged([by_id[i] for i in members])
    applied = _apply(mm, cbid, members, st)
    pt = mm["point"]
    cur = con.execute('INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
        cbid, mm["type"], mm["title"], pt[0] if pt else None, pt[1] if pt else None, mm["start"], mm["end"],
        mm["sitelinks"], mm["connections"], json.dumps(mm["population"]), json.dumps(mm["capital_of"]),
        json.dumps(members), json.dumps(mm["sources"], ensure_ascii=False), json.dumps(mm["extent"]),
        mm["start_source"], mm["end_source"], len(applied), json.dumps(mm["flags"])))
    rid = cur.lastrowid
    if pt:
        con.execute("INSERT INTO pos VALUES (?,?,?,?,?)", (rid, pt[0], pt[0], pt[1], pt[1]))
    elif mm["extent"]:
        e = mm["extent"]
        con.execute("INSERT INTO pos VALUES (?,?,?,?,?)", (rid, e[0], e[2], e[1], e[3]))
    con.executemany("INSERT INTO names VALUES (?,?,?,?,?,?)", [(cbid, *nm) for nm in mm["names"]])
    con.executemany("INSERT INTO links VALUES (?,?)", [(cbid, i) for i in members])
    ext = sorted({link["identifier"] for i in members for link in by_id[i].get("links") or []})
    con.executemany("INSERT INTO xlinks VALUES (?,?)", [(cbid, x) for x in ext])
    con.executemany("INSERT INTO links VALUES (?,?)", [(cbid, x) for x in ext if x not in members])


def _capitals(st: dict) -> list:
    caps_file = db_dir() / "capitals.json"
    caps = json.loads(caps_file.read_text(encoding="utf-8")) if caps_file.exists() else []
    hidden = {tuple(h) for h in st["hidden_capitals"]}
    caps = [c for c in caps if (c["polity"], c["capital"], c.get("start"), c.get("end")) not in hidden]
    return caps + st["capitals"]


def build_index(log=print) -> dict:
    """Make index.sqlite from the source layer, the matches, the capitals and your edits."""
    st = overlay()
    recs = all_records(st)
    by_id = {r["@id"]: r for r in recs}
    same, different = _decisions(st, by_id)
    m = match(recs, same, different)
    (db_dir() / "matches.json").write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    tmp = index_path().with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    n = 0
    for cbid, members in m["clusters"].items():
        _write_cluster(con, cbid, members, by_id, st)
        n += 1
    con.executemany("INSERT INTO capitals VALUES (?,?,?,?,?)",
                    [(c["polity"], c["capital"], c.get("start"), c.get("end"), c.get("source")) for c in _capitals(st)])
    con.executemany("INSERT INTO meta VALUES (?,?)", [("built", date.today().isoformat()), ("records", str(n)),
                                                     ("review", str(len(m["review"])))])
    con.commit()
    con.close()
    tmp.replace(index_path())
    _SOURCES.clear()
    log(f"  index: {n} records from {len(recs)} source records; {len(m['review'])} matches to review")
    return {"records": n, "source_records": len(recs), "review": len(m["review"])}


# --------------------------------------------------------------------------- after an edit: only what changed

_SOURCES: dict = {}


def sources_by_id(st: dict | None = None) -> dict:
    """The source records by id, kept in memory while the files do not change (the editor asks often)."""
    files = source_files() + pending_files()
    key = tuple((str(f), f.stat().st_mtime_ns) for f in files)
    if _SOURCES.get("key") != key:
        _SOURCES.clear()
        _SOURCES["key"] = key
        _SOURCES["all"] = {r["@id"]: r for r in load_sources()}
        _SOURCES["pending"] = {}
        for f in pending_files():
            name = f.name[:-len(".lpf.json")]
            for feat in lpf.read(f)["features"]:
                feat.setdefault("cb", {})["_dataset"] = f.name
                _SOURCES["pending"][feat["@id"]] = (name, feat)
    by_id = dict(_SOURCES["all"])
    st = st if st is not None else overlay()
    for rid, (name, feat) in _SOURCES["pending"].items():
        d = st["imports"].get((name, feat["properties"]["src_id"]))
        if d and d["op"] == "import.accept":
            by_id[rid] = feat
    return by_id


def reindex(record_ids) -> dict:
    """Bring the index up to date for some records after an edit (their clusters are matched again and
    written again) without making the whole index: a name or a date shows on the map at once."""
    st = overlay()
    by_id = sources_by_id(st)
    con = sqlite3.connect(index_path())
    con.row_factory = sqlite3.Row
    try:
        todo = {record_key_of(r) for r in record_ids}
        cbids, members = set(), set()
        for rid in todo:  # the clusters the records are in now (and what they hold)
            for row in con.execute("SELECT cbid FROM links WHERE id = ?", (rid,)).fetchall():
                cbids.add(row["cbid"])
            if rid in by_id:
                members.add(rid)
        for c in cbids:
            row = con.execute("SELECT members FROM records WHERE cbid = ?", (c,)).fetchone()
            if row:
                members |= set(json.loads(row["members"]))
        members &= set(by_id)
        same, different = _decisions(st, by_id)
        sub = [by_id[i] for i in members]
        # the neighbours a record could be matched with by name are in the same small area
        near = set()
        for r in sub:
            p = _point(r)
            if p:
                for row in con.execute("""SELECT r.members FROM records r JOIN pos ON pos.id = r.rowid
                                          WHERE pos.minx <= ? AND pos.maxx >= ? AND pos.miny <= ? AND pos.maxy >= ?""",
                                       (p[0] + .3, p[0] - .3, p[1] + .3, p[1] - .3)).fetchall():
                    near |= set(json.loads(row["members"]))
        near = (near - members) & set(by_id)
        m = match(sub + [by_id[i] for i in near], same, different)
        new_clusters = {c: mem for c, mem in m["clusters"].items() if set(mem) & members}
        members |= {i for mem in new_clusters.values() for i in mem}
        old = set(cbids)
        for i in members:
            for row in con.execute("SELECT cbid FROM links WHERE id = ?", (i,)).fetchall():
                old.add(row["cbid"])
        for c in old:
            rid = con.execute("SELECT rowid FROM records WHERE cbid = ?", (c,)).fetchone()
            if rid:
                con.execute("DELETE FROM pos WHERE id = ?", (rid[0],))
            for t in ("records", "names", "links", "xlinks"):
                con.execute(f"DELETE FROM {t} WHERE cbid = ?", (c,))
        for c, mem in new_clusters.items():
            _write_cluster(con, c, mem, by_id, st)
        con.execute("DELETE FROM capitals")
        con.executemany("INSERT INTO capitals VALUES (?,?,?,?,?)",
                        [(c["polity"], c["capital"], c.get("start"), c.get("end"), c.get("source")) for c in _capitals(st)])
        con.commit()
        return {"clusters": sorted(new_clusters), "replaced": sorted(old)}
    finally:
        con.close()


def record_key_of(rid: str) -> str:
    from .overlay import record_key
    return record_key(rid)


def connect() -> sqlite3.Connection | None:
    p = index_path()
    if not p.exists():
        return None
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con
