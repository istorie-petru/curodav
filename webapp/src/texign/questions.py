"""Questions in documents (István 2026-12-12: worksheets and exams from the bank are kinds of document, printed by Texign).

An Exercises part holds questions of seven types (short and long answers, multiple choice, true or false, fill in the blanks,
matching, putting in order) and texts to read; each has its answer, its answer space (lines, a squared grid, an empty box or none),
its points and its keywords. With the Teaching module on, the questions written in documents are the question bank
(teaching_docs.py keeps the two in step), and a "Questions from the bank" part draws N questions of a type by keywords for every
variant of an exam (teaching_worksheet.generate). This file turns both into Texign LaTeX and into what the paper preview shows.
"""

from __future__ import annotations

import html
import random
import re

from .. import i18n, notebook_latex

QTYPES = {"short": i18n.N_("Short answer"), "long": i18n.N_("Long answer"), "choice": i18n.N_("Multiple choice"), "truefalse": i18n.N_("True or false"),
          "cloze": i18n.N_("Fill in the blanks"), "matching": i18n.N_("Matching"), "ordering": i18n.N_("Put in order"), "text": i18n.N_("Text to read")}
SPACES = {"lines": i18n.N_("Lines"), "grid": i18n.N_("Squared grid"), "box": i18n.N_("Empty box"), "none": i18n.N_("No space")}
LINES = {"short": 2, "long": 8}
MAX_ITEMS = 100
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
# A "Questions from the bank" part: the types it can draw. "map", a blank map from Atlas, is still read in older documents but never
# offered and draws nothing since Atlas moved to Cphy (AT-22, 2026-12-20; OFFERED_BANK_TYPES).
BANK_TYPES = {**{k: v for k, v in QTYPES.items()}, "map": i18n.N_("Blank map")}
OFFERED_BANK_TYPES = {k: v for k, v in BANK_TYPES.items() if k != "map"}
SCORING = {"partial": i18n.N_("Partial credit"), "all": i18n.N_("All or nothing"), "french": i18n.N_("French system")}
OVERLAPS = {"none": i18n.N_("Never repeat a question"), "questions": i18n.N_("Questions may repeat"), "blocks": i18n.N_("Parts may repeat"),
            "identical": i18n.N_("All the same")}
EXAM_DEFAULT = {"variants": 30, "overlap": "questions", "shuffle": True, "total": 100, "duplex": True}
_BLANK = re.compile(r"\[([^\[\]\n]{1,80})\](?!\()")


def _text(value, limit: int = 4000) -> str:
    return str(value or "")[:limit]


def _line(value, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def _int(value, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(float(value))))
    except (TypeError, ValueError):
        return default


def _float(value, low: float, high: float, default: float) -> float:
    try:
        return round(max(low, min(high, float(value))), 2)
    except (TypeError, ValueError):
        return default


def words(value) -> list[str]:
    raw = value if isinstance(value, list) else str(value or "").replace("\n", ",").split(",")
    out, seen = [], set()
    for w in raw:
        w = _line(w, 80)
        if w and w.casefold() not in seen:
            seen.add(w.casefold())
            out.append(w)
    return out[:30]


def new_item(qtype: str = "short", n: int = 0) -> dict:
    item = {"id": f"q{n}", "type": qtype, "q": "", "a": "", "lines": LINES.get(qtype, 0 if qtype in ("choice", "truefalse", "matching", "ordering", "text") else 2),
            "space": "lines", "points": 0, "keywords": []}
    if qtype == "choice":
        item["choices"] = [{"t": "", "ok": False}, {"t": "", "ok": False}]
    elif qtype == "matching":
        item["pairs"] = [["", ""], ["", ""]]
    elif qtype == "ordering":
        item["order"] = ["", ""]
    return item


