"""The shared base of the modules: a record store, stages, an activity log per record, and export.

A module declares its kinds of record once (`Kind`, with its `Field`s and optional `Stage`s) and gets storage, validation, tags and
keywords, ordering under a parent, a per-record history of changes and a zip export without writing SQL. Values are plain dicts.
The tables belong to the kit and are shared by every module, told apart by `module` and `kind`.

Feature document: curodav-notes/documentation/features/module-kit.md
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import uuid
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from . import clock, modules

FIELD_TYPES = ("text", "longtext", "number", "date", "choice", "bool", "list", "json", "link", "links")


class KitError(ValueError):
    """A refused value; `field` names it so the page can raise a toast."""

    def __init__(self, field_key: str, message: str):
        super().__init__(message)
        self.field = field_key


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    type: str = "text"
    choices: tuple[str, ...] = ()
    default: object = None
    required: bool = False


@dataclass(frozen=True)
class Stage:
    """One step of a pipeline: a record is in exactly one stage at a time."""
    key: str
    label: str
    color: str = "gray"


@dataclass(frozen=True)
class Kind:
    module: str
    key: str
    label: str
    fields: tuple[Field, ...] = ()
    stages: tuple[Stage, ...] = ()
    term_groups: tuple[str, ...] = ()
    title_field: str = "title"
    ordered: bool = False

    def field(self, key: str) -> Field | None:
        return next((f for f in self.fields if f.key == key), None)


KINDS: dict[tuple[str, str], Kind] = {}
EXTRA_EXPORTS: dict[str, Callable[[sqlite3.Connection, Callable[[str, bytes], None]], None]] = {}


def declare(kind: Kind) -> Kind:
    for f in kind.fields:
        if f.type not in FIELD_TYPES:
            raise ValueError(f"unknown field type {f.type}")
    KINDS[(kind.module, kind.key)] = kind
    return kind


def kind_of(module: str, key: str) -> Kind:
    try:
        return KINDS[(module, key)]
    except KeyError:
        raise KeyError(f"{module}:{key}") from None


def kinds_of(module: str) -> list[Kind]:
    return [k for (m, _), k in KINDS.items() if m == module]


def export_extra(module: str, add: Callable[[sqlite3.Connection, Callable[[str, bytes], None]], None]) -> None:
    """Lets a module put more files in its export (a PDF, say): add(conn, put(name, bytes))."""
    EXTRA_EXPORTS[module] = add


def _schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS module_records (
            uid TEXT PRIMARY KEY, module TEXT NOT NULL, kind TEXT NOT NULL, parent_uid TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0,
            data TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_module_records_kind ON module_records (module, kind, parent_uid);
        CREATE TABLE IF NOT EXISTS module_record_terms (
            record_uid TEXT NOT NULL, term_group TEXT NOT NULL, term TEXT NOT NULL, norm TEXT NOT NULL,
            PRIMARY KEY (record_uid, term_group, norm));
        CREATE INDEX IF NOT EXISTS idx_module_record_terms_norm ON module_record_terms (term_group, norm);
        CREATE TABLE IF NOT EXISTS module_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, record_uid TEXT NOT NULL, module TEXT NOT NULL, kind TEXT NOT NULL,
            at TEXT NOT NULL, action TEXT NOT NULL, field TEXT NOT NULL DEFAULT '', before TEXT NOT NULL DEFAULT '', after TEXT NOT NULL DEFAULT '');
        CREATE INDEX IF NOT EXISTS idx_module_activity_record ON module_activity (record_uid, id);
    """)


modules.migration("kit", "001_records", _schema)


def _now() -> str:
    return clock.now().isoformat()


def norm(term: str) -> str:
    return " ".join(str(term).split()).casefold()


def clean_terms(values) -> list[str]:
    seen, out = set(), []
    for v in values or []:
        t = " ".join(str(v).split())
        if t and norm(t) not in seen:
            seen.add(norm(t))
            out.append(t)
    return out


def _coerce(f: Field, value):
    """The stored form of one value, or a KitError naming the field."""
    empty = value is None or value == "" or value == [] or value == {}
    if empty:
        if f.required:
            raise KitError(f.key, f"{f.label} is needed")
        return _empty(Field(f.key, f.label, f.type))
    if f.type in ("text", "longtext", "link"):
        return str(value).strip() if f.type != "longtext" else str(value)
    if f.type == "number":
        try:
            n = float(value)
        except (TypeError, ValueError):
            raise KitError(f.key, f"{f.label} must be a number") from None
        return int(n) if n == int(n) else n
    if f.type == "date":
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError:
            raise KitError(f.key, f"{f.label} must be a date") from None
    if f.type == "choice":
        if str(value) not in f.choices:
            raise KitError(f.key, f"{f.label} must be one of {', '.join(f.choices)}")
        return str(value)
    if f.type == "bool":
        return value in (True, 1, "1", "true", "on", "yes")
    if f.type in ("list", "links"):
        if isinstance(value, str):
            value = [p for p in value.replace("\n", ",").split(",")]
        return clean_terms(value) if f.type == "list" else [str(v).strip() for v in value if str(v).strip()]
    return value


