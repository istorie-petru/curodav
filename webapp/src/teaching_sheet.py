"""Worksheets written as block documents (plan-worksheet-editor-2026-12-06.md): the questions written in them are the question bank.

A worksheet (`sheet`) is a column of blocks kept in order in its `blocks` list. Headings, instructions, callouts and page breaks live in
the list itself; a question or a text block (`item`) points at its bank record (kind `question`, field `sheet`), so a question is edited in
one place and the bank follows. A question that is not finished is kept and left out of automatic worksheets (`teaching.complete`).

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations

import sqlite3
import uuid

from . import module_kit as kit, teaching as t

KINDS = ("heading", "instruction", "callout", "item", "pagebreak")
QUESTION_KINDS = ("short", "long", "choice", "truefalse")
ITEM_TYPES = QUESTION_KINDS + ("text",)
COLORS = ("blue", "green", "yellow", "orange", "red", "purple", "teal", "magenta", "gray")
ICONS = {"info": "Information", "lightbulb": "Idea", "triangle-alert": "Warning", "circle-check": "Remember", "book-open": "Reading", "star": "Important"}
LINES = {"short": 2, "long": 8}
LOOSE = "Loose questions"
_LAYOUT_FIELDS = {"heading": ("level", "text"), "instruction": ("text",), "callout": ("text", "color", "icon"), "pagebreak": ()}


def _sheet(conn: sqlite3.Connection, uid: str) -> dict:
    s = kit.get(conn, uid)
    if not s or s["kind"] != "sheet":
        raise t.TeachingError("sheet", "No such worksheet")
    return s


def _save_blocks(conn: sqlite3.Connection, uid: str, blocks: list[dict]) -> None:
    kit.update(conn, uid, {"blocks": blocks})


def _index(blocks: list[dict], block_id: str) -> int:
    for i, b in enumerate(blocks):
        if b["id"] == block_id:
            return i
    raise t.TeachingError("block", "No such block")


def new_sheet(conn: sqlite3.Connection, title: str = "New worksheet", tag_names: list[str] | None = None) -> dict:
    for name in tag_names or []:
        t.ensure_tag(conn, name)
    sheet = t.create(conn, "sheet", {"title": title, "blocks": []}, terms={"tags": tag_names or []})
    add_block(conn, sheet["uid"], "item", qtype="short")
    return kit.get(conn, sheet["uid"])


def sheets(conn: sqlite3.Connection, q: str = "", tag: str = "", keyword: str = "") -> list[dict]:
    ensure_loose(conn)
    terms = {k: [v] for k, v in (("tags", tag), ("keywords", keyword)) if v}
    out = t._records(conn, "sheet", q=q, terms=terms)
    for s in out:
        items = [b for b in s["blocks"] or [] if b["kind"] == "item"]
        s["questions"] = len(items)
    return out


def _question_terms(sheet: dict, own: list[str]) -> dict:
    words = kit.clean_terms(list(sheet["terms"].get("keywords", [])) + list(own))
    return {"keywords": words, "tags": list(sheet["terms"].get("tags", []))}


def _new_question(conn: sqlite3.Connection, sheet: dict, qtype: str) -> dict:
    options = [{"text": "", "correct": False}, {"text": "", "correct": False}] if qtype == "choice" else []
    return t.create(conn, "question", {"type": qtype, "text": "", "options": options, "answer": "", "sheet": sheet["uid"], "lines": LINES.get(qtype), "own": []},
                    terms=_question_terms(sheet, []))


def add_block(conn: sqlite3.Connection, uid: str, kind: str, after: str = "", qtype: str = "short") -> str:
    """A new block after `after` (at the end without it); a question or text block makes its bank record. Returns the block's id."""
    sheet = _sheet(conn, uid)
    if kind not in KINDS:
        raise t.TeachingError("kind", "Unknown block")
    block = {"id": uuid.uuid4().hex[:10], "kind": kind}
    if kind == "heading":
        block |= {"level": 2, "text": ""}
    elif kind == "instruction":
        block |= {"text": ""}
    elif kind == "callout":
        block |= {"text": "", "color": "blue", "icon": "info"}
    elif kind == "item":
        if qtype not in ITEM_TYPES:
            raise t.TeachingError("type", "Unknown question type")
        block["ref"] = _new_question(conn, sheet, qtype)["uid"]
    blocks = list(sheet["blocks"] or [])
    blocks.insert(_index(blocks, after) + 1 if after else len(blocks), block)
    _save_blocks(conn, uid, blocks)
    return block["id"]


