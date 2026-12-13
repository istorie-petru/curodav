"""Edits to a note's Markdown for the API and MCP: text anchors and headings instead of block ids.

A note is a Markdown file with no ids in it (canon.md, notes as Markdown), so an edit names what it changes by text the
reader can see in `get_note`'s Markdown: an exact passage (`find`) or a heading (`heading`). Each operation works on the
whole Markdown in turn; `api_write.edit_note` reads the result back into blocks, the same way a hand edit of the file is read.

Endnotes: a fragment's own `[^x]: ...` definitions get labels no other endnote uses, so two edits never mix their notes; a
`[^n]` without a definition in the fragment points at the note's existing endnote n.
"""

from __future__ import annotations

import re
from typing import Any

from .notebook_markdown import DEFINITION, FENCE, HEADING

OPS = ("replace", "delete", "insert_before", "insert_after", "append", "replace_section", "delete_section")
MAX_OPS = 50
MAX_MARKDOWN = 100_000

_REF = re.compile(r"\[\^([^\]\s]+)\](?!:)")


class EditError(ValueError):
    """An edit that cannot be applied; `code` is conflict, not_found or invalid."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


# ---- Lines outside code fences ----

def _lines(text: str) -> list[tuple[int, str, bool]]:
    """(offset, line, in_fence) for every line of `text`; the offset is where the line starts."""
    out, pos, fence = [], 0, None
    for line in text.split("\n"):
        m = FENCE.match(line)
        inside = fence is not None
        if m and fence is None:
            fence, inside = m.group(1), True
        elif fence and re.match(r"^[ \t]{0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*$", line):
            fence = None
        out.append((pos, line, inside))
        pos += len(line) + 1
    return out


def _clean(title: str) -> str:
    return re.sub(r"\s+", " ", title.lstrip("#").strip()).casefold()


def _body_end(text: str) -> int:
    """Where the endnote definitions at the end of the note start (the length of the text when there are none)."""
    for pos, line, inside in _lines(text):
        if not inside and DEFINITION.match(line):
            return pos
    return len(text)


def _section(text: str, heading: Any) -> tuple[int, int, int]:
    """(start of the heading line, end of the heading line, end of its section) for the one heading named."""
    if not isinstance(heading, str) or not heading.strip():
        raise EditError("invalid", "heading must be the text of a heading in the note")
    wanted, level_given = _clean(heading), len(heading.strip()) - len(heading.strip().lstrip("#"))
    lines, end_of_body = _lines(text), _body_end(text)
    found = []
    for n, (pos, line, inside) in enumerate(lines):
        m = HEADING.match(line) if not inside and pos < end_of_body else None
        if m and _clean(m.group(2) or "") == wanted and (not level_given or len(m.group(1)) == level_given):
            found.append((n, len(m.group(1))))
    if not found:
        raise EditError("not_found", f"No heading {heading.strip()!r} in the note")
    if len(found) > 1:
        raise EditError("invalid", f"{len(found)} headings read {heading.strip()!r}; add its # marks to tell them apart")
    n, level = found[0]
    start, line_end = lines[n][0], lines[n][0] + len(lines[n][1])
    end = end_of_body
    for pos, line, inside in lines[n + 1:]:
        m = HEADING.match(line) if not inside else None
        if pos >= end_of_body:
            break
        if m and len(m.group(1)) <= level:
            end = pos
            break
    return start, line_end, end


def _find(text: str, find: Any, every: bool = False) -> list[int]:
    if not isinstance(find, str) or not find:
        raise EditError("invalid", "find must be text copied from the note's Markdown")
    hits, at = [], text.find(find)
    while at != -1:
        hits.append(at)
        at = text.find(find, at + len(find))
    if not hits:
        raise EditError("not_found", f"The note has no text {_short(find)}")
    if len(hits) > 1 and not every:
        raise EditError("invalid", f"{_short(find)} is in the note {len(hits)} times; give more of the text around it, or all: true")
    return hits


def _short(text: str) -> str:
    return repr(text if len(text) <= 60 else text[:57] + "...")


# ---- Fragments of new Markdown ----

def _fragment(markdown: Any, labels: set[str], allow_empty: bool = False) -> tuple[str, list[str]]:
    """The fragment's body with its own endnotes given fresh labels, and those endnotes' definition lines."""
    if not isinstance(markdown, str) or (not markdown.strip() and not allow_empty):
        raise EditError("invalid", "markdown must be non-empty text")
    if len(markdown) > MAX_MARKDOWN:
        raise EditError("invalid", "markdown is too long")
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    body, defs, renamed, fence = [], [], {}, None
    lines = markdown.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        m = FENCE.match(line)
        if m and fence is None:
            fence = m.group(1)
        elif fence and re.match(r"^[ \t]{0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*$", line):
            fence = None
        d = DEFINITION.match(line) if fence is None else None
        if not d:
            body.append(line)
            i += 1
            continue
        new = _fresh(labels)
        renamed[d.group(1)] = new
        defs.append(f"[^{new}]: {d.group(2)}")
        i += 1
        while i < len(lines) and re.match(r"^(?: {2,}|\t)\S", lines[i]):
            defs.append(lines[i])
            i += 1
    text = "\n".join(body)
    text = text.strip("\n") if not allow_empty else text.rstrip("\n") if defs else text
    if renamed:
        text = _REF.sub(lambda m: f"[^{renamed.get(m.group(1), m.group(1))}]", text)
    return text, defs


def _fresh(labels: set[str]) -> str:
    n = len(labels) + 1
    while str(n) in labels:
        n += 1
    labels.add(str(n))
    return str(n)


def _labels(text: str) -> set[str]:
    return {m.group(1) for _pos, line, inside in _lines(text) if not inside for m in [DEFINITION.match(line)] if m}


def _with_defs(text: str, defs: list[str]) -> str:
    if not defs:
        return text
    gap = "\n" if _body_end(text) < len(text.rstrip("\n")) else "\n\n"  # after the note's own endnotes, or a new list of them
    return text.rstrip("\n") + gap + "\n".join(defs) + "\n"


def _blocks_around(text: str, at: int, end: int, fragment: str) -> str:
    """`fragment` put in place of text[at:end] as blocks of its own: a blank line on each side."""
    before, after = text[:at].rstrip("\n"), text[end:].lstrip("\n")
    return (before + "\n\n" if before else "") + fragment.strip("\n") + ("\n\n" + after if after else "\n")


# ---- Applying operations ----

def apply(markdown: str, ops: Any) -> str:
    """The note's Markdown after every operation, in order. Raises EditError on the first one that cannot be applied."""
    if not isinstance(ops, list) or not ops:
        raise EditError("invalid", "ops must be a non-empty list")
    if len(ops) > MAX_OPS:
        raise EditError("invalid", f"at most {MAX_OPS} operations per edit")
    text = (markdown or "").replace("\r\n", "\n")
    for n, op in enumerate(ops, 1):
        kind = op.get("op") if isinstance(op, dict) else None
        if kind not in OPS:
            raise EditError("invalid", f"operation {n}: op must be one of {', '.join(OPS)}")
        try:
            text = _one(text, kind, op)
        except EditError as exc:
            raise EditError(exc.code, f"operation {n} ({kind}): {exc}") from None
    return text