def _empty(f: Field):
    if f.default is not None:
        return f.default
    return {"list": [], "links": [], "json": None, "bool": False, "number": None}.get(f.type, "")


def _row(kind: Kind, row, terms: dict[str, list[str]]) -> dict:
    data = json.loads(row["data"] or "{}")
    out = {"uid": row["uid"], "module": row["module"], "kind": row["kind"], "parent": row["parent_uid"], "title": row["title"],
           "stage": row["stage"], "position": row["position"], "created_at": row["created_at"], "updated_at": row["updated_at"]}
    for f in kind.fields:
        out[f.key] = data[f.key] if f.key in data else _empty(f)
    out["terms"] = terms
    return out


def _load_terms(conn: sqlite3.Connection, uids: list[str]) -> dict[str, dict[str, list[str]]]:
    out: dict[str, dict[str, list[str]]] = {u: {} for u in uids}
    for i in range(0, len(uids), 500):
        chunk = uids[i:i + 500]
        for r in conn.execute(f"SELECT record_uid, term_group, term FROM module_record_terms WHERE record_uid IN ({','.join('?' * len(chunk))}) ORDER BY term COLLATE NOCASE", chunk):
            out[r["record_uid"]].setdefault(r["term_group"], []).append(r["term"])
    return out


def _build(conn: sqlite3.Connection, rows: list) -> list[dict]:
    if not rows:
        return []
    terms = _load_terms(conn, [r["uid"] for r in rows])
    return [_row(kind_of(r["module"], r["kind"]), r, terms[r["uid"]]) for r in rows]


def _log(conn, rec_uid: str, kind: Kind, action: str, field_key: str = "", before="", after="") -> None:
    conn.execute("INSERT INTO module_activity (record_uid, module, kind, at, action, field, before, after) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (rec_uid, kind.module, kind.key, _now(), action, field_key, _text(before), _text(after)))


def _text(v) -> str:
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, sort_keys=True) if v not in (None, "") else ""


def _set_terms(conn, uid: str, kind: Kind, terms: dict[str, list[str]]) -> dict[str, tuple[list[str], list[str]]]:
    """Replaces the terms of the groups given; returns {group: (before, after)} for the groups that changed."""
    changed = {}
    for group, values in terms.items():
        if group not in kind.term_groups:
            raise KitError(group, f"{kind.label} has no {group}")
        before = [r["term"] for r in conn.execute("SELECT term FROM module_record_terms WHERE record_uid = ? AND term_group = ? ORDER BY term COLLATE NOCASE", (uid, group))]
        after = clean_terms(values)
        if sorted(map(norm, before)) != sorted(map(norm, after)):
            conn.execute("DELETE FROM module_record_terms WHERE record_uid = ? AND term_group = ?", (uid, group))
            conn.executemany("INSERT INTO module_record_terms (record_uid, term_group, term, norm) VALUES (?, ?, ?, ?)", [(uid, group, t, norm(t)) for t in after])
            changed[group] = (before, after)
    return changed


def _values(kind: Kind, values: dict, partial: bool) -> dict:
    out = {}
    for f in kind.fields:
        if f.key in values:
            out[f.key] = _coerce(f, values[f.key])
        elif not partial:
            out[f.key] = _coerce(f, f.default)
    unknown = set(values) - {f.key for f in kind.fields}
    if unknown:
        raise KitError(sorted(unknown)[0], f"Unknown field {sorted(unknown)[0]}")
    return out


