"""The printed side of Teaching: worksheets, answer sheets, scoresheets and the course pack, drawn with `pdf_writer`.

A worksheet, its answer sheet and its scoresheet share the variant's name. `build_files` turns generated variants (`teaching_worksheet.generate`) into the
files of an export: one PDF per exam or all exams one after another, blank pages so that odd and even pages print in two passes, and an answer sheet
that is one universal file when every exam is identical.

Feature document: curodav-notes/documentation/features/teaching.md
"""

from __future__ import annotations

import re

from . import i18n, pdf_writer as pw, teaching_text as tt
from .teaching_worksheet import MAP, MODES, SHEET_TYPES

_g = i18n.gettext  # words printed on a PDF, in the language of i18n.using() set by the caller (Settings > General > Language > Exports)

MARGIN, TOP, BOTTOM = 18.0, 20.0, 18.0
WIDTH = pw.A4[0] - 2 * MARGIN
LEAD = 1.32


class Flow:
    """Text laid down top to bottom, starting a new page when the next piece does not fit; each page gets a footer at the end."""

    def __init__(self, title: str, footer: str = ""):
        self.doc = pw.Document(title)
        self.footer = footer
        self.page = self.doc.new_page()
        self.y = TOP

    def ensure(self, h: float) -> None:
        if self.y + h > pw.A4[1] - BOTTOM:
            self.page = self.doc.new_page()
            self.y = TOP

    def gap(self, mm: float) -> None:
        self.y += mm

    def lines(self, text: str, font="regular", size=10.5, indent=0.0, hang=0.0, width: float | None = None, after=1.2, gray=0.0, keep=False) -> None:
        """A wrapped paragraph; the first line starts at `indent`, later ones at `indent + hang`."""
        w = (width or WIDTH) - indent
        wrapped = pw.wrap(text, font, size, w - hang) if hang else pw.wrap(text, font, size, w)
        step = size / pw.PT * LEAD
        if keep:
            self.ensure(step * len(wrapped))
        for i, line in enumerate(wrapped):
            self.ensure(step)
            self.page.text(MARGIN + indent + (hang if i else 0), self.y + step * 0.8, line, font, size, gray)
            self.y += step
        self.y += after

    def finish(self, blank_to_even: bool = False) -> pw.Document:
        total = len(self.doc.pages)
        for i, page in enumerate(self.doc.pages, 1):
            if self.footer:
                page.line(MARGIN, pw.A4[1] - 14, pw.A4[0] - MARGIN, pw.A4[1] - 14, 0.2, 0.6)
                page.text(MARGIN, pw.A4[1] - 10, self.footer, "regular", 8.5, 0.4)
                label = f"{i} / {total}"
                page.text(pw.A4[0] - MARGIN - pw.Font.get("regular").width(label, 8.5), pw.A4[1] - 10, label, "regular", 8.5, 0.4)
        if blank_to_even and total % 2:
            self.doc.new_page()
        return self.doc


def _plain(text: str) -> str:
    return re.sub(r"[ \t]+", " ", re.sub(r"\r", "", text or "")).strip()


def _points(p: float) -> str:
    return f"{p:g} {'point' if p == 1 else 'points'}"


def _header(flow: Flow, title: str, variant: dict, subtitle: str = "", options: dict | None = None) -> None:
    options = options or {}
    page = flow.page
    page.text(MARGIN, flow.y + 5, title, "bold", 16)
    name = variant["name"]
    page.text(pw.A4[0] - MARGIN - pw.Font.get("bold").width(name, 13), flow.y + 5, name, "bold", 13)
    flow.y += 9
    if subtitle:
        flow.lines(subtitle, "regular", 10, after=2, gray=0.35)
    if options.get("fields", True):
        for i, label in enumerate((_g("Name"), _g("Class"), _g("Date"))):
            x = MARGIN + i * (WIDTH / 3)
            page.text(x, flow.y + 7, label, "regular", 9.5, 0.35)
            page.line(x + 12, flow.y + 7.4, x + WIDTH / 3 - 4, flow.y + 7.4, 0.25)
        flow.y += 12
    facts = []
    if options.get("minutes"):
        facts.append(_g("Working time %(n)s minutes", n=int(options['minutes'])))
    if options.get("show_points", True):
        facts.append(_g("Total %(points)s", points=_points(variant['points'])))
    if facts:
        page.text(MARGIN, flow.y + 3, "  ·  ".join(facts), "italic", 9.5, 0.35)
        flow.y += 8
    if _plain(options.get("instructions", "")):
        flow.lines(_plain(options["instructions"]), "regular", 10, after=3)