def clean_item(it, k: int, ids: set) -> dict | None:
    """One question as saved. Questions written before 2026-12-12 ({q, a, lines}) are short or long answers."""
    if not isinstance(it, dict):
        return None
    qtype = it.get("type") if it.get("type") in QTYPES else ("long" if _int(it.get("lines"), 0, 40, 3) > 4 else "short")
    iid = re.sub(r"[^A-Za-z0-9_-]", "", str(it.get("id") or ""))[:24] or f"q{k}"
    while iid in ids:
        iid += "x"
    ids.add(iid)
    out = {"id": iid, "type": qtype, "q": _text(it.get("q")), "a": _text(it.get("a")), "lines": _int(it.get("lines"), 0, 40, LINES.get(qtype, 0)),
           "space": it.get("space") if it.get("space") in SPACES else "lines", "points": _float(it.get("points"), 0, 1000, 0), "keywords": words(it.get("keywords"))}
    if it.get("fixed"):
        out["fixed"] = True  # points typed by hand: a worksheet's points rule leaves them as they are
    bank = re.sub(r"[^A-Za-z0-9_-]", "", str(it.get("bank") or ""))[:64]
    if bank:
        out["bank"] = bank  # a question of the bank written in another document: printed as it is there, edited there
    if qtype in ("short", "long"):
        # marking criteria (István 2026-12-12, as the Bacalaureat's barem: 0-2 points for X, 0-4 for Y, 0-1 for the language);
        # a question with criteria is worth their sum
        crit = [{"t": _line(c.get("t")), "points": _float(c.get("points"), 0, 1000, 0)} for c in (it.get("criteria") or [])[:20] if isinstance(c, dict)]
        crit = [c for c in crit if c["t"]]
        if crit:
            out["criteria"] = crit
            out["points"] = round(sum(c["points"] for c in crit), 2)
    if qtype == "truefalse":
        out["a"] = out["a"].strip().lower() if out["a"].strip().lower() in ("true", "false") else ""
    if qtype == "choice":
        out["choices"] = [{"t": _text(c.get("t"), 1000), "ok": bool(c.get("ok"))} for c in (it.get("choices") or [])[:12] if isinstance(c, dict)]
    elif qtype == "matching":
        out["pairs"] = [[_text(p[0], 500), _text(p[1], 500)] for p in (it.get("pairs") or [])[:16] if isinstance(p, (list, tuple)) and len(p) == 2]
    elif qtype == "ordering":
        out["order"] = [_text(x, 500) for x in (it.get("order") or [])[:16] if isinstance(x, str)]
    return out


def clean_items(items) -> list[dict]:
    ids: set = set()
    return [x for x in (clean_item(it, k, ids) for k, it in enumerate((items if isinstance(items, list) else [])[:MAX_ITEMS], 1)) if x]


def clean_bank(m: dict) -> dict:
    """A "Questions from the bank" part: what it draws, how many, by which keywords and shares, and how it scores."""
    split = []
    for s in (m.get("split") or [])[:10]:
        if isinstance(s, dict) and _line(s.get("keyword"), 80):
            split.append({"keyword": _line(s.get("keyword"), 80), "percent": _float(s.get("percent"), 0, 100, 0)})
    qtype = m.get("qtype") if m.get("qtype") in BANK_TYPES else "choice"
    weight = m.get("weight")
    return {"title": _line(m.get("title")), "qtype": qtype, "count": _int(m.get("count"), 0, 100, 5), "multi": bool(m.get("multi")),
            "scoring": m.get("scoring") if m.get("scoring") in SCORING else "partial", "weight": None if weight in (None, "") else _float(weight, 0, 1000, 1),
            "keywords": words(m.get("keywords")), "split": split, "lines": _int(m.get("lines"), 0, 40, LINES.get(qtype, 2)),
            "room": m.get("room") if m.get("room") in SPACES else "lines",  # the answer space ("space" is every part's layout)
            "map": re.sub(r"[^a-z0-9/-]", "", str(m.get("map") or ""))[:121] if qtype == "map" else "",
            **({"number": "steps"} if qtype == "map" and m.get("number") == "steps" else {})}  # kept as an old blank map had it


def clean_exam(data) -> dict:
    data = data if isinstance(data, dict) else {}
    return {"variants": _int(data.get("variants"), 1, 200, EXAM_DEFAULT["variants"]),
            "overlap": data.get("overlap") if data.get("overlap") in OVERLAPS else EXAM_DEFAULT["overlap"],
            "shuffle": bool(data.get("shuffle", True)), "total": _float(data.get("total"), 0, 10000, EXAM_DEFAULT["total"]), "duplex": bool(data.get("duplex", True))}


def bank_parts(modules: list[dict]) -> list[dict]:
    from .designer import walk

    return [m for m in walk(modules) if m["type"] == "bank"]


def block_of(m: dict) -> dict:
    """A bank part as teaching_worksheet reads a block."""
    return {"id": m["id"], "type": m["qtype"], "count": m["count"], "multi": m["multi"], "mode": m["scoring"], "weight": m["weight"],
            "keywords": m["keywords"], "split": m["split"], "map": m["map"],
            "number": m.get("number") or "places"}


