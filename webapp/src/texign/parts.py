"""The parts that make documents from zero (István 2026-12-17, plan documents-maker/plan-2026-12-17.md): a callout, signature and
date, form fields, sender and recipient addresses, a logo, terms typed in the document, big text for posters and slides, and a
dated list for a CV. Each part here has what designer.py asks of every part: a new one, a clean one, its paper preview and its
LaTeX. My details (Settings > PDF engine > Documents > My details, settings.front) fill what a part leaves empty.
"""

from __future__ import annotations

import html
import re
from datetime import date

from .. import i18n, notebook_latex, notebook_markdown

# type: (label, icon, what it is)
MODULES = {
    "callout": (i18n.N_("Callout"), "message-square", i18n.N_("A box with a short label: a note, a tip, a rule to remember")),
    "signature": (i18n.N_("Signature"), "signature", i18n.N_("One person: a name, a role and a line to sign on, with your signature picture if it is yours")),
    "placedate": (i18n.N_("Place and date"), "map-pin", i18n.N_("Where and when: the day it is printed, a line to write it on, or a date typed here")),
    "fields": (i18n.N_("Form fields"), "text-cursor-input", i18n.N_("Labels with a line, boxes or tick boxes to fill in by hand")),
    "addresses": (i18n.N_("Addresses"), "mail", i18n.N_("Who it is from and who it is to, with a number line for a request")),
    "logo": (i18n.N_("Logo"), "badge", i18n.N_("Your logo, or any picture, at a small fixed size")),
    "terms": (i18n.N_("Terms"), "book-open", i18n.N_("Terms and their meanings, typed here")),
    "bigtext": (i18n.N_("Big text"), "type", i18n.N_("A few words in large letters, for posters, diplomas and slides")),
    "dated": (i18n.N_("Dated list"), "calendar-range", i18n.N_("Rows with dates on the left: work, studies, events")),
    "nameline": (i18n.N_("Name line"), "id-card", i18n.N_("Lines a pupil fills in: name, class, group, date, and a box for the grade")),
}
FIELD_KINDS = {"line": i18n.N_("A line"), "lines": i18n.N_("Several lines"), "box": i18n.N_("A box"), "ticks": i18n.N_("Tick boxes"),
               "date": i18n.N_("A date"), "digits": i18n.N_("Boxes, one per letter")}
CALLOUT_LOOKS = {"bar": i18n.N_("A line beside it"), "box": i18n.N_("A frame around it")}
DATE_MODES = {"today": i18n.N_("The day it is printed"), "blank": i18n.N_("A line to write it on"), "typed": i18n.N_("Typed here")}
SIGNERS = {"me": i18n.N_("Me, from My details"), "other": i18n.N_("Someone else")}
LOGO_SIZES = {"small": "18mm", "medium": "30mm", "large": "50mm"}
BIG_SIZES = {"large": (24, 29), "huge": (36, 42), "giant": (54, 60)}
MAX_ROWS = 60


