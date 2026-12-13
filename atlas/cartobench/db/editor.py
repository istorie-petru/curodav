"""What the database editor in the browser (`/db`, 0.10) asks: the list, a record's sheet, your edits (each
with a citation), undo / redo / revert, the review queue, the gap report for the open map, the sources,
imports (they wait in the review queue) and exports. The web server only passes these on (server.py).

After every edit the records it touches are matched and indexed again (store.reindex), so the map
maker's catalog sees the change on its next question (its cache is keyed by the index's time).
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import date

from . import lpf, overlay, store

KINDS = {"places": ("place",), "states": ("polity",), "water": ("water",), "relief": ("mountain", "desert"),
         "all": None}
SRC = {"pleiades": "Pleiades", "ne": "Natural Earth", "wd": "Wikidata", "clio": "Cliopatria", "imp": "import",
       "lib": "your library"}


class EditorError(ValueError):
    pass


def _con():
    con = store.connect()
    if con is None:
        raise EditorError("The database has not been built yet: run `carto db build` (see docs/database.md).")
    return con


def _area(region=None, bbox=None):
    from .. import catalog
    if bbox:
        return tuple(float(v) for v in bbox)
    if region:
        return catalog.resolve_area(region)[1]
    return None


def _exists(row, year):
    if year is None:
        return True
    from . import _exists as ex
    return ex(row, year, 1950)


def _names(con, cbid):
    return [dict(r) for r in con.execute('SELECT lang, toponym, start, "end", source FROM names WHERE cbid = ?',
                                         (cbid,)).fetchall()]


def _src_of(members):
    return sorted({m.split(":", 1)[0] for m in members}, key=lambda s: list(SRC).index(s) if s in SRC else 9)


# --------------------------------------------------------------------------- the list

def _in_range(row, start, end) -> bool:
    """Whether a record exists at some time between two years (either may be open). A record with no date at
    all is a place of today, as on the maps: it is in a range that reaches 1950."""
    s, e = row["start"], row["end"]
    if s is None and e is None:
        return end is None or end >= 1950
    if end is not None and s is not None and s > end:
        return False
    if start is not None and e is not None and e < start:
        return False
    return True


def search(q: str = "", kind: str = "places", region=None, bbox=None, year=None, lang: str = "ro",
           only: str | None = None, limit: int = 200, offset: int = 0, start=None, end=None) -> dict:
    """Records, the most important first; `q` finds a name in any language or a source id
    (pleiades:108751, Q365, wd:Q365); `only`: untranslated | undated | edited | review.
    `start` and `end` (years, either open) keep the records that exist at some time between them."""
    con = _con()
    area = _area(region, bbox)
    types = KINDS.get(kind)
    where, args = [], []
    if types:
        where.append("r.type IN (%s)" % ",".join("?" * len(types)))
        args += list(types)
    q = (q or "").strip()
    if q:
        ident = q if ":" in q else (f"wd:{q}" if re.fullmatch(r"Q\d+", q) else None)
        if ident:
            where.append("r.cbid IN (SELECT cbid FROM links WHERE id = ?)")
            args.append(ident)
        else:
            where.append("r.cbid IN (SELECT cbid FROM names WHERE toponym LIKE ? COLLATE NOCASE)")
            args.append(f"%{q}%")
    if area and (types is None or "polity" not in types or not q):
        w, s, e, n = area
        where.append("r.rowid IN (SELECT id FROM pos WHERE minx <= ? AND maxx >= ? AND miny <= ? AND maxy >= ?)")
        args += [e, w, n, s]
    if only == "edited":
        where.append("r.edited > 0")
    if only == "undated":
        where.append('r.start IS NULL AND r."end" IS NULL')
    sql = "SELECT r.* FROM records r" + (" WHERE " + " AND ".join(where) if where else "") + \
          " ORDER BY (r.sitelinks * 2 + r.connections) DESC LIMIT 3000"
    rows = [r for r in con.execute(sql, args).fetchall() if _exists(r, year)
            and (start is None and end is None or _in_range(r, start, end))]
    review_ids = _review_ids() if only == "review" else None
    shown = None
    if year is not None and area and kind == "places":  # the names as the map of that year gives them
        shown = _shown(area, int(year), lang)
    out = []
    for r in rows:
        members = json.loads(r["members"])
        nm = _names(con, r["cbid"])
        has = [n for n in nm if n["lang"] == lang]
        on = (shown or {}).get(r["cbid"])
        if shown is not None and on is not None:
            has = [{"toponym": on["name"]}] if not on.get("untranslated") else []
        off = shown is not None and on is None  # in the database, but not on the map of that year
        item = {"cbid": r["cbid"], "title": r["title"], "type": r["type"], "name": has[0]["toponym"] if has else None,
                "start": r["start"], "end": r["end"], "start_source": r["start_source"], "sources": _src_of(members),
                "edited": r["edited"], "lon": r["lon"], "lat": r["lat"], "untranslated": not has and not off, "off_map": off,
                "on_map": on["name"] if on else None, "capital": bool(on and on.get("capital")),
                "main": bool(on and on.get("main"))}
        if only == "untranslated" and has:
            continue
        if review_ids is not None and not set(members) & review_ids:
            continue
        out.append(item)
    counts = {"total": len(out)}
    return {"items": out[offset:offset + limit], "counts": counts}


def _shown(bbox, year, lang) -> dict:
    """{cb id: item} of the map maker's city list for an area and year (what a map would show)."""
    from .. import catalog
    try:
        return {it["id"]: it for it in catalog._cities(tuple(bbox), year, lang, None, None, False)}
    except Exception:
        return {}