# --------------------------------------------------------------------------- the bank's questions as document questions

def from_record(q: dict) -> dict:
    """A question of the bank (Teaching's record) as a document question."""
    qtype = q.get("type") if q.get("type") in QTYPES else "short"
    opts = q.get("options") or []
    item = {"id": "b" + str(q.get("uid", ""))[:20], "type": qtype, "q": str(q.get("text") or ""), "a": str(q.get("answer") or ""),
            "lines": int(q.get("lines") or LINES.get(qtype, 0)), "space": q.get("space") if q.get("space") in SPACES else "lines", "points": 0, "keywords": []}
    if qtype == "choice":
        item["choices"] = [{"t": str(o.get("text", "")), "ok": bool(o.get("correct"))} for o in opts]
    elif qtype == "matching":
        item["pairs"] = [[str(o.get("text", "")), str(o.get("match", ""))] for o in opts]
    elif qtype == "ordering":
        item["order"] = [str(o.get("text", "")) for o in opts]
    return item


def to_record(it: dict) -> dict:
    """A document question as the bank keeps it (teaching.QUESTION's fields)."""
    options: list[dict] = []
    if it["type"] == "choice":
        options = [{"text": c["t"].strip(), "correct": c["ok"]} for c in it.get("choices") or [] if c["t"].strip()]
    elif it["type"] == "matching":
        options = [{"text": a.strip(), "match": b.strip()} for a, b in it.get("pairs") or [] if a.strip() or b.strip()]
    elif it["type"] == "ordering":
        options = [{"text": x.strip()} for x in it.get("order") or [] if x.strip()]
    return {"type": it["type"], "text": it["q"], "options": options, "answer": it["a"], "lines": it["lines"], "own": list(it.get("keywords") or [])}


def generated(item: dict, block: dict) -> dict:
    """A question teaching_worksheet.generate picked for one variant, as a document question with its points and shuffled options."""
    out = {"id": "g" + str(item.get("uid", ""))[:20], "type": item["type"] if item["type"] in QTYPES else "short", "q": item.get("text", ""), "a": item.get("answer", ""),
           "lines": block["lines"], "space": block["room"], "points": float(item.get("points") or 0), "keywords": []}
    opts = item.get("options") or []
    if out["type"] == "choice":
        out["choices"] = [{"t": str(o.get("text", "")), "ok": bool(o.get("correct"))} for o in opts]
    elif out["type"] == "matching":
        out["pairs"] = [[str(o.get("text", "")), str(o.get("match", ""))] for o in opts]
    elif out["type"] == "ordering":
        out["order"] = [str(o.get("text", "")) for o in opts]
    return out


# --------------------------------------------------------------------------- the shapes every print and the preview share

def cloze(text: str) -> list[tuple[str, str]]:
    """A fill-in-the-blanks text in pieces: ("t", words) and ("b", the word in [brackets] that is left blank)."""
    out, last = [], 0
    for m in _BLANK.finditer(text or ""):
        out.append(("t", text[last:m.start()]))
        out.append(("b", m.group(1).strip()))
        last = m.end()
    out.append(("t", (text or "")[last:]))
    return [p for p in out if p[1]]


def matching(it: dict) -> tuple[list[str], list[tuple[str, str]], list[str]]:
    """The left column in order, the right column shuffled (the same every print) with letters, and the right letter for each left row."""
    pairs = [p for p in it.get("pairs") or [] if p[0].strip() or p[1].strip()]
    right = list(range(len(pairs)))
    random.Random(it["id"] + ":m").shuffle(right)
    letters = {k: LETTERS[i % 26] for i, k in enumerate(right)}
    return [p[0] for p in pairs], [(LETTERS[i % 26], pairs[k][1]) for i, k in enumerate(right)], [letters[k] for k in range(len(pairs))]


def ordering(it: dict) -> list[tuple[str, int]]:
    """The things to put in order, mixed (the same every print), each with its right place."""
    rows = [(x, k) for k, x in enumerate(it.get("order") or [], 1) if x.strip()]
    mixed = rows[:]
    random.Random(it["id"] + ":o").shuffle(mixed)
    if len(mixed) > 1 and mixed == rows:
        mixed = mixed[1:] + mixed[:1]
    return mixed