def create(conn: sqlite3.Connection, module: str, kind_key: str, values: dict, *, parent: str = "", terms: dict | None = None,
           stage: str = "", position: int | None = None, uid: str = "") -> dict:
    kind = kind_of(module, kind_key)
    data = _values(kind, values, partial=False)
    title = str(data.get(kind.title_field) or "").strip()
    if kind.title_field and not title and kind.field(kind.title_field) and kind.field(kind.title_field).required:
        raise KitError(kind.title_field, f"{kind.field(kind.title_field).label} is needed")
    if kind.stages:
        stage = stage or kind.stages[0].key
        if stage not in {s.key for s in kind.stages}:
            raise KitError("stage", "Unknown stage")
    uid = uid or uuid.uuid4().hex
    if position is None:
        position = (conn.execute("SELECT COALESCE(MAX(position), 0) FROM module_records WHERE module = ? AND kind = ? AND parent_uid = ?", (module, kind_key, parent)).fetchone()[0] + 1) if kind.ordered else 0
    now = _now()
    conn.execute("INSERT INTO module_records (uid, module, kind, parent_uid, title, stage, position, data, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (uid, module, kind_key, parent, title, stage, position, json.dumps(data, ensure_ascii=False), now, now))
    _set_terms(conn, uid, kind, terms or {})
    _log(conn, uid, kind, "created", after=title)
    conn.commit()
    return get(conn, uid)


def get(conn: sqlite3.Connection, uid: str) -> dict | None:
    row = conn.execute("SELECT * FROM module_records WHERE uid = ?", (uid,)).fetchone()
    return _build(conn, [row])[0] if row else None


def update(conn: sqlite3.Connection, uid: str, values: dict | None = None, *, terms: dict | None = None, parent: str | None = None) -> dict:
    row = conn.execute("SELECT * FROM module_records WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KitError("uid", "No such record")
    kind = kind_of(row["module"], row["kind"])
    old = json.loads(row["data"] or "{}")
    new = {**old, **_values(kind, values or {}, partial=True)}
    title = str(new.get(kind.title_field) or "").strip() if kind.title_field else row["title"]
    for key, value in new.items():
        if old.get(key) != value:
            _log(conn, uid, kind, "changed", key, old.get(key, ""), value)
    if parent is not None and parent != row["parent_uid"]:
        _log(conn, uid, kind, "moved", "parent", row["parent_uid"], parent)
    conn.execute("UPDATE module_records SET title = ?, data = ?, parent_uid = ?, updated_at = ? WHERE uid = ?",
                 (title, json.dumps(new, ensure_ascii=False), row["parent_uid"] if parent is None else parent, _now(), uid))
    for group, (before, after) in _set_terms(conn, uid, kind, terms or {}).items():
        _log(conn, uid, kind, "changed", group, before, after)
    conn.commit()
    return get(conn, uid)


def set_stage(conn: sqlite3.Connection, uid: str, stage: str) -> dict:
    row = conn.execute("SELECT * FROM module_records WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KitError("uid", "No such record")
    kind = kind_of(row["module"], row["kind"])
    if stage not in {s.key for s in kind.stages}:
        raise KitError("stage", "Unknown stage")
    if stage != row["stage"]:
        conn.execute("UPDATE module_records SET stage = ?, updated_at = ? WHERE uid = ?", (stage, _now(), uid))
        _log(conn, uid, kind, "stage", "stage", row["stage"], stage)
        conn.commit()
    return get(conn, uid)


def move(conn: sqlite3.Connection, uid: str, position: int) -> None:
    row = conn.execute("SELECT module, kind, parent_uid FROM module_records WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        raise KitError("uid", "No such record")
    siblings = [r[0] for r in conn.execute("SELECT uid FROM module_records WHERE module = ? AND kind = ? AND parent_uid = ? ORDER BY position, created_at", tuple(row)) if r[0] != uid]
    siblings.insert(max(0, min(position, len(siblings))), uid)
    for i, u in enumerate(siblings, 1):
        conn.execute("UPDATE module_records SET position = ? WHERE uid = ?", (i, u))
    conn.commit()


def delete(conn: sqlite3.Connection, uid: str) -> bool:
    """Removes a record, its terms and what hangs under it. The activity of a removed record stays, ending in a 'deleted' line."""
    row = conn.execute("SELECT module, kind, title FROM module_records WHERE uid = ?", (uid,)).fetchone()
    if row is None:
        return False
    for child in [r[0] for r in conn.execute("SELECT uid FROM module_records WHERE parent_uid = ?", (uid,))]:
        delete(conn, child)
    _log(conn, uid, kind_of(row["module"], row["kind"]), "deleted", before=row["title"])
    conn.execute("DELETE FROM module_record_terms WHERE record_uid = ?", (uid,))
    conn.execute("DELETE FROM module_records WHERE uid = ?", (uid,))
    conn.commit()
    return True


def list_records(conn: sqlite3.Connection, module: str, kind_key: str, *, parent: str | None = None, stage: str = "", q: str = "",
                 terms: dict[str, list[str]] | None = None, any_terms: bool = False, limit: int = 0) -> list[dict]:
    """Records of one kind. `terms` filters by {group: [term, ...]}: all of them, or any with `any_terms`. `q` matches the title and
    the text fields (case-insensitive). Ordered kinds come in position order, the others by title."""
    kind = kind_of(module, kind_key)
    where, args = ["module = ?", "kind = ?"], [module, kind_key]
    if parent is not None:
        where.append("parent_uid = ?")
        args.append(parent)
    if stage:
        where.append("stage = ?")
        args.append(stage)
    for group, wanted in (terms or {}).items():
        wanted = [norm(t) for t in clean_terms(wanted)]
        if not wanted:
            continue
        marks = ",".join("?" * len(wanted))
        if any_terms:
            where.append(f"uid IN (SELECT record_uid FROM module_record_terms WHERE term_group = ? AND norm IN ({marks}))")
            args += [group, *wanted]
        else:
            where.append(f"(SELECT COUNT(DISTINCT norm) FROM module_record_terms WHERE record_uid = module_records.uid AND term_group = ? AND norm IN ({marks})) = ?")
            args += [group, *wanted, len(wanted)]
    order = "position, created_at" if kind.ordered else "title COLLATE NOCASE, created_at"
    rows = conn.execute(f"SELECT * FROM module_records WHERE {' AND '.join(where)} ORDER BY {order}", args).fetchall()
    out = _build(conn, rows)
    if q.strip():
        needle = q.casefold()
        text_keys = [f.key for f in kind.fields if f.type in ("text", "longtext", "list")]
        out = [r for r in out if needle in r["title"].casefold() or any(needle in (" ".join(r[k]) if isinstance(r[k], list) else str(r[k])).casefold() for k in text_keys)
               or any(needle in t.casefold() for ts in r["terms"].values() for t in ts)]
    return out[:limit] if limit else out


def term_counts(conn: sqlite3.Connection, module: str, kind_key: str, group: str) -> list[tuple[str, int]]:
    """Every term of a group used by the kind, with how many records carry it, most used first."""
    rows = conn.execute("SELECT MIN(t.term) AS term, COUNT(*) AS n FROM module_record_terms t JOIN module_records r ON r.uid = t.record_uid "
                        "WHERE r.module = ? AND r.kind = ? AND t.term_group = ? GROUP BY t.norm ORDER BY n DESC, term COLLATE NOCASE", (module, kind_key, group))
    return [(r["term"], r["n"]) for r in rows]


def stage_counts(conn: sqlite3.Connection, module: str, kind_key: str, *, parent: str | None = None) -> dict[str, int]:
    kind = kind_of(module, kind_key)
    counts = {s.key: 0 for s in kind.stages}
    sql, args = "SELECT stage, COUNT(*) FROM module_records WHERE module = ? AND kind = ?", [module, kind_key]
    if parent is not None:
        sql += " AND parent_uid = ?"
        args.append(parent)
    for stage, n in conn.execute(sql + " GROUP BY stage", args):
        counts[stage] = n
    return counts


def activity(conn: sqlite3.Connection, uid: str, limit: int = 100) -> list[dict]:
    """What changed on one record, newest first, in plain words."""
    out = []
    for r in conn.execute("SELECT * FROM module_activity WHERE record_uid = ? ORDER BY id DESC LIMIT ?", (uid, limit)):
        kind = kind_of(r["module"], r["kind"])
        f = kind.field(r["field"])
        label = (f.label if f else r["field"]).lower() if r["field"] else ""
        if r["action"] == "created":
            what = "Created"
        elif r["action"] == "deleted":
            what = "Deleted"
        elif r["action"] == "stage":
            names = {s.key: s.label for s in kind.stages}
            what = f"Stage: {names.get(r['before'], r['before'] or 'none')} to {names.get(r['after'], r['after'])}"
        elif r["action"] == "moved":
            what = "Moved"
        else:
            what = f"Changed {label}"
        out.append({"at": r["at"], "action": r["action"], "field": r["field"], "what": what, "before": r["before"], "after": r["after"]})
    return out


def _flat(v) -> str:
    return "; ".join(map(str, v)) if isinstance(v, list) else "" if v is None else json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else str(v)


def export_zip(conn: sqlite3.Connection, module: str) -> bytes:
    """Everything of one module as a zip: a JSON file and a CSV per kind, the activity log, and what the module adds itself."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for kind in kinds_of(module):
            records = list_records(conn, module, kind.key)
            z.writestr(f"{kind.key}.json", json.dumps(records, ensure_ascii=False, indent=2))
            columns = ["uid", "parent", "stage", "title", *[f.key for f in kind.fields if f.key != kind.title_field], *[f"terms:{g}" for g in kind.term_groups]]
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(columns)
            for r in records:
                w.writerow([_flat(r.get(c)) if not c.startswith("terms:") else _flat(r["terms"].get(c[6:], [])) for c in columns])
            z.writestr(f"{kind.key}.csv", out.getvalue())
        log = [dict(r) for r in conn.execute("SELECT record_uid, kind, at, action, field, before, after FROM module_activity WHERE module = ? ORDER BY id", (module,))]
        z.writestr("activity.json", json.dumps(log, ensure_ascii=False, indent=2))
        extra = EXTRA_EXPORTS.get(module)
        if extra:
            extra(conn, lambda name, data: z.writestr(name, data))
    return buf.getvalue()


def export_name(module: str) -> str:
    return f"{module}-{datetime.fromisoformat(_now()).date().isoformat()}.zip"
