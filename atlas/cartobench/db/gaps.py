"""What the local database lacks, or where it disagrees with Cartobench's own tables, for one region and
year: `carto db gaps --region X --year Y [--json]`.

    capitals      states shown that year with no capital from a source (Wikidata P36 / P1376, referenced)
    undated       towns that would be on the map but have no sourced date of founding (they only show on
                  maps of today)
    untranslated  towns with no name in the language asked (no machine translation: a name comes from a
                  source or from your edit)
    review        matches the build was not sure of (same name, more than one candidate)
    config        the rows of config/capitals.yaml, founding.yaml and names.yaml that concern the region,
                  checked against the sourced data: confirmed, conflict (the sources say otherwise) or
                  unverified (nothing in the database confirms it; the row cites only a general source)
"""

from __future__ import annotations

import json
import math

from . import store

TOP = 150  # towns looked at: the most important that year (what a map shows), not every hamlet


def _near(a, b, km=25.0) -> bool:
    return a and b and store.km(a, b) <= km


def _overlap(a0, a1, b0, b1) -> bool:
    lo = max(a0 if a0 is not None else -10 ** 6, b0 if b0 is not None else -10 ** 6)
    hi = min(a1 if a1 is not None else 10 ** 6, b1 if b1 is not None else 10 ** 6)
    return lo <= hi


def gaps(region: str | None, year: int, lang: str = "ro", bbox=None) -> dict:
    from .. import catalog, names, recipes
    from . import places
    con = store.connect()
    if con is None:
        raise RuntimeError("the database has not been built yet: carto db build")
    if bbox is None:
        reg = recipes.regions()
        bbox = tuple(reg[region]["bbox"]) if region in reg else catalog.resolve_area(region)[1]
    bbox = tuple(bbox)
    w, s, e, n = bbox
    out: dict = {"region": region, "year": year, "lang": lang, "bbox": list(bbox)}

    # states of the year and their capitals
    try:
        from ..sources_io import cliopatria_year
        states = sorted({p.get("Name") for p, _ in cliopatria_year(year, bbox)} - {None})
    except FileNotFoundError:
        states = []
    from . import capitals_of, state_qids
    sq = state_qids(con, states)
    caps = capitals_of(states, year, con)
    table = catalog.capitals_table()
    out["capitals"] = []
    for st in states:
        mine = [c for c in caps if c["state"] == st]
        cfg = [c for c in table.get(st, []) or [] if _overlap(c.get("from"), c.get("to"), year, year)]
        if not mine:
            wd = sorted(i for i in sq.get(st) or [] if i.startswith("wd:"))
            prow = con.execute("""SELECT r.cbid FROM names nm JOIN records r ON r.cbid = nm.cbid
                                  WHERE r.type = 'polity' AND nm.toponym = ? LIMIT 1""", (st,)).fetchone()
            out["capitals"].append({"state": st, "cbid": prow["cbid"] if prow else None, "wikidata": wd or None,
                                    "config": bool(cfg),
                                    "why": "no Wikidata id for the state" if not wd else
                                           "Wikidata has no referenced capital for that year"})

    # towns that year
    rows = places(bbox, year, lang, catalog.MODERN_FROM, states) or []
    rows.sort(key=lambda r: -r["score"])
    top = rows[:TOP]
    # untranslated as the map shows it: names.yaml and the Pleiades names count, as in the catalog
    shown = catalog._db_cities(bbox, year, lang) or {}
    out["untranslated"] = [{"cbid": r["cbid"], "title": r["title"], "on_map": shown[r["cbid"]]["name"], "ids": r["ids"]} for r in top
                           if r["cbid"] in shown and not shown[r["cbid"]]["translated"]]
    every = con.execute("""SELECT r.cbid, r.title, r.lon, r.lat, r.sitelinks, r.start_source FROM records r
                           JOIN pos p ON p.id = r.rowid WHERE p.minx <= ? AND p.maxx >= ? AND p.miny <= ?
                           AND p.maxy >= ? AND r.type = 'place' AND r.start IS NULL AND r."end" IS NULL
                           AND r.sitelinks >= 40 ORDER BY r.sitelinks DESC LIMIT ?""", (e, w, n, s, TOP)).fetchall()
    out["undated"] = [{"cbid": r["cbid"], "title": r["title"], "sitelinks": r["sitelinks"]} for r in every]

    # the review queue, inside the region
    m = store.db_dir() / "matches.json"
    review = json.loads(m.read_text(encoding="utf-8"))["review"] if m.exists() else []
    pos = {}
    for q in review:
        for i in [q["record"], *q["candidates"]]:
            row = con.execute("SELECT r.lon, r.lat FROM links l JOIN records r ON r.cbid = l.cbid WHERE l.id = ?",
                              (i,)).fetchone()
            pos[i] = (row["lon"], row["lat"]) if row and row["lon"] is not None else None
    out["review"] = [q for q in review if pos.get(q["record"]) and w <= pos[q["record"]][0] <= e
                     and s <= pos[q["record"]][1] <= n]

    out["config"] = _check_config(con, bbox, year, states, caps, table, names)
    out["counts"] = {k: len(v) for k, v in out.items() if isinstance(v, list) and k != "bbox"}
    out["counts"]["config"] = {k: sum(1 for r in out["config"] if r["status"] == k)
                               for k in ("confirmed", "conflict", "unverified")}
    return out