def change(conn: sqlite3.Connection, uid: str, block_id: str, field: str, value) -> dict:
    """One change to one block, as the editor sends it the moment it is made. Returns the block as the page draws it."""
    sheet = _sheet(conn, uid)
    blocks = list(sheet["blocks"] or [])
    block = blocks[_index(blocks, block_id)]
    if block["kind"] == "item":
        _change_question(conn, sheet, block["ref"], field, value)
    else:
        if field not in _LAYOUT_FIELDS[block["kind"]]:
            raise t.TeachingError(field, "That cannot be changed here")
        if field == "level":
            value = int(value) if str(value) in ("1", "2", "3") else 2
        elif field == "color" and value not in COLORS:
            raise t.TeachingError("color", "Unknown colour")
        elif field == "icon" and value not in ICONS:
            raise t.TeachingError("icon", "Unknown icon")
        block[field] = value if field in ("level",) else str(value or "")
        _save_blocks(conn, uid, blocks)
    return next(b for b in view(conn, uid)["blocks"] if b["id"] == block_id)


def _change_question(conn: sqlite3.Connection, sheet: dict, ref: str, field: str, value) -> None:
    q = kit.get(conn, ref)
    if not q or q["kind"] != "question":
        raise t.TeachingError("block", "The question of this block is gone")
    if field == "type":
        if value not in ITEM_TYPES:
            raise t.TeachingError("type", "Unknown question type")
        values = {"type": value}
        if value == "choice" and len(q["options"] or []) < 2:
            values["options"] = (q["options"] or []) + [{"text": "", "correct": False}] * (2 - len(q["options"] or []))
        if value in LINES and q["type"] not in LINES:
            values["lines"] = LINES[value]
        if value == "truefalse" and str(q["answer"]).strip().lower() not in ("true", "false"):
            values["answer"] = ""
        kit.update(conn, ref, values)
    elif field == "options":
        opts = [{"text": str(o.get("text", ""))[:2000], "correct": bool(o.get("correct"))} for o in (value or [])][:10]
        kit.update(conn, ref, {"options": opts})
    elif field == "lines":
        kit.update(conn, ref, {"lines": max(1, min(40, int(value)))})
    elif field == "own":
        own = kit.clean_terms(str(value or "").replace("\n", ",").split(",") if isinstance(value, str) else value)
        kit.update(conn, ref, {"own": own}, terms=_question_terms(sheet, own))
    elif field in ("text", "answer"):
        kit.update(conn, ref, {field: str(value or "")})
    else:
        raise t.TeachingError(field, "That cannot be changed here")


def set_sheet(conn: sqlite3.Connection, uid: str, field: str, value) -> dict:
    """The worksheet's own name, keywords and tags; keywords and tags pass on to every question in it."""
    sheet = _sheet(conn, uid)
    if field == "title":
        title = str(value or "").strip()
        if not title:
            raise t.TeachingError("title", "A worksheet needs a name")
        return kit.update(conn, uid, {"title": title})
    if field not in ("keywords", "tags"):
        raise t.TeachingError(field, "That cannot be changed here")
    words = kit.clean_terms(str(value or "").replace("\n", ",").split(",") if isinstance(value, str) else value)
    if field == "tags":
        for name in words:
            t.ensure_tag(conn, name)
    sheet = kit.update(conn, uid, {}, terms={field: words})
    for b in sheet["blocks"] or []:
        if b["kind"] == "item" and (q := kit.get(conn, b["ref"])):
            kit.update(conn, q["uid"], {}, terms=_question_terms(sheet, q.get("own") or []))
    return sheet


def move(conn: sqlite3.Connection, uid: str, block_id: str, step: int) -> None:
    blocks = list(_sheet(conn, uid)["blocks"] or [])
    i = _index(blocks, block_id)
    j = max(0, min(len(blocks) - 1, i + (1 if step > 0 else -1)))
    blocks.insert(j, blocks.pop(i))
    _save_blocks(conn, uid, blocks)


