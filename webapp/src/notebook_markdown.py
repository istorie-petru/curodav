"""Notes as Curodav Markdown: the editor's block list to and from Markdown text, plus the frontmatter of an exported note.

Every block and inline piece the editor holds is written, and reading the text back gives the same note (`check-library.mjs`
lists any note that does not). References are written by name: `[[Note]]`, `@[Contact]`, `$[Task]`, `[@handle, page]`; a
`notebook_markdown_names.Names` gives the names and reads them back. The editor bundle's `markdown.js` writes the same text.
Dialect: curodav-notes/documentation/plan-next-2026-11-26/curodav-markdown/.
"""

from __future__ import annotations

import json
import re

from . import notebook_markdown_inline as inl
from .notebook_markdown_names import Names

CALLOUT_TYPES = ("note", "tip", "warning", "danger", "important")
CALLOUT_ALIASES = {"info": "note", "abstract": "note", "summary": "note", "tldr": "note", "todo": "note", "example": "note",
                   "question": "note", "help": "note", "faq": "note", "hint": "tip", "success": "tip", "check": "tip", "done": "tip",
                   "caution": "warning", "attention": "warning", "failure": "danger", "fail": "danger", "missing": "danger",
                   "error": "danger", "bug": "danger"}
RULES = {"stars": "***", "line": "---", "dots": "___"}
CITE_KINDS = {"page_citation", "ibidem", "opere_citato", "confer", "apud", "passim", "idem"}
SINGLE_KINDS = {"page_citation", "confer", "idem", "passim", "ibidem", "opere_citato"}
MODE_OF_KIND = {"confer": "cf.", "idem": "idem", "passim": "passim", "apud": "apud"}
REF = r"[\w:.-]+?(?:@[\w-]+)?"
CITE = re.compile(r"^\[(?:(full|cf\.|idem|passim|apud)\s+)?@(" + REF + r")(?:\s+in\s+@(" + REF + r"))?(?:,\s*((?:[^\]\\]|\\.)*?))?\s*\](.*)$", re.S)
RESERVED = {"title", "type", "space", "template", "labels", "tags", "uid", "created", "updated", "journal", "week", "pinned"}