def view(it: dict, answers: bool) -> dict:
    """A question as the paper preview draws it."""
    out = {**it, "answers": answers}
    if it["type"] == "cloze":
        out["pieces"] = cloze(it["q"])
    elif it["type"] == "matching":
        out["left"], out["right"], out["key"] = matching(it)
    elif it["type"] == "ordering":
        out["mixed"] = ordering(it)
    elif it["type"] in ("short", "long") and "\n" in (it["q"] or ""):
        out["blocks"] = rich_html(it["q"])
    elif it["type"] == "choice":
        out["choices"] = [{**c, "letter": LETTERS[i % 26]} for i, c in enumerate(c for c in it.get("choices") or [] if c["t"].strip())]
    return out


# --------------------------------------------------------------------------- LaTeX

def _inline(text: str) -> str:
    return notebook_latex.inline(html.escape(text or ""))


def _blocks(text: str) -> list[tuple[str, list[str]]]:
    """A question's text in blocks: ("p", [its lines]) and ("ul", [its items]); lines starting with "- " are list items."""
    out: list[tuple[str, list[str]]] = []
    for para in re.split(r"\n\s*\n", text or ""):
        for line in para.splitlines():
            if not line.strip():
                continue
            kind = "ul" if re.match(r"\s*[-•*]\s+", line) else "p"
            value = re.sub(r"^\s*[-•*]\s+", "", line).strip() if kind == "ul" else line.strip()
            if out and out[-1][0] == kind and (kind == "ul" or not out[-1][2]):
                out[-1][1].append(value)
            else:
                out.append([kind, [value], False])  # type: ignore[list-item]
        if out:
            out[-1][2] = True  # a blank line ends the paragraph  # type: ignore[index]
    return [(k, v) for k, v, _ in out]


def rich_latex(text: str, tail: str = "") -> str:
    """A question's text that may run over paragraphs and lists (an essay's instructions); `tail` ends its last line (the points)."""
    blocks = _blocks(text)
    if not blocks:
        return tail
    out = []
    for k, (kind, rows) in enumerate(blocks):
        last = k == len(blocks) - 1
        if kind == "ul":
            items = [r"\item " + _inline(r) for r in rows]
            if last:
                items[-1] += tail
            out.append(r"\begin{itemize}" + "\n".join(items) + r"\end{itemize}")
        else:
            out.append(" ".join(_inline(r) for r in rows) + (tail if last else ""))
    return r"\par ".join(out)


def rich_html(text: str) -> list[dict]:
    """The same blocks for the paper preview."""
    return [{"kind": kind, "rows": rows} for kind, rows in _blocks(text)]


def _space(it: dict) -> str:
    n = it["lines"]
    if it["space"] == "none" or not n:
        return ""
    if it["space"] == "grid":
        return rf"\answergrid[{n * 8}mm]"
    if it["space"] == "box":
        return rf"\answerbox[{n * 8}mm]"
    return rf"\answerlines[{n}]"


