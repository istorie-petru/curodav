"""A note's stored blocks as clean HTML for reading and printing (the PDF export), with endnotes gathered at the end.

Inline markup is filtered to the tags the editor itself holds; anything else keeps its text and loses its tag.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

INLINE = {"b", "strong", "i", "em", "s", "strike", "del", "u", "code", "a", "br", "mark", "sub", "sup"}
COLORS = {"red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray"}
CALLOUTS = {"note": "Note", "tip": "Tip", "warning": "Warning", "danger": "Danger", "important": "Important"}
_SAFE_HREF = re.compile(r"^(https?:|mailto:|/|#)", re.I)


class _Inline(HTMLParser):
    """Rebuilds inline markup from the allowed tags only. An endnote marker becomes a numbered superscript and its text is kept."""

    def __init__(self, notes: list[str]):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.notes = notes
        self.open: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.skip:
            self.skip += 1 if tag == "sup" else 0
            return
        if tag == "sup" and "cdx-footnote-ref" in (a.get("class") or ""):
            self.notes.append(inline(html.unescape(a.get("data-note") or ""), []))
            n = len(self.notes)
            self.out.append(f'<sup class="nb-ref"><a href="#nb-note-{n}" id="nb-ref-{n}">{n}</a></sup>')
            self.skip = 1
            return
        if tag == "span" and "cdx-wikilink" in (a.get("class") or ""):
            title = a.get("data-target-title") or ""
            self.out.append(f'<span class="nb-wikilink" data-title="{html.escape(title, quote=True)}">' if title else '<span class="nb-wikilink">')
            self.open.append("span")
            return
        if tag not in INLINE:
            return
        if tag == "br":
            self.out.append("<br>")
            return
        if tag == "a":
            href = a.get("href") or ""
            self.out.append(f'<a href="{html.escape(href)}">' if _SAFE_HREF.match(href) else "<a>")
        else:
            self.out.append(f"<{tag}>")
        self.open.append(tag)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == "sup":
                self.skip -= 1
            return
        if tag in self.open:
            while self.open:
                last = self.open.pop()
                self.out.append(f"</{last}>")
                if last == tag:
                    break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data))

    def result(self) -> str:
        return "".join(self.out) + "".join(f"</{t}>" for t in reversed(self.open))


def inline(markup: str, notes: list[str]) -> str:
    parser = _Inline(notes)
    parser.feed(markup or "")
    parser.close()
    return parser.result()


def _list(items: list, style: str, notes: list[str]) -> str:
    tag = "ol" if style == "ordered" else "ul"
    cls = ' class="nb-checklist"' if style == "checklist" else ""
    rows = []
    for item in items or []:
        content = item if isinstance(item, str) else item.get("content", "")
        children = [] if isinstance(item, str) else item.get("items") or []
        box = ""
        if style == "checklist":
            done = isinstance(item, dict) and (item.get("meta") or {}).get("checked")
            box = f'<span class="nb-box{" is-done" if done else ""}" aria-hidden="true"></span>'
        rows.append(f"<li>{box}{inline(content, notes)}{_list(children, style, notes) if children else ''}</li>")
    return f"<{tag}{cls}>{''.join(rows)}</{tag}>"


def _table(data: dict, notes: list[str]) -> str:
    rows = [r for r in data.get("content") or [] if r]
    if not rows:
        return ""
    align = data.get("align") or {}
    out = []
    for r, row in enumerate(rows):
        tag = "th" if data.get("withHeadings") and r == 0 else "td"
        cells = []
        for c, cell in enumerate(row):
            side = (align.get(str(c)) or align.get(c)) if isinstance(align, dict) else (align[c] if isinstance(align, list) and c < len(align) else None)
            style = f' class="nb-align-{side}"' if side in ("left", "center", "right") else ""
            cells.append(f"<{tag}{style}>{inline(cell if isinstance(cell, str) else '', notes)}</{tag}>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    return '<div class="nb-table-wrap"><table class="nb-table">' + "".join(out) + "</table></div>"


def _figure(data: dict, notes: list[str]) -> str:
    from . import i18n, map_figures

    images = data.get("images") or ([{"src": data["url"], "alt": data.get("caption", "")}] if data.get("url") else [])
    if any(map_figures.is_old(str(i.get("src", ""))) for i in images):  # an Atlas map, removed with it (AT-22): one quiet line
        moved = f'<p class="nb-moved-map">{html.escape(i18n.gettext(map_figures.LINE))}</p>'
        images = [i for i in images if not map_figures.is_old(str(i.get("src", "")))]
        return moved + (_figure({**data, "images": images, "url": ""}, notes) if images else "")
    pics = "".join(f'<img src="{html.escape(i.get("src", ""))}" alt="{html.escape(re.sub(r"<[^>]+>", "", i.get("alt", "") or ""))}">'
                   for i in images if str(i.get("src", "")).startswith(("/", "data:image/", "https://", "http://")))
    caption = " ".join(t for t in (inline(data.get("caption", ""), notes), inline(data.get("credit", ""), notes)) if t)
    return f'<figure class="nb-figure">{pics}{f"<figcaption>{caption}</figcaption>" if caption else ""}</figure>' if pics else ""


def _timeline(data: dict, notes: list[str]) -> str:
    rows = []
    for item in data.get("items") or []:
        date = html.escape(item.get("date") or "")
        title = inline(item.get("title") or "", notes)
        text = "" if item.get("noDescription") else inline(item.get("description") or "", notes)
        if date or title or text:
            rows.append(f'<li><span class="nb-when">{date}</span><div><div class="nb-what">{title}</div>{f"<p>{text}</p>" if text else ""}</div></li>')
    return f'<ol class="nb-timeline">{"".join(rows)}</ol>' if rows else ""


def blocks_to_html(blocks: list[dict]) -> str:
    """The note body, then its endnotes as a numbered list."""
    notes: list[str] = []
    parts: list[str] = []
    for block in blocks or []:
        data = block.get("data") or {}
        kind = block.get("type")
        if kind == "paragraph":
            text = inline(data.get("text", ""), notes)
            parts.append(f"<p>{text}</p>" if text.strip() else "")
        elif kind == "header":
            level = max(1, min(5, int(data.get("level") or 2)))
            parts.append(f"<h{level + 1}>{inline(data.get('text', ''), notes)}</h{level + 1}>")
        elif kind == "list":
            parts.append(_list(data.get("items") or [], data.get("style", "unordered"), notes))
        elif kind == "checklist":
            parts.append(_list([{"content": i.get("text", ""), "meta": {"checked": i.get("checked")}} for i in data.get("items") or []], "checklist", notes))
        elif kind == "quote":
            color = data.get("color") if data.get("color") in COLORS else "blue"
            caption = inline(data.get("caption", ""), notes)
            parts.append(f'<blockquote class="nb-quote nb-{color}"><p>{inline(data.get("text", ""), notes)}</p>{f"<cite>{caption}</cite>" if caption else ""}</blockquote>')
        elif kind == "callout":
            kind_name = data.get("type") if data.get("type") in CALLOUTS else "note"
            title = inline(data.get("title", ""), notes) or CALLOUTS[kind_name]
            head = "" if data.get("hideTitle") else f'<div class="nb-callout-title">{title}</div>'
            parts.append(f'<aside class="nb-callout nb-callout-{kind_name}">{head}<div>{inline(data.get("message", ""), notes)}</div></aside>')
        elif kind == "code":
            parts.append(f'<pre class="nb-code"><code>{html.escape(data.get("code", ""))}</code></pre>')
        elif kind == "delimiter":
            parts.append(f'<hr class="nb-rule nb-rule-{data.get("style") if data.get("style") in ("stars", "dots", "line") else "stars"}">')
        elif kind == "table":
            parts.append(_table(data, notes))
        elif kind == "image":
            parts.append(_figure(data, notes))
        elif kind == "timeline":
            parts.append(_timeline(data, notes))
    body = "\n".join(p for p in parts if p)
    if notes:
        items = "".join(f'<li id="nb-note-{n}">{text} <a href="#nb-ref-{n}" class="nb-back" aria-label="Back to the text">↩</a></li>' for n, text in enumerate(notes, start=1))
        body += f'\n<section class="nb-endnotes"><h2>Notes</h2><ol>{items}</ol></section>'
    return body