# --------------------------------------------------------------------------- one record

def _on_map(con, row, year, lang):
    """The name the map maker gives the place in that year and language, and why."""
    if year is None or row["type"] != "place" or row["lon"] is None:
        return None
    from .. import catalog, names
    pad = 0.02
    found = _shown((row["lon"] - pad, row["lat"] - pad, row["lon"] + pad, row["lat"] + pad), year, lang)
    c = found.get(row["cbid"])
    if c is None:
        if row["start"] is not None and row["start"] > year:
            why = f"it begins in {_y(row['start'])} ({row['start_source']})"
        elif row["end"] is not None and row["end"] < year:
            why = f"it ends in {_y(row['end'])} ({row['end_source']})"
        elif row["start"] is None and row["end"] is None:
            why = "no sourced date: places without one show only on maps of today"
        else:
            why = "another record of the same place is shown instead"
        return {"shown": False, "why": why}
    pl = json.loads(row["flags"] or "{}").get("pleiades_title")
    title = catalog.city_name(int(json.loads(row["flags"])["pleiades"]), pl, year) if pl else row["title"]
    mine = [n for n in _names(con, row["cbid"]) if n["lang"] == lang and n["toponym"] == c["name"]
            and str(n["source"]).startswith("your edit")]
    if mine:
        why = mine[0]["source"].replace("your edit: ", "your edit · ")
    elif names.lookup("cities", title, year, lang):
        why = "from config/names.yaml"
    elif c.get("untranslated"):
        why = f"no name in '{lang}' for that year in any source: shown as it is, marked untranslated"
    else:
        nm = [n for n in _names(con, row["cbid"]) if n["lang"] == lang and n["toponym"] == c["name"]]
        src = nm[0]["source"] if nm else "Pleiades"
        dated = nm and (nm[0]["start"] is not None or nm[0]["end"] is not None)
        why = f"{src}" + ("" if dated else " (today's name: the place's older names have ended by then)")
    return {"shown": True, "name": c["name"], "translated": not c.get("untranslated"), "capital": bool(c.get("capital")),
            "main": bool(c.get("main")), "why": why}