BLANK = re.compile(r"^[ \t]*$")
HEADING = re.compile(r"^(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
FENCE = re.compile(r"^(`{3,}|~{3,})[ \t]*([\w+#.-]*)[ \t]*$")
RULE = re.compile(r"^[ \t]{0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
LIST_ITEM = re.compile(r"^([ \t]*)([-*+]|\d{1,9}[.)])(?:[ \t]+(.*?)|)[ \t]*$")
TASK = re.compile(r"^\[([ xX])\](?:[ \t]+(.*)|)$")
TABLE_SEP = re.compile(r"^[ \t]*\|?[ \t]*:?-+:?[ \t]*(\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*$")
DIV_OPEN = re.compile(r"^:::[ \t]*(\w+)(.*)$")
DIV_CLOSE = re.compile(r"^:::[ \t]*$")
DEFINITION = re.compile(r"^\[\^([^\]\s]+)\]:[ \t]?(.*)$")
WIDTHS = re.compile(r"^\{widths=([\d, ]+)\}[ \t]*$")
IMAGE = re.compile(r"!\[((?:[^\]\\]|\\.)*)\]\((?:<([^<>\n]*)>|([^\s()]*))(?:[ \t]+\"((?:[^\"\\]|\\.)*)\")?\)(?:\{(\d{1,3})%\})?")
OBSIDIAN_IMAGE = re.compile(r"!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")


def _bool(value) -> bool:
    return value is True or value in ("true", "True", 1, "1")


def _listify(items: list) -> list[dict]:
    return [{"content": item, "meta": {}, "items": []} if isinstance(item, str) else item for item in items or []]


# Blocks -> Markdown

class _BlockWriter:
    def __init__(self, names: Names):
        self.names = names
        self.notes: list[str] = []
        self.last: str | None = None
        self.used: set[str] = set()
        self.previous: tuple | None = None
        self.inline = inl.Writer(self._atom)

    def text(self, markup: str, ctx: inl.Context) -> str:
        return self.inline.write(inl.html_to_runs(markup), ctx)

    # Atoms

    def _atom(self, run: dict) -> str:
        kind = run["atom"]
        if kind == "note":
            self.notes.append(self._definition(run["attrs"]))
            return f"[^{len(self.notes)}]"
        if kind == "wikilink":
            title = self.names.note_title(run["uid"], run["title"] or run["label"])
            label = run["label"] if run["label"].strip() != run["title"] else ""
            return _wikilink(title, run.get("heading", ""), label)
        if kind == "mention":
            m_kind, uid, text = run["kind"], run["uid"], run["label"].strip()
            if m_kind == "icon":
                return f":{uid}:" if uid else ""
            fallback = f"{text}, {run['date']}" if m_kind == "event" and run.get("date") else text
            label = _bracket_escape(self.names.label(m_kind, uid, fallback))
            if m_kind == "contact":
                return f"@[{label}]"
            if m_kind in ("task", "event"):
                return f"$[{label}]"
            return _wikilink(self.names.entry_term(uid, text), "", "")
        return ""

    def _definition(self, attrs: dict) -> str:
        kind = attrs.get("data-footnote-kind", "")
        comment = attrs.get("data-note-comment", "")
        if attrs.get("data-cite"):
            try:
                spec = json.loads(attrs["data-cite"])
            except ValueError:
                spec = {}
            mode = "" if spec.get("mode") in ("auto", None) else spec["mode"] + " "
            refs = f"@{self.names.handle(spec.get('uid', ''))}"
            if spec.get("secondary"):
                refs += f" in @{self.names.handle(spec['secondary'])}"
            return _cite(mode, refs, spec.get("page", ""), comment)
        if kind in CITE_KINDS:
            try:
                data = json.loads(attrs.get("data-footnote-data") or "{}")
            except ValueError:
                data = {}
            page = str(data.get("page") or "")
            if kind == "apud":
                pair = data.get("citations") or {}
                original, secondary = (pair.get("original") or {}).get("uid", ""), (pair.get("secondary") or {}).get("uid", "")
                self.used |= {u for u in (original, secondary) if u}
                self.last = None
                return _cite("apud ", f"@{self.names.handle(original)} in @{self.names.handle(secondary)}", page, comment)
            uid = (data.get("citation") or {}).get("uid", "")
            auto = "ibidem" if self.last == uid else "opere_citato" if uid in self.used else "page_citation"
            mode = MODE_OF_KIND.get(kind, "full" if kind == "page_citation" and auto != "page_citation" else "")
            self.last = uid if kind in SINGLE_KINDS else None
            self.used.add(uid)
            return _cite(mode + " " if mode else "", f"@{self.names.handle(uid)}", page, comment)
        self.last = None
        return self.inline.write(inl.html_to_runs(attrs.get("data-note", "")), inl.Context(brk="\\\n    ", line_start=False))

    # Blocks

    def block(self, block: dict) -> str:
        text = self._block(block)
        if block.get("type") not in ("list", "checklist") and text.strip(" \t\n"):
            self.previous = None
        return text

    def _block(self, block: dict) -> str:
        data = block.get("data") or {}
        kind = block.get("type")
        if kind == "checklist":
            kind, data = "list", {"style": "checklist", "items": [{"content": i.get("text", ""), "meta": {"checked": bool(i.get("checked"))}, "items": []} for i in data.get("items") or []]}
        if kind == "paragraph":
            return self.text(data.get("text", ""), inl.Context())
        if kind == "header":
            level = max(1, min(5, int(data.get("level") or 2)))
            text = self.text(data.get("text", ""), inl.Context(brk="<br>", line_start=False))
            return "#" * level + (" " + text if text else "")
        if kind == "list":
            style = data.get("style") or "unordered"
            alternate = self.previous == ("list", style, False)
            self.previous = ("list", style, alternate)
            return "\n".join(self._list(_listify(data.get("items")), style, 0, alternate))
        if kind == "quote":
            return self._quote(data)
        if kind == "callout":
            return self._callout(data)
        if kind == "code":
            code = data.get("code", "")
            longest = max((len(m) for m in re.findall(r"^[ \t]*(`{3,})", code, re.M)), default=0)
            fence = "`" * max(3, longest + 1)
            language = data.get("language") or ""
            return f"{fence}{'' if language == 'plaintext' else language}\n{code}\n{fence}"
        if kind == "delimiter":
            return RULES.get(data.get("style") or "stars", "***")
        if kind == "table":
            return self._table(data)
        if kind == "timeline":
            return self._timeline(data)
        if kind == "image":
            return self._figure(data)
        if data.get("text"):
            return self.text(data["text"], inl.Context())
        return ""

    def _list(self, items: list[dict], style: str, indent: int, alternate: bool = False) -> list[str]:
        """A list right after another of the same kind uses `+` or `1)`, so a reader does not join the two."""
        lines = []
        for number, item in enumerate(items, start=1):
            marker = (f"{number})" if alternate else f"{number}.") if style == "ordered" else ("+" if alternate else "-")
            box = ""
            if style == "checklist":
                box = "[x] " if (item.get("meta") or {}).get("checked") else "[ ] "
            pad = " " * (indent + len(marker) + 1)
            content = self.text(item.get("content", ""), inl.Context(brk="\\\n" + pad, line_start=not box))
            line = f"{' ' * indent}{marker} {box}{content}".rstrip(" \t")
            lines.append(line)
            children = _listify(item.get("items"))
            child_style = "checklist" if any("checked" in (c.get("meta") or {}) for c in children) else "unordered" if style == "checklist" else style
            lines += self._list(children, child_style, indent + len(marker) + 1)
        return lines

    def _quote(self, data: dict) -> str:
        color = data.get("color") or "blue"
        lines = [] if color == "blue" else [f"> [!quote|{color}]"]
        text = self.text(data.get("text", ""), inl.Context(brk="\\\n> ", quote=True))
        if text:
            lines.append("> " + text)
        caption = self.text(data.get("caption", ""), inl.Context(brk="<br>", line_start=False))
        if caption:
            lines.append("> -- " + caption)
        return "\n".join(lines) or ">"

    def _callout(self, data: dict) -> str:
        kind = data.get("type") if data.get("type") in CALLOUT_TYPES else "note"
        title = "" if data.get("hideTitle") else self.text(data.get("title", ""), inl.Context(brk="<br>", line_start=False))
        lines = [f"> [!{kind}]" + (" " + title if title else "")]
        message = self.text(data.get("message", ""), inl.Context(brk="\\\n> "))
        if message:
            lines.append("> " + message)
        return "\n".join(lines)

    def _table(self, data: dict) -> str:
        rows = [row for row in data.get("content") or [] if row]
        if not rows:
            return ""
        width = max(len(row) for row in rows)
        cells = [[self.text(cell if isinstance(cell, str) else "", inl.Context(brk="<br>", line_start=False, cell=True)) for cell in row] + [""] * (width - len(row)) for row in rows]
        headed = data.get("withHeadings") and any(cells[0])
        head = cells[0] if headed else [""] * width
        body = cells[1:] if headed else cells
        align = data.get("align") or {}
        sep = []
        for c in range(width):
            a = align.get(str(c), align.get(c, "")) if isinstance(align, dict) else ""
            sep.append({"left": ":---", "center": ":---:", "right": "---:"}.get(a, "---"))
        row = lambda r: "|" + "|".join(f" {c} " if c else " " for c in r) + "|"
        lines = [row(head), "|" + "|".join(sep) + "|"] + [row(r) for r in body]
        widths = [int(w or 0) for w in (data.get("colWidths") or [])][:width]
        if any(widths):
            lines.append("{widths=" + ",".join(str(w) for w in widths + [0] * (width - len(widths))) + "}")
        return "\n".join(lines)

    def _timeline(self, data: dict) -> str:
        head = "::: timeline" + (" dates" if data.get("showDates") else "") + (f" {data['color']}" if data.get("color") in inl.COLORS else "")
        lines = [head]
        for item in data.get("items") or []:
            date = inl.plain_text(item.get("date") or "").strip().replace(": ", "\\: ")
            if date.endswith(":"):
                date = date[:-1] + "\\:"
            title = self.text(item.get("title", ""), inl.Context(brk="<br>", line_start=False))
            if date:
                line = f"- {date}:" + (f" {title}" if title else "")
            else:
                line = f"- : {title}" if ":" in title else ("- " + title if title else "-")
            lines.append(line)
            desc = "" if item.get("noDescription") else self.text(item.get("description", ""), inl.Context(brk="\\\n  "))
            if desc:
                lines.append("  " + desc)
        lines.append(":::")
        return "\n".join(lines)

    def _figure(self, data: dict) -> str:
        images = data.get("images") if isinstance(data.get("images"), list) else ([{"src": data["url"], "alt": ""}] if data.get("url") else [])
        width = int(data.get("width") or 100)
        caption_runs = inl.html_to_runs(data.get("caption", ""))
        plain_caption = all("text" in r and not r["marks"] for r in caption_runs)
        caption_text = "".join(r.get("text", "") for r in caption_runs).strip()
        if len(images) == 1 and not inl.plain_text(data.get("credit", "")).strip() and not data.get("numbered") and plain_caption:
            return _image(images[0], caption_text) + (f"{{{width}%}}" if width != 100 else "")
        head = "::: figure" + (f" {width}%" if width != 100 else "") + (" numbered" if data.get("numbered") else "")
        columns = max(1, min(int(data.get("columns") or 1), len(images) or 1))
        lines = [head]
        for start in range(0, len(images), columns):
            lines.append(" ".join(_image(img, "") for img in images[start:start + columns]))
        caption = self.inline.write(caption_runs, inl.Context(quote=True))
        credit = self.text(data.get("credit", ""), inl.Context(brk="<br>", line_start=False))
        if caption or credit:
            lines.append("")
            if caption:
                lines.append(caption)
            if credit:
                lines.append("-- " + credit)
        lines.append(":::")
        return "\n".join(lines)


def _bracket_escape(text: str) -> str:
    return re.sub(r"([\\\[\]])", r"\\\1", text)


def _wikilink(title: str, heading: str, text: str) -> str:
    target = re.sub(r"([\\\[\]|#])", r"\\\1", title)
    if heading:
        target += "#" + re.sub(r"([\\\[\]|])", r"\\\1", heading)
    alias = text.strip()
    return f"[[{target}|{_bracket_escape(alias)}]]" if alias and alias != title else f"[[{target}]]"


def _cite(mode: str, refs: str, page: str, comment: str) -> str:
    page = re.sub(r"([\\\]])", r"\\\1", page.strip())
    return f"[{mode}{refs}" + (f", {page}" if page else "") + "]" + comment


def _image(image: dict, caption: str) -> str:
    src = image.get("src") or ""
    dest = f"<{src}>" if re.search(r"[\s()<>]", src) else src
    title = ' "' + caption.replace("\\", "\\\\").replace('"', '\\"') + '"' if caption else ""
    return f"![{_bracket_escape(image.get('alt') or '')}]({dest}{title})"


def blocks_to_markdown(blocks: list[dict], names: Names | None = None) -> str:
    """The note body as Markdown, endnote definitions last, numbered in reading order."""
    writer = _BlockWriter(names or Names())
    parts = []
    for block in blocks or []:
        text = writer.block(block)
        if text.strip(" \t\n"):
            parts.append(text)
    if writer.notes:
        parts.append("\n".join(f"[^{n}]: {text}".rstrip(" ") for n, text in enumerate(writer.notes, start=1)))
    return "\n\n".join(parts) + "\n" if parts else ""


# Markdown -> blocks

class _BlockReader:
    def __init__(self, names: Names, definitions: dict[str, str]):
        self.names = names
        self.definitions = definitions
        self.reader = inl.Reader(set(definitions), self._make_atom)
        self.count = 0

    def _make_atom(self, name: str, /, **kw) -> dict:
        return inl.atom(name, **kw)

    def html(self, text: str) -> str:
        return inl.runs_to_html(self.reader.read(text), self._atom_html)

    def _atom_html(self, run: dict) -> str:
        kind = run["atom"]
        if kind == "ref":
            return self._marker(self.definitions[run["label"]])
        if kind == "wikilink":
            target, uid, info = self.names.link_target(run["title"])
            text = run["label"] or run["title"]
            if target == "entry":
                return self._chip("entry", uid, text)
            attrs = {"class": "cdx-wikilink", "contenteditable": "false", "data-target-uid": uid, "data-target-title": run["title"],
                     "data-target-note-type": info.get("note_type", ""), "data-target-color": info.get("color", ""), "data-target-icon": info.get("icon", "")}
            if run.get("heading"):
                attrs["data-target-heading"] = run["heading"]
            return "<span " + " ".join(f'{k}="{inl._attr(v)}"' for k, v in attrs.items()) + ">" + inl.html.escape(text, quote=False) + "</span>"
        if kind == "mention":
            label = run["label"] + (f", {run['date']}" if run.get("date") else "")
            uid = self.names.find(run["kind"], label)
            if not uid and run["kind"] == "event":
                uid = self.names.find("task", label)
                if uid:
                    return self._chip("task", uid, label)
            return self._chip(run["kind"], uid, run["label"], run.get("date", ""))
        return ""

    @staticmethod
    def _chip(kind: str, uid: str, text: str, date: str = "") -> str:
        extra = f' data-date="{date}"' if date else ""
        return f'<data class="cdx-mention" data-kind="{kind}" value="{kind}:{inl._attr(uid)}"{extra} contenteditable="false">{inl.html.escape(text, quote=False)}</data>'

    def _marker(self, definition: str) -> str:
        self.count += 1
        ident = f'data-note-id="md-{self.count}"'
        cite = CITE.match(definition.strip())
        if cite:
            spec = {"mode": cite.group(1) or "auto", "uid": self.names.ref(cite.group(2)), "secondary": self.names.ref(cite.group(3)) if cite.group(3) else "",
                    "page": inl._unescape(cite.group(4) or "").strip()}
            comment = f' data-note-comment="{inl._attr(cite.group(5))}"' if cite.group(5) else ""
            return f'<sup class="cdx-footnote-ref" {ident} data-note="" data-cite="{inl.json_attr(spec)}"{comment}></sup>'
        body = inl.runs_to_html(self.reader.read(definition), lambda r: "" if r["atom"] == "ref" else self._atom_html(r))
        return f'<sup class="cdx-footnote-ref" {ident} data-note="{inl._attr(body)}"></sup>'

    # Block parsing

    def blocks(self, lines: list[str]) -> list[dict]:
        out: list[dict] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            if BLANK.match(line):
                i += 1
                continue
            for parse in (self._fence, self._div, self._heading, self._rule, self._quote, self._table, self._list, self._paragraph):
                result = parse(lines, i)
                if result:
                    found, i = result
                    out += found if isinstance(found, list) else [found] if found else []
                    break
        return out

    def _fence(self, lines, i):
        m = FENCE.match(lines[i])
        if not m:
            return None
        fence = m.group(1)
        code = []
        i += 1
        while i < len(lines) and not re.match(r"^[ \t]{0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*$", lines[i]):
            code.append(lines[i])
            i += 1
        return {"type": "code", "data": {"code": "\n".join(code), "language": m.group(2) or "plaintext"}}, i + 1

    def _div(self, lines, i):
        m = DIV_OPEN.match(lines[i])
        if not m:
            return None
        name, options = m.group(1).lower(), m.group(2).split()
        inner = []
        i += 1
        while i < len(lines) and not DIV_CLOSE.match(lines[i]):
            inner.append(lines[i])
            i += 1
        i += 1
        if name == "timeline":
            return self._timeline(inner, options), i
        if name == "figure":
            return self._figure_div(inner, options), i
        return self.blocks(inner), i

    def _heading(self, lines, i):
        m = HEADING.match(lines[i])
        if not m:
            return None
        return {"type": "header", "data": {"text": self.html(m.group(2) or ""), "level": min(5, len(m.group(1)))}}, i + 1

    def _rule(self, lines, i):
        if not RULE.match(lines[i]):
            return None
        char = lines[i].strip()[0]
        return {"type": "delimiter", "data": {"style": {"*": "stars", "-": "line", "_": "dots"}[char]}}, i + 1

    def _quote(self, lines, i):
        if not lines[i].lstrip(" ").startswith(">"):
            return None
        body = []
        while i < len(lines) and lines[i].lstrip(" ").startswith(">"):
            body.append(re.sub(r"^[ \t]*>[ \t]?", "", lines[i]))
            i += 1
        head = re.match(r"^\[!(\w+)(?:\|(\w+))?\][-+]?[ \t]*(.*)$", body[0])
        if head:
            kind = head.group(1).lower()
            rest = body[1:]
            if kind in ("quote", "cite"):
                color = head.group(2) if head.group(2) in inl.COLORS else "blue"
                return self._plain_quote(([head.group(3)] if head.group(3) else []) + rest, color), i
            kind = kind if kind in CALLOUT_TYPES else CALLOUT_ALIASES.get(kind, "note")
            title = head.group(3).strip(" \t")
            return {"type": "callout", "data": {"type": kind, "title": self.html(title), "message": self._joined(rest), "hideTitle": not title}}, i
        return self._plain_quote(body, "blue"), i

    def _joined(self, lines: list[str]) -> str:
        """Lines of one inline field; a blank line between paragraphs is kept as two line breaks."""
        lines = [line.strip(" \t") for line in lines]
        while lines and not lines[-1]:
            lines.pop()
        while lines and not lines[0]:
            lines.pop(0)
        return self.html("\n".join(lines))

    def _plain_quote(self, body: list[str], color: str) -> dict:
        caption = ""
        while body and BLANK.match(body[-1]):
            body = body[:-1]
        if body:
            m = re.match(r"^(?:--|—|―)[ \t]+(.*)$", body[-1])
            if m:
                caption = self.html(m.group(1))
                body = body[:-1]
        text = self._joined([line for line in body if not BLANK.match(line)])
        return {"type": "quote", "data": {"text": text, "caption": caption, "color": color}}

    def _table(self, lines, i):
        if "|" not in lines[i] or i + 1 >= len(lines) or not TABLE_SEP.match(lines[i + 1]) or "|" not in lines[i + 1]:
            return None
        head = _cells(lines[i])
        aligns = _cells(lines[i + 1])
        width = len(head)
        rows = []
        i += 2
        while i < len(lines) and "|" in lines[i] and not BLANK.match(lines[i]):
            cells = _cells(lines[i])
            rows.append((cells + [""] * width)[:width])
            i += 1
        data: dict = {}
        with_headings = any(c.strip() for c in head)
        content = ([head] if with_headings else []) + rows
        data["withHeadings"] = with_headings
        data["content"] = [[self.html(c) for c in row] for row in content]
        align = {}
        for c, spec in enumerate(aligns[:width]):
            spec = spec.strip()
            if spec.startswith(":") and spec.endswith(":"):
                align[str(c)] = "center"
            elif spec.startswith(":"):
                align[str(c)] = "left"
            elif spec.endswith(":"):
                align[str(c)] = "right"
        if align:
            data["align"] = align
        if i < len(lines):
            m = WIDTHS.match(lines[i])
            if m:
                widths = [int(w) for w in re.findall(r"\d+", m.group(1))][:width]
                data["colWidths"] = widths + [0] * (width - len(widths))
                i += 1
        if not data["content"]:
            data["content"] = [[""] * width]
        return {"type": "table", "data": data}, i

    def _list(self, lines, i):
        if not LIST_ITEM.match(lines[i]):
            return None
        items, i, style = self._items(lines, i, None)
        return {"type": "list", "data": {"style": style, "items": items}}, i

    def _items(self, lines, i, parent_indent):
        """Items at one level: same marker kind, the first item's indent. Returns (items, next line, style)."""
        first = LIST_ITEM.match(lines[i])
        indent = len(first.group(1).expandtabs(4))
        style = _style(first)
        bullet = first.group(2)[-1]
        items: list[dict] = []
        while i < len(lines):
            m = LIST_ITEM.match(lines[i])
            if BLANK.match(lines[i]):
                j = i
                while j < len(lines) and BLANK.match(lines[j]):
                    j += 1
                nxt = LIST_ITEM.match(lines[j]) if j < len(lines) else None
                if nxt and len(nxt.group(1).expandtabs(4)) >= indent and (len(nxt.group(1).expandtabs(4)) > indent or (_style(nxt) == style and nxt.group(2)[-1] == bullet)):
                    i = j
                    continue
                break
            if not m:
                lead = len(lines[i]) - len(lines[i].lstrip(" \t"))
                if items and lead > indent:
                    items[-1]["_lines"].append(lines[i].strip(" \t"))
                    i += 1
                    continue
                break
            d = len(m.group(1).expandtabs(4))
            if d < indent or (parent_indent is not None and d <= parent_indent):
                break
            if d > indent and items:
                children, i, _ = self._items(lines, i, indent)
                items[-1]["items"] += children
                continue
            if _style(m) != style or m.group(2)[-1] != bullet:
                break
            content = m.group(3) or ""
            meta: dict = {}
            if style == "checklist":
                box = TASK.match(content)
                meta = {"checked": box.group(1).lower() == "x"}
                content = box.group(2) or ""
            items.append({"_lines": [content], "meta": meta, "items": []})
            i += 1
        items = [{"content": self.html("\n".join(item["_lines"])), "meta": item["meta"], "items": item["items"]} for item in items]
        return items, i, style

    def _paragraph(self, lines, i):
        para = []
        while i < len(lines) and not BLANK.match(lines[i]):
            if para and (FENCE.match(lines[i]) or HEADING.match(lines[i]) or lines[i].lstrip(" ").startswith(">") or DIV_OPEN.match(lines[i])
                         or RULE.match(lines[i]) or LIST_ITEM.match(lines[i])):
                break
            para.append(lines[i].strip(" \t"))
            i += 1
        figure = self._figure_lines(para)
        if figure:
            return figure, i
        return {"type": "paragraph", "data": {"text": self.html("\n".join(para))}}, i

    # Figures and timelines

    def _image_rows(self, lines: list[str]):
        rows = []
        for line in lines:
            pieces, rest = [], line.strip()
            while rest:
                m = IMAGE.match(rest) or OBSIDIAN_IMAGE.match(rest)
                if not m:
                    return None
                pieces.append(m)
                rest = rest[m.end():].lstrip(" \t")
            rows.append(pieces)
        return rows

    @staticmethod
    def _image_data(m) -> dict:
        if m.re is OBSIDIAN_IMAGE:
            return {"src": m.group(1).strip(), "alt": ""}
        return {"src": inl._unescape(m.group(2) if m.group(2) is not None else m.group(3)), "alt": inl._unescape(m.group(1))}

    def _figure_lines(self, para: list[str]):
        rows = self._image_rows(para) if para else None
        if not rows or not rows[0]:
            return None
        images = [self._image_data(m) for row in rows for m in row]
        caption, width = "", 100
        if len(images) == 1 and rows[0][0].re is IMAGE:
            m = rows[0][0]
            caption = inl.html.escape(inl._unescape(m.group(4) or ""), quote=False)
            width = int(m.group(5)) if m.group(5) else 100
        return {"type": "image", "data": {"images": images, "columns": len(rows[0]), "width": width, "caption": caption, "credit": "", "numbered": False}}

    def _figure_div(self, inner: list[str], options: list[str]) -> dict:
        width = next((int(o[:-1]) for o in options if re.match(r"^\d{1,3}%$", o)), 100)
        numbered = "numbered" in options
        image_lines, i = [], 0
        while i < len(inner) and not BLANK.match(inner[i]):
            image_lines.append(inner[i])
            i += 1
        rows = self._image_rows(image_lines) or []
        images = [self._image_data(m) for row in rows for m in row]
        rest = [line for line in inner[i:]]
        credit = ""
        while rest and BLANK.match(rest[-1]):
            rest.pop()
        if rest:
            m = re.match(r"^--[ \t]+(.*)$", rest[-1].strip(" \t"))
            if m:
                credit = self.html(m.group(1))
                rest.pop()
        caption = self._joined(rest)
        return {"type": "image", "data": {"images": images, "columns": max(1, len(rows[0])) if rows else 1, "width": width,
                                          "caption": caption, "credit": credit, "numbered": numbered}}

    def _timeline(self, inner: list[str], options: list[str]) -> dict:
        items: list[dict] = []
        for line in inner:
            if BLANK.match(line):
                continue
            m = re.match(r"^-(?:[ \t]+(.*)|)$", line)
            if m and not line.startswith((" ", "\t")):
                date, title = _split_date(m.group(1) or "")
                items.append({"title": self.html(title), "date": inl._unescape(date), "_desc": []})
            elif items:
                items[-1]["_desc"].append(line.strip(" \t"))
        for item in items:
            desc = item.pop("_desc")
            item["description"] = self.html("\n".join(desc)) if desc else ""
            if not desc:
                item["noDescription"] = True
        color = next((o for o in options if o in inl.COLORS), "")
        return {"type": "timeline", "data": {"showDates": "dates" in options, "color": color,
                                             "items": items or [{"title": "", "date": "", "description": "", "noDescription": True}]}}


def _split_date(text: str) -> tuple[str, str]:
    if text.startswith(": ") or text == ":":
        return "", text[2:]
    i = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == ":" and (i + 1 == len(text) or text[i + 1] == " "):
            return text[:i].strip(), text[i + 2:]
        i += 1
    return "", text


def _cells(line: str) -> list[str]:
    inner = line.strip(" \t")
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|") and not inl._escaped_at(inner, len(inner) - 1):
        inner = inner[:-1]
    cells, current, i = [], [], 0
    while i < len(inner):
        if inner[i] == "\\" and i + 1 < len(inner):
            current.append("|" if inner[i + 1] == "|" else inner[i:i + 2])
            i += 2
            continue
        if inner[i] == "|":
            cells.append("".join(current).strip(" \t"))
            current = []
        else:
            current.append(inner[i])
        i += 1
    cells.append("".join(current).strip(" \t"))
    return cells


def _style(m) -> str:
    if TASK.match(m.group(3) or ""):
        return "checklist"
    return "ordered" if m.group(2)[0].isdigit() else "unordered"


def _definitions(lines: list[str]) -> tuple[list[str], dict[str, str]]:
    """Endnote definitions taken out of the body: `[^n]: text`, continued by indented lines."""
    body, notes = [], {}
    i, fence = 0, None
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
        text = [d.group(2)]
        i += 1
        while i < len(lines):
            if re.match(r"^(?: {2,}|\t)\S", lines[i]):
                text.append(lines[i].strip(" \t"))
                i += 1
            elif BLANK.match(lines[i]) and i + 1 < len(lines) and re.match(r"^(?: {2,}|\t)\S", lines[i + 1]):
                text.append("")
                i += 1
            else:
                break
        notes.setdefault(d.group(1), "\n".join(text).strip("\n"))
    return body, notes


def markdown_to_blocks(markdown: str, names: Names | None = None, cite_notes: bool = False) -> list[dict]:
    """Blocks from Markdown. A citation endnote (`[@handle, page]`) becomes a marker with `data-cite`, which `api_endnotes.resolve`
    fills with the generated citation; with `cite_notes` off it stays a plain note."""
    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    body, notes = _definitions(lines)
    if not cite_notes:
        notes = {k: _bracket_escape(v) if CITE.match(v.strip()) else v for k, v in notes.items()}
    return _BlockReader(names or Names(), notes).blocks(body)


# Frontmatter

def _scalar(value):
    value = value.strip()
    if value.startswith('"'):
        try:
            return json.loads(value)
        except ValueError:
            return value.strip('"')
    if value.startswith("[") and value.endswith("]"):
        return [_scalar(v) for v in _split_flow(value[1:-1]) if v.strip()]
    if value in ("true", "false"):
        return value == "true"
    return value.strip("'")


def _split_flow(text: str) -> list[str]:
    parts, current, quoted = [], [], False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        if ch == "," and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
    parts.append("".join(current))
    return parts


def split_frontmatter(text: str) -> tuple[dict, str]:
    text = text.lstrip("﻿")
    match = re.match(r"^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", text, flags=re.S)
    if not match:
        return {}, text
    meta: dict = {}
    key = None
    for raw in match.group(1).split("\n"):
        if re.match(r"^\s+-\s+", raw) and key:
            if not isinstance(meta.get(key), list):
                meta[key] = [meta[key]] if meta.get(key) else []
            meta[key].append(_scalar(raw.split("-", 1)[1]))
            continue
        pair = re.match(r"^([A-Za-z0-9_ .-]+):\s*(.*)$", raw)
        if pair:
            key = pair.group(1).strip()
            meta[key] = _scalar(pair.group(2)) if pair.group(2).strip() else ""
    return meta, text[match.end():]


def _yaml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return "[" + ", ".join(_yaml(v) for v in value) + "]"
    text = str(value)
    plain = re.fullmatch(r"[^\s\-?:,\[\]{}#&*!|>'\"%@`][^:#,\[\]{}]*", text) and not text.endswith(" ") and text not in ("true", "false", "null", "yes", "no", "~")
    return text if plain else json.dumps(text, ensure_ascii=False)


def note_to_markdown(doc: dict, blocks: list[dict], names: Names | None = None) -> str:
    """A note as a Markdown file: its metadata as frontmatter, then the body."""
    head: dict = {"title": doc["title"]}
    if doc.get("note_type"):
        head["type"] = doc["note_type"]
    if doc.get("space"):
        head["space"] = doc["space"]
    if doc.get("tags"):
        head["tags"] = list(doc["tags"])
    if doc.get("is_template"):
        head["template"] = True
    if doc.get("journal_week"):
        head["journal"] = doc["journal_week"]
    if doc.get("pinned"):
        head["pinned"] = True
    for key, field in (("created", "created_at"), ("updated", "updated_at")):
        if doc.get(field):
            head[key] = str(doc[field])[:10]
    for prop in doc.get("properties", []):
        value = prop["value"]
        try:
            parsed = json.loads(value) if isinstance(value, str) and value.startswith("[") else value
        except ValueError:
            parsed = value
        head[prop["key"]] = parsed
    front = "\n".join(f"{k}: {_yaml(v)}" for k, v in head.items())
    return f"---\n{front}\n---\n\n{blocks_to_markdown(blocks, names)}"


def parse_note(text: str, filename: str = "", names: Names | None = None) -> dict:
    """A note from a Markdown file: title, type, tags, template flag, journal week, other frontmatter as properties, and blocks."""
    meta, body = split_frontmatter(text)
    blocks = markdown_to_blocks(body, names)
    title = str(meta.get("title") or "").strip()
    if not title and blocks and blocks[0]["type"] == "header" and blocks[0]["data"]["level"] == 1:
        title = inl.plain_text(blocks.pop(0)["data"]["text"]).strip()
    if not title:
        title = re.sub(r"\.(md|markdown)$", "", filename.rsplit("/", 1)[-1], flags=re.I).strip() or "Untitled"
    tags = meta.get("tags", meta.get("labels", []))
    tags = tags if isinstance(tags, list) else [tags] if tags else []
    properties = [
        {"key": k, "value": json.dumps(v) if isinstance(v, list) else str(v)}
        for k, v in meta.items() if k.lower() not in RESERVED and v not in ("", None)
    ]
    return {
        "uid": str(meta.get("uid") or ""), "title": title, "note_type": str(meta.get("type") or ""),
        "is_template": 1 if _bool(meta.get("template")) else 0, "space": str(meta.get("space") or ""),
        "journal_week": str(meta.get("journal") or meta.get("week") or ""), "pinned": 1 if _bool(meta.get("pinned")) else 0,
        "tags": [str(x) for x in tags], "properties": properties, "blocks": blocks,
    }