def duplicate(conn: sqlite3.Connection, uid: str, block_id: str) -> str:
    """A copy of a block right under it; a question is copied as a new bank question."""
    blocks = list(_sheet(conn, uid)["blocks"] or [])
    i = _index(blocks, block_id)
    copy = {**blocks[i], "id": uuid.uuid4().hex[:10]}
    if copy["kind"] == "item":
        q = kit.get(conn, copy["ref"])
        values = {f.key: q.get(f.key) for f in t.QUESTION.fields}
        copy["ref"] = t.create(conn, "question", values, terms={k: list(v) for k, v in q["terms"].items()})["uid"]
    blocks.insert(i + 1, copy)
    _save_blocks(conn, uid, blocks)
    return copy["id"]


def remove(conn: sqlite3.Connection, uid: str, block_id: str) -> None:
    """Removes a block; a question or text block takes its bank question with it."""
    blocks = list(_sheet(conn, uid)["blocks"] or [])
    block = blocks.pop(_index(blocks, block_id))
    _save_blocks(conn, uid, blocks)
    if block["kind"] == "item" and kit.get(conn, block["ref"]):
        kit.delete(conn, block["ref"])


def forget(conn: sqlite3.Connection, record: dict) -> None:
    """Before a worksheet or a question is deleted: a worksheet's questions go with it, a question leaves its worksheet's blocks."""
    if record["kind"] == "sheet":
        for b in record["blocks"] or []:
            if b["kind"] == "item" and kit.get(conn, b["ref"]):
                kit.delete(conn, b["ref"])
    elif record.get("sheet") and (s := kit.get(conn, record["sheet"])):
        _save_blocks(conn, s["uid"], [b for b in s["blocks"] or [] if b.get("ref") != record["uid"]])


def ensure_loose(conn: sqlite3.Connection) -> int:
    """Questions made before worksheets were written (or left without one) go, once, into a worksheet named Loose questions."""
    t.detach_text_questions(conn)
    lost = [q for q in t._records(conn, "question") if not q.get("sheet") or not kit.get(conn, q["sheet"])]
    if not lost:
        return 0
    sheet = next((s for s in t._records(conn, "sheet") if s["title"] == LOOSE), None) or t.create(conn, "sheet", {"title": LOOSE, "blocks": []})
    blocks = list(sheet["blocks"] or [])
    for q in lost:
        own = list(q["terms"].get("keywords", []))
        kit.update(conn, q["uid"], {"sheet": sheet["uid"], "own": own, "lines": q.get("lines") or LINES.get(q["type"])})
        blocks.append({"id": uuid.uuid4().hex[:10], "kind": "item", "ref": q["uid"]})
    _save_blocks(conn, sheet["uid"], blocks)
    return len(lost)


def view(conn: sqlite3.Connection, uid: str) -> dict:
    """The worksheet with each block ready to draw: a question block carries its question, its number and whether it is finished."""
    sheet = _sheet(conn, uid)
    out, number = [], 0
    for b in sheet["blocks"] or []:
        b = dict(b)
        if b["kind"] == "item":
            q = kit.get(conn, b["ref"])
            if not q:
                continue
            b["q"] = q
            b["complete"] = t.complete(q)
            if q["type"] != "text":
                number += 1
                b["number"] = number
        out.append(b)
    return {"sheet": sheet, "blocks": out, "questions": number}


def where_is(conn: sqlite3.Connection, question_uid: str) -> tuple[str, str]:
    """The worksheet and block that hold a bank question, for opening it where it is written."""
    q = kit.get(conn, question_uid)
    if not q or q["kind"] != "question":
        raise t.TeachingError("question", "No such question")
    if not q.get("sheet") or not kit.get(conn, q["sheet"]):
        ensure_loose(conn)
        q = kit.get(conn, question_uid)
    block = next((b["id"] for b in kit.get(conn, q["sheet"])["blocks"] or [] if b.get("ref") == question_uid), "")
    return q["sheet"], block


# ---------------------------------------------------------------- print

