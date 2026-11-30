"""Inline Curodav Markdown: a note's inline editor HTML and its Markdown text, both read into one list of runs.

A run is a piece of text (or one inline atom: line break, endnote, wikilink, mention) with the set of marks on it. Writing
Markdown from runs and reading runs from Markdown follow the same rules as the editor bundle's `markdown.js`, so both sides
write the same text. Dialect: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/.
"""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from html.parser import HTMLParser

COLORS = ("red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray")
RANK = ("link", "color", "underline", "bold", "italic", "strike", "sub", "sup", "code")
DELIMS = {"bold": "**", "italic": "*", "strike": "~~", "sub": "~", "sup": "^"}
TAGS = {"bold": "strong", "italic": "em", "strike": "s", "underline": "u", "code": "code", "sub": "sub", "sup": "sup"}
WS = " \t\n"
PUNCT = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")


# Runs

def text_run(text: str, marks=frozenset()) -> dict:
    return {"text": text, "marks": frozenset(marks)}


def atom(name: str, marks=frozenset(), /, **attrs) -> dict:
    return {"atom": name, "marks": frozenset(marks), **attrs}


def merge(runs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for run in runs:
        if "text" in run and not run["text"]:
            continue
        if out and "text" in run and "text" in out[-1] and out[-1]["marks"] == run["marks"]:
            out[-1] = text_run(out[-1]["text"] + run["text"], run["marks"])
        else:
            out.append(run)
    return out


def _rank(mark: tuple) -> int:
    return RANK.index(mark[0])


def _edge_marks(mark: tuple) -> bool:
    return mark[0] in DELIMS or mark == ("color", "yellow")


def tidy(runs: list[dict]) -> list[dict]:
    """The runs as Markdown can hold them: atoms carry no code mark, line breaks no marks, no delimiter mark starts or ends on
    whitespace, and no line starts or ends with spaces."""
    runs = [{**r, "marks": frozenset() if r["atom"] == "br" else r["marks"] - {("code",)}} if "atom" in r else r for r in runs]
    runs = merge(runs)
    for n, run in enumerate(runs):
        if "atom" in run:
            continue
        text = run["text"]
        if n == 0 or runs[n - 1].get("atom") == "br":
            text = text.lstrip(" \t")
        if n == len(runs) - 1 or runs[n + 1].get("atom") == "br":
            text = text.rstrip(" \t")
        runs[n] = text_run(text, run["marks"])
    runs = merge(runs)
    while runs and runs[-1].get("atom") == "br":
        runs.pop()
    for mark in sorted({m for r in runs for m in r["marks"] if _edge_marks(m)}, key=lambda m: (_rank(m), str(m))):
        runs = _trim_mark(runs, mark)
    return merge([text_run(r["text"], frozenset(m for m in r["marks"] if not _edge_marks(m))) if "atom" not in r and not r["text"].strip(" \t") else r for r in runs])


def _trim_mark(runs: list[dict], mark: tuple) -> list[dict]:
    out: list[dict] = []
    i = 0
    while i < len(runs):
        if mark not in runs[i]["marks"]:
            out.append(runs[i])
            i += 1
            continue
        j = i
        while j < len(runs) and mark in runs[j]["marks"]:
            j += 1
        span = [dict(r) for r in runs[i:j]]
        lead: list[dict] = []
        while span and "text" in span[0] and span[0]["text"][:1] in (" ", "\t"):
            stripped = span[0]["text"].lstrip(" \t")
            lead.append(text_run(span[0]["text"][: len(span[0]["text"]) - len(stripped)], span[0]["marks"] - {mark}))
            if stripped:
                span[0] = text_run(stripped, span[0]["marks"])
            else:
                span.pop(0)
        tail: list[dict] = []
        while span and "text" in span[-1] and span[-1]["text"][-1:] in (" ", "\t"):
            stripped = span[-1]["text"].rstrip(" \t")
            tail.insert(0, text_run(span[-1]["text"][len(stripped):], span[-1]["marks"] - {mark}))
            if stripped:
                span[-1] = text_run(stripped, span[-1]["marks"])
            else:
                span.pop()
        out += lead + span + tail
        i = j
    return out


# Editor HTML -> runs

def _classes(attrs: dict) -> list[str]:
    return (attrs.get("class") or "").split()


class _HtmlReader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.runs: list[dict] = []
        self.stack: list[tuple[str, tuple | None]] = []
        self.capture: dict | None = None
        self.depth = 0

    def marks(self) -> frozenset:
        return frozenset(m for _, m in self.stack if m)

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if self.capture is not None:
            self.depth += 1
            return
        if tag == "br":
            self.runs.append(atom("br", self.marks()))
            return
        if tag in ("img", "input", "hr", "wbr"):
            return
        if tag == "sup" and "cdx-footnote-ref" in _classes(a):
            self._begin(atom("note", self.marks(), attrs=a))
            return
        if tag == "span" and "cdx-wikilink" in _classes(a):
            self._begin(atom("wikilink", self.marks(), uid=a.get("data-target-uid", ""), title=a.get("data-target-title", ""),
                             heading=a.get("data-target-heading", ""), label=""))
            return
        if tag == "data" and "cdx-mention" in _classes(a):
            kind, _, ident = a.get("value", "").partition(":")
            self._begin(atom("mention", self.marks(), kind=a.get("data-kind") or kind, uid=ident, label="", date=a.get("data-date", "")))
            return
        self.stack.append((tag, self._mark(tag, a)))

    def _begin(self, run: dict) -> None:
        self.capture, self.depth = run, 1
        self.runs.append(run)

    @staticmethod
    def _mark(tag: str, a: dict) -> tuple | None:
        if tag in ("b", "strong"):
            return ("bold",)
        if tag in ("i", "em"):
            return ("italic",)
        if tag in ("s", "strike", "del"):
            return ("strike",)
        if tag == "u":
            return ("underline",)
        if tag == "code":
            return ("code",)
        if tag in ("sub", "sup"):
            return (tag,)
        if tag == "a" and a.get("href"):
            return ("link", a["href"])
        if tag == "mark":
            for cls in _classes(a):
                m = re.match(r"nb-(?:hl|tc)-(\w+)$", cls)
                if m and m.group(1) in COLORS:
                    return ("color", m.group(1))
            return ("color", "yellow")
        return None

    def handle_endtag(self, tag):
        if self.capture is not None:
            self.depth -= 1
            if self.depth == 0:
                self.capture = None
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in ("br", "img", "input", "hr", "wbr"):
            self.handle_endtag(tag)

    def handle_data(self, data):
        data = re.sub(r"[ \t\r\n\f]+", " ", data)
        if self.capture is not None:
            if "label" in self.capture:
                self.capture["label"] += data
            return
        self.runs.append(text_run(data, self.marks()))


def html_to_runs(markup: str) -> list[dict]:
    reader = _HtmlReader()
    reader.feed(markup or "")
    reader.close()
    runs = merge(reader.runs)
    for n in range(1, len(runs)):
        if "atom" not in runs[n] and "atom" not in runs[n - 1] and runs[n - 1]["text"].endswith(" ") and runs[n]["text"].startswith(" "):
            runs[n] = text_run(runs[n]["text"][1:], runs[n]["marks"])
    return merge(runs)


def plain_text(markup: str) -> str:
    return "".join(r.get("text", "") for r in html_to_runs(markup))


# Icons

@lru_cache(maxsize=1)
def _icons() -> tuple[dict[str, str], dict[str, str]]:
    from . import icon_font

    by_name = {name: chr(code) for name, code in icon_font.codes().items()}
    return by_name, {char: name for name, char in by_name.items()}


ICON_NAME = re.compile(r":([a-z0-9]+(?:-[a-z0-9]+)*):")


# Runs -> Markdown

class Context:
    """Where inline text is written: `brk` is a line break, `line_start` escapes block markers at the start of each line,
    `cell` escapes pipes, `quote` escapes a line that would read as a quote caption."""

    def __init__(self, brk: str = "\\\n", line_start: bool = True, cell: bool = False, quote: bool = False):
        self.brk, self.line_start, self.cell, self.quote = brk, line_start, cell, quote


LINE_START = re.compile(r"^(#{1,6}(?=[ \t]|$)|>|[-+](?=[ \t-]|$)|:::|-- )")
ORDERED_START = re.compile(r"^(\d{1,9})([.)])(?=[ \t]|$)")


def escape_text(text: str, ctx: Context, at_line_start: bool) -> str:
    by_name, by_char = _icons()
    icon_colons = {m.start() for m in ICON_NAME.finditer(text) if m.group(1) in by_name}
    out = []
    n = len(text)
    for i, ch in enumerate(text):
        prev = text[i - 1] if i else ""
        nxt = text[i + 1] if i + 1 < n else ""
        if ch in by_char:
            out.append(f":{by_char[ch]}:")
        elif i in icon_colons or ch in "\\*`[]~^":
            out.append("\\" + ch)
        elif ch == "_" and not (prev.isalnum() and nxt.isalnum()):
            out.append("\\_")
        elif ch == "=" and (prev == "=" or nxt == "="):
            out.append("\\=" if nxt == "=" else "=")
        elif ch == "<" and (nxt.isalpha() or nxt in "/!"):
            out.append("\\<")
        elif ch == "|" and ctx.cell:
            out.append("\\|")
        else:
            out.append(ch)
    s = "".join(out)
    if at_line_start and ctx.line_start:
        s = _escape_line_start(s, ctx)
    return s


def _escaped_at(s: str, i: int) -> bool:
    k = i - 1
    count = 0
    while k >= 0 and s[k] == "\\":
        count += 1
        k -= 1
    return count % 2 == 1


def _escape_line_start(s: str, ctx: Context) -> str:
    m = ORDERED_START.match(s)
    if m:
        return m.group(1) + "\\" + s[len(m.group(1)):]
    m = LINE_START.match(s)
    if m:
        if m.group(1) == "-- " and not ctx.quote:
            return s
        return "\\" + s
    return s


def _code_span(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") or (text.startswith(" ") and text.endswith(" ") and text.strip(" ")) else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _link_dest(href: str) -> str:
    if re.search(r"[\s()<>]", href):
        return "<" + href.replace("<", "%3C").replace(">", "%3E") + ">"
    return href


def _opener(mark: tuple) -> str:
    if mark[0] in DELIMS:
        return DELIMS[mark[0]]
    if mark == ("color", "yellow"):
        return "=="
    return "["


def _closer(mark: tuple) -> str:
    if mark[0] in DELIMS:
        return DELIMS[mark[0]]
    if mark[0] == "color":
        return "==" if mark[1] == "yellow" else "]{." + mark[1] + "}"
    if mark[0] == "underline":
        return "]{.underline}"
    if mark[0] == "link":
        return "](" + _link_dest(mark[1]) + ")"
    return ""


def _autolink(runs: list[dict], i: int, mark: tuple) -> bool:
    """A link whose whole text is its address, with nothing else on it, is written <address>."""
    run = runs[i]
    return ("text" in run and run["marks"] == {mark} and run["text"] == mark[1] and re.match(r"^(https?://|mailto:)\S+$", mark[1]) is not None
            and (i + 1 >= len(runs) or mark not in runs[i + 1]["marks"]) and (i == 0 or mark not in runs[i - 1]["marks"]))


class Writer:
    """Writes runs as Markdown. `atom` writes one atom (endnote, wikilink, mention) and is given by the block writer."""

    def __init__(self, atom_writer):
        self.atom_writer = atom_writer

    def write(self, runs: list[dict], ctx: Context) -> str:
        runs = tidy(runs)
        out: list[str] = []
        stack: list[tuple] = []
        line_start = True

        def extent(mark, i):
            j = i
            while j < len(runs) and mark in runs[j]["marks"]:
                j += 1
            return j - i

        text_at = [-1]

        def emit(piece: str, text: bool = False):
            """Appends a piece; an `=` written next to another `=` is escaped so it never joins a highlight marker."""
            if not piece:
                return
            if piece.startswith("=") and out and out[-1].endswith("=") and not _escaped_at(out[-1], len(out[-1]) - 1):
                if text:
                    piece = "\\" + piece
                elif text_at[0] == len(out) - 1:
                    out[-1] = out[-1][:-1] + "\\="
            out.append(piece)
            if text:
                text_at[0] = len(out) - 1

        def close(mark):
            """A delimiter cannot close after a space, so trailing spaces move outside it."""
            if _edge_marks(mark) and out and text_at[0] == len(out) - 1:
                stripped = out[-1].rstrip(" \t")
                if stripped != out[-1] and not stripped.endswith("\\"):
                    space = out[-1][len(stripped):]
                    out[-1] = stripped
                    emit(_closer(mark))
                    emit(space, text=True)
                    return
            emit(_closer(mark))

        for i, run in enumerate(runs):
            needed = run["marks"]
            keep = 0
            while keep < len(stack) and stack[keep] in needed:
                keep += 1
            for mark in reversed(stack[keep:]):
                close(mark)
            del stack[keep:]
            opening = sorted((m for m in needed if m not in stack and m != ("code",)), key=lambda m: (-extent(m, i), _rank(m), str(m)))
            if any(m[0] == "link" for m in opening) and _autolink(runs, i, next(m for m in opening if m[0] == "link")):
                emit("<" + run["text"] + ">")
                line_start = False
                continue
            body = run.get("text", "")
            for mark in opening:
                if _edge_marks(mark) and "atom" not in run and ("code",) not in needed and body[:1] in (" ", "\t"):
                    lead = body[: len(body) - len(body.lstrip(" \t"))]
                    emit(lead, text=True)
                    body = body[len(lead):]
                emit(_opener(mark))
                stack.append(mark)
            if "atom" in run:
                if run["atom"] == "br":
                    emit(ctx.brk)
                    line_start = True
                else:
                    emit(self.atom_writer(run))
                    line_start = False
                continue
            if ("code",) in needed:
                code = _code_span(body)
                emit(code.replace("|", "\\|") if ctx.cell else code)
            else:
                text = escape_text(body, ctx, line_start and not opening)
                if i < len(runs) - 1 and text[-1:] in ("@", "$", "!") and not _escaped_at(text, len(text) - 1):
                    text = text[:-1] + "\\" + text[-1]
                if text.startswith(":") and not opening and i and runs[i - 1].get("atom") == "note":
                    text = body[0] + escape_text(body[1:], ctx, False) if body[0] in _icons()[1] else "\\" + text
                emit(text, text=True)
            line_start = False
        for mark in reversed(stack):
            close(mark)
        return "".join(out)


# Markdown -> runs

def _rule_of_three(opener: list, closer: list) -> bool:
    """CommonMark's rule: a run that can both open and close does not pair with one when their lengths add up to a multiple of three."""
    both = opener[4] or closer[3]
    total = opener[5] + closer[5]
    return bool(both and total % 3 == 0 and not (opener[5] % 3 == 0 and closer[5] % 3 == 0))


MARK_OF = {"*": {1: ("italic",), 2: ("bold",)}, "_": {1: ("italic",), 2: ("bold",)}, "~": {1: ("sub",), 2: ("strike",)},
           "^": {1: ("sup",)}, "=": {2: ("color", "yellow")}}


def _use(char: str, opener: int, closer: int) -> int:
    if char == "^":
        return 1
    if char == "=":
        return 2 if opener >= 2 and closer >= 2 else 0
    return 2 if opener >= 2 and closer >= 2 else 1


def _unescape(s: str) -> str:
    return re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", s)


def _find_close(s: str, start: int, open_ch: str = "[", close_ch: str = "]") -> int:
    """Index of the bracket closing the one at `start`, skipping escapes and code spans; -1 when there is none."""
    depth = 0
    i = start
    while i < len(s):
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "`":
            run = len(re.match(r"`+", s[i:]).group(0))
            end = s.find("`" * run, i + run)
            while end != -1 and (end + run < len(s) and s[end + run] == "`"):
                end = s.find("`" * run, end + run + 1)
            if end != -1:
                i = end + run
                continue
            i += run
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _first_unescaped(s: str, target: str, start: int = 0) -> int:
    i = start
    while i < len(s):
        if s[i] == "\\":
            i += 2
            continue
        if s.startswith(target, i):
            return i
        i += 1
    return -1


class Reader:
    """Reads inline Markdown into runs. `refs` names the endnote labels defined in the note; `atoms` builds the atoms."""

    def __init__(self, refs: set[str] | None = None, make_atom=None):
        self.refs = refs or set()
        self.make_atom = make_atom or (lambda name, /, **kw: atom(name, **kw))

    def read(self, s: str) -> list[dict]:
        return merge(self._flatten(self._nodes(s), frozenset()))

    def _nodes(self, s: str) -> list:
        by_name, _ = _icons()
        nodes: list = []
        text: list[str] = []
        i, n = 0, len(s)

        def flush():
            if text:
                nodes.append(("text", "".join(text)))
                text.clear()

        while i < n:
            ch = s[i]
            if ch == "\\" and i + 1 < n and s[i + 1] == "\n":
                flush()
                nodes.append(("atom", self.make_atom("br")))
                i += 2
                continue
            if ch == "\\" and i + 1 < n and s[i + 1] in PUNCT:
                text.append(s[i + 1])
                i += 2
                continue
            if ch == "\n":
                while text and text[-1] in (" ", "\t"):
                    text.pop()
                flush()
                nodes.append(("atom", self.make_atom("br")))
                i += 1
                continue
            if ch == "`":
                run = len(re.match(r"`+", s[i:]).group(0))
                m = re.compile(r"(?<!`)" + "`" * run + r"(?!`)").search(s, i + run)
                if m:
                    code = s[i + run:m.start()].replace("\n", " ")
                    if len(code) > 1 and code.startswith(" ") and code.endswith(" ") and code.strip(" "):
                        code = code[1:-1]
                    flush()
                    nodes.append(("runs", [text_run(code, {("code",)})]))
                    i = m.end()
                    continue
                text.append("`" * run)
                i += run
                continue
            if ch == "<":
                m = re.match(r"<br\s*/?>", s[i:], re.I)
                if m:
                    flush()
                    nodes.append(("atom", self.make_atom("br")))
                    i += m.end()
                    continue
                m = re.match(r"<((?:https?://|mailto:)[^\s<>]+)>", s[i:])
                if m:
                    flush()
                    nodes.append(("runs", [text_run(m.group(1), {("link", m.group(1))})]))
                    i += m.end()
                    continue
            if ch == "!" and s.startswith("![[", i):
                end = _first_unescaped(s, "]]", i + 3)
                if end != -1 and "\n" not in s[i + 3:end]:
                    flush()
                    nodes.append(("atom", self._wikilink(s[i + 3:end])))
                    i = end + 2
                    continue
            if ch == "[" and s.startswith("[[", i):
                end = _first_unescaped(s, "]]", i + 2)
                inner = s[i + 2:end] if end != -1 else ""
                if end != -1 and inner and "\n" not in inner and _first_unescaped(inner, "[") == -1 and _first_unescaped(inner, "]") == -1:
                    flush()
                    nodes.append(("atom", self._wikilink(inner)))
                    i = end + 2
                    continue
            if ch == "[" and s.startswith("[^", i):
                m = re.match(r"\[\^([^\]\s]+)\]", s[i:])
                if m and m.group(1) in self.refs:
                    flush()
                    nodes.append(("atom", self.make_atom("ref", label=m.group(1))))
                    i += m.end()
                    continue
            if ch in "@$" and s.startswith("[", i + 1):
                end = _first_unescaped(s, "]", i + 2)
                if end != -1 and "\n" not in s[i + 2:end] and s[i + 2:end].strip():
                    flush()
                    nodes.append(("atom", self._mention(ch, _unescape(s[i + 2:end]))))
                    i = end + 1
                    continue
            if ch == "[":
                end = _find_close(s, i)
                if end != -1:
                    inner = s[i + 1:end]
                    after = s[end + 1:]
                    m = re.match(r"\{\.([\w-]+)\}", after)
                    if m:
                        cls = m.group(1)
                        mark = ("underline",) if cls == "underline" else ("color", cls) if cls in COLORS else None
                        flush()
                        runs = self.read(inner)
                        nodes.append(("runs", [{**r, "marks": r["marks"] | {mark}} for r in runs] if mark else runs))
                        i = end + 1 + m.end()
                        continue
                    dest = self._link_dest(after)
                    if dest is not None:
                        href, length = dest
                        flush()
                        nodes.append(("runs", [{**r, "marks": r["marks"] | {("link", href)}} for r in self.read(inner)]))
                        i = end + 1 + length
                        continue
                text.append("[")
                i += 1
                continue
            if ch == ":":
                m = ICON_NAME.match(s, i)
                if m and m.group(1) in by_name:
                    text.append(by_name[m.group(1)])
                    i = m.end()
                    continue
            if ch in "*_~^=":
                run = len(re.match(re.escape(ch) + "+", s[i:]).group(0))
                prev = s[i - 1] if i else ""
                nxt = s[i + run] if i + run < n else ""
                can_open = nxt != "" and nxt not in WS
                can_close = prev != "" and prev not in WS
                if ch == "_":
                    can_open = can_open and not prev.isalnum()
                    can_close = can_close and not nxt.isalnum()
                if ch == "=" and run < 2:
                    can_open = can_close = False
                if can_open or can_close:
                    flush()
                    nodes.append(["delim", ch, run, can_open, can_close, run])
                    i += run
                    continue
                text.append(ch * run)
                i += run
                continue
            text.append(ch)
            i += 1
        flush()
        return self._emphasis(nodes)

    @staticmethod
    def _link_dest(after: str):
        m = re.match(r"\(\s*<([^<>\n]*)>(?:\s+\"(?:[^\"\\]|\\.)*\")?\s*\)", after) or re.match(r"\(\s*([^\s()]*)(?:\s+\"(?:[^\"\\]|\\.)*\")?\s*\)", after)
        if not m:
            return None
        return _unescape(m.group(1)), m.end()

    def _wikilink(self, inner: str) -> dict:
        target, alias = inner, ""
        bar = _first_unescaped(inner, "|")
        if bar != -1:
            target, alias = inner[:bar], inner[bar + 1:]
        hash_at = _first_unescaped(target, "#")
        heading = ""
        if hash_at != -1:
            target, heading = target[:hash_at], target[hash_at + 1:]
        return self.make_atom("wikilink", title=_unescape(target).strip(), heading=_unescape(heading).strip(), label=_unescape(alias))

    def _mention(self, trigger: str, label: str) -> dict:
        if trigger == "@":
            return self.make_atom("mention", kind="contact", label=label)
        m = re.match(r"^(.*),\s*(\d{4}-\d{2}-\d{2})$", label)
        if m:
            return self.make_atom("mention", kind="event", label=m.group(1).strip(), date=m.group(2))
        return self.make_atom("mention", kind="task", label=label)

    @staticmethod
    def _emphasis(nodes: list) -> list:
        stack: list[int] = []
        i = 0
        while i < len(nodes):
            node = nodes[i]
            if not (isinstance(node, list) and node[0] == "delim"):
                i += 1
                continue
            _, char, count, can_open, can_close, _ = node
            matched = False
            after_opener = i > 0 and isinstance(nodes[i - 1], list) and nodes[i - 1][0] == "delim"
            if can_close and not after_opener:
                k = len(stack) - 1
                while k >= 0 and (nodes[stack[k]][1] != char or _rule_of_three(nodes[stack[k]], node)):
                    k -= 1
                if k >= 0:
                    oi = stack[k]
                    opener = nodes[oi]
                    use = _use(char, opener[2], count)
                    if use and use in MARK_OF[char]:
                        span = ("span", MARK_OF[char][use], nodes[oi + 1:i])
                        nodes[oi + 1:i] = [span]
                        i = oi + 2
                        opener[2] -= use
                        node[2] -= use
                        del stack[k + 1:]
                        if opener[2] == 0:
                            nodes.pop(oi)
                            stack.pop(k)
                            i -= 1
                        if node[2] == 0:
                            nodes.pop(i)
                        matched = True
            if matched:
                continue
            if can_open and node[2]:
                stack.append(i)
            i += 1
        return nodes

    def _flatten(self, nodes: list, marks: frozenset) -> list[dict]:
        out: list[dict] = []
        for node in nodes:
            kind = node[0]
            if kind == "text":
                out.append(text_run(node[1], marks))
            elif kind == "delim":
                out.append(text_run(node[1] * node[2], marks))
            elif kind == "atom":
                out.append({**node[1], "marks": node[1].get("marks", frozenset()) | marks})
            elif kind == "runs":
                out += [{**r, "marks": r["marks"] | marks} for r in node[1]]
            elif kind == "span":
                out += self._flatten(node[2], marks | {node[1]})
        return out


# Runs -> editor HTML

def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def runs_to_html(runs: list[dict], atom_html) -> str:
    out: list[str] = []
    stack: list[tuple] = []
    runs = merge(runs)

    def extent(mark, i):
        j = i
        while j < len(runs) and mark in runs[j]["marks"]:
            j += 1
        return j - i

    def open_tag(mark):
        if mark[0] == "link":
            return f'<a href="{_attr(mark[1])}">'
        if mark[0] == "color":
            return f'<mark class="nb-hl-{mark[1]}">'
        return f"<{TAGS[mark[0]]}>"

    def close_tag(mark):
        return "</a>" if mark[0] == "link" else "</mark>" if mark[0] == "color" else f"</{TAGS[mark[0]]}>"

    for i, run in enumerate(runs):
        needed = run["marks"]
        keep = 0
        while keep < len(stack) and stack[keep] in needed:
            keep += 1
        for mark in reversed(stack[keep:]):
            out.append(close_tag(mark))
        del stack[keep:]
        for mark in sorted((m for m in needed if m not in stack), key=lambda m: (-extent(m, i), _rank(m), str(m))):
            out.append(open_tag(mark))
            stack.append(mark)
        if "atom" in run:
            out.append("<br>" if run["atom"] == "br" else atom_html(run))
        else:
            out.append(html.escape(run["text"], quote=False))
    for mark in reversed(stack):
        out.append(close_tag(mark))
    return "".join(out)


def json_attr(value) -> str:
    return _attr(json.dumps(value, ensure_ascii=False))
