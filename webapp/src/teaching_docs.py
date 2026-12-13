"""Teaching inside Documents (István 2026-12-12: "the teaching module simply adds some new features into documents").

Worksheets are documents with Exercises parts and exams are documents with "Questions from the bank" parts (texign/designer.py,
texign/questions.py). With the module on:
- every question written in a document is a question of the bank: `sync` runs after each save and keeps one bank record per question
  (field `origin` = "<document id>:<question id>"), so the bank's filters, keywords and the exams find it;
- an exam's variants are drawn from the bank by teaching_worksheet.generate (`generate`);
- the worksheets and automatic worksheets made before (teaching_sheet.py, the `exam` designer) move once into documents (`migrate`),
  their questions keeping their bank records, and the links of classes and examinations follow them.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations

import sqlite3

from . import i18n, module_kit as kit, modules, teaching as t, teaching_worksheet as tw
from .log import get_logger
from .texign import designer, questions

logger = get_logger(__name__)
MIGRATED_KEY = "teaching_documents_migrated"


def on() -> bool:
    return modules.is_enabled(t.MODULE)


def _origin(doc: dict, item: dict) -> str:
    return f"{doc['uid']}:{item['id']}"


def _mine(conn: sqlite3.Connection, doc_uid: str) -> dict[str, dict]:
    return {q["origin"]: q for q in t._records(conn, "question") if str(q.get("origin") or "").startswith(doc_uid + ":")}


def sync(conn: sqlite3.Connection, path: str, doc: dict) -> None:
    """The bank follows the questions written in this document: new ones join it, changed ones change, removed ones leave it.
    A question taken from the bank (`bank`) stays the other document's."""
    if not on():
        return
    mine = _mine(conn, doc["uid"])
    seen = set()
    ai = bool(doc.get("ai"))  # an assistant's document (István 2026-12-13): the bank waits until he saves it in the editor
    for m in designer.walk(doc["modules"]):
        if m["type"] not in ("exercises", "question"):
            continue
        for it in m.get("items") or [m["item"]]:
            if it.get("bank") or not it["q"].strip():
                continue
            origin = _origin(doc, it)
            seen.add(origin)
            values = {**questions.to_record(it), "origin": origin}
            keywords = kit.clean_terms(list(doc.get("keywords") or []) + list(it["keywords"]))
            rec = mine.get(origin)
            if ai:  # the bank keeps what István last saved himself; a question only the assistant wrote stays out
                if rec is None:
                    seen.discard(origin)
                continue
            if rec is None:
                kit.create(conn, t.MODULE, "question", values, terms={"keywords": keywords})
            elif any(rec.get(k) != v for k, v in values.items()) or sorted(rec["terms"].get("keywords", [])) != sorted(keywords):
                kit.update(conn, rec["uid"], values, terms={"keywords": keywords})
    for origin, rec in mine.items():
        if origin not in seen:
            kit.delete(conn, rec["uid"])


def removed(conn: sqlite3.Connection, doc: dict) -> None:
    """A document moved to the bin takes its questions out of the bank (they come back if it is restored and opened)."""
    if not on():
        return
    for rec in _mine(conn, doc["uid"]).values():
        kit.delete(conn, rec["uid"])


designer.AFTER_SAVE.append(sync)
designer.AFTER_REMOVE.append(removed)


# ---------------------------------------------------------------- exams from the bank

def _doc_of(rec: dict) -> str:
    return str(rec.get("origin") or "").split(":")[0]


def present(conn: sqlite3.Connection, rows: list[dict], docs: dict | None = None) -> list[dict]:
    """Leaves out the questions whose document is gone from Home > Documents (deleted or overwritten outside Curodav).
    They are only hidden, never deleted: they come back if their document does."""
    if docs is None:
        docs = {d["uid"]: d for d in designer.listing(conn) if d["uid"]}
    return [r for r in rows if not r.get("origin") or _doc_of(r) in docs]


def _bank_for(conn: sqlite3.Connection, doc: dict) -> list[dict]:
    """The bank an exam draws from: every finished question but the ones written in the exam itself."""
    own = doc["uid"] + ":"
    return [q for q in present(conn, t.question_bank(conn)) if not str(q.get("origin") or "").startswith(own)]


