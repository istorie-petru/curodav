"""Your edits to the local database: a journal, each entry with a citation, kept apart from the sources
(`overlay.json`). A refresh of a source never touches it; the index applies it on top of the sources.

    {"v": 2, "edits": [{"id": 7, "at": "2026-11-19T17:40:12", "record": "wd:Q365", "op": "name.add",
                        "data": {"lang": "la", "toponym": "Colonia", "start": 800, "end": 1500},
                        "cite": "…", "undone": false}, …],
     "redo": [8]}

An edit names a record by one of its source ids (the record's own id, `cb:wd-Q365` → `wd:Q365`), so it
still finds the place after the sources are matched differently.

    name.add      {lang, toponym, start?, end?}      a name of the place, in a language, for some years
    name.hide     {lang, toponym}                    a source's name you do not want on maps
    field.set     {field: start|end|point|title, value}
    capital.add   {capital: <record id>, start?, end?}   (the record is a state)
    capital.hide  {capital, start?, end?}            a source's capital you do not want
    match.same    {other: <record id>}               the two records are one place
    match.different {other: <record id>}             they are not (and need not be asked again)
    import.accept {dataset, id, as?: <record id>}    an imported record taken in (as a new place or as that one)
    import.reject {dataset, id}
    revert        {to: <edit id> | null, undid: [ids]}   the record as it was after edit `to`

Undo marks the last edit undone (and keeps it for redo); a new edit clears what could be redone.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

OPS = ("name.add", "name.hide", "field.set", "capital.add", "capital.hide", "match.same", "match.different",
       "import.accept", "import.reject", "revert")
_LOCK = threading.RLock()


class EditError(ValueError):
    pass


def path() -> Path:
    from .store import db_dir
    return db_dir() / "overlay.json"


def load() -> dict:
    f = path()
    if not f.exists():
        return {"v": 2, "edits": [], "redo": []}
    raw = json.loads(f.read_text(encoding="utf-8"))
    if raw.get("v") == 2:
        return raw
    # 0.9's overlay: {record: {names: {lang: name}, fields: {...}, citations: [{label, date}]}}
    out = {"v": 2, "edits": [], "redo": []}
    for rid, e in raw.items():
        cite = "; ".join(c["label"] for c in e.get("citations") or []) or "?"
        at = ((e.get("citations") or [{}])[-1].get("date") or "") + "T00:00:00"
        for lang, t in (e.get("names") or {}).items():
            out["edits"].append({"record": rid, "op": "name.add", "data": {"lang": lang, "toponym": t}, "cite": cite, "at": at})
        for k, v in (e.get("fields") or {}).items():
            out["edits"].append({"record": rid, "op": "field.set", "data": {"field": k, "value": v}, "cite": cite, "at": at})
    for i, e in enumerate(out["edits"], 1):
        e.update(id=i, undone=False)
    return out


def save(j: dict) -> None:
    f = path()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def record_key(rid: str) -> str:
    """A record's key in the journal: a source id (`cb:wd-Q365` → `wd:Q365`)."""
    if rid.startswith("cb:"):
        body = rid[3:]
        scheme, _, rest = body.partition("-")
        return f"{scheme}:{rest}"
    return rid


def _check(op: str, data: dict) -> None:
    if op not in OPS:
        raise EditError(f"unknown change '{op}'")
    need = {"name.add": ("lang", "toponym"), "name.hide": ("toponym",), "field.set": ("field", "value"),
            "capital.add": ("capital",), "capital.hide": ("capital",), "match.same": ("other",),
            "match.different": ("other",), "import.accept": ("dataset", "id"), "import.reject": ("dataset", "id")}
    for k in need.get(op, ()):
        if data.get(k) in (None, ""):
            raise EditError(f"{op}: '{k}' is missing")
    if op == "field.set" and data["field"] not in ("start", "end", "point", "title"):
        raise EditError("field.set: start, end, point or title")
    if op == "name.add" and not str(data["toponym"]).strip():
        raise EditError("name.add: the name is empty")