def record(cbid: str, year=None, lang: str = "ro") -> dict:
    con = _con()
    r = con.execute("SELECT * FROM records WHERE cbid = ?", (cbid,)).fetchone()
    if r is None:
        row = con.execute("SELECT cbid FROM links WHERE id = ?", (overlay.record_key(cbid),)).fetchone()
        if row is None:
            raise EditorError(f"no record {cbid}")
        r = con.execute("SELECT * FROM records WHERE cbid = ?", (row["cbid"],)).fetchone()
    cbid = r["cbid"]
    members = json.loads(r["members"])
    by_id = store.sources_by_id()
    srcs = []
    for m in members:
        f = by_id.get(m) or {}
        s = (f.get("cb") or {}).get("sources") or [{}]
        srcs.append({"id": m, "source": SRC.get(m.split(":")[0], m.split(":")[0]), "title": (f.get("properties") or {}).get("title"),
                     "url": s[0].get("url"), "retrieved": s[0].get("retrieved"),
                     "point": (f.get("geometry") or {}).get("coordinates") if (f.get("geometry") or {}).get("type") == "Point" else None,
                     "years": list(lpf.span(f.get("when"))), "refreshable": m.split(":")[0] in ("pleiades", "wd")})
    links = [x["id"] for x in con.execute("SELECT id FROM xlinks WHERE cbid = ?", (cbid,)).fetchall()]
    pops = sorted(json.loads(r["population"]), key=lambda p: (p.get("when") is None, p.get("when") or 0))
    out = {"cbid": cbid, "key": overlay.record_key(cbid), "type": r["type"], "title": r["title"],
           "point": [r["lon"], r["lat"]] if r["lon"] is not None else None,
           "start": r["start"], "end": r["end"], "start_source": r["start_source"], "end_source": r["end_source"],
           "names": _names(con, cbid), "sources": srcs, "links": links, "population": pops,
           "sitelinks": r["sitelinks"], "connections": r["connections"],
           "capital_of": json.loads(r["capital_of"]), "edited": r["edited"],
           "history": history(cbid), "review": [q for q in review() if set([q["record"], *q["candidates"]]) & set(members)]}
    if r["type"] == "polity":
        out["capitals"] = capitals_of_state(con, cbid, members, links)
    if year is not None:
        out["on_map"] = _on_map(con, r, int(year), lang)
    # which sources' names the edits hide (shown greyed, with a way back)
    st = overlay.state()
    out["hidden_names"] = [list(h) for k in [out["key"], *members] for h in (st["records"].get(k) or {}).get("hidden", [])]
    return out


def capitals_of_state(con, cbid, members, links) -> list:
    """A state's capitals: Wikidata (referenced), your edits, and config/capitals.yaml (shown as unverified)."""
    from .. import catalog
    ids = set(members) | set(links)
    out = []
    for c in con.execute("SELECT * FROM capitals").fetchall():
        if c["polity"] in ids:
            place = con.execute("SELECT r.cbid, r.title FROM links l JOIN records r ON r.cbid = l.cbid WHERE l.id = ?",
                                (c["capital"],)).fetchone()
            out.append({"capital": c["capital"], "cbid": place["cbid"] if place else None,
                        "title": place["title"] if place else c["capital"], "start": c["start"], "end": c["end"],
                        "source": c["source"], "kind": "edit" if str(c["source"]).startswith("your edit") else "source"})
    titles = {n["toponym"] for n in _names(con, cbid)}
    for st, rows in catalog.capitals_table().items():
        if st in titles:
            for c in rows or []:
                label = (c.get("names") or {}).get("en") or f"pleiades:{c.get('pleiades')}"
                place = con.execute("SELECT r.cbid, r.title FROM links l JOIN records r ON r.cbid = l.cbid WHERE l.id = ?",
                                    (f"pleiades:{c['pleiades']}",)).fetchone() if c.get("pleiades") else None
                out.append({"capital": f"pleiades:{c['pleiades']}" if c.get("pleiades") else None,
                            "cbid": place["cbid"] if place else None, "title": place["title"] if place else label,
                            "start": c.get("from"), "end": c.get("to"), "source": c.get("source"), "kind": "config"})
    out.sort(key=lambda c: (c["start"] if c["start"] is not None else -10 ** 6))
    return out


def history(cbid: str) -> list:
    con = _con()
    row = con.execute("SELECT members FROM records WHERE cbid = ?", (cbid,)).fetchone()
    members = json.loads(row["members"]) if row else [overlay.record_key(cbid)]
    j = overlay.load()
    in_force = {e["id"] for e in overlay.active(j)}
    ids = set(members) | {overlay.record_key(cbid)}
    out = []
    for e in j["edits"]:
        if e["record"] in ids or e["data"].get("other") in ids or e["data"].get("capital") in ids \
                or e["data"].get("as") in ids:
            out.append({**e, "in_force": e["id"] in in_force, "what": describe(e)})
    by_id = store.sources_by_id()
    for m in members:  # where the record came from: the sources' versions
        s = ((by_id.get(m) or {}).get("cb") or {}).get("sources") or [{}]
        out.insert(0, {"id": None, "at": s[0].get("retrieved"), "record": m, "op": "source",
                       "what": f"imported from {SRC.get(m.split(':')[0], m)} ({m})", "cite": s[0].get("url") or "",
                       "in_force": True, "undone": False})
    return out