def _year(v) -> str:
    return "…" if v is None else (f"{-v} BC" if v < 0 else str(v))


def _years(a, b) -> str:
    y = lambda v: "…" if v is None else (f"{-v} BC" if v < 0 else str(v))
    if a is not None and b is not None and a < 0 and b < 0:
        return f"{-a}–{-b} BC"
    return f"{y(a)}–{y(b)}"


def _cbid_of(con, scheme_id):
    row = con.execute("SELECT cbid FROM links WHERE id = ?", (scheme_id,)).fetchone()
    return row["cbid"] if row else None


def _record(con, cbid):
    return con.execute("SELECT * FROM records WHERE cbid = ?", (cbid,)).fetchone() if cbid else None


def _check_config(con, bbox, year, states, caps, table, names) -> list[dict]:
    w, s, e, n = bbox
    inside = lambda lon, lat: lon is not None and w <= lon <= e and s <= lat <= n
    out = []
    # capitals.yaml: every row of a state of the region (any year), against Wikidata's capitals
    for st in states:
        sq = {q for q in (con.execute("""SELECT DISTINCT x.id FROM names nm JOIN records r ON r.cbid = nm.cbid
                                          JOIN xlinks x ON x.cbid = r.cbid WHERE r.type = 'polity'
                                          AND nm.toponym = ? AND x.id LIKE 'wd:%'""", (st,)).fetchall())}
        sq = {r["id"] for r in sq}
        wd_caps = [dict(c) for q in sq for c in con.execute("SELECT * FROM capitals WHERE polity = ?", (q,)).fetchall()]
        for c in table.get(st, []) or []:
            if c.get("pleiades"):
                rec = _record(con, _cbid_of(con, f"pleiades:{c['pleiades']}"))
                where = (rec["lon"], rec["lat"]) if rec else None
                label = (rec["title"] if rec else "") + f" (pleiades:{c['pleiades']})"
            else:
                where = tuple(c["at"]) if c.get("at") else None
                label = (c.get("names") or {}).get("en")
            agree, other = [], []
            for wc in wd_caps:
                if not _overlap(wc["start"], wc["end"], c.get("from"), c.get("to")):
                    continue
                rec = _record(con, _cbid_of(con, wc["capital"]))
                (agree if rec and _near(where, (rec["lon"], rec["lat"])) else other).append(wc["source"])
            status = "confirmed" if agree else "conflict" if other else "unverified"
            prow = con.execute("""SELECT r.cbid FROM names nm JOIN records r ON r.cbid = nm.cbid
                                  WHERE r.type = 'polity' AND nm.toponym = ? LIMIT 1""", (st,)).fetchone()
            out.append({"table": "capitals.yaml", "row": f"{st}: {label}, {_years(c.get('from'), c.get('to'))}",
                        "status": status, "cites": c.get("source"), "evidence": agree or other or None,
                        "cbid": prow["cbid"] if prow else None,
                        "fix": {"op": "capital.add", "data": {"capital": f"pleiades:{c['pleiades']}" if c.get("pleiades") else None,
                                                              "start": c.get("from"), "end": c.get("to")}}})
    # founding.yaml: the rows of places in the region, against Wikidata's inception / dissolution
    import yaml
    from .. import packs
    f = packs.ROOT / "config" / "founding.yaml"
    for k, v in (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).items():
        if str(k).isdigit():
            rec = _record(con, _cbid_of(con, f"pleiades:{k}"))
        else:
            row = con.execute("""SELECT r.cbid FROM records r JOIN names nm ON nm.cbid = r.cbid
                                 WHERE nm.toponym = ? AND nm.source = 'Natural Earth' AND r.type = 'place'""",
                              (str(k).split(":", 1)[-1],)).fetchone()
            rec = _record(con, row["cbid"] if row else None)
        if not rec or not inside(rec["lon"], rec["lat"]):
            continue
        for field, col in (("founded", "start"), ("ended", "end")):
            if field not in v:
                continue
            src = rec[f"{col}_source"]
            if src and src.startswith("Wikidata"):
                ok = abs(rec[col] - int(v[field])) <= 5
                status, ev = ("confirmed" if ok else "conflict"), f"{src}: {rec[col]}"
            else:
                status, ev = "unverified", None
            out.append({"table": "founding.yaml", "row": f"{v.get('name') or rec['title']} ({k}): {field} {_year(int(v[field]))}",
                        "status": status, "cites": v.get("source"), "evidence": ev, "cbid": rec["cbid"],
                        "fix": {"op": "field.set", "data": {"field": col, "value": int(v[field])}}})
    # names.yaml cities: today's name in Romanian against Wikidata's Romanian label of the same place
    for key, v in (names.table().get("cities") or {}).items():
        # the place the catalog means by this Pleiades name: inside the region, the best-connected one
        # (several places share a name: Babylon in Mesopotamia and the fortress in Egypt)
        row = con.execute("""SELECT r.cbid, r.lon, r.lat FROM names nm JOIN records r ON r.cbid = nm.cbid
                             WHERE nm.toponym = ? AND nm.source = 'Pleiades' AND r.type = 'place'
                             AND r.lon BETWEEN ? AND ? AND r.lat BETWEEN ? AND ?
                             ORDER BY r.connections DESC, r.sitelinks DESC LIMIT 1""", (key, w, e, s, n)).fetchone()
        if not row or not inside(row["lon"], row["lat"]):
            continue
        entries = v if isinstance(v, list) else [v]
        today = next((x for x in entries if isinstance(x, dict) and x.get("to") is None), None)
        for x in entries:
            if not isinstance(x, dict) or not x.get("ro"):
                continue
            label = con.execute("""SELECT toponym FROM names WHERE cbid = ? AND lang = 'ro'
                                   AND source = 'Wikidata label'""", (row["cbid"],)).fetchone()
            if x is today and label and label["toponym"] == x["ro"]:
                status, ev = "confirmed", f"Wikidata label (ro): {label['toponym']}"
            elif x is today and label:
                # not a conflict: names.yaml often gives the name of the map's time, the label is today's
                status, ev = "unverified", f"Wikidata's Romanian label today: {label['toponym']}"
            else:
                status, ev = "unverified", ("a historical name: needs a citation" if x is not today else None)
            out.append({"table": "names.yaml", "row": f"cities / {key}: ro {x['ro']}" + (f" (to {x['to']})" if x.get("to") is not None else ""),
                        "status": status, "cites": None, "evidence": ev, "cbid": row["cbid"],
                        "fix": {"op": "name.add", "data": {"lang": "ro", "toponym": x["ro"], "start": x.get("from"),
                                                            "end": x.get("to")}}})
    return out