def _block_title(ob: dict, letter: str) -> str:
    b = ob["block"]
    if _plain(b.get("title", "")):
        return _plain(b['title'])
    kind = SHEET_TYPES[b["type"]]
    extra = ""
    if b["type"] == "choice":
        extra = ", several answers may be correct" if b.get("multi") else ", one correct answer"
    return f"{letter}. {kind}{extra}"


ANSWER_LINES = {"short": 2, "long": 8}
BULLET = "\u2022"


def _long_text(flow: Flow, item: dict) -> None:
    """A text as a page of reading: its paragraphs, headings, quotes and lists (teaching_text). Bold and italic inside a line
    print plain: a line keeps one face."""
    flow.ensure(24)
    for b in tt.blocks(item["text"]):
        if b["kind"] == "heading":
            flow.lines(b["plain"], "bold", 11.5 if b["level"] == 1 else 10.5, after=1.2, keep=True)
        elif b["kind"] == "quote":
            flow.lines(b["plain"], "italic", 10.5, indent=6, after=1.8, gray=0.25)
        elif b["kind"] == "list":
            for n, i in enumerate(b["items"], b["start"]):
                flow.lines(f"{str(n) + '.' if b['ordered'] else BULLET} {i['plain']}", "regular", 10.5, indent=3, hang=5, after=0.6)
            flow.y += 1.2
        else:
            flow.lines(b["plain"], "regular", 10.5, after=1.8)
    flow.y += 1.5


MAP_MAX_HEIGHT = 150.0  # mm: a portrait map leaves room for its answer lines
BADGE = 2.4  # mm, the radius of a number's circle
OFFSETS = ((4.2, -4.2), (-4.2, -4.2), (4.2, 4.2), (-4.2, 4.2), (6.5, 0), (-6.5, 0), (0, -6.5), (0, 6.5))


def _badges(places: list[dict], x0: float, y0: float, w: float, h: float) -> list[tuple[dict, tuple[float, float], tuple[float, float]]]:
    """Where each number goes: beside its place (the place's own dot stays visible), on the first side that keeps clear of the numbers
    already set and inside the map."""
    out, taken = [], []
    for m in places:
        dx, dy = x0 + m["x"] * w, y0 + m["y"] * h
        spots = [(dx + ox, dy + oy) for ox, oy in OFFSETS]
        inside = [p for p in spots if x0 + BADGE <= p[0] <= x0 + w - BADGE and y0 + BADGE <= p[1] <= y0 + h - BADGE] or spots
        clear = [p for p in inside if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > (2 * BADGE + 0.6) ** 2 for q in taken)]
        spot = (clear or inside)[0]
        taken.append(spot)
        out.append((m, (dx, dy), spot))
    return out


def _map_item(flow: Flow, item: dict, pts: str, picture: tuple[bytes, int, int] | None) -> None:
    """A blank map with its places numbered in circles, then one answer line for each number."""
    w = WIDTH
    h = w * item["aspect"]
    if h > MAP_MAX_HEIGHT:
        w, h = MAP_MAX_HEIGHT / item["aspect"], MAP_MAX_HEIGHT
    flow.ensure(h + 18)
    flow.lines(f"{item['number']}. {_plain(item['text'])}{pts}", "regular", 10.5, hang=6, after=1.5)
    x0, y0 = MARGIN + (WIDTH - w) / 2, flow.y
    if picture:
        flow.page.image(x0, y0, w, h, flow.doc.add_image(*picture))
    flow.page.rect(x0, y0, w, h, 0.3)
    bold = pw.Font.get("bold")
    for m, (dx, dy), (cx, cy) in _badges(item["places"], x0, y0, w, h):
        flow.page.line(dx, dy, cx, cy, 0.3)
        flow.page.circle(cx, cy, BADGE, 0.35, fill=1.0)
        label = str(m["mark"])
        flow.page.text(cx - bold.width(label, 7.5) / 2, cy + 1.0, label, "bold", 7.5)
    flow.y += h + 4
    per_row = 3
    col = WIDTH / per_row
    for i, m in enumerate(item["places"]):
        if i % per_row == 0:
            flow.ensure(8)
            if i:
                flow.y += 8
        x = MARGIN + (i % per_row) * col
        flow.page.text(x, flow.y + 5, f"{m['mark']}.", "bold", 10)
        flow.page.line(x + 7, flow.y + 5.5, x + col - 5, flow.y + 5.5, 0.2, 0.6)
    flow.y += 10