def item_latex(it: dict, answers: bool, lang: str, tf: bool = True) -> str:
    """One question inside Texign's questions list: its points, its text, its options or blanks, its answer space and its answer."""
    tr = lambda w: notebook_latex.escape(i18n.translate(w, lang or None))  # noqa: E731
    kind = it["type"]
    if kind == "text":
        paragraphs = [p for p in re.split(r"\n\s*\n", it["q"] or "") if p.strip()]
        return r"\item[] " + r"\par ".join(_inline(p) for p in paragraphs)
    head = r"\question" + (f"[{it['points']:g}]" if it["points"] else "") + " "
    inline = kind == "short" and it["space"] == "lines" and it["lines"] == 1
    if kind in ("short", "long") and it["space"] == "lines" and it["lines"] > 1 and not answers:
        head = rf"\texignqneed{{{min(it['lines'], 3) * 1.9 + 2:.1f}}}" + head  # a question keeps its first lines with it
    if kind == "cloze":
        parts = []
        for k, value in cloze(it["q"]):
            if k == "t":
                parts.append((" " if value[:1].isspace() else "") + _inline(value) + (" " if value[-1:].isspace() else ""))
            else:
                width = max(16, min(70, int(len(value) * 2.3 + 6)))
                parts.append(rf"\blank[{width}mm]{{{notebook_latex.escape(value)}}}")
        return head + "".join(parts) + r"\qpoints"
    rich = kind in ("short", "long") and ("\n" in (it["q"] or ""))
    out = [head + (rich_latex(it["q"]) if rich else _inline(it["q"]))]
    if kind == "choice":
        rows = [c for c in it.get("choices") or [] if c["t"].strip()]
        if len(rows) >= 5:  # five or six options read best in three columns, A B C over D E F (István 2026-12-12: exam-like)
            cells = []
            for i, c in enumerate(rows):
                text = _inline(c["t"])
                if answers and c["ok"]:
                    text = r"\textbf{\textcolor{accent}{" + text + "}}"
                cells.append(r"\textsf{\small\texignstrongfont " + LETTERS[i % 26] + r".}~" + text)
            lines = [" & ".join(cells[k:k + 3] + [""] * (3 - len(cells[k:k + 3]))) + r" \\" for k in range(0, len(cells), 3)]
            out.append(r"\par\nopagebreak\noindent\begin{tabular}{@{}*{3}{>{\raggedright\arraybackslash}p{\dimexpr 0.333\linewidth - 0.67em\relax}}@{}}"
                       + "\n" + "\n".join(lines) + "\n" + r"\end{tabular}")
        elif rows:
            out.append(r"\begin{choices}")
            out += [(r"\correct " if c["ok"] else r"\choice ") + _inline(c["t"]) for c in rows]
            out.append(r"\end{choices}")
    elif kind == "truefalse":
        t, f = tr("True"), tr("False")
        if answers and it["a"] == "true":
            t = r"\textbf{\textcolor{accent}{" + t + "}}"
        if answers and it["a"] == "false":
            f = r"\textbf{\textcolor{accent}{" + f + "}}"
        out[0] += (r"\qpoints[" + t + r"\quad{}" + f + "]") if tf else r"\qpoints"  # tf off: the words stay off the sheet (marked on the answer grid)
    elif kind == "matching":
        left, right, key = matching(it)
        if left or right:
            rows = []
            for k in range(max(len(left), len(right))):
                slot = (r"\textcolor{accent}{\textbf{" + key[k] + "}}") if answers and k < len(key) else r"\textcolor{write}{\rule[-1.5pt]{7mm}{0.4pt}}"
                lcell = (slot + rf"~{k + 1}.~" + _inline(left[k])) if k < len(left) else ""
                rcell = (rf"{right[k][0]}.~" + _inline(right[k][1])) if k < len(right) else ""
                rows.append(lcell + " & " + rcell + r" \\[2pt]")
            out.append(r"\par\smallskip\noindent\begin{tabular}{@{}p{0.46\linewidth}@{\hspace{0.04\linewidth}}p{0.44\linewidth}@{}}" + "\n" + "\n".join(rows) + "\n" + r"\end{tabular}")
    elif kind == "ordering":
        rows = []
        for value, place in ordering(it):
            box = r"\textcolor{accent}{\textbf{" + str(place) + "}}" if answers else r"\phantom{0}"
            rows.append(r"\noindent\fbox{\makebox[1.1em]{" + box + r"}}\enspace " + _inline(value) + r"\par\smallskip")
        if rows:
            out.append(r"\par\smallskip" + "\n" + "\n".join(rows))
    if inline:
        out[0] += r"\answerinline"  # a one-line answer is written on the question's own line
    if rich and not inline:
        out[0] = head + rich_latex(it["q"], r"\qpoints")  # the points on the last line, in a list's last item too
    elif kind != "truefalse":
        out[0] += r"\qpoints"  # the points, flush right on the question's last line
    if kind in ("short", "long") and not inline:
        out.append(_space(it))
        if it["a"].strip():
            out.append(r"\begin{answer}" + _inline(it["a"]) + r"\end{answer}")
    return "\n".join(x for x in out if x)