def _line(value, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def _lines(value, limit: int = 8) -> str:
    """A short text that keeps its line breaks: an address, a big title on two lines."""
    rows = [" ".join(r.split())[:200] for r in str(value or "").replace("\r", "").split("\n")]
    while rows and not rows[-1]:
        rows.pop()
    return "\n".join(rows[:limit])


def _pick(value, allowed, default):
    value = str(value or "")
    return value if value in allowed else default


def new(kind: str) -> dict:
    """What a new part of this type holds."""
    return {
        "callout": {"label": "", "body": "", "look": "bar"},
        "signature": {"who": "me", "name": "", "role": "", "picture": False, "stamp": False},
        "placedate": {"place": "", "date_mode": "today", "date": ""},
        "fields": {"rows": [{"label": "", "kind": "line", "options": "", "n": 1}], "cols": 1},
        "addresses": {"sender": "", "recipient": "", "number": False, "recipient_align": "left"},
        "logo": {"src": "", "size": "medium"},
        "terms": {"title": "", "rows": [{"t": "", "d": ""}]},
        "bigtext": {"text": "", "size": "huge", "bold": True},
        "dated": {"title": "", "rows": [{"when": "", "what": "", "where": "", "more": ""}]},
        "nameline": {"fields": ["name", "cls", "date"], "grade": False},
    }[kind]


def clean(m: dict) -> dict:
    """The part's own fields, checked (the id, type and layout are designer.py's)."""
    kind = m["type"]
    if kind == "callout":
        return {"label": _line(m.get("label"), 120), "body": str(m.get("body") or "")[:40_000], "look": _pick(m.get("look"), CALLOUT_LOOKS, "bar")}
    if kind == "signature":
        return {"who": _pick(m.get("who"), SIGNERS, "me"), "name": _line(m.get("name"), 160), "role": _line(m.get("role"), 160),
                "picture": bool(m.get("picture")), "stamp": bool(m.get("stamp"))}
    if kind == "placedate":
        return {"place": _line(m.get("place"), 120), "date_mode": _pick(m.get("date_mode"), DATE_MODES, "today"), "date": _line(m.get("date"), 60)}
    if kind == "fields":
        rows = []
        for r in (m.get("rows") if isinstance(m.get("rows"), list) else [])[:MAX_ROWS]:
            if not isinstance(r, dict):
                continue
            try:
                n = max(1, min(30, int(r.get("n") or 1)))
            except (TypeError, ValueError):
                n = 1
            rows.append({"label": _line(r.get("label"), 200), "kind": _pick(r.get("kind"), FIELD_KINDS, "line"), "options": _line(r.get("options"), 400), "n": n})
        return {"rows": rows or [{"label": "", "kind": "line", "options": "", "n": 1}], "cols": 2 if str(m.get("cols")) == "2" else 1}
    if kind == "addresses":
        return {"sender": _lines(m.get("sender")), "recipient": _lines(m.get("recipient")), "number": bool(m.get("number")),
                "recipient_align": _pick(m.get("recipient_align"), ("left", "right"), "left")}
    if kind == "logo":
        return {"src": str(m.get("src") or "")[:300], "size": _pick(m.get("size"), LOGO_SIZES, "medium")}
    if kind == "terms":
        rows = [{"t": _line(r.get("t"), 200), "d": str(r.get("d") or "")[:4000].strip()} for r in (m.get("rows") if isinstance(m.get("rows"), list) else [])[:200]
                if isinstance(r, dict)]
        return {"title": _line(m.get("title"), 200), "rows": rows or [{"t": "", "d": ""}]}
    if kind == "bigtext":
        return {"text": _lines(m.get("text"), 6), "size": _pick(m.get("size"), BIG_SIZES, "huge"), "bold": bool(m.get("bold", True))}
    if kind == "nameline":
        fields = m.get("fields") if isinstance(m.get("fields"), list) else ["name", "cls", "date"]
        return {"fields": [f for f in NAME_ORDER if f in {str(x) for x in fields}], "grade": bool(m.get("grade"))}
    if kind == "dated":
        rows = [{"when": _line(r.get("when"), 60), "what": _line(r.get("what"), 200), "where": _line(r.get("where"), 200), "more": str(r.get("more") or "")[:2000].strip()}
                for r in (m.get("rows") if isinstance(m.get("rows"), list) else [])[:MAX_ROWS] if isinstance(r, dict)]
        return {"title": _line(m.get("title"), 200), "rows": rows or [{"when": "", "what": "", "where": "", "more": ""}]}
    return {}


# --------------------------------------------------------------------------- what My details fill in

def sender_lines(m: dict, me: dict) -> list[str]:
    """Who a letter is from: the part's own lines, else My details (name, role, organisation, address, phone and e-mail)."""
    if m.get("sender"):
        return m["sender"].split("\n")
    rows = [me.get("author", ""), me.get("role", ""), me.get("organization", "")] + (me.get("address") or "").split("\n")
    rows += [" · ".join(x for x in (me.get("phone", ""), me.get("email", "")) if x)]
    return [r for r in rows if r]


def signature_of(m: dict, me: dict, lang: str) -> dict:
    """The words of a signature part: one person's name and role; mine come from My details where the part leaves them empty."""
    mine = m.get("who", "me") == "me"
    return {"name": m.get("name") or (me.get("author", "") if mine else ""), "role": m.get("role") or (me.get("role", "") if mine else ""),
            "picture": me.get("signature", "") if mine and m.get("picture") else ""}


def place_date(m: dict, me: dict, lang: str) -> dict:
    """Where and when: the part's place or My details' location, and the day it prints, a typed date or a line to write it on."""
    when = {"today": written_date(date.today().isoformat(), lang), "typed": m.get("date", ""), "blank": ""}[m.get("date_mode", "today")]
    return {"place": m.get("place") or me.get("location", ""), "date": when, "blank": m.get("date_mode") == "blank"}


def split_signatures(items) -> list:
    """A signature part from before 2026-12-17 21:16 held place and date too (István: a signature is one person, place and date a
    part of their own). Each becomes a Place and date and a Signature, side by side in columns where it had them so."""
    out = []
    for m in items if isinstance(items, list) else []:
        if not isinstance(m, dict):
            out.append(m)
            continue
        if m.get("type") == "section":
            m = {**m, "children": split_signatures(m.get("children"))}
        elif m.get("type") == "columns":
            m = {**m, "cols": [split_signatures(c) for c in (m.get("cols") or [])]}
        elif m.get("type") == "signature" and any(k in m for k in ("layout", "place", "date_mode")):
            mid = str(m.get("id") or "s")[:16]
            sign = {"id": mid, "type": "signature", "who": "me", **{k: m[k] for k in ("name", "role", "picture", "stamp", "space", "show", "width") if k in m}}
            when = {"id": mid + "d", "type": "placedate", **{k: m[k] for k in ("place", "date_mode", "date", "show") if k in m}}
            layout = m.get("layout") or "split"
            if layout == "split":
                out.append({"id": mid + "c", "type": "columns", "mode": "side", "widths": "1:1", "gap": "normal", "rule": False, "align": "bottom",
                            "cell_align": ["left", "right"], "cols": [[when], [sign]]})
            else:
                out += [{**when, "align": layout}, {**sign, "align": layout}]
            continue
        out.append(m)
    return out


def logo_src(m: dict, me: dict) -> str:
    return m.get("src") or me.get("logo", "")


def written_date(iso: str, lang: str) -> str:
    return notebook_latex._doc_date(iso, lang)


def tick_options(row: dict) -> list[str]:
    return [o.strip() for o in (row.get("options") or "").split(",") if o.strip()]


# --------------------------------------------------------------------------- the paper preview

def preview(m: dict, me: dict, lang: str, blocks_html) -> dict:
    """What _document_preview.html draws for the part."""
    kind = m["type"]
    md = lambda text: blocks_html(notebook_markdown.markdown_to_blocks(text)) if text else ""
    if kind == "callout":
        return {"label": m["label"], "html": md(m["body"]), "look": m["look"]}
    if kind == "signature":
        return {"sign": signature_of(m, me, lang), "stamp": m["stamp"]}
    if kind == "placedate":
        return {"when": place_date(m, me, lang)}
    if kind == "fields":
        return {"rows": [{**r, "ticks": tick_options(r)} for r in m["rows"]], "cols": m["cols"]}
    if kind == "addresses":
        return {"sender": sender_lines(m, me), "recipient": m["recipient"].split("\n") if m["recipient"] else [], "number": m["number"],
                "recipient_align": m["recipient_align"], "number_word": i18n.translate("No.", lang or None)}
    if kind == "logo":
        src = logo_src(m, me)
        return {"src": "/explorer/files/open?path=" + html.escape(src) if src else "", "size": m["size"]}
    if kind == "terms":
        return {"title": m["title"], "rows": [{"t": r["t"], "html": md(r["d"])} for r in m["rows"] if r["t"] or r["d"]]}
    if kind == "bigtext":
        return {"lines": m["text"].split("\n") if m["text"] else [], "size": m["size"], "bold": m["bold"]}
    if kind == "dated":
        return {"title": m["title"], "rows": [{**r, "html": md(r["more"])} for r in m["rows"] if any(r.values())]}
    if kind == "nameline":
        return {"names": [(f, i18n.translate(NAME_WORDS[f], lang or None)) for f in m["fields"]], "grade": m["grade"]}
    return {}


# --------------------------------------------------------------------------- printing

def _md(text: str, collected, prefix: str) -> str:
    return notebook_latex.blocks_to_latex(notebook_markdown.markdown_to_blocks(text), collected, prefix, 1) if text else ""


def _box(size: str) -> str:
    """An empty square to tick or write one letter in, on the baseline."""
    return r"\raisebox{-0.15em}{\setlength{\fboxsep}{0pt}\setlength{\fboxrule}{0.5pt}\fbox{\rule{0pt}{" + size + r"}\rule{" + size + r"}{0pt}}}"


def _field_latex(r: dict, lang: str) -> str:
    esc = notebook_latex.escape
    label = (r"{\sffamily " + esc(r["label"]) + r"}") if r["label"] else ""
    kind = r["kind"]
    if kind == "line":
        return r"\noindent " + label + r"\enspace\textcolor{write}{\hrulefill}\par\medskip"
    if kind == "lines":
        rows = "".join(r"\par\vspace{1.4em}\noindent\textcolor{write}{\hrulefill}" for _ in range(r["n"]))
        return r"\noindent " + label + rows + r"\par\medskip"
    if kind == "box":
        return (r"\noindent " + label + r"\par\smallskip\noindent\fcolorbox{write}{white}{\begin{minipage}[t][" + f"{r['n'] * 1.6:.1f}" + r"em]{\dimexpr\linewidth-2\fboxsep-2\fboxrule\relax}\null\end{minipage}}\par\medskip")
    if kind == "ticks":
        opts = tick_options(r) or [i18n.translate("Yes", lang or None), i18n.translate("No", lang or None)]
        return r"\noindent " + label + r"\enspace " + r"\quad ".join(r"\mbox{" + _box("0.8em") + r"~" + esc(o) + "}" for o in opts) + r"\par\medskip"
    if kind == "date":
        two, four = _box("1em") + _box("1em"), "".join(_box("1em") for _ in range(4))
        return r"\noindent " + label + r"\enspace " + two + r"\,.\," + two + r"\,.\," + four + r"\par\medskip"
    return r"\noindent " + label + r"\enspace " + "".join(_box("1em") for _ in range(min(40, max(1, r["n"])))) + r"\par\medskip"


def latex(m: dict, me: dict, lang: str, collected, prefix: str, pictures) -> str:
    """The part as Texign LaTeX. `pictures(src)` gives (bytes, ext) of a picture in Files, or None."""
    esc = notebook_latex.escape
    kind = m["type"]
    tr = lambda w: i18n.translate(w, lang or None)
    if kind == "callout":
        body = _md(m["body"], collected, prefix) or "~"
        head = (r"{\sffamily\texignstrongfont " + esc(m["label"]) + r"}\par\smallskip" + "\n") if m["label"] else ""
        frame = "texign/callout bar" if m["look"] == "bar" else "texign/callout box"  # the looks live in texign-blocks.sty
        return r"\begin{tcolorbox}[enhanced,breakable,colback=paper,coltext=ink,right=2mm,top=1.5mm,bottom=1.5mm,before skip=6pt,after skip=6pt," + frame + "]\n" + head + body + "\n\\end{tcolorbox}"
    if kind == "signature":  # one block, centred on itself; the part's Align or its column places it
        s = signature_of(m, me, lang)
        pic = ""
        if s["picture"]:
            got = pictures(s["picture"])
            if got:
                name = f"{prefix}-signature.{got[1]}"
                collected.images[name] = got[0]
                pic = r"\includegraphics[height=13mm]{" + name + "}"
        return (r"\par\medskip\noindent{\sffamily\small\begin{tabular}[b]{@{}c@{}}" + (esc(s["name"]) + r"\\" if s["name"] else "")
                + (r"{\small\color{muted}" + esc(s["role"]) + r"}\\" if s["role"] else "")
                + (pic or r"\rule{0pt}{13mm}") + r"\\[-1mm]\textcolor{write}{\rule{45mm}{0.4pt}}\\{\footnotesize\color{muted}"
                # one caption line under every line, so two signatures side by side keep their lines level
                + esc(tr("signature and stamp" if m["stamp"] else "signature")) + r"}\end{tabular}}\par")
    if kind == "nameline":  # its place is the part's own: above the title, under it, anywhere (István 2026-12-20)
        return name_line(lang, m["fields"], m["grade"])
    if kind == "placedate":
        w = place_date(m, me, lang)
        when = r"\textcolor{write}{\rule[-1.5pt]{30mm}{0.4pt}}" if w["blank"] else esc(w["date"])
        line = ", ".join(x for x in (esc(w["place"]), when) if x)
        return (r"\par\medskip\noindent{\sffamily\small " + line + r"}\par") if line else ""
    if kind == "fields":
        rows = [_field_latex(r, lang) for r in m["rows"] if r["label"] or r["kind"] != "line"]
        if not rows:
            return ""
        if m["cols"] == 2:
            return r"\begin{multicols}{2}" + "\n" + "\n".join(rows) + "\n" + r"\end{multicols}"
        return "\n".join(rows)
    if kind == "addresses":
        sender = sender_lines(m, me)
        left = r"\\".join(esc(x) for x in sender)
        number = (esc(tr("No.")) + r"~\rule[-1.5pt]{18mm}{0.4pt}\,/\,\rule[-1.5pt]{25mm}{0.4pt}") if m["number"] else ""
        out = r"\par\noindent{\sffamily\small\begin{tabular*}{\linewidth}{@{}l@{\extracolsep{\fill}}r@{}}" + (r"\begin{tabular}[t]{@{}l@{}}" + left + r"\end{tabular}" if left else "") + " & " + number + r"\end{tabular*}}\par"
        if m["recipient"]:
            rec = r"\\".join(esc(x) for x in m["recipient"].split("\n"))
            out += r"\par\bigskip\noindent" + (r"\hfill" if m["recipient_align"] == "right" else "") + r"{\begin{tabular}[t]{@{}" + ("r" if m["recipient_align"] == "right" else "l") + "@{}}" + rec + r"\end{tabular}}\par"
        return out + r"\bigskip"
    if kind == "logo":
        got = pictures(logo_src(m, me))
        if not got:
            return ""
        name = f"{prefix}-logo.{got[1]}"
        collected.images[name] = got[0]
        return r"\par\noindent\includegraphics[width=" + LOGO_SIZES[m["size"]] + r",height=" + LOGO_SIZES[m["size"]] + r",keepaspectratio]{" + name + r"}\par"
    if kind == "terms":
        rows = [r for r in m["rows"] if r["t"]]
        if not rows:
            return ""
        items = "\n".join(r"\item[" + esc(r["t"]) + "] " + (_md(r["d"], collected, f"{prefix}t{k}") or "~") for k, r in enumerate(rows, 1))
        head = (r"\subsection*{" + esc(m["title"]) + "}\n") if m["title"] else ""
        return head + r"\begin{description}" + "\n" + items + "\n" + r"\end{description}"
    if kind == "bigtext":
        if not m["text"]:
            return ""
        size, skip = BIG_SIZES[m["size"]]
        weight = r"\bfseries" if m["bold"] else ""
        ragged = "" if m.get("align") in ("center", "right") else r"\raggedright"  # a few big words never stretch to the margins
        return r"\par{\texignbigfont" + ragged + weight + rf"\fontsize{{{size}}}{{{skip}}}\selectfont " + r"\\".join(esc(x) for x in m["text"].split("\n")) + r"\par}\medskip"
    if kind == "dated":
        rows = [r for r in m["rows"] if any(r.values())]
        if not rows:
            return ""
        lines = []
        for k, r in enumerate(rows, 1):
            what = (r"\textbf{" + esc(r["what"]) + "}" if r["what"] else "") + ((r", " if r["what"] else "") + esc(r["where"]) if r["where"] else "")
            more = _md(r["more"], collected, f"{prefix}d{k}")
            lines.append(r"\leavevmode{\sffamily\small\textcolor{muted}{" + esc(r["when"]) + "}} & " + what + ((r"\par{\small " + more + "}") if more else "") + r" \\")
        head = (r"\subsection*{" + esc(m["title"]) + "}\n") if m["title"] else ""
        # without a title of its own, the list keeps clear of what stands above it (a big heading on a slide)
        return (head or r"\par\medskip") + r"\par\noindent\begin{tabularx}{\linewidth}{@{}p{28mm}>{\raggedright\arraybackslash}X@{}}" + "\n" + "\n\\noalign{\\vskip 1.2ex}\n".join(lines) + "\n" + r"\end{tabularx}\par"
    return ""


def markdown(m: dict, me: dict, lang: str) -> list[str]:
    """The part in the document's Markdown (Export > Markdown, Word): its words only."""
    kind = m["type"]
    if kind == "callout":
        return [("> **" + m["label"] + "**\n>\n" if m["label"] else "") + "\n".join("> " + x for x in (m["body"] or "").split("\n"))] if m["body"] or m["label"] else []
    if kind == "signature":
        s = signature_of(m, me, lang)
        return ["  \n".join(x for x in (s["name"], s["role"], "______________________") if x)]
    if kind == "nameline":
        return ["   ".join(i18n.translate(NAME_WORDS[f], lang or None) + ": ______" for f in m["fields"])] if m["fields"] else []
    if kind == "placedate":
        w = place_date(m, me, lang)
        return [", ".join(x for x in (w["place"], "__________" if w["blank"] else w["date"]) if x)]
    if kind == "fields":
        out = []
        for r in m["rows"]:
            if r["kind"] == "ticks":
                out.append(f"{r['label']}  " + "  ".join(f"☐ {o}" for o in tick_options(r)))
            else:
                out.append(f"{r['label']}: ______________________________")
        return ["  \n".join(out)]
    if kind == "addresses":
        out = ["  \n".join(sender_lines(m, me))] if sender_lines(m, me) else []
        if m["number"]:
            out.append(i18n.translate("No.", lang or None) + " ______ / __________")
        if m["recipient"]:
            out.append("  \n".join(m["recipient"].split("\n")))
        return out
    if kind == "terms":
        return ([f"## {m['title']}"] if m["title"] else []) + [f"**{r['t']}**: {r['d']}" for r in m["rows"] if r["t"]]
    if kind == "bigtext":
        return [f"# {x}" for x in m["text"].split("\n") if x]
    if kind == "dated":
        return ([f"## {m['title']}"] if m["title"] else []) + [f"**{r['when']}** {r['what']}" + (f", {r['where']}" if r["where"] else "") + (f"  \n{r['more']}" if r["more"] else "")
                                                               for r in m["rows"] if any(r.values())]
    return []


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def long_table(rows: list[list[str]], headings: bool) -> str:
    """A table that runs over pages with its header row on each (a Plan's: yearly planning, a lesson project). Every column wraps;
    the first ones as wide as their longest word allows, the rest share the line."""
    rows = [r for r in rows if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    cells = [[notebook_latex.inline(c if isinstance(c, str) else "") for c in r] + [""] * (width - len(r)) for r in rows]
    spec = "@{}" + ">{\\raggedright\\arraybackslash}X" * width + "@{}"
    out = [r"\par\noindent{\texigntablestyle", r"\begin{xltabular}{\linewidth}{" + spec + "}"]
    body = cells
    if headings:
        head = " & ".join(rf"\head{{{c}}}" for c in cells[0]) + r" \\ \texignheadrule"
        out += [head, r"\endfirsthead", head, r"\endhead"]
        body = cells[1:]
    out += [" & ".join(r) + r" \\ \texignrowrule" for r in body]
    out.append(r"\end{xltabular}}\par")
    return "\n".join(out)


# The name line a pupil fills in and the answer grid (moved from designer.py, 2026-12-20, to keep it under the size limit)
NAME_WORDS = {"name": i18n.N_("Name"), "cls": i18n.N_("Class"), "group": i18n.N_("Group"), "date": i18n.N_("Date")}
NAME_WIDTH = {"cls": "22mm", "group": "18mm", "date": "25mm"}
NAME_ORDER = ("name", "cls", "group", "date")


def name_line(lang: str, fields: list[str] | tuple = ("name", "cls", "date"), grade: bool = False) -> str:
    """The line a pupil fills in (the Name line part, or the answer grid's own): name, class and date by default, the fields the
    part picks, in this order, and a box for the grade at the end."""
    tr = lambda w: notebook_latex.escape(i18n.translate(w, lang or None))  # noqa: E731
    bits = [tr(NAME_WORDS[f]) + (r" \hrulefill" if f == "name" else rf" \rule[-1pt]{{{NAME_WIDTH[f]}}}{{0.4pt}}") for f in fields if f in NAME_WORDS]
    if grade:
        bits.append(r"\hfill\fbox{\begin{minipage}[c][8mm][t]{20mm}\scriptsize " + tr("Grade") + r"\end{minipage}}")
    if not bits:
        return ""
    return r"\par\noindent{\sffamily\small " + r"\quad ".join(bits) + r"}\par\bigskip"


def grid_how(rows: list, lang: str) -> str:
    """The one line under the answer grid's title that says how to fill it in (print and preview alike)."""
    how = i18n.translate("Mark one lozenge on each line.", lang or None)
    if any(r.get("tf") for r in rows):
        t, f = (i18n.translate(w, lang or None) for w in ("True", "False"))
        how += f" {t[:1].upper()} = {t}, {f[:1].upper()} = {f}."
    if any(r["kind"] == "box" for r in rows):
        how += " " + i18n.translate("Write words and numbers in the boxes.", lang or None)
    return how


def grid_latex(m: dict, grid: list, answers: bool, look: dict, lang: str) -> str:
    """The answer grid (Cambridge style, István 2026-12-12): a sheet of its own, as plain as it can be: the name line, one line
    to say how, then every row the same height with its lozenges at the same places (A always under A), in up to three columns,
    so a punched template laid over it shows the right answers."""
    esc = notebook_latex.escape
    tr = lambda w: esc(i18n.translate(w, lang or None))  # noqa: E731
    exercises = [(label, rows) for label, rows in grid if rows]
    if not exercises:
        return ""
    flat = []
    for label, rows in exercises:
        for r in rows:
            if len(exercises) == 1:
                flat.append((esc(r["label"]) or r"\ref{" + label + "}", r))
            else:  # "I.3", or the section's number alone for a section of one question
                flat.append((r"\ref{" + label + "}" + (("." + esc(r["label"])) if r["label"] else ""), r))
    cols = min(3, -(-len(flat) // 15))
    per = -(-len(flat) // cols)
    how = esc(grid_how([r for _, r in flat], lang))
    title = m["title"] or i18n.translate("Answer grid", lang or None)
    if answers:  # the same sheet filled in is the marking key ("Answer sheet · Answer key")
        title += " · " + i18n.translate("Answer key", lang or None)
    out = [r"\clearpage", "" if answers else name_line(lang), r"\begin{center}\sffamily\large\texignstrongfont " + esc(title)
           + ("" if answers else r"\par\smallskip\normalfont\small " + how) + r"\end{center}\medskip", r"\begingroup\setlength\parskip{0pt}\noindent"]
    for c in range(cols):
        if c:
            out.append(r"\hfill")
        out.append(rf"\begin{{minipage}}[t]{{{0.98 / cols:.3f}\linewidth}}")
        for label, r in flat[c * per:(c + 1) * per]:
            if r["kind"] == "bubbles":
                cells = "".join(r"\makebox[8.5mm][l]{" + (r"\texignbubble*{" if answers and o in r["right"] else r"\texignbubble{") + esc(o) + "}}" for o in r["options"])
            else:
                cells = r"\texignwritebox{" + str(min(r["width"], 50 if cols > 1 else 70)) + "}{" + (esc(r["answer"]) if answers else "") + "}"
            pts = (r"\hfill{\sffamily\footnotesize\qpts{" + f"{r['points']:g}" + "}}") if answers and r.get("points") else ""
            out.append(r"\noindent\rule{0pt}{6.5mm}\makebox[2.6em][r]{\sffamily\small " + label + r"}\hspace{3mm}" + cells + pts + r"\par")
        out.append(r"\end{minipage}")
    out.append(r"\par\endgroup")
    total = sum(r.get("points") or 0 for _, r in flat)
    if answers and total:  # the filled grid is the marking key: its total under it
        out.append(r"\par\bigskip\noindent\hfill{\sffamily\small\texignstrongfont " + tr("Total") + r"\enspace\qpts{" + f"{total:g}" + r"}}\par")
    return "\n".join(out)