def _item(flow: Flow, item: dict, lines: int = 0, show_points: bool = True, pictures: dict | None = None) -> None:
    pts = f"  ({_points(item['points'])})" if show_points else ""
    if item["type"] == MAP:
        _map_item(flow, item, pts, (pictures or {}).get(item["map"]))
        return
    if item["type"] == "text":
        _long_text(flow, item)
        for c in item["children"]:
            _item(flow, c, lines, show_points)
        return
    flow.ensure(14 + 6 * len(item["options"]))
    flow.lines(f"{item['number']}. {_plain(item['text'])}{pts}", "regular", 10.5, hang=6, after=1.2)
    if item["type"] == "choice":
        for o in item["options"]:
            if item.get("multi"):
                flow.ensure(6)
                flow.page.rect(MARGIN + 7, flow.y + 0.9, 3.2, 3.2, 0.25)
                flow.lines(f"{o['letter']}) {_plain(o['text'])}", indent=12, hang=0, after=0.8)
            else:
                flow.lines(f"{o['letter']}) {_plain(o['text'])}", indent=7, after=0.8)
    elif item["type"] == "truefalse":
        flow.ensure(7)
        for i, label in enumerate((_g("True"), _g("False"))):
            x = MARGIN + 7 + i * 28
            flow.page.rect(x, flow.y + 0.9, 3.2, 3.2, 0.25)
            flow.page.text(x + 5, flow.y + 4, label, "regular", 10)
        flow.y += 6
    elif lines and item["type"] in ANSWER_LINES:
        for _ in range(lines):
            flow.ensure(7)
            flow.page.line(MARGIN + 7, flow.y + 5.5, pw.A4[0] - MARGIN, flow.y + 5.5, 0.2, 0.6)
            flow.y += 7
    flow.y += 2.2


def worksheet(variant: dict, title: str, subtitle: str = "", options: dict | None = None) -> Flow:
    options = options or {}
    flow = Flow(f"{title} {variant['name']}", f"{title}  ·  {variant['name']}")
    _header(flow, title, variant, subtitle, options)
    lettered = 0
    for ob in variant["blocks"]:
        if not ob["items"]:
            continue
        flow.ensure(24)
        if ob["block"]["type"] != "text" or _plain(ob["block"].get("title", "")):  # a text block reads on without a heading of its own
            flow.lines(_block_title(ob, "ABCDEFGHIJ"[lettered % 10]), "bold", 11.5, after=2.5, keep=True)
            lettered += ob["block"]["type"] != "text"
        if _plain(ob["block"].get("instruction", "")):
            flow.lines(_plain(ob["block"]["instruction"]), "italic", 9.5, after=2, gray=0.35)
        lines = ob["block"].get("lines")
        for item in ob["items"]:
            _item(flow, item, ANSWER_LINES.get(item["type"], 0) if lines in (None, "") else int(lines), options.get("show_points", True), options.get("maps"))
        flow.gap(2)
    return flow


def _flat(variant: dict) -> list[dict]:
    out = []
    for ob in variant["blocks"]:
        for item in ob["items"]:
            out += item["children"] if item["type"] == "text" else [item]
    return out