def describe(e: dict) -> str:
    d, op = e["data"], e["op"]
    yrs = lambda: (f" ({_y(d.get('start'))}–{_y(d.get('end'))})" if d.get("start") is not None or d.get("end") is not None else "")
    return {"name.add": lambda: f"name {d.get('lang') or '—'} “{d.get('toponym')}”{yrs()} added",
            "name.hide": lambda: f"name “{d.get('toponym')}” hidden",
            "field.set": lambda: f"{d.get('field')} set to {_y(d.get('value')) if d.get('field') in ('start', 'end') else d.get('value')}",
            "capital.add": lambda: f"capital {d.get('capital')}{yrs()} added",
            "capital.hide": lambda: f"capital {d.get('capital')} hidden",
            "match.same": lambda: f"{e['record']} and {d.get('other')}: the same place",
            "match.different": lambda: f"{e['record']} and {d.get('other')}: different places",
            "import.accept": lambda: f"import {d.get('dataset')}/{d.get('id')} accepted" + (f" as {d['as']}" if d.get("as") else ""),
            "import.reject": lambda: f"import {d.get('dataset')}/{d.get('id')} refused",
            "revert": lambda: f"back to the version after change {d.get('to')}" if d.get("to") else "back to the sources' version",
            }.get(op, lambda: op)()