def exercise_latex(title: str, items: list[dict], answers: bool, lang: str, label: str = "", section: bool = False, tf: bool = True) -> str:
    if not items:
        return ""
    head = rf"\begin{{exercise}}[title={{{notebook_latex.escape(title)}}}]" if title else r"\begin{exercise}"
    if section and title:  # the exercise is a section: "I. Title ... (10 × 1p)", questions 1. 2. 3. (István 2026-12-12)
        pts = [it.get("points") or 0 for it in items if it["type"] != "text"]
        rule = (rf"\texignrule{{{len(pts)}}}{{{pts[0]:g}}}" if len(set(pts)) == 1 else rf"\texignrule{{1}}{{{sum(pts):g}}}") if any(pts) else ""
        head = rf"\begin{{exercise}}[title={{{notebook_latex.escape(title)}}}, rule={{{rule}}}]"
        if label:
            head += rf"\label{{{label}}}"
        body = [item_latex(it, answers, lang, tf) for it in items]
        one = len(pts) == 1  # a section of one question: the section is the question, no number of its own
        return "\n".join([head, r"\begin{questions}[label={}, leftmargin=0pt, labelsep=0pt]" if one else r"\begin{questions}"] + body + [r"\end{questions}", r"\end{exercise}"])
    # an exercise of one question gives it no letter of its own (István 2026-12-12: only an exercise's questions get letters)
    one = sum(1 for it in items if it["type"] != "text") == 1
    if one and not title:  # the exercise is its question: "3. Name the prince ... 2p"
        head, start = r"\begin{exercise}[inline=true]", r"\begin{questions}[label={\texignexlabel}]"
    else:
        start = r"\begin{questions}[label={}, leftmargin=0pt, labelsep=0pt]" if one else r"\begin{questions}"
    if label:
        head += rf"\label{{{label}}}"
    return "\n".join([head, start] + [item_latex(it, answers, lang, tf) for it in items] + [r"\end{questions}", r"\end{exercise}"])


def markdown(items: list[dict]) -> list[str]:
    out = []
    for k, it in enumerate(items, 1):
        if it["type"] == "text":
            out.append(it["q"])
            continue
        line = f"{k}. " + re.sub(_BLANK, "_____", it["q"])
        if it["type"] == "choice":
            line += "\n" + "\n".join(f"   - {c['t']}" for c in it.get("choices") or [] if c["t"].strip())
        elif it["type"] == "matching":
            left, right, _ = matching(it)
            line += "\n" + "\n".join(f"   - {i + 1}. {a}" for i, a in enumerate(left)) + "\n" + "\n".join(f"   - {letter}. {b}" for letter, b in right)
        elif it["type"] == "ordering":
            line += "\n" + "\n".join(f"   - {v}" for v, _ in ordering(it))
        out.append(line)
    return out


def grid_rows(it: dict, letter: str, lang: str = "") -> list[dict]:
    """A question's rows on the answer grid (Cambridge style): lozenges to mark for a choice, true/false or matching row,
    small boxes to write a word or a number in for the rest; long answers stay on the paper. Each row: {label, kind, options, right, answer}."""
    kind, letter = it["type"], letter.rstrip(").")
    if kind == "choice":
        rows = [c for c in it.get("choices") or [] if c["t"].strip()]
        return [{"label": letter, "kind": "bubbles", "options": [LETTERS[i % 26] for i in range(len(rows))],
                 "right": [LETTERS[i % 26] for i, c in enumerate(rows) if c["ok"]]}] if rows else []
    if kind == "truefalse":
        t, f = (i18n.translate(w, lang or None)[:1].upper() for w in ("True", "False"))
        return [{"label": letter, "kind": "bubbles", "options": [t, f], "right": [{"true": t, "false": f}.get(it["a"], "")], "tf": True}]
    if kind == "matching":
        left, right, key = matching(it)
        options = [x for x, _ in right]
        return [{"label": f"{letter} {k + 1}".strip(), "kind": "bubbles", "options": options, "right": [key[k]] if k < len(key) else []} for k in range(len(left))]
    if kind == "cloze":
        blanks = [v for k, v in cloze(it["q"]) if k == "b"]
        return [{"label": f"{letter} {k}".strip() if len(blanks) > 1 else letter, "kind": "box", "answer": v, "width": 40} for k, v in enumerate(blanks, 1)]
    if kind == "short" and it.get("space") == "lines" and it.get("lines") == 1:
        return [{"label": letter, "kind": "box", "answer": it["a"], "width": 55}]
    return []


def answer_text(it: dict, lang: str = "") -> str:
    """The right answer in a few words, for the answer key."""
    kind = it["type"]
    if kind == "choice":
        rows = [c for c in it.get("choices") or [] if c["t"].strip()]
        return ", ".join(LETTERS[i % 26] for i, c in enumerate(rows) if c["ok"])
    if kind == "truefalse":
        return i18n.translate({"true": "True", "false": "False"}.get(it["a"], ""), lang or None) if it["a"] else ""
    if kind == "cloze":
        return "; ".join(v for k, v in cloze(it["q"]) if k == "b")
    if kind == "matching":
        _, _, key = matching(it)
        return ", ".join(f"{i + 1}-{letter}" for i, letter in enumerate(key))
    if kind == "ordering":
        return ", ".join(str(p) for _, p in ordering(it))
    return it["a"]