def answer_sheet(variant: dict, title: str, universal: bool = False) -> Flow:
    label = "all exams" if universal else variant["name"]
    flow = Flow(_g("%(title)s answer sheet", title=title), f"{title}  ·  {_g('answer sheet')}  ·  {label}")
    flow.page.text(MARGIN, flow.y + 5, _g("%(title)s, answer sheet", title=title), "bold", 15)
    flow.page.text(pw.A4[0] - MARGIN - pw.Font.get("bold").width(label, 13), flow.y + 5, label, "bold", 13)
    flow.y += 12
    for item in _flat(variant):
        if item["type"] == "choice":
            right = ", ".join(o["letter"] for o in item["options"] if o.get("correct"))
            mode = f"  ({_g(MODES[item['mode']]).lower()})" if item.get("multi") else ""
            line = f"{item['number']}.  {right}{mode}  ·  {_points(item['points'])}"
        elif item["type"] == "truefalse":
            truth = _g("True") if str(item["answer"]).strip().lower() in ("true", "t", "1", "yes", "adevarat", "adevărat") else _g("False")
            line = f"{item['number']}.  {truth}  ·  {_points(item['points'])}"
        else:
            line = f"{item['number']}.  {_plain(item['answer']) or _g('(no model answer)')}  ·  {_points(item['points'])}"
        flow.lines(line, hang=8, after=1.6)
    return flow


def scoresheet(variant: dict, title: str) -> Flow:
    """A universal answer card for multiple choice and true or false: a row of bubbles for each question, filled in by the student."""
    cards = [i for i in _flat(variant) if i["type"] in ("choice", "truefalse")]
    flow = Flow(_g("%(title)s scoresheet", title=title), f"{title}  ·  {_g('scoresheet')}  ·  {variant['name']}")
    _header(flow, _g("%(title)s, scoresheet", title=title), variant)
    flow.y += 1
    per_col, col_w = 25, WIDTH / 2
    letters = "ABCDE"
    for n, item in enumerate(cards):
        col, row = divmod(n % (per_col * 2), per_col)
        if n and n % (per_col * 2) == 0:
            flow.page = flow.doc.new_page()
            flow.y = TOP
            flow.y += 4
        x, y = MARGIN + col * col_w, flow.y + row * 8
        flow.page.text(x, y + 4, f"{item['number']:>2}", "bold", 10)
        marks = letters if item["type"] == "choice" else "TF"
        for i, m in enumerate(marks):
            cx = x + 14 + i * 9
            flow.page.circle(cx, y + 2.6, 3, 0.3)
            flow.page.text(cx - pw.Font.get("regular").width(m, 8) / 2, y + 3.9, m, "regular", 8, 0.45)
    flow.y += per_col * 8 + 6
    flow.ensure(18)
    flow.page.text(MARGIN, flow.y + 4, _g("Points"), "bold", 10)
    flow.page.rect(MARGIN + 20, flow.y - 1, 30, 8, 0.4)
    flow.page.text(MARGIN + 54, flow.y + 4, _g("of %(n)s", n=f"{variant['points']:g}"), "regular", 10)
    return flow


def _name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", text).strip()[:80] or "Exam"


def build_files(result, title: str, subtitle: str = "", single: bool = False, duplex: bool = True, answers: bool = True, scores: bool = True,
                identical: bool = False, options: dict | None = None) -> dict[str, bytes]:
    """The export's files by name. `single` puts the exams one after another in one PDF; `duplex` pads each exam to an even number of pages."""
    t = _name(title)
    kinds: dict[str, list[tuple[str, pw.Document]]] = {"worksheet": [], "answers": [], "scores": []}
    for v in result.variants:
        kinds["worksheet"].append((v["name"], worksheet(v, title, subtitle, options).finish(duplex)))
        if scores and any(i["type"] in ("choice", "truefalse") for i in _flat(v)):
            kinds["scores"].append((v["name"], scoresheet(v, title).finish(duplex)))
        if answers and not (identical and v["index"] > 0):
            kinds["answers"].append((_g("all exams") if identical else v["name"], answer_sheet(v, title, identical).finish(duplex)))
    files: dict[str, bytes] = {}
    labels = {"worksheet": "worksheet", "answers": "answer sheet", "scores": "scoresheet"}
    for kind, docs in kinds.items():
        if not docs:
            continue
        if single and len(docs) > 1:
            whole = pw.Document(f"{title} {labels[kind]}s")
            for _, d in docs:
                whole.append(d)
            files[f"{t} - {labels[kind]}s.pdf"] = whole.save()
        else:
            for name, d in docs:
                files[f"{t} - {name} - {labels[kind]}.pdf"] = d.save()
    return files