def _y(v):
    if v is None:
        return "…"
    try:
        v = int(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{-v} BC" if v < 0 else str(v)


# --------------------------------------------------------------------------- edits

def _touched(e: dict) -> list:
    d = e["data"]
    return [x for x in (e["record"], d.get("other"), d.get("as"), d.get("capital")) if x] + \
           ([f"imp:{d['dataset']}/{d['id']}"] if e["op"].startswith("import.") else [])


def edit(cbid: str, op: str, data: dict, cite: str) -> dict:
    """One change, with its citation; the index is brought up to date for the records it touches."""
    try:
        e = overlay.add(cbid, op, data, cite)
    except overlay.EditError as err:
        raise EditorError(str(err))
    store.reindex(_touched(e))
    return {"edit": e, "what": describe(e)}


def undo() -> dict:
    e = overlay.undo()
    if e:
        store.reindex(_touched(e) + _reverted(e))
    return {"edit": e, "what": describe(e) if e else None, "can": can()}


def redo() -> dict:
    e = overlay.redo()
    if e:
        store.reindex(_touched(e) + _reverted(e))
    return {"edit": e, "what": describe(e) if e else None, "can": can()}


def _reverted(e):
    if e["op"] != "revert":
        return []
    j = overlay.load()
    return [x for i in e["data"].get("undid") or [] for x in _touched(next(y for y in j["edits"] if y["id"] == i))]


def revert(cbid: str, to) -> dict:
    e = overlay.revert(cbid, int(to) if to not in (None, "", "null") else None)
    store.reindex(_touched(e) + _reverted(e))
    return {"edit": e, "what": describe(e)}


def can() -> dict:
    j = overlay.load()
    return {"undo": any(not e["undone"] for e in j["edits"]), "redo": bool(j["redo"]),
            "edits": len([e for e in overlay.active(j) if e["op"] != "revert"])}


def places_for_capital(q: str, near=None, limit: int = 12) -> list:
    """Towns to choose a capital from (by name, nearest the state first)."""
    con = _con()
    rows = con.execute("""SELECT DISTINCT r.cbid, r.title, r.lon, r.lat, r.sitelinks, r.connections, r.members
                          FROM names n JOIN records r ON r.cbid = n.cbid WHERE r.type = 'place'
                          AND n.toponym LIKE ? COLLATE NOCASE LIMIT 400""", (f"%{q}%",)).fetchall()
    def key(r):
        d = store.km(near, (r["lon"], r["lat"])) if near and r["lon"] is not None else 0
        return (d > 1500, -(r["sitelinks"] * 2 + r["connections"]))
    return [{"cbid": r["cbid"], "key": overlay.record_key(r["cbid"]), "title": r["title"], "lon": r["lon"], "lat": r["lat"]}
            for r in sorted(rows, key=key)[:limit]]


def create_place(name: str, lang: str, point, start=None, end=None, cite: str = "") -> dict:
    """A town or city drawn on the map (Curodav's place database): kept as one of your imports
    (pending/drawn.lpf.json) and accepted at once, so it is in your edits, with its citation, and Undo takes it
    back. Only places: rivers, lakes and the other shapes come from the sources and are only edited."""
    name, cite = (name or "").strip(), (cite or "").strip()
    if not name:
        raise EditorError("the place needs a name")
    if not cite:
        raise EditorError("every change needs a citation: where it comes from (a book and page, an article, a link)")
    try:
        lon, lat = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError):
        raise EditorError("where the place is: a longitude and a latitude")
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise EditorError("where the place is: a longitude and a latitude")
    start = int(start) if start not in (None, "") else None
    end = int(end) if end not in (None, "") else None
    if start is not None and end is not None and start > end:
        raise EditorError("it cannot end before it begins")
    path = store.db_dir() / "pending" / "drawn.lpf.json"
    feats = lpf.read(path)["features"] if path.exists() else []
    n = max([int(f["properties"]["src_id"].rsplit("/", 1)[-1]) for f in feats
             if f["properties"]["src_id"].rsplit("/", 1)[-1].isdigit()], default=0) + 1
    sid = f"drawn/{n}"
    feats.append(lpf.feature("imp", sid, name, "place",
                             geometry={"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]},
                             start=start, end=end, names=[lpf.name(name, lang or "", start, end, cite)],
                             cb={"cite": cite, "drawn": date.today().isoformat()}))
    lpf.write(path, feats, {"source": "your places drawn on the map", "imported": date.today().isoformat()})
    out = edit(f"imp:{sid}", "import.accept", {"dataset": "drawn", "id": sid}, cite)
    row = _con().execute("SELECT cbid FROM links WHERE id = ?", (f"imp:{sid}",)).fetchone()
    return out | {"cbid": row["cbid"] if row else None}


# --------------------------------------------------------------------------- the review queue

def _decided() -> set:
    st = overlay.state()
    out = {frozenset(p) for p in st["same"] + st["different"]}
    return out


def review() -> list:
    """The matches the build was not sure of, without the ones you decided, then the imports waiting."""
    f = store.db_dir() / "matches.json"
    raw = json.loads(f.read_text(encoding="utf-8"))["review"] if f.exists() else []
    decided = _decided()
    out = []
    for i, q in enumerate(raw):
        pairs = [frozenset((q["record"], c)) for c in q["candidates"]]
        if any(p in decided for p in pairs):
            continue
        out.append({**q, "kind": "match", "key": f"m{i}"})
    by_id = store.sources_by_id()
    for q in out:
        q["titles"] = {i: ((by_id.get(i) or {}).get("properties") or {}).get("title") for i in [q["record"], *q["candidates"]]}
    st = overlay.state()
    for f in store.pending_files():
        name = f.name[:-len(".lpf.json")]
        for feat in lpf.read(f)["features"]:
            if (name, feat["properties"]["src_id"]) not in st["imports"]:
                out.append({"kind": "import", "key": f"i:{name}/{feat['properties']['src_id']}", "record": feat["@id"],
                            "titles": {feat["@id"]: feat["properties"]["title"]},
                            "dataset": name, "id": feat["properties"]["src_id"], "candidates": [],
                            "reason": "a new record from your import", "km": None})
    return out


def _review_ids() -> set:
    return {i for q in review() for i in [q["record"], *q["candidates"]]}


def review_item(key: str) -> dict:
    q = next((x for x in review() if x["key"] == key), None)
    if q is None:
        raise EditorError("that item is not in the queue any more")
    con = _con()
    by_id = store.sources_by_id()
    pending = store._SOURCES.get("pending") or {}

    def card(rid):
        f = by_id.get(rid) or (pending.get(rid) or (None, None))[1] or {}
        row = con.execute("SELECT r.cbid, r.members FROM links l JOIN records r ON r.cbid = l.cbid WHERE l.id = ?",
                          (rid,)).fetchone()
        p = (f.get("geometry") or {}).get("coordinates") if (f.get("geometry") or {}).get("type") == "Point" else None
        return {"id": rid, "source": SRC.get(rid.split(":")[0], rid.split(":")[0]), "title": (f.get("properties") or {}).get("title"),
                "point": p, "years": list(lpf.span(f.get("when"))),
                "names": sorted({n["toponym"] for n in f.get("names") or []})[:8],
                "types": [t.get("label") for t in f.get("types") or []][:4],
                "cbid": row["cbid"] if row else None,
                "with": [m for m in json.loads(row["members"]) if m != rid] if row else [],
                "cite": (f.get("cb") or {}).get("cite")}
    a = card(q["record"])
    if q["kind"] == "import":  # candidates: same name close by
        cands = []
        if a["point"]:
            x, y = a["point"]
            for r in con.execute("""SELECT r.cbid, r.members FROM records r JOIN pos ON pos.id = r.rowid
                                    WHERE pos.minx <= ? AND pos.maxx >= ? AND pos.miny <= ? AND pos.maxy >= ?
                                    AND r.type = 'place'""", (x + .3, x - .3, y + .3, y - .3)).fetchall():
                titles = {store.norm(n["toponym"]) for n in _names(con, r["cbid"])}
                if titles & {store.norm(t) for t in a["names"] + [a["title"] or ""]}:
                    cands.append(json.loads(r["members"])[0])
        q = {**q, "candidates": cands[:3]}
    cs = [card(c) for c in q["candidates"]]
    for c in cs:
        c["km"] = round(store.km(a["point"], c["point"]), 1) if a["point"] and c["point"] else None
    return {**q, "a": a, "b": cs, "position": [x["key"] for x in review()].index(q["key"]) + 1, "total": len(review())}


def decide(key: str, decision: str, other: str | None = None, cite: str = "") -> dict:
    """same (with `other`), different, new (an import kept as a new place), reject (an import refused)."""
    q = next((x for x in review() if x["key"] == key), None)
    if q is None:
        raise EditorError("that item is not in the queue any more")
    if q["kind"] == "import":
        if decision == "reject":
            return edit(q["record"], "import.reject", {"dataset": q["dataset"], "id": q["id"]}, cite)
        data = {"dataset": q["dataset"], "id": q["id"]}
        if decision == "same" and other:
            data["as"] = other
        return edit(q["record"], "import.accept", data, cite or "your import")
    if decision == "same":
        return edit(q["record"], "match.same", {"other": other or q["candidates"][0]},
                    cite or "the same place: checked in the database editor")
    if decision == "different":
        out = None
        for c in q["candidates"]:
            out = edit(q["record"], "match.different", {"other": c}, cite)
        return out
    raise EditorError("same, different, new or reject")


# --------------------------------------------------------------------------- gaps for the open map

def map_context(map_name: str) -> dict:
    """The open map's area, year and language (what the views are about by default)."""
    import yaml
    from .. import catalog
    from ..web.server import _map_dir
    d = _map_dir(map_name)
    f = d / "map.yaml"
    if not f.exists():
        raise EditorError(f"no map {map_name}")
    m = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    area = m.get("region") or (m.get("area") or {}).get("region") or (m.get("area") or {}).get("bbox")
    key, bbox, label = catalog.resolve_area(area)
    return {"map": map_name, "title": (m.get("map") or {}).get("title") or map_name, "region": key, "label": label,
            "bbox": list(bbox), "year": m.get("year"), "lang": m.get("language") or "ro"}


def gaps_for(map_name: str | None = None, region=None, year=None, lang="ro") -> dict:
    from . import gaps as G
    if map_name:
        ctx = map_context(map_name)
        g = G.gaps(None, int(ctx["year"] if year is None else year), ctx["lang"] or lang, bbox=ctx["bbox"])
        g["region"] = ctx["label"]
        g["map"] = map_name
        return g
    return G.gaps(region, int(year), lang)


# --------------------------------------------------------------------------- sources, imports, exports

def sources() -> dict:
    con = _con()
    from .. import packs
    lock = packs.read_lock()
    counts = {}
    for row in con.execute("SELECT members FROM records").fetchall():
        for m in json.loads(row["members"]):
            s = m.split(":", 1)[0]
            counts[s] = counts.get(s, 0) + 1
    meta = {}
    for f in store.source_files():
        cb = lpf.read(f).get("cb") or {}
        meta[f.name] = {"source": cb.get("source"), "licence": cb.get("licence"), "built": cb.get("built"),
                        "region": cb.get("region"), "dropped": cb.get("dropped_unreferenced"),
                        "discovery": cb.get("discovery"), "bytes": f.stat().st_size}
    versions = {"pleiades": "dump " + ", ".join(sorted({(v.get("url") or "").rsplit("/", 1)[-1] for v in (lock.get("pleiades") or {}).values()})),
                "ne": "Natural Earth " + ", ".join(sorted({str(v.get("version")) for v in (lock.get("natural_earth") or {}).values() if v.get("version")}) or ["5.1.2"]),
                "clio": "Cliopatria (pinned zip)"}
    j = overlay.load()
    pend = [{"name": f.name[:-len(".lpf.json")], "count": len(lpf.read(f)["features"])} for f in store.pending_files()]
    return {"counts": counts, "datasets": meta, "versions": versions, "built": dict(con.execute("SELECT k, v FROM meta").fetchall()),
            "edits": len([e for e in overlay.active(j) if e["op"] != "revert"]), "pending": pend, "where": str(store.db_dir())}


def refresh_source(name: str, log=lambda m: None) -> dict:
    """Ask a source again: a Wikidata dataset (or all), or one record; the packs (Pleiades, Natural Earth,
    Cliopatria) are imported again from their pinned files. Your edits stay."""
    from . import build, refresh
    if name in ("pleiades", "natural_earth", "cliopatria"):
        r = build(None, wikidata_on=False, sources=(name,), log=log)
        return {"changed": None, "result": {k: v for k, v in r.items() if k != "wikidata"}}
    ch = refresh.refresh(name, log=log)
    return {"changed": {k: v for k, v in ch.items() if v}}


COLS = {"name": ("name", "title", "toponym", "nume"), "lon": ("lon", "lng", "longitude", "x"),
        "lat": ("lat", "latitude", "y"), "start": ("start", "from", "begin", "de_la"), "end": ("end", "to", "până_la"),
        "lang": ("lang", "language", "limba"), "cite": ("cite", "citation", "source", "sursa"), "id": ("id",)}


def import_rows(text: str, fmt: str | None, name: str, cite: str = "", mapping: dict | None = None,
                lang: str = "") -> dict:
    """A CSV or GeoJSON file as records waiting for your review: each needs a citation (a column, or one
    for the whole file). Nothing enters the database before you accept it in the review queue."""
    from .. import library
    rows = library.read_rows(text, fmt)
    if not rows:
        raise EditorError("no rows in the file")
    cols = {k.lower(): k for k in rows[0]}
    mp = dict(mapping or {})
    for k, alts in COLS.items():
        mp.setdefault(k, next((cols[a] for a in alts if a in cols), None))
    if not mp.get("name"):
        raise EditorError("which column has the names? (name, title, nume…)")
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "import").lower()).strip("-") or "import"
    feats, problems = [], []
    for i, r in enumerate(rows, 1):
        nm = str(r.get(mp["name"]) or "").strip()
        c = str(r.get(mp["cite"]) or "").strip() if mp.get("cite") else ""
        c = c or cite
        if not nm:
            problems.append(f"row {i}: no name")
            continue
        if not c:
            problems.append(f"row {i} ({nm}): no citation")
            continue
        try:
            lon, lat = float(r.get(mp["lon"])), float(r.get(mp["lat"]))
            geom = {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]}
        except (TypeError, ValueError):
            geom = r.get("_geometry")
        try:
            start = library._year(r.get(mp["start"])) if mp.get("start") else None
            end = library._year(r.get(mp["end"])) if mp.get("end") else None
        except Exception as err:
            problems.append(f"row {i} ({nm}): {err}")
            continue
        rid = str(r.get(mp["id"]) or i) if mp.get("id") else str(i)
        lg = (str(r.get(mp["lang"]) or "") if mp.get("lang") else "") or lang
        feats.append(lpf.feature("imp", f"{slug}/{rid}", nm, "place", geometry=geom, start=start, end=end,
                                 names=[lpf.name(nm, lg, start, end, c)], cb={"cite": c, "row": i}))
    if not feats:
        raise EditorError("nothing to import: " + "; ".join(problems[:5]))
    p = store.db_dir() / "pending" / f"{slug}.lpf.json"
    lpf.write(p, feats, {"source": f"your import: {name}", "imported": date.today().isoformat()})
    return {"dataset": slug, "waiting": len(feats), "problems": problems, "mapping": mp}