def generate(conn: sqlite3.Connection, doc: dict) -> tw.Result:
    blocks = [questions.block_of(m) for m in questions.bank_parts(doc["modules"])]
    ex = doc["exam"]
    return tw.generate(blocks, _bank_for(conn, doc), ex["variants"], ex["overlap"], doc["uid"], ex["shuffle"], ex["total"], maps=t.sheet_maps(conn, blocks))


def summaries(conn: sqlite3.Connection, doc: dict) -> dict:
    """For each bank part, its rows (keyword, needed, in the bank, missing); and the exam's shortages for its variants and overlap."""
    blocks = [questions.block_of(m) for m in questions.bank_parts(doc["modules"])]
    bank, maps = _bank_for(conn, doc), t.sheet_maps(conn, blocks)
    ex = doc["exam"]
    short = tw.shortages(blocks, bank, ex["variants"], ex["overlap"], maps)
    return {"parts": {b["id"]: t.block_summary(b, bank, maps) for b in blocks},
            "shortages": [{"part": blocks[s.block]["id"], "keyword": s.keyword, "needed": s.needed, "available": s.available, "missing": s.missing} for s in short]}


def bank_rows(conn: sqlite3.Connection, q: str = "", qtype: str = "", limit: int = 80) -> list[dict]:
    """The questions of the bank for a document's "From the question bank" list: newest first, found by words and keywords."""
    needle = " ".join((q or "").split()).casefold()
    docs = {d["uid"]: d for d in designer.listing(conn) if d["uid"]}
    out = []
    for r in present(conn, t.bank_overview(conn, qtype=qtype if qtype in questions.QTYPES else ""), docs):
        words = list(r["terms"].get("keywords", [])) + list(r["terms"].get("tags", []))
        if needle and needle not in str(r.get("text") or "").casefold() and not any(needle in w.casefold() for w in words):
            continue
        where = docs.get(str(r.get("origin") or "").split(":")[0])
        out.append({"uid": r["uid"], "type": r["type"], "type_name": questions.QTYPES.get(r["type"], r["type"]), "text": " ".join(str(r.get("text") or "").split())[:160],
                    "keywords": words[:6], "document": where["title"] if where else "", "complete": t.complete(r)})
        if len(out) >= limit:
            break
    return out


def where(conn: sqlite3.Connection, question_uid: str) -> str:
    """The designer's address of the document a bank question is written in, at its question; "" when it has none."""
    q = kit.get(conn, question_uid)
    origin = str((q or {}).get("origin") or "")
    if ":" not in origin:
        return ""
    doc_uid, item = origin.split(":", 1)
    path = designer.find(conn, doc_uid)
    if not path:
        return ""
    from urllib.parse import quote

    return "/documents/edit?path=" + quote(path) + "&question=" + quote(item)


def documents(conn: sqlite3.Connection) -> list[dict]:
    """The worksheets and exams a class row or an examination can link: {uid, title, variants, href}."""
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
    doc["look"]["nameline"] = bool(exam.get("fields", True))
    doc["exam"] = questions.clean_exam({"variants": exam.get("variants") or 1, "overlap": exam.get("overlap") or "questions", "shuffle": exam.get("shuffle", True),
                                        "total": exam.get("total") or 100, "duplex": exam.get("duplex", True)})
    mods = [{"id": "m1", "type": "title"}]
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
    """Each worksheet and automatic worksheet not moved yet becomes a document in Home > Documents; its questions keep their bank
    records (now written in the document), and the class rows and examinations that linked it link the document. Returns how many moved."""
    if not on():
        return 0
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
    return moved


def document_of(conn: sqlite3.Connection, record_uid: str) -> str:
    """The designer's address of the document an old worksheet moved into, or ""."""
    from urllib.parse import quote

    r = kit.get(conn, record_uid)
    path = designer.find(conn, str((r or {}).get("document") or ""))
    return "/documents/edit?path=" + quote(path) if path else ""