def _day(iso: str) -> str:
    from datetime import date

    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso
    return f"{i18n.strftime(d, '%a')} {d.day} {i18n.strftime(d, '%b %Y')}"


def course_pack(view: dict) -> pw.Document:
    """One PDF to hand to a class or a colleague: syllabus with keywords, readings, how it is examined and the calendar."""
    course = view["course"]
    flow = Flow(course["title"], f"{course['title']}  ·  {_g('course pack')}")
    flow.page.text(MARGIN, flow.y + 6, course["title"], "bold", 20)
    flow.y += 11
    sub = ", ".join(x for x in (course["class_name"], course["track"]) if x)
    if sub:
        flow.lines(sub, "regular", 11.5, after=3, gray=0.35)
    if course["summary"]:
        flow.lines(_plain(course["summary"]), after=4)

    def heading(text: str) -> None:
        flow.gap(3)
        flow.ensure(16)
        flow.lines(text, "bold", 13, after=1.5, keep=True)
        flow.page.line(MARGIN, flow.y, pw.A4[0] - MARGIN, flow.y, 0.25, 0.6)
        flow.gap(2.5)

    if view["units"]:
        heading(_g("Syllabus"))
        for i, u in enumerate(view["units"], 1):
            flow.lines(f"{i}. {u['title']}", "bold", 10.5, after=0.6, keep=True)
            if u["description"]:
                flow.lines(_plain(u["description"]), indent=6, after=0.6)
            words = u["terms"].get("keywords", [])
            if words:
                flow.lines(_g("Keywords: ") + ", ".join(words), "italic", 9.5, indent=6, after=1.8, gray=0.35)
    if view["slots"]:
        heading(_g("Timetable"))
        for sl in view["slots"]:
            flow.lines(_g("%(day)s %(start)s to %(end)s", day=_g(sl['day']), start=sl['start'], end=sl['end']) + (", " + _g("%(weeks)s weeks", weeks=_g(sl['weeks'])) if sl["weeks"] != "all" else "") + (f", {sl['room']}" if sl["room"] else ""), after=1)
    if view["readings"]:
        heading(_g("Bibliography"))
        for r in view["readings"]:
            line = r["title"] + (f", {r['author']}" if r["author"] else "") + (f", {r['locator']}" if r["locator"] else "")
            flow.lines(f"{line}  ({_g(r['category_label']).lower()})", hang=4, after=1.2)
    if view["ways"]:
        heading(_g("Examination"))
        for w in view["ways"]:
            share = _g("eliminatory") if w.get("elimination") else (_g("%(n)s%% of the grade", n=f"{w['weight']:g}") if isinstance(w.get("weight"), (int, float)) else "")
            flow.lines(w["name"] + (f", {w['form'].lower()}" if w.get("form") else "") + (f", {share}" if share else ""), "bold", 10.5, after=0.5, keep=True)
            for m in w.get("milestones", []):
                flow.lines(f"{m['title']}" + (f", {_day(m['date'])}" if m.get("date") else ""), indent=6, after=0.6)
    if view["classes"]:
        heading(_g("Calendar"))
        widths = (34, 40, 74, WIDTH - 148)
        flow.ensure(10)
        x = MARGIN
        for label, w in zip((_g("Date"), _g("Hour"), _g("Lesson plans"), _g("Note")), widths):
            flow.page.text(x, flow.y + 4, label, "bold", 9.5, 0.35)
            x += w
        flow.gap(6)
        for r in view["classes"]:
            s = r["session"] or {}
            plans = "; ".join(p["title"] for p in r["plan_items"])
            cells = [_day(r["date"]), r["start"], (r["label"] + (": " if plans else "") + plans), _plain(s.get("note", ""))]
            wrapped = [pw.wrap(c, "bold" if r["kind"] == "exam" and i == 2 else "regular", 9.5, w - 3) for i, (c, w) in enumerate(zip(cells, widths))]
            rows = max(len(w) for w in wrapped)
            step = 9.5 / pw.PT * LEAD
            flow.ensure(step * rows + 2)
            x = MARGIN
            for lines, w in zip(wrapped, widths):
                for i, line in enumerate(lines):
                    flow.page.text(x, flow.y + step * (i + 0.8), line, "regular", 9.5)
                x += w
            flow.y += step * rows + 1.5
            flow.page.line(MARGIN, flow.y, pw.A4[0] - MARGIN, flow.y, 0.15, 0.8)
            flow.gap(1)
    return flow.finish()


