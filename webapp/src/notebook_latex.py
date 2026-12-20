"""Notes as Texign LaTeX: the stored blocks become the body of a texign-article or texign-book document (features/notebook-export.md).

Inline markup keeps bold, italic, code, links and endnotes (as Texign's \\note); colours, wikilink markers and anything else become plain
text. Pictures are written next to the source by the caller from the `images` this module collects.
"""

from __future__ import annotations

import base64
import html
import re
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from html.parser import HTMLParser

CLASSES = {"article": "Article", "book": "Book"}
LANGS = {"ro": "Romanian", "en": "English", "fr": "French"}
NOTES = {"foot": "Footnotes", "margin": "Margin notes", "end": "Endnotes"}
# books only (NB-2, István 2026-12-19): where endnotes print, and whether note numbers restart with each chapter (the Romanian norm)
ENDNOTES = {"chapter": "End of each chapter", "book": "End of the book"}
NOTENUMBERS = {"chapter": "Restart each chapter", "run": "Run through the book"}
CITATIONS = {"academia": "Academia Română", "chicago": "Chicago notes", "chicago-authordate": "Chicago author-date", "authordate": "Author-date", "numeric": "Numeric"}
COVERS = {"none": "No cover", "plain": "Plain cover", "modern": "Modern cover"}
CALLOUT_BOX = {"note": "remark", "tip": "example", "important": "concept", "warning": "warning", "danger": "warning"}
_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
            "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def escape(text: str) -> str:
    return "".join(_SPECIAL.get(ch, ch) for ch in text)


@dataclass
class Options:
    doc_class: str = "article"
    lang: str = "ro"
    notes: str = "foot"
    citations: str = "chicago"
    one_sided: bool = False
    bibliography: bool = True
    theme: str = "texign"
    cover: str = "none"  # none, plain or modern (texign-cover.sty)
    colophon: bool = False
    endnotes: str = "chapter"
    notenumbers: str = "chapter"

    @classmethod
    def from_form(cls, values: dict) -> "Options":
        pick = lambda key, allowed, default: values.get(key) if values.get(key) in allowed else default  # noqa: E731
        return cls(pick("doc_class", CLASSES, "article"), pick("lang", LANGS, "ro"), pick("notes", NOTES, "foot"),
                   pick("citations", CITATIONS, "chicago"), values.get("sides") == "one", values.get("bibliography") != "0", values.get("theme") or "texign",
                   pick("cover", COVERS, "none"), values.get("colophon") == "1", pick("endnotes", ENDNOTES, "chapter"),
                   pick("notenumbers", NOTENUMBERS, "chapter"))


@dataclass
class Collected:
    images: dict[str, bytes] = field(default_factory=dict)  # file name -> bytes


_CITER: ContextVar[Callable[[dict], str | None] | None] = ContextVar("citer", default=None)
_INLINE_CITE = re.compile(r"\[(?:(full|cf\.|idem|passim|apud)\s+)?@([\w:.-]+?(?:@[\w-]+)?)(?:\s+in\s+@([\w:.-]+?(?:@[\w-]+)?))?(?:,\s*([^\[\]]*?))?\s*\](?![(\[])")


class _Inline(HTMLParser):
    def __init__(self, cite_text: bool = True):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self.skip = 0
        self.cite_text = cite_text  # off inside an endnote, where a citation would become a note within a note

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip:
            self.skip += 1 if tag == "sup" else 0
            return
        if tag == "sup" and "cdx-footnote-ref" in (a.get("class") or ""):
            citer = _CITER.get()
            self.out.append((citer and citer(a)) or r"\note{" + inline(html.unescape(a.get("data-note") or ""), cite_text=False) + "}")
            self.skip = 1
            return
        opener = {"b": r"\texignstrong{", "strong": r"\texignstrong{", "i": r"\emph{", "em": r"\emph{", "code": r"\texttt{", "sub": r"\textsubscript{",
                  "sup": r"\textsuperscript{"}.get(tag)
        if tag == "a" and re.match(r"^https?://", a.get("href") or ""):
            opener = r"\href{" + (a["href"].replace("\\", "").replace("{", "").replace("}", "").replace("%", r"\%").replace("#", r"\#")) + "}{"
        if tag == "br":
            self.out.append(r"\\" + "\n")
            return
        if opener:
            self.out.append(opener)
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == "sup":
                self.skip -= 1
            return
        if tag in self.stack:
            while self.stack:
                last = self.stack.pop()
                self.out.append("}")
                if last == tag:
                    break

    def handle_data(self, data):
        if self.skip:
            return
        citer = _CITER.get() if self.cite_text and "code" not in self.stack else None
        at = 0
        for m in _INLINE_CITE.finditer(data) if citer else ():
            spec = {"mode": m.group(1) or "auto", "uid": m.group(2), "secondary": m.group(3) or "", "page": (m.group(4) or "").strip()}
            tex = citer.in_text(spec)
            if tex:  # a handle nobody has stays as written
                self.out.append(escape(data[at:m.start()].rstrip()) + tex)
                at = m.end()
        self.out.append(escape(data[at:]))

    def result(self) -> str:
        return "".join(self.out) + "}" * len(self.stack)


