"""The long text of a text with questions, written in a small part of Markdown: `#` to `###` headings, paragraphs (a blank line
between them), `-` or `*` and `1.` lists, `>` quotes, `**bold**`, `*italic*` (or `_italic_`) and `++underline++` or `[underline]{.underline}` (the note editor's way). A backslash
before a mark shows the mark itself. Anything else is plain text.

`blocks()` turns it into a list the question window draws as HTML (escaped by Jinja) and the worksheet PDF prints. No HTML is
ever produced here, so a text can hold nothing that runs or styles the page."""
from __future__ import annotations

import re

_HEADING = re.compile(r"^(#{1,3})\s+(.*)$")
_BULLET = re.compile(r"^[-*+]\s+(.*)$")
_NUMBER = re.compile(r"^(\d{1,3})[.)]\s+(.*)$")
_QUOTE = re.compile(r"^>\s?(.*)$")
_INLINE = re.compile(r"\*\*(?!\s)(.+?)(?<!\s)\*\*|__(?!\s)(.+?)(?<!\s)__|(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])|(?<![\w_])_(?![\s_])(.+?)(?<![\s_])_(?![\w_])|\+\+(?!\s)(.+?)(?<!\s)\+\+|\[([^\]]+)\]\{\.underline\}")
_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!<>|~])")
_HELD = re.compile("[\ue000-\ue07f]")


def runs(text: str) -> list[dict]:
    """A line as pieces of plain, bold, italic and underlined text: [{"text", "bold", "italic", "underline"}]."""
    out: list[dict] = []
    for r in _runs(_ESCAPED.sub(lambda m: chr(0xE000 + ord(m.group(1))), text)):
        r["text"] = _HELD.sub(lambda m: chr(ord(m.group()) - 0xE000), r["text"])
        out.append(r)
    return out


def _runs(text: str) -> list[dict]:
    out: list[dict] = []
    at = 0
    for m in _INLINE.finditer(text):
        if m.start() > at:
            out.append({"text": text[at:m.start()], "bold": False, "italic": False, "underline": False})
        bold, under = m.group(1) or m.group(2), m.group(5) or m.group(6)
        italic = m.group(3) or m.group(4)
        out.append({"text": bold or italic or under or "", "bold": bold is not None, "italic": italic is not None, "underline": under is not None})
        at = m.end()
    if at < len(text):
        out.append({"text": text[at:], "bold": False, "italic": False, "underline": False})
    return [r for r in out if r["text"]]


def plain(text: str) -> str:
    """The text without its marks, one line per block: for lists of questions and searching."""
    return "\n".join(b["plain"] for b in blocks(text))


def first_line(text: str) -> str:
    found = blocks(text)
    return found[0]["plain"] if found else ""


def blocks(text: str) -> list[dict]:
    """[{"kind": "heading"|"paragraph"|"quote"|"list", "level", "ordered", "runs" or "items", "plain"}]; a list's items each
    carry their own runs and plain text."""
    out: list[dict] = []
    para: list[str] = []
    quote: list[str] = []

    def flush() -> None:
        if para:
            line = " ".join(para)
            out.append({"kind": "paragraph", "runs": runs(line), "plain": _strip(line)})
            para.clear()
        if quote:
            line = " ".join(quote)
            out.append({"kind": "quote", "runs": runs(line), "plain": _strip(line)})
            quote.clear()

    for raw in (text or "").replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            flush()
            continue
        heading, bullet, number, q = _HEADING.match(line), _BULLET.match(line), _NUMBER.match(line), _QUOTE.match(line)
        if heading:
            flush()
            body = heading.group(2).strip()
            out.append({"kind": "heading", "level": len(heading.group(1)), "runs": runs(body), "plain": _strip(body)})
        elif bullet or number:
            flush()
            body = (bullet.group(1) if bullet else number.group(2)).strip()
            ordered = bool(number)
            last = out[-1] if out else None
            if not (last and last["kind"] == "list" and last["ordered"] == ordered):
                last = {"kind": "list", "ordered": ordered, "start": int(number.group(1)) if number else 1, "items": [], "plain": ""}
                out.append(last)
            last["items"].append({"runs": runs(body), "plain": _strip(body)})
            last["plain"] = "\n".join(i["plain"] for i in last["items"])
        elif q:
            if para:
                flush()
            quote.append(q.group(1).strip())
        else:
            if quote:
                flush()
            para.append(line)
    flush()
    return out


def _strip(line: str) -> str:
    return "".join(r["text"] for r in runs(line))
