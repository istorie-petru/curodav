"""Teaching inside Documents (István 2026-12-12: "the teaching module simply adds some new features into documents").

Worksheets are documents with Exercises parts (texign/designer.py, texign/questions.py). The question bank is retired (István
2026-12-17; it comes back later as an app of its own): questions written in documents no longer join it, "Questions from the bank"
parts and exams from the bank are no longer offered, and the bank's records stay in the database untouched. Once, with `retire`:
- every exam from the bank becomes a plain worksheet: each bank part becomes an Exercises part holding the questions of its first
  variant, and a question taken from the bank into a document is written out in it (`flatten_exams`); the files as they were are
  kept in System > Teaching bank;
- the old lesson plans become plain notes in α > Teaching > Lesson plans (teaching.plans_to_notes).
The worksheets and automatic worksheets of before 2026-12-12 (teaching_sheet.py, the `exam` designer) move once into documents
(`migrate`), and the links of classes and examinations follow them.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from . import clock, db, files_tree, i18n, module_kit as kit, modules, teaching as t, teaching_worksheet as tw
from .log import get_logger
from .texign import designer, questions

logger = get_logger(__name__)
MIGRATED_KEY = "teaching_documents_migrated"
FLATTENED_KEY = "teaching_bank_retired"
KEPT = "System/Teaching bank"  # the exam files as they were before they became plain worksheets


def on() -> bool:
    return modules.is_enabled(t.MODULE)


# ---------------------------------------------------------------- the exams of the retired bank, written out once

def _present(conn: sqlite3.Connection, rows: list[dict]) -> list[dict]:
    """Leaves out the questions whose document is gone (they were only hidden from the bank, never deleted)."""
    docs = {d["uid"] for d in designer.listing(conn) if d["uid"]}
    return [r for r in rows if not r.get("origin") or str(r["origin"]).split(":")[0] in docs]


def generate(conn: sqlite3.Connection, doc: dict) -> tw.Result:
    """The variants an exam from the bank drew (what it printed until 2026-12-17)."""
    blocks = [questions.block_of(m) for m in questions.bank_parts(doc["modules"])]
    own = doc["uid"] + ":"
    bank = [q for q in _present(conn, t.question_bank(conn)) if not str(q.get("origin") or "").startswith(own)]
    ex = doc["exam"]
    return tw.generate(blocks, bank, ex["variants"], ex["overlap"], doc["uid"], ex["shuffle"], ex["total"])


def _flat(conn: sqlite3.Connection, doc: dict) -> dict:
    """An exam as a plain worksheet: its first variant written out, and questions taken from the bank written in."""
    variant = generate(conn, doc).variants[0] if questions.bank_parts(doc["modules"]) else None

    def walk_list(mods: list[dict]) -> list[dict]:
        out = []
        for m in mods:
            if m["type"] == "bank":
                ob = next((b for b in (variant or {}).get("blocks", []) if b["block"]["id"] == m["id"]), None)
                items = []
                for k, it in enumerate([questions.generated(i, m) for i in (ob or {}).get("items", [])], 1):
                    items.append({**it, "id": f"{m['id']}q{k}", "fixed": True})
                out.append({"id": m["id"], "type": "exercises", "title": m.get("title", ""), "items": items})
                continue
            if m["type"] in ("exercises", "question"):
                if m["type"] == "question":
                    m = {**m, "item": designer.resolve_items(conn, [m["item"]])[0]}
                    m["item"].pop("bank", None)
                else:
                    m = {**m, "items": [{k: v for k, v in it.items() if k != "bank"} for it in designer.resolve_items(conn, m.get("items") or [])]}
            for key in ("children",):
                if isinstance(m.get(key), list):
                    m = {**m, key: walk_list(m[key])}
            if isinstance(m.get("cols"), list):
                m = {**m, "cols": [walk_list(c) for c in m["cols"]]}
            out.append(m)
        return out

    doc = {**doc, "modules": walk_list(doc["modules"])}
    look = doc.get("look") or {}
    for key in ("header", "footer"):
        if isinstance(look.get(key), list):
            look[key] = [str(x).replace("{variant}", "").strip() for x in look[key]]
    return doc


def _bank_bound(mods: list[dict]) -> bool:
    return any(m["type"] == "bank" or (m["type"] == "question" and (m.get("item") or {}).get("bank"))
               or (m["type"] == "exercises" and any(it.get("bank") for it in m.get("items") or [])) for m in designer.walk(mods))


def flatten_exams(conn: sqlite3.Connection) -> int:
    """Once: every document that draws on the bank becomes a plain worksheet (see the top of this file). Returns how many changed."""
    if db.get_app_meta(conn, FLATTENED_KEY):
        return 0
    root = files_tree.root_for(conn)
    changed = 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for row in designer.listing(conn):
        try:
            doc = designer.load(conn, row["path"])
        except designer.DocumentError:
            continue
        if not _bank_bound(doc["modules"]):
            continue
        try:
            if root is not None:
                keep = root / KEPT / stamp / row["path"].rpartition("/")[2]
                keep.parent.mkdir(parents=True, exist_ok=True)
                keep.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            designer.save(conn, row["path"], _flat(conn, doc))
            changed += 1
        except (designer.DocumentError, PermissionError, OSError, IndexError) as exc:
            logger.warning("Exam %s could not become a plain worksheet: %s", row["path"], exc)
    db.set_app_meta(conn, FLATTENED_KEY, clock.now().isoformat())
    conn.commit()
    if changed:
        logger.info("The question bank is retired: %s exams became plain worksheets (as they were: %s)", changed, KEPT)
    return changed


def retire(conn: sqlite3.Connection) -> None:
    """The 2026-12-17 Teaching move, once: exams become worksheets, lesson plans become plain notes."""
    flatten_exams(conn)
    t.plans_to_notes(conn)


def documents(conn: sqlite3.Connection) -> list[dict]:
    """The worksheets a class row or an examination can link: {uid, title, kind, label, href}."""
    from urllib.parse import quote

    return [{"uid": d["uid"], "title": d["title"], "kind": d["kind"]["key"], "label": d["kind"]["label"], "href": "/documents/edit?path=" + quote(d["path"])}
            for d in designer.listing(conn) if d["uid"] and d["kind"]["key"] in ("worksheet", "exam")]


# ---------------------------------------------------------------- moving the old worksheets into Documents (once)

CALLOUT_COLORS = {"blue": "blue", "green": "green", "yellow": "yellow", "orange": "orange", "red": "red", "purple": "purple", "teal": "teal", "magenta": "purple", "gray": "gray"}


def _sheet_doc(conn: sqlite3.Connection, sheet: dict) -> tuple[dict, list[tuple[str, str]]]:
    """A written worksheet as a document, and the (bank record, question id) pairs it takes over."""
    doc = designer.blank(conn, sheet["title"], "worksheet")
    doc["keywords"] = list(sheet["terms"].get("keywords", []))
    mods = [{"id": "m1", "type": "title"}]
    taken: list[tuple[str, str]] = []
    run: dict | None = None
    n = [1]

    def part(kind: str, **fields) -> dict:
        n[0] += 1
        return {"id": f"m{n[0]}", "type": kind, **fields}

    for b in sheet["blocks"] or []:
        if b["kind"] == "item":
            q = kit.get(conn, b.get("ref") or "")
            if not q or q["kind"] != "question":
                continue
            if run is None:
                run = part("exercises", title="", items=[])
                mods.append(run)
            item = questions.from_record(q)
            item["id"] = f"q{len(taken) + 1}"
            item["keywords"] = list(q.get("own") or [])
            run["items"].append(item)
            taken.append((q["uid"], item["id"]))
            continue
        run = None
        if b["kind"] == "heading":
            mods.append(part("text", heading=b.get("text", ""), body=""))
        elif b["kind"] == "instruction":
            mods.append(part("text", heading="", body=b.get("text", "")))
        elif b["kind"] == "callout":
            inner = part("text", heading="", body=b.get("text", ""))
            mods.append(part("section", title="", numbering="none", points=0, frame="filled", color=CALLOUT_COLORS.get(b.get("color"), "blue"),
                             keep=True, newpage=False, children=[inner]))
        elif b["kind"] == "pagebreak":
            mods.append(part("pagebreak"))
    doc["modules"] = mods
    return doc, taken


def _exam_doc(conn: sqlite3.Connection, exam: dict) -> dict:
    """An automatic worksheet (a design of blocks drawn from the bank) as an exam document."""
    doc = designer.blank(conn, exam["title"], "exam")
    doc["subtitle"] = exam.get("subtitle") or ""
    doc["exam"] = questions.clean_exam({"variants": exam.get("variants") or 1, "overlap": exam.get("overlap") or "questions", "shuffle": exam.get("shuffle", True),
                                        "total": exam.get("total") or 100, "duplex": exam.get("duplex", True)})
    # the name line is a part of its own (2026-12-20), first on the sheet
    mods = ([{"id": "m0", "type": "nameline", "fields": ["name", "cls", "date"], "grade": False}] if exam.get("fields", True) else []) + [{"id": "m1", "type": "title"}]
    if str(exam.get("instructions") or "").strip():
        mods.append({"id": "m2", "type": "text", "heading": "", "body": exam["instructions"]})
    for b in exam.get("blocks") or []:
        k = len(mods) + 1
        if b.get("instruction"):
            mods.append({"id": f"m{k}", "type": "text", "heading": "", "body": b["instruction"]})
            k += 1
        mods.append({"id": f"m{k}", "type": "bank", **questions.clean_bank({"title": b.get("title"), "qtype": b.get("type"), "count": b.get("count"), "multi": b.get("multi"),
                                                                            "scoring": b.get("mode"), "weight": b.get("weight"), "keywords": b.get("keywords"),
                                                                            "split": b.get("split"), "lines": b.get("lines"), "map": b.get("map")})})
    doc["modules"] = mods
    return doc


def migrate(conn: sqlite3.Connection) -> int:
    """Each worksheet and automatic worksheet not moved yet becomes a document in α > Documents; its questions keep their bank
    records (now written in the document), and the class rows and examinations that linked it link the document. Then the bank's
    retirement runs once (`retire`). Returns how many moved."""
    moved = _migrate(conn) if on() else 0
    retire(conn)
    return moved


def _migrate(conn: sqlite3.Connection) -> int:
    moved = 0
    relink: dict[str, str] = {}
    t.detach_text_questions(conn)
    for sheet in t._records(conn, "sheet"):
        if sheet.get("document"):
            continue
        doc, taken = _sheet_doc(conn, sheet)
        doc = designer.normalize(conn, doc)
        try:
            designer._root(conn)
            designer._write_new(conn, designer.FOLDER, doc)
        except (designer.DocumentError, PermissionError, OSError) as exc:
            logger.warning("Worksheet %s could not move into Documents: %s", sheet["uid"], exc)
            continue
        for rec_uid, item_id in taken:
            kit.update(conn, rec_uid, {"origin": f"{doc['uid']}:{item_id}"})
        kit.update(conn, sheet["uid"], {"document": doc["uid"]})
        relink[sheet["uid"]] = doc["uid"]
        moved += 1
    lost = [q for q in t._records(conn, "question") if not q.get("origin") and not q.get("parent")
            and (not q.get("sheet") or not (kit.get(conn, q["sheet"]) or {}).get("document"))]
    if lost:  # questions made outside any worksheet (or whose worksheet is gone) gather in one document
        doc, taken = _sheet_doc(conn, {"title": i18n.gettext("Loose questions"), "terms": {}, "blocks": [{"kind": "item", "ref": q["uid"]} for q in lost]})
        doc = designer.normalize(conn, doc)
        try:
            designer._root(conn)
            designer._write_new(conn, designer.FOLDER, doc)
            for rec_uid, item_id in taken:
                kit.update(conn, rec_uid, {"origin": f"{doc['uid']}:{item_id}"})
            moved += 1
        except (designer.DocumentError, PermissionError, OSError) as exc:
            logger.warning("Loose questions could not move into Documents: %s", exc)
    for exam in t._records(conn, "exam"):
        if exam.get("document"):
            continue
        doc = designer.normalize(conn, _exam_doc(conn, exam))
        try:
            designer._root(conn)
            designer._write_new(conn, designer.FOLDER, doc)
        except (designer.DocumentError, PermissionError, OSError) as exc:
            logger.warning("Automatic worksheet %s could not move into Documents: %s", exam["uid"], exc)
            continue
        kit.update(conn, exam["uid"], {"document": doc["uid"]})
        relink[exam["uid"]] = doc["uid"]
        moved += 1
    if relink:
        for kind in ("session", "evaluation"):
            for r in t._records(conn, kind):
                if r.get("exam") in relink:
                    kit.update(conn, r["uid"], {"exam": relink[r["exam"]]})
    if moved:
        logger.info("Moved %s worksheets into Documents", moved)
        db.set_app_meta(conn, FLATTENED_KEY, "")  # exams just moved in draw on the bank: they are written out too
    return moved


def document_of(conn: sqlite3.Connection, record_uid: str) -> str:
    """The designer's address of the document an old worksheet moved into, or ""."""
    from urllib.parse import quote

    r = kit.get(conn, record_uid)
    path = designer.find(conn, str((r or {}).get("document") or ""))
    return "/documents/edit?path=" + quote(path) if path else ""