def text(g: dict) -> str:
    """The report for a person."""
    c = g["counts"]
    lines = [f"Gaps for {g['region']} in {g['year']} ({g['lang']})", ""]
    lines.append(f"States without a sourced capital that year: {c.get('capitals', 0)}")
    for x in g["capitals"][:40]:
        lines.append(f"  · {x['state']}: {x['why']}" + (" (config/capitals.yaml has one, unverified)" if x["config"] else ""))
    lines.append(f"\nTowns with no name in {g['lang']} (of the {TOP} most important): {c.get('untranslated', 0)}")
    lines.append("  " + ", ".join(x.get("on_map") or x["title"] for x in g["untranslated"][:60]))
    lines.append(f"\nWell-known towns with no sourced date (shown only on maps of today): {c.get('undated', 0)}")
    lines.append("  " + ", ".join(x["title"] for x in g["undated"][:60]))
    lines.append(f"\nMatches to review here: {c.get('review', 0)}")
    for q in g["review"][:20]:
        lines.append(f"  · {q['record']} ~ {', '.join(q['candidates'])}: {q['reason']}")
    cc = c["config"]
    lines.append(f"\nCartobench's own tables: {cc['confirmed']} confirmed, {cc['conflict']} in conflict, "
                 f"{cc['unverified']} unverified")
    for r in sorted(g["config"], key=lambda r: ("conflict", "unverified", "confirmed").index(r["status"])):
        if r["status"] != "confirmed":
            lines.append(f"  {r['status']:10} {r['table']}: {r['row']}" + (f"  [{r['evidence']}]" if r["evidence"] else ""))
    return "\n".join(lines)