def year_plan(course: dict, plan: dict) -> pw.Document:
    """The planificare calendaristică of a class (teaching_year.year_plan) by calendar month: under each month a one-line row per unit
    taught in it (competențe, conținuturi, its dates and hours that month) and the holidays that start in it."""
    year = plan["year"]
    flow = Flow(course["title"], f"{course['title']}  ·  {_g('year plan')}  ·  {year['title']}")
    flow.page.text(MARGIN, flow.y + 6, _g("Year plan"), "bold", 18)
    flow.y += 10
    sub = ", ".join(x for x in (course["title"], course.get("class_name") or "", year["title"]) if x)
    flow.lines(sub, "regular", 11, after=1.5, gray=0.35)
    flow.lines(_g("%(n)s lessons in the year, %(p)s hours planned in units", n=plan["hours"], p=plan["planned"]), "regular", 9.5, after=4, gray=0.35)
    widths = (8, 44, 22, WIDTH - 120, 34, 12)
    size, height = 9, 6.4

    def one_line(text: str, font: str, w: float) -> str:
        lines = pw.wrap(text, font, size, w - 2.5) or [""]
        if len(lines) == 1:
            return lines[0]
        cut = lines[0]
        while cut and pw.Font.get(font).width(cut + "…", size) > w - 2.5:
            cut = cut[:-1]
        return cut.rstrip() + "…"

    def row(cells: list[str], font: str = "regular", gray: float = 0.0, right: tuple[int, ...] = (5,)) -> None:
        flow.ensure(height)
        x = MARGIN
        for i, (c, w) in enumerate(zip(cells, widths)):
            text = one_line(c, font, w)
            tx = x + w - 2.5 - pw.Font.get(font).width(text, size) if i in right else x
            flow.page.text(tx, flow.y + 4.3, text, font, size, gray)
            x += w
        flow.y += height
        flow.page.line(MARGIN, flow.y, pw.A4[0] - MARGIN, flow.y, 0.15, 0.85)

    row([_g("Nr."), _g("Unit"), _g("Competențe"), _g("Conținuturi"), _g("Dates"), _g("Hours")], "bold", 0.35)
    for m in plan["months"]:
        flow.ensure(height * 2 + 3)
        flow.gap(3)
        flow.ensure(height)
        flow.page.text(MARGIN, flow.y + 4.3, m["label"].upper(), "bold", size, 0.3)
        label = _g("%(h)s h", h=m["hours"]) if m["hours"] else ""
        flow.page.text(pw.A4[0] - MARGIN - 2.5 - pw.Font.get("bold").width(label, size), flow.y + 4.3, label, "bold", size, 0.3)
        flow.y += height
        flow.page.line(MARGIN, flow.y, pw.A4[0] - MARGIN, flow.y, 0.25, 0.6)
        for r in m["rows"]:
            dates = r["dates"]
            if r["kind"] == "holiday":
                row(["", r["label"], "", "", dates, ""], "italic", 0.4)
                continue
            u = r["unit"]
            contents = " · ".join(x.strip() for x in (u.get("contents") or "").split("\n") if x.strip())
            title = u["title"] + (f" ({_g('continued')})" if r["continued"] else "")
            row([str(r["n"]), title, ", ".join(u.get("competences") or []), contents, dates, str(r["hours"])])
    if plan["competences"]:
        flow.gap(6)
        flow.ensure(16)
        flow.lines(_g("Competențe specifice"), "bold", 12, after=1.5, keep=True)
        for c in plan["competences"]:
            flow.lines(f"{c['code']}  {_plain(c.get('text') or '')}", hang=8, after=1)
    return flow.finish()