def _one(text: str, kind: str, op: dict[str, Any]) -> str:
    labels = _labels(text)
    if kind in ("replace", "delete"):
        if "heading" in op:
            raise EditError("invalid", "a heading and what follows it is changed with replace_section or delete_section")
        hits = _find(text, op.get("find"), bool(op.get("all")))
        new, defs = ("", []) if kind == "delete" else _fragment(op.get("with", op.get("markdown")), labels, allow_empty=True)
        for at in reversed(hits):
            before, after = text[:at], text[at + len(op["find"]):]
            if not new and before.endswith("\n\n") and after.startswith("\n"):
                after = after.lstrip("\n")  # a removed paragraph leaves one blank line, not two
            text = before + new + after
        return _with_defs(text, defs)
    if kind in ("replace_section", "delete_section"):
        start, _line_end, end = _section(text, op.get("heading"))
        if kind == "delete_section":
            before, after = text[:start].rstrip("\n"), text[end:].lstrip("\n")
            return before + ("\n\n" if before and after else "") + after + ("\n" if before and not after else "")
        fragment, defs = _fragment(op.get("markdown"), labels)
        return _with_defs(_blocks_around(text, start, end, fragment), defs)
    fragment, defs = _fragment(op.get("markdown"), labels)
    if kind == "append":
        if op.get("heading"):
            _start, _line_end, end = _section(text, op["heading"])
        else:
            end = _body_end(text)
        return _with_defs(_blocks_around(text, end, end, fragment), defs)
    if op.get("heading") is not None and op.get("find") is not None:
        raise EditError("invalid", "give find or heading, not both")
    if op.get("heading") is not None:
        start, line_end, _end = _section(text, op["heading"])
        at = start if kind == "insert_before" else line_end
        return _with_defs(_blocks_around(text, at, at, fragment), defs)
    at = _find(text, op.get("find"))[0]
    at = at if kind == "insert_before" else at + len(op["find"])
    return _with_defs(text[:at] + fragment + text[at:], defs)