def inline(markup: str, cite_text: bool = True) -> str:
    parser = _Inline(cite_text)
    parser.feed(markup or "")
    parser.close()
    return re.sub(r"[ \t]+", " ", parser.result()).strip()


def _list(items: list, style: str) -> str:
    env = "enumerate" if style == "ordered" else "itemize"
    rows = []
    for item in items or []:
        content = item if isinstance(item, str) else item.get("content", "")
        children = [] if isinstance(item, str) else item.get("items") or []
        mark = ""
        if style == "checklist":
            done = isinstance(item, dict) and (item.get("meta") or {}).get("checked")
            mark = r"[\rule{.62em}{.62em}]" if done else r"[\fbox{\rule{0pt}{.4em}\hspace{.4em}}]"
        rows.append(rf"\item{mark} {inline(content)}" + ("\n" + _list(children, style) if children else ""))
    return f"\\begin{{{env}}}\n" + "\n".join(rows) + f"\n\\end{{{env}}}"


TABLE_SHORT = 14  # a column whose longest cell has at most this many letters keeps its natural width; the rest share the line


def _table(data: dict) -> str:
    """A table in Texign's table look (texign-blocks: \\texigntablestyle, "Lines"): short columns as wide as their text, long
    ones sharing the rest of the line and wrapping, a rule under the header and a hairline under each row (István 2026-12-12)."""
    rows = [r for r in data.get("content") or [] if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    align = data.get("align") or {}
    def side(c):
        value = (align.get(str(c)) or align.get(c)) if isinstance(align, dict) else (align[c] if isinstance(align, list) and c < len(align) else None)
        return {"center": "c", "right": "r"}.get(value, "l")
    longest = [max((len(r[c]) if c < len(r) and isinstance(r[c], str) else 0) for r in rows) for c in range(width)]
    wraps = {"l": r"\raggedright", "c": r"\centering", "r": r"\raggedleft"}
    spec = "@{}" + "".join(side(c) if longest[c] <= TABLE_SHORT else ">{" + wraps[side(c)] + r"\arraybackslash}X" for c in range(width)) + "@{}"
    env = "tabularx" if "X" in spec else "tabular"
    lines = [r"\par\noindent{\texigntablestyle", rf"\begin{{{env}}}" + (r"{\linewidth}" if env == "tabularx" else "") + f"{{{spec}}}"]
    for r, row in enumerate(rows):
        cells = [inline(c if isinstance(c, str) else "") for c in row] + [""] * (width - len(row))
        if data.get("withHeadings") and r == 0:
            lines.append(" & ".join(rf"\head{{{c}}}" for c in cells) + r" \\ \texignheadrule")
        else:
            lines.append(" & ".join(cells) + r" \\ \texignrowrule")
    lines += [rf"\end{{{env}}}}}\par"]
    return "\n".join(lines)


def _figure(data: dict, collected: Collected, prefix: str) -> str:
    from . import i18n, map_figures

    images = data.get("images") or ([{"src": data["url"]}] if data.get("url") else [])
    caption = inline(" ".join(t for t in (data.get("caption") or "", data.get("credit") or "") if t))
    out = []
    for img in images:
        m = re.match(r"^data:image/(png|jpe?g);base64,(.*)$", img.get("src") or "", re.S)
        if not m:
            if map_figures.is_old(img.get("src") or ""):  # an Atlas map: a removed feature, printed as one quiet line
                out.append(rf"\par\noindent\textit{{{escape(i18n.gettext(map_figures.LINE))}}}\par")
            continue
        name = f"{prefix}-img{len(collected.images) + 1}.{'jpg' if m.group(1).startswith('j') else 'png'}"
        collected.images[name] = base64.b64decode(m.group(2))
        out.append(rf"\image[body]{{{name}}}{{{caption}}}")
    return "\n".join(out)


BOOK_LEVELS = [r"\part", r"\chapter", r"\section", r"\subsection", r"\subsubsection"]  # the editor's Outline: Part, Chapter, Section, ...


def has_chapters(blocks: list[dict]) -> bool:
    """Whether a note has Part or Chapter headings (levels 1 and 2), so that alone it can be a whole book."""
    return any(b.get("type") == "header" and int((b.get("data") or {}).get("level") or 2) <= 2 for b in blocks or [])


def blocks_to_latex(blocks: list[dict], collected: Collected, prefix: str = "n", heading_offset: int = 0, book: bool = False) -> str:
    """The note body. `heading_offset` 1 moves headings one level down, for a note that is a section of a document holding several notes.
    `book` keeps the Outline's meaning instead: Part and Chapter headings become the book's own parts and chapters (NB-2), so note
    numbers restart and endnotes gather by chapter as in a book made of several notes."""
    levels = BOOK_LEVELS if book else [r"\section", r"\subsection", r"\subsubsection", r"\paragraph", r"\subparagraph"]
    used = [int((b.get("data") or {}).get("level") or 2) for b in blocks or [] if b.get("type") == "header"]
    top = 1 if book else min(used) if used else 1  # otherwise the note's highest heading becomes a section, whatever level it was typed at
    parts = []
    for block in blocks or []:
        data = block.get("data") or {}
        kind = block.get("type")
        if kind == "paragraph":
            text = inline(data.get("text", ""))
            if text:
                parts.append(text)
        elif kind == "header":
            level = max(0, min(5, int(data.get("level") or 2)) - top) + heading_offset
            parts.append(rf"{levels[min(level, 4)]}{{{inline(data.get('text', ''))}}}")
        elif kind == "list":
            parts.append(_list(data.get("items") or [], data.get("style", "unordered")))
        elif kind == "quote":
            caption = inline(data.get("caption", ""))
            parts.append(rf"\begin{{quotation}}{f'[{caption}]' if caption else ''}" + "\n" + inline(data.get("text", "")) + "\n" + r"\end{quotation}")
        elif kind == "callout":
            box = CALLOUT_BOX.get(data.get("type") or "note", "remark")
            title = "" if data.get("hideTitle") else inline(data.get("title", ""))
            parts.append(rf"\begin{{{box}}}{f'[{title}]' if title else ''}" + "\n" + inline(data.get("message", "")) + "\n" + rf"\end{{{box}}}")
        elif kind == "code":
            parts.append("\\begin{verbatim}\n" + (data.get("code") or "").replace("\\end{verbatim}", "\\end {verbatim}") + "\n\\end{verbatim}")
        elif kind == "delimiter":
            parts.append(r"\bigskip\begin{center}*\quad*\quad*\end{center}\bigskip")
        elif kind == "table":
            parts.append(_keep_notes(_table(data)))
        elif kind == "image":
            parts.append(_keep_notes(_figure(data, collected, prefix)))
        elif kind == "timeline":
            events = [rf"\event{{{escape(i.get('date') or '')}}}{{{inline(i.get('title') or '')}}}{{{'' if i.get('noDescription') else inline(i.get('description') or '')}}}"
                      for i in data.get("items") or [] if (i.get("date") or i.get("title"))]
            if events:
                parts.append(_keep_notes("\\begin{timeline}\n" + "\n".join(events) + "\n\\end{timeline}"))
    return "\n\n".join(p for p in parts if p)


def _keep_notes(latex: str) -> str:
    """LaTeX drops the text of a footnote set inside a table, a timeline or a caption unless it is saved around it."""
    return "\\begin{savenotes}\n" + latex + "\n\\end{savenotes}" if "\\note{" in latex or "\\cite" in latex else latex


def _front(details: dict) -> str:
    """The cover and colophon details as one \\texigncoverset; a logo is not taken from here."""
    pairs = [f"{key}={{{escape(value)}}}" for key, value in details.items() if value and key not in ("author", "logo", "address", "phone", "email", "signature")]
    return r"\texigncoverset{" + ", ".join(pairs) + "}" if pairs else ""


def _doc_date(iso: str, lang: str) -> str:
    """The date under the title, written out in the document's language ("9 decembrie 2026", "December 9, 2026")."""
    from . import i18n

    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", iso)
    if not m or lang not in i18n.LANGS:
        return iso
    year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    name = i18n.MONTHS[lang][month - 1]
    return f"{day} {name} {year}" if lang == "ro" else f"{name} {day}, {year}"


def document(notes: list[dict], options: Options, title: str = "", author: str = "", citer=None, palette: dict | None = None,
             front: dict | None = None) -> tuple[str, Collected]:
    """A whole Texign document. `notes` are {title, blocks, date}: one note is an article (or a one-chapter book); several are
    sections of an article or chapters of a book. With a `citer` (texign/citations.py), library citations become `\\cite` and the
    cited sources are collected as `sources.bib` and printed at the end. A cover (`options.cover`) takes the place of the title block;
    `front` holds what it and the colophon print (texign/settings.FRONT). A figure of an Atlas map prints as one quiet line
    (map_figures.py)."""
    collected = Collected()
    sides = ",sides=one" if options.one_sided and options.doc_class == "book" else ""
    if options.doc_class == "book":  # the class defaults are chapter and chapter, so only a change is written
        sides += (",endnotes=book" if options.endnotes == "book" else "") + (",notenumbers=run" if options.notenumbers == "run" else "")
    head = [rf"\documentclass[lang={options.lang},notes={options.notes},citations={options.citations}{sides}]{{texign-{options.doc_class}}}"]
    single = len(notes) == 1
    doc_title = title or (notes[0]["title"] if single else "")
    front = front or {}
    author = author or front.get("author") or ""
    head += [rf"\title{{{escape(doc_title or 'Untitled')}}}", rf"\author{{{escape(author)}}}", r"\date{" + escape(_doc_date(notes[0].get("date") or "", options.lang) if single else "") + "}"]
    if options.cover in ("plain", "modern") or options.colophon:
        head += [line for line in (_front(front),) if line]
    head.append(r"\begin{document}")
    if options.cover in ("plain", "modern"):
        head.append(rf"\texigncover[{options.cover}]")
    if options.colophon:
        head.append(r"\texigncolophon")
    if options.cover not in ("plain", "modern"):
        head.append(r"\maketitle")
    head[1:1] = [rf"\definecolor{{{name}}}{{HTML}}{{{value.lstrip('#').upper()}}}" for name, value in (palette or {}).items()]
    body = []
    token = _CITER.set(citer)
    for n, note in enumerate(notes, start=1):
        if options.doc_class == "book" and single and has_chapters(note["blocks"]):  # one long note: its own chapters, its title on the title page
            body.append(blocks_to_latex(note["blocks"], collected, f"n{n}", book=True))
        elif options.doc_class == "book":
            body.append(rf"\chapter{{{escape(note['title'] or 'Untitled')}}}")
            body.append(blocks_to_latex(note["blocks"], collected, f"n{n}"))
        elif single:
            body.append(blocks_to_latex(note["blocks"], collected, f"n{n}"))
        else:
            body.append(rf"\section{{{escape(note['title'] or 'Untitled')}}}")
            body.append(blocks_to_latex(note["blocks"], collected, f"n{n}", 1))
    _CITER.reset(token)
    tail = [r"\printnotes"] if options.notes == "end" else []
    if any("\\begin{savenotes}" in part for part in body):
        head.insert(1, r"\usepackage{footnotehyper}")
    bib = citer.bib() if citer else ""
    if bib:
        collected.images["sources.bib"] = bib.encode("utf-8")
        head.insert(1, r"\addbibresource{sources.bib}")
        if options.bibliography:
            tail.append(r"\printsources")
    return "\n".join(head) + "\n\n" + "\n\n".join(body) + "\n\n" + "\n".join(tail + [r"\end{document}"]) + "\n", collected