def export(fmt: str = "lpf", kind: str = "places", region=None, bbox=None) -> tuple[str, str]:
    """The merged records (sources and your edits) of an area: LPF, GeoJSON or CSV. -> (text, mime)."""
    con = _con()
    area = _area(region, bbox)
    types = KINDS.get(kind)
    where, args = [], []
    if types:
        where.append("r.type IN (%s)" % ",".join("?" * len(types)))
        args += list(types)
    if area:
        w, s, e, n = area
        where.append("r.rowid IN (SELECT id FROM pos WHERE minx <= ? AND maxx >= ? AND miny <= ? AND maxy >= ?)")
        args += [e, w, n, s]
    rows = con.execute("SELECT r.* FROM records r" + (" WHERE " + " AND ".join(where) if where else ""), args).fetchall()
    if fmt == "csv":
        buf = io.StringIO()
        wr = csv.writer(buf)
        wr.writerow(["cbid", "title", "type", "lon", "lat", "start", "start_source", "end", "end_source", "name_ro",
                     "name_en", "ids"])
        for r in rows:
            nm = _names(con, r["cbid"])
            pick = lambda lg: next((n["toponym"] for n in nm if n["lang"] == lg), "")
            wr.writerow([r["cbid"], r["title"], r["type"], r["lon"], r["lat"], r["start"], r["start_source"], r["end"],
                         r["end_source"], pick("ro"), pick("en"), " ".join(json.loads(r["members"]))])
        return buf.getvalue(), "text/csv; charset=utf-8"
    feats = []
    for r in rows:
        members = json.loads(r["members"])
        geom = {"type": "Point", "coordinates": [r["lon"], r["lat"]]} if r["lon"] is not None else None
        if fmt == "geojson":
            nm = _names(con, r["cbid"])
            feats.append({"type": "Feature", "geometry": geom,
                          "properties": {"cbid": r["cbid"], "title": r["title"], "type": r["type"], "start": r["start"],
                                         "end": r["end"], "ids": members,
                                         **{f"name_{lg}": next((n["toponym"] for n in nm if n["lang"] == lg), None)
                                            for lg in ("ro", "en")}}})
            continue
        f = lpf.feature("cb", r["cbid"][3:], r["title"], r["type"] if r["type"] in lpf.CB_TYPES else "other",
                        geometry=geom, start=r["start"], end=r["end"],
                        names=[lpf.name(n["toponym"], n["lang"], n["start"], n["end"], n["source"]) for n in _names(con, r["cbid"])],
                        links=[{"type": "closeMatch", "identifier": m} for m in members])
        f["cb"]["sources"] = json.loads(r["sources"])
        feats.append(f)
    if fmt == "geojson":
        return json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False), "application/geo+json"
    return json.dumps(lpf.collection(feats, {"source": "Cartobench local database", "exported": date.today().isoformat()}),
                      ensure_ascii=False), "application/ld+json"


# --------------------------------------------------------------------------- the editor's little map

_BASE: dict = {}


def basemap(bbox) -> dict:
    """Land in an area, simplified for a small map in the editor: {"land": [[[lon, lat], …], …]}."""
    from shapely.geometry import box
    from .. import catalog
    b = tuple(round(float(v), 2) for v in bbox)
    if b not in _BASE:
        w, s, e, n = b
        pad = max(e - w, n - s) * 0.1
        clip = box(w - pad, s - pad, e + pad, n + pad)
        tol = max(e - w, n - s) / 400
        rings = []
        for _props, g in catalog._ne("ne_10m_land.geojson"):
            if not g.intersects(clip):
                continue
            part = g.intersection(clip).simplify(tol)
            for poly in getattr(part, "geoms", [part]):
                if poly.geom_type == "Polygon" and poly.area > tol * tol * 4:
                    rings.append([[round(x, 3), round(y, 3)] for x, y in poly.exterior.coords])
        if len(_BASE) > 16:
            _BASE.clear()
        _BASE[b] = {"land": rings}
    return _BASE[b]
