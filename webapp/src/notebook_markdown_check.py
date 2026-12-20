"""Checks that notes survive Markdown: a note's blocks, written as Markdown and read back, must hold the same content.

`comparable` reduces a block list to what a reader sees and what Markdown keeps: ids, stored citation text and other values the
app works out again are left out, and the few shapes that have one Markdown form are made equal (an empty callout title is a
hidden one). Run by `tools/editor-bundle/check-library.mjs`, which passes the editor's own conversions to `main`.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from typing import Any

from . import notebook_markdown as md
from . import notebook_markdown_inline as inl
from . import notebook_markdown_names

CITE_MODES = {"confer": "cf.", "idem": "idem", "passim": "passim", "apud": "apud"}


class _Notes:
    """Endnotes in reading order, so a stored Ibid. or op. cit. is compared with what the order works out."""

    def __init__(self):
        self.last: str | None = None
        self.used: set[str] = set()
        self.recomputed = 0

    def key(self, attrs: dict) -> tuple:
        if attrs.get("data-cite"):
            spec = json.loads(attrs["data-cite"])
            refs = (spec.get("uid", ""), spec.get("secondary", ""))
            mode = spec.get("mode") or "auto"
            self._step(mode, refs)
            return ("cite", mode, refs, spec.get("page", "").strip(), attrs.get("data-note-comment", ""))
        kind = attrs.get("data-footnote-kind", "")
        if kind in md.CITE_KINDS:
            try:
                data = json.loads(attrs.get("data-footnote-data") or "{}")
            except ValueError:
                data = {}
            page = str(data.get("page") or "").strip()
            if kind == "apud":
                pair = data.get("citations") or {}
                refs = ((pair.get("original") or {}).get("uid", ""), (pair.get("secondary") or {}).get("uid", ""))
                self._step("apud", refs)
                return ("cite", "apud", refs, page, attrs.get("data-note-comment", ""))
            uid = (data.get("citation") or {}).get("uid", "")
            auto = "ibidem" if self.last == uid else "opere_citato" if uid in self.used else "page_citation"
            if kind in CITE_MODES:
                mode = CITE_MODES[kind]
            elif kind == "page_citation" and auto != "page_citation":
                mode = "full"
            else:
                mode = "auto"
            if kind in ("ibidem", "opere_citato") and kind != auto:
                self.recomputed += 1
            self.last = uid if kind in md.SINGLE_KINDS else None
            self.used.add(uid)
            return ("cite", mode, (uid, ""), page, attrs.get("data-note-comment", ""))
        self.last = None
        return ("note", _runs(attrs.get("data-note", ""), self))

    def _step(self, mode: str, refs: tuple) -> None:
        main = refs[0]
        if mode == "apud":
            self.used |= {r for r in refs if r}
            self.last = None
            return
        if mode == "auto":
            self.last = main
        else:
            self.last = main
        self.used.add(main)


def _runs(markup: str, notes: _Notes) -> tuple:
    runs = inl.tidy(inl.html_to_runs(markup))
    out: list[Any] = []
    for run in runs:
        marks = tuple(sorted("/".join(m) for m in run["marks"]))
        if "atom" not in run:
            out.append(("t", run["text"], marks))
        elif run["atom"] == "br":
            out.append(("br",))
        elif run["atom"] == "note":
            out.append(("note", notes.key(run["attrs"]), marks))
        elif run["atom"] == "wikilink":
            label = run["label"].strip()
            out.append(("link", run["uid"] or run["title"].casefold(), run.get("heading", ""), "" if label == run["title"] else label, marks))
        elif run["atom"] == "mention":
            kind, uid, label = run["kind"], run["uid"], run["label"].strip()
            if kind == "icon":
                char = inl._icons()[0].get(uid, "")
                out.append(("t", char, marks))
            elif kind in ("doc", "note"):
                out.append(("link", uid or label.casefold(), "", "", marks))
            else:
                out.append(("mention", kind, uid or label.casefold(), marks))
    merged: list[Any] = []
    for item in out:
        if item[0] == "t" and merged and merged[-1][0] == "t" and merged[-1][2] == item[2]:
            merged[-1] = ("t", merged[-1][1] + item[1], item[2])
        elif item[0] != "t" or item[1]:
            merged.append(item)
    cleaned: list[Any] = []
    for n, item in enumerate(merged):
        if item[0] == "t":
            text = re.sub(r"[ \t\n]+", " ", item[1])
            if n == 0 or merged[n - 1][0] == "br":
                text = text.lstrip(" ")
            if n == len(merged) - 1 or merged[n + 1][0] == "br":
                text = text.rstrip(" ")
            if not text:
                continue
            item = ("t", text, item[2])
        cleaned.append(item)
    while cleaned and cleaned[-1][0] == "br":
        cleaned.pop()
    return tuple(cleaned)


def _items(items: list, style: str, notes: _Notes) -> tuple:
    out = []
    for item in md._listify(items):
        checked = bool((item.get("meta") or {}).get("checked")) if style == "checklist" else None
        out.append((_runs(item.get("content", ""), notes), checked, _items(item.get("items"), style, notes)))
    return tuple(out)


def comparable(blocks: list[dict], notes: _Notes | None = None) -> list:
    notes = notes or _Notes()
    out: list = []
    for block in blocks or []:
        kind = block.get("type")
        data = block.get("data") or {}
        if kind == "checklist":
            kind, data = "list", {"style": "checklist", "items": [{"content": i.get("text", ""), "meta": {"checked": bool(i.get("checked"))}, "items": []} for i in data.get("items") or []]}
        if kind == "paragraph":
            runs = _runs(data.get("text", ""), notes)
            if runs:
                out.append(("p", runs))
        elif kind == "header":
            out.append(("h", max(1, min(5, int(data.get("level") or 2))), _runs(data.get("text", ""), notes)))
        elif kind == "list":
            style = data.get("style") or "unordered"
            out.append(("list", style, _items(data.get("items"), style, notes)))
        elif kind == "quote":
            out.append(("quote", data.get("color") or "blue", _runs(data.get("text", ""), notes), _runs(data.get("caption", ""), notes)))
        elif kind == "callout":
            title = () if data.get("hideTitle") else _runs(data.get("title", ""), notes)
            out.append(("callout", data.get("type") if data.get("type") in md.CALLOUT_TYPES else "note", title, _runs(data.get("message", ""), notes)))
        elif kind == "code":
            out.append(("code", data.get("language") or "plaintext", data.get("code", "")))
        elif kind == "delimiter":
            out.append(("hr", data.get("style") or "stars"))
        elif kind == "table":
            rows = [r for r in data.get("content") or [] if r]
            width = max((len(r) for r in rows), default=0)
            cells = tuple(tuple(_runs(c if isinstance(c, str) else "", notes) for c in r) + ((),) * (width - len(r)) for r in rows)
            align = data.get("align") or {}
            align = tuple(sorted((str(k), v) for k, v in align.items() if v)) if isinstance(align, dict) else ()
            widths = tuple(int(w or 0) for w in (data.get("colWidths") or [])[:width])
            headed = bool(data.get("withHeadings")) and bool(cells) and any(cells[0])
            out.append(("table", headed, cells, align, widths if any(widths) else ()))
        elif kind == "timeline":
            items = tuple((inl.plain_text(i.get("date") or "").strip(), _runs(i.get("title", ""), notes),
                           () if i.get("noDescription") else _runs(i.get("description", ""), notes)) for i in data.get("items") or [])
            out.append(("timeline", bool(data.get("showDates")), data.get("color") if data.get("color") in inl.COLORS else "", items))
        elif kind == "image":
            images = data.get("images") if isinstance(data.get("images"), list) else ([{"src": data["url"], "alt": ""}] if data.get("url") else [])
            columns = max(1, min(int(data.get("columns") or 1), len(images) or 1))
            out.append(("figure", tuple((i.get("src", ""), i.get("alt", "")) for i in images), columns, int(data.get("width") or 100),
                        _runs(data.get("caption", ""), notes), _runs(data.get("credit", ""), notes), bool(data.get("numbered"))))
        else:
            out.append(("unsupported", kind))
    return out


def differences(a: list, b: list) -> list[str]:
    """Short descriptions of where two comparable notes differ, block by block."""
    found = []
    for n in range(max(len(a), len(b))):
        x = a[n] if n < len(a) else None
        y = b[n] if n < len(b) else None
        if x != y:
            found.append(f"block {n + 1}: {repr(x)[:160]} -> {repr(y)[:160]}")
        if len(found) >= 3:
            break
    return found


def check_note(conn: sqlite3.Connection, names, blocks: list[dict], md_js: str | None = None, blocks_js: list | None = None) -> dict:
    from . import api_endnotes

    stored = _Notes()
    expected = comparable(blocks, stored)
    md_py = md.blocks_to_markdown(blocks, names)
    again = md.markdown_to_blocks(md_py, names, cite_notes=True)
    try:
        api_endnotes.resolve(conn, again)
    except api_endnotes.CiteError as exc:
        return {"ok": False, "problems": [f"citation: {exc}"], "markdown": md_py}
    problems = [f"server: {d}" for d in differences(expected, comparable(again))]
    if md.blocks_to_markdown(again, names) != md_py:
        problems.append("server: writing the note again changes its Markdown")
    if [b[0] for b in expected if b[0] == "unsupported"]:
        problems.append("holds blocks Markdown cannot hold: " + ", ".join(sorted({b[1] for b in expected if b[0] == "unsupported"})))
    if md_js is not None and md_js != md_py:
        line = next((i for i, (x, y) in enumerate(zip(md_js.split("\n"), md_py.split("\n"))) if x != y), min(md_js.count("\n"), md_py.count("\n")))
        problems.append(f"editor and server write different Markdown from line {line + 1}: {md_js.split(chr(10))[line][:120]!r} vs {md_py.split(chr(10))[line][:120]!r}")
    if blocks_js is not None:
        problems += [f"editor: {d}" for d in differences(expected, comparable(blocks_js))]
    notes = [f"{stored.recomputed} Ibid./op. cit. citation(s) no longer match their place and will be worked out again"] if stored.recomputed else []
    return {"ok": not problems, "problems": problems, "notes": notes, "markdown": md_py}


def prepare(source: str, folder: str) -> str:
    """A copy of the database in `folder`, brought up to the current schema. The source is only read."""
    from pathlib import Path

    from . import db

    target = Path(folder) / "curodav.sqlite"
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    src.backup(dst)
    src.close()
    dst.close()
    with db.connect(target):
        pass
    return str(target)


def main(argv: list[str]) -> int:
    """`prepare DB FOLDER` prints the path of a migrated copy; `names DB` prints the name lookups as JSON; `blocks DB` prints every
    note's blocks as read from its Markdown; `check DB FILE` checks the notes in FILE (JSON from check-library.mjs)."""
    command, path = argv[0], argv[1]
    if command == "prepare":
        sys.stdout.write(prepare(path, argv[2]) + "\n")
        return 0
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    names = notebook_markdown_names.from_db(conn)
    if command == "blocks":
        from . import db

        rows = conn.execute("SELECT uid, title FROM notebook_documents ORDER BY title").fetchall()
        json.dump([{"uid": r["uid"], "title": r["title"], "blocks": (db.get_notebook_document_content(conn, r["uid"], names) or {}).get("blocks", [])}
                   for r in rows], sys.stdout, ensure_ascii=False)
        return 0
    if command == "names":
        json.dump({"notes": names.notes, "entries": names.entries, "contacts": names.contacts, "tasks": names.tasks,
                   "events": names.events, "handles": names.handles}, sys.stdout, ensure_ascii=False)
        return 0
    with open(argv[2], encoding="utf-8") as fh:
        notes = json.load(fh)
    report = []
    for note in notes:
        result = check_note(conn, names, note["blocks"], note.get("markdown"), note.get("blocks_js"))
        report.append({"uid": note["uid"], "title": note["title"], **result})
    json.dump(report, sys.stdout, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
