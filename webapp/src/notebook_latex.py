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
CITATIONS = {"academia": "Academia Română", "chicago": "Chicago notes", "chicago-authordate": "Chicago author-date", "authordate": "Author-date", "numeric": "Numeric"}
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

    @classmethod
    def from_form(cls, values: dict) -> "Options":
        pick = lambda key, allowed, default: values.get(key) if values.get(key) in allowed else default  # noqa: E731
        return cls(pick("doc_class", CLASSES, "article"), pick("lang", LANGS, "ro"), pick("notes", NOTES, "foot"),
                   pick("citations", CITATIONS, "chicago"), values.get("sides") == "one", values.get("bibliography") != "0", values.get("theme") or "texign")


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
        opener = {"b": r"\textbf{", "strong": r"\textbf{", "i": r"\emph{", "em": r"\emph{", "code": r"\texttt{", "sub": r"\textsubscript{",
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


def _table(data: dict) -> str:
    rows = [r for r in data.get("content") or [] if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    align = data.get("align") or {}
    def side(c):
        value = (align.get(str(c)) or align.get(c)) if isinstance(align, dict) else (align[c] if isinstance(align, list) and c < len(align) else None)
        return {"center": "c", "right": "r"}.get(value, "l")
    spec = "@{\\extracolsep{\\fill}}" + "".join(side(c) for c in range(width)) + "@{}"
    lines = [r"\begin{center}", rf"\begin{{tabular*}}{{\linewidth}}{{{spec}}}", r"\toprule"]
    for r, row in enumerate(rows):
        cells = [inline(c if isinstance(c, str) else "") for c in row] + [""] * (width - len(row))
        if data.get("withHeadings") and r == 0:
            lines += [" & ".join(rf"\head{{{c}}}" for c in cells) + r" \\", r"\midrule"]
        else:
            lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular*}", r"\end{center}"]
    return "\n".join(lines)


def _figure(data: dict, collected: Collected, prefix: str) -> str:
    images = data.get("images") or ([{"src": data["url"]}] if data.get("url") else [])
    caption = inline(" ".join(t for t in (data.get("caption") or "", data.get("credit") or "") if t))
    out = []
    for img in images:
        m = re.match(r"^data:image/(png|jpe?g);base64,(.*)$", img.get("src") or "", re.S)
        if not m:
            continue
        name = f"{prefix}-img{len(collected.images) + 1}.{'jpg' if m.group(1).startswith('j') else 'png'}"
        collected.images[name] = base64.b64decode(m.group(2))
        out.append(rf"\image[body]{{{name}}}{{{caption}}}")
    return "\n".join(out)


def blocks_to_latex(blocks: list[dict], collected: Collected, prefix: str = "n", heading_offset: int = 0) -> str:
    """The note body. `heading_offset` 1 moves headings one level down, for a note that is a section of a document holding several notes."""
    levels = [r"\section", r"\subsection", r"\subsubsection", r"\paragraph", r"\subparagraph"]
    used = [int((b.get("data") or {}).get("level") or 2) for b in blocks or [] if b.get("type") == "header"]
    top = min(used) if used else 1  # the note's highest heading becomes a section, whatever level it was typed at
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


def document(notes: list[dict], options: Options, title: str = "", author: str = "", citer=None, palette: dict | None = None) -> tuple[str, Collected]:
    """A whole Texign document. `notes` are {title, blocks, date}: one note is an article (or a one-chapter book); several are
    sections of an article or chapters of a book. With a `citer` (texign/citations.py), library citations become `\\cite` and the
    cited sources are collected as `sources.bib` and printed at the end."""
    collected = Collected()
    sides = ",sides=one" if options.one_sided and options.doc_class == "book" else ""
    head = [rf"\documentclass[lang={options.lang},notes={options.notes},citations={options.citations}{sides}]{{texign-{options.doc_class}}}"]
    single = len(notes) == 1
    doc_title = title or (notes[0]["title"] if single else "")
    head += [rf"\title{{{escape(doc_title or 'Untitled')}}}", rf"\author{{{escape(author)}}}", r"\date{" + escape(notes[0].get("date") or "" if single else "") + "}",
             r"\begin{document}", r"\maketitle"]
    head[1:1] = [rf"\definecolor{{{name}}}{{HTML}}{{{value.lstrip('#').upper()}}}" for name, value in (palette or {}).items()]
    body = []
    token = _CITER.set(citer)
    for n, note in enumerate(notes, start=1):
        if options.doc_class == "book":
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