def add(record: str, op: str, data: dict, cite: str, check_cite: bool = True) -> dict:
    """Record one edit. Every edit needs a citation (where it comes from), except a decision that
    two records are not the same place and the refusal of an import (they add nothing)."""
    data = dict(data or {})
    _check(op, data)
    if check_cite and op not in ("match.different", "import.reject") and not (cite or "").strip():
        raise EditError("every change needs a citation: where it comes from (a book and page, an article, a link)")
    with _LOCK:
        j = load()
        e = {"id": max([x["id"] for x in j["edits"]], default=0) + 1, "at": datetime.now().isoformat(timespec="seconds"),
             "record": record_key(record), "op": op, "data": data, "cite": (cite or "").strip(), "undone": False}
        j["edits"].append(e)
        j["redo"] = []
        save(j)
    return e


def undo() -> dict | None:
    with _LOCK:
        j = load()
        live = [e for e in j["edits"] if not e["undone"]]
        if not live:
            return None
        e = live[-1]
        e["undone"] = True
        j["redo"].append(e["id"])
        save(j)
        return e


def redo() -> dict | None:
    with _LOCK:
        j = load()
        if not j["redo"]:
            return None
        eid = j["redo"].pop()
        e = next(x for x in j["edits"] if x["id"] == eid)
        e["undone"] = False
        save(j)
        return e


def revert(record: str, to: int | None, cite: str = "reverted to an earlier version") -> dict:
    """The record as it was after edit `to` (None: as the sources give it): the later edits of the record
    are set aside by one new edit, which can itself be undone."""
    key = record_key(record)
    j = load()
    undid = [e["id"] for e in active(j) if e["record"] == key and (to is None or e["id"] > to)
             and e["op"] != "revert"]
    return add(key, "revert", {"to": to, "undid": undid}, cite, check_cite=False)


def active(j: dict | None = None) -> list[dict]:
    """The edits in force: not undone, not set aside by a revert in force."""
    j = j or load()
    live = [e for e in j["edits"] if not e["undone"]]
    gone = {i for e in live if e["op"] == "revert" for i in e["data"].get("undid") or []}
    return [e for e in live if e["id"] not in gone]


def history(member_ids) -> list[dict]:
    ids = set(member_ids)
    return [e for e in load()["edits"] if e["record"] in ids or e["data"].get("other") in ids
            or e["data"].get("capital") in ids]


def state() -> dict:
    """The edits in force, folded: {"records": {id: {names, hidden, fields, edits}}, "same": [(a, b)],
    "different": [(a, b)], "capitals": [{polity, capital, start, end, source}], "hidden_capitals": [...],
    "imports": {(dataset, id): decision}}."""
    out = {"records": {}, "same": [], "different": [], "capitals": [], "hidden_capitals": [], "imports": {}}
    for e in active():
        r = out["records"].setdefault(e["record"], {"names": [], "hidden": [], "fields": {}, "edits": []})
        d = e["data"]
        if e["op"] != "revert":
            r["edits"].append(e["id"])
        if e["op"] == "name.add":
            r["names"].append((d["lang"], d["toponym"], d.get("start"), d.get("end"), "your edit: " + e["cite"]))
        elif e["op"] == "name.hide":
            r["hidden"].append((d.get("lang") or "", d["toponym"]))
        elif e["op"] == "field.set":
            r["fields"][d["field"]] = d["value"]
        elif e["op"] == "capital.add":
            out["capitals"].append({"polity": e["record"], "capital": d["capital"], "start": d.get("start"),
                                    "end": d.get("end"), "source": "your edit: " + e["cite"]})
        elif e["op"] == "capital.hide":
            out["hidden_capitals"].append((e["record"], d["capital"], d.get("start"), d.get("end")))
        elif e["op"] == "match.same":
            out["same"].append((e["record"], d["other"]))
        elif e["op"] == "match.different":
            out["different"].append((e["record"], d["other"]))
        elif e["op"] in ("import.accept", "import.reject"):
            out["imports"][(d["dataset"], str(d["id"]))] = {"op": e["op"], "as": d.get("as"), "cite": e["cite"]}
    return out