def _md(flow, text: str, size: float = 10.5, indent: float = 0.0) -> None:
    """Markdown as print: headings bold, quotes italic, lists with marks; bold, italic and underline inside a line print plain."""
    from . import teaching_pdf as tp

    for b in tp.tt.blocks(text):
        if b["kind"] == "heading":
            flow.lines(b["plain"], "bold", size + (1 if b["level"] == 1 else 0), indent=indent, after=1.2, keep=True)
        elif b["kind"] == "quote":
            flow.lines(b["plain"], "italic", size, indent=indent + 6, after=1.6, gray=0.25)
        elif b["kind"] == "list":
            for n, i in enumerate(b["items"], b["start"]):
                flow.lines(f"{str(n) + '.' if b['ordered'] else tp.BULLET} {i['plain']}", "regular", size, indent=indent + 3, hang=5, after=0.6)
            flow.y += 1
        else:
            flow.lines(b["plain"], "regular", size, indent=indent, after=1.6)


def pdf(conn: sqlite3.Connection, uid: str, answers: bool = False) -> tuple[bytes, str]:
    """The worksheet as it is written, in the look of the generated ones (name, class and date fields); or its answer sheet.
    Printed words follow Settings > General > Language > Exports."""
    from . import i18n

    with i18n.using(i18n.output_language(conn, "exports")):
        return _pdf(conn, uid, answers)


def _pdf(conn: sqlite3.Connection, uid: str, answers: bool) -> tuple[bytes, str]:
    from . import teaching_pdf as tp

    _g = tp._g

    data = view(conn, uid)
    title = data["sheet"]["title"]
    name = tp._name(title)
    if answers:
        flow = tp.Flow(_g("%(title)s answer sheet", title=title), f"{title}  ·  {_g('answer sheet')}")
        flow.page.text(tp.MARGIN, flow.y + 5, _g("%(title)s, answer sheet", title=title), "bold", 15)
        flow.y += 12
        for b in data["blocks"]:
            if b["kind"] != "item" or b["q"]["type"] == "text":
                continue
            q = b["q"]
            if q["type"] == "choice":
                letters = "abcdefghij"
                right = ", ".join(letters[i] for i, o in enumerate([o for o in q["options"] if str(o.get("text", "")).strip()]) if o.get("correct"))
                line = right or _g("(no right answer ticked)")
            elif q["type"] == "truefalse":
                line = {"true": _g("True"), "false": _g("False")}.get(str(q["answer"]).lower(), _g("(not set)"))
            else:
                line = tp._plain(q["answer"]) or _g("(no model answer)")
            flow.lines(f"{b['number']}.  {line}", hang=8, after=1.6)
        return flow.finish().save(), f"{name} - answer sheet.pdf"
    flow = tp.Flow(title, title)
    tp._header(flow, title, {"name": "", "points": 0}, "", {"fields": True, "show_points": False})
    for b in data["blocks"]:
        kind = b["kind"]
        if kind == "heading":
            size = {1: 15, 2: 12.5, 3: 11}.get(b["level"], 12.5)
            flow.gap(2 if b["level"] > 1 else 4)
            flow.lines(tp._plain(b["text"]), "bold", size, after=2, keep=True)
        elif kind == "instruction":
            _md(flow, b["text"], 10)
        elif kind == "callout":
            top_page, top = flow.page, flow.y
            _md(flow, b["text"], 10, indent=6)
            if flow.page is top_page:
                flow.page.line(tp.MARGIN + 1.5, top + 0.5, tp.MARGIN + 1.5, flow.y - 1, 1.4, 0.45)
            flow.gap(1.5)
        elif kind == "pagebreak":
            flow.page = flow.doc.new_page()
            flow.y = tp.TOP
        elif b["q"]["type"] == "text":
            flow.ensure(20)
            _md(flow, b["q"]["text"])
            flow.gap(1.5)
        else:
            q = b["q"]
            opts = [o for o in q["options"] or [] if str(o.get("text", "")).strip()]
            item = {"type": q["type"], "number": b["number"], "text": q["text"], "points": 0, "multi": sum(1 for o in opts if o.get("correct")) > 1,
                    "options": [{**o, "letter": "abcdefghij"[i]} for i, o in enumerate(opts)]}
            tp._item(flow, item, int(q.get("lines") or LINES.get(q["type"], 0)), show_points=False)
    return flow.finish().save(), f"{name} - worksheet.pdf"
