"""sources.bib, the file Notebook Sources live in: writing a source as a BibLaTeX entry and reading entries back, also ones that
Zotero, JabRef or a hand edit wrote. Nothing here touches the database; src/sources.py does.

An entry's key is the source's handle. Two fields of Curodav's own keep what BibLaTeX has no word for: `curodavid` (the source's
id, so a renamed key is the same source) and `plackid` (the Plack entry of the owned book). `curodavtype` keeps a type BibLaTeX
writes the same as another (a manga is a @book). Unknown fields are kept as they are, in the source's `extra`.
canon: 6.4 Sources
"""

from __future__ import annotations

import re
from typing import Any

# Curodav type -> BibLaTeX entry type; reading back, the first Curodav type of an entry type wins unless curodavtype says otherwise.
TYPES = {"book": "book", "manga": "book", "article-journal": "article", "chapter": "incollection", "conference-paper": "inproceedings",
         "thesis": "thesis", "report": "report", "webpage": "online", "film": "movie", "tv": "video", "anime": "video", "game": "software",
         "other": "misc"}
_FROM_BIB = {"book": "book", "mvbook": "book", "inbook": "chapter", "bookinbook": "chapter", "incollection": "chapter", "article": "article-journal",
             "inproceedings": "conference-paper", "proceedings": "book", "thesis": "thesis", "phdthesis": "thesis", "mastersthesis": "thesis",
             "report": "report", "techreport": "report", "online": "webpage", "www": "webpage", "electronic": "webpage", "movie": "film",
             "video": "tv", "software": "game", "misc": "other"}
# Curodav field -> BibLaTeX field (container_title, authors, editors, year and keywords are written on their own).
FIELDS = (("subtitle", "subtitle"), ("edition", "edition"), ("series", "series"), ("volume", "volume"), ("issue", "number"),
          ("pages", "pages"), ("publisher", "publisher"), ("place", "location"), ("isbn", "isbn"), ("issn", "issn"), ("doi", "doi"),
          ("url", "url"), ("accessed", "urldate"), ("institution", "institution"), ("degree", "type"), ("note", "note"), ("language", "langid"))
_READ_ALSO = {"address": "place", "school": "institution", "year": "year", "date": "year", "journal": "container_title",
              "journaltitle": "container_title", "booktitle": "container_title", "maintitle": "container_title"}
_OWN = ("curodavid", "plackid", "curodavtype")
_ESCAPE = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
           "~": r"\textasciitilde{}", "^": r"\^{}"}
_UNESCAPE = [(r"\textbackslash{}", "\\"), (r"\textasciitilde{}", "~"), (r"\^{}", "^"), (r"\{", "{"), (r"\}", "}"), (r"\&", "&"),
             (r"\%", "%"), (r"\$", "$"), (r"\#", "#"), (r"\_", "_")]
HEADER = ("% Curodav Sources: the works your notes cite. Curodav keeps this file; you may edit it here or in Zotero or JabRef.\n"
          "% The key of an entry is the handle notes cite it by: [@key, page].\n")


def tex(text: Any) -> str:
    return "".join(_ESCAPE.get(ch, ch) for ch in str(text or "").strip())


def untex(text: str) -> str:
    """A field's value as plain text: escapes undone, grouping braces dropped, runs of white space made one space."""
    out = text
    for escaped, plain in _UNESCAPE:
        out = out.replace(escaped, "\x00" + str(ord(plain)) + "\x00")
    out = out.replace("{", "").replace("}", "")
    out = re.sub(r"\x00(\d+)\x00", lambda m: chr(int(m.group(1))), out)
    return re.sub(r"\s+", " ", out).strip()


def names(people: list[dict[str, Any]]) -> str:
    return " and ".join(tex(", ".join(x for x in (p.get("family") or "", p.get("given") or "") if x)) for p in people
                        if p.get("family") or p.get("given"))


def parse_names(text: str) -> list[dict[str, str]]:
    """`Family, Given and Given Family` as [{family, given}]; a name in braces (an organisation) is one family name."""
    people = []
    for part in re.split(r"\s+and\s+", text.strip()) if text.strip() else []:
        whole = part.strip()
        if whole.startswith("{") and whole.endswith("}") and "," not in whole:
            people.append({"family": untex(whole), "given": ""})
            continue
        plain = untex(whole)
        if "," in plain:
            family, _, given = plain.partition(",")
            people.append({"family": family.strip(), "given": given.strip()})
        elif " " in plain:
            given, _, family = plain.rpartition(" ")
            people.append({"family": family.strip(), "given": given.strip()})
        elif plain:
            people.append({"family": plain, "given": ""})
    return people


def entry(key: str, source: dict[str, Any]) -> str:
    """One source as a BibLaTeX entry keyed by its handle."""
    kind = TYPES.get(source.get("type") or "", "misc")
    lines = [f"@{kind}{{{key},"]
    if source.get("authors"):
        lines.append(f"  author = {{{names(source['authors'])}}},")
    if source.get("editors"):
        lines.append(f"  editor = {{{tex(source['editors'])}}},")
    lines.append(f"  title = {{{tex(source.get('title'))}}},")
    if source.get("container_title"):
        field = "journaltitle" if kind == "article" else "booktitle" if kind in ("incollection", "inproceedings") else "maintitle"
        lines.append(f"  {field} = {{{tex(source['container_title'])}}},")
    if source.get("year"):
        lines.append(f"  date = {{{tex(source['year'])}}},")
    for name, bib_name in FIELDS:
        if source.get(name):
            lines.append(f"  {bib_name} = {{{tex(source[name])}}},")
    if source.get("keywords"):
        lines.append(f"  keywords = {{{tex(', '.join(source['keywords']))}}},")
    for bib_name, value in sorted((source.get("extra") or {}).items()):
        lines.append(f"  {bib_name} = {{{value}}},")
    if source.get("type") and _FROM_BIB.get(kind) != source["type"]:
        lines.append(f"  curodavtype = {{{source['type']}}},")
    if source.get("uid"):
        lines.append(f"  curodavid = {{{source['uid']}{'@' + source['edition_uid'] if source.get('edition_uid') else ''}}},")
    if source.get("plack_uid"):
        lines.append(f"  plackid = {{{source['plack_uid']}{'@' + source['plack_edition'] if source.get('plack_edition') else ''}}},")
    lines.append("}")
    return "\n".join(lines)


def render(sources: list[tuple[str, dict[str, Any]]]) -> str:
    return HEADER + "".join("\n" + entry(key, s) + "\n" for key, s in sources)


# ---- reading

class BibError(ValueError):
    """A file that cannot be read as BibLaTeX, with where it went wrong."""


def _value(text: str, i: int) -> tuple[str, int]:
    """The raw value starting at text[i] ({...}, "..." or a bare word, joined by #), and where it ends."""
    parts = []
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            raise BibError("a field has no value")
        if text[i] == "{":
            depth, j = 0, i
            while j < len(text):
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "{":
                    depth += 1
                elif text[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if depth:
                raise BibError("a brace is never closed")
            parts.append(text[i + 1:j])
            i = j + 1
        elif text[i] == '"':
            j, depth = i + 1, 0
            while j < len(text) and not (text[j] == '"' and depth == 0 and text[j - 1] != "\\"):
                depth += 1 if text[j] == "{" else -1 if text[j] == "}" else 0
                j += 1
            if j >= len(text):
                raise BibError("a quote is never closed")
            parts.append(text[i + 1:j])
            i = j + 1
        else:
            m = re.compile(r"[A-Za-z0-9_.:-]+").match(text, i)
            if not m:
                raise BibError("a field value cannot be read")
            parts.append(m.group(0))
            i = m.end()
        while i < len(text) and text[i].isspace():
            i += 1
        if i < len(text) and text[i] == "#":
            i += 1
            continue
        return "".join(parts), i


def parse(text: str) -> list[dict[str, Any]]:
    """Every entry as {key, type, fields: {name: raw value}}, in file order; @comment, @string and @preamble are skipped."""
    out, i = [], 0
    while True:
        at = text.find("@", i)
        if at < 0:
            return out
        m = re.compile(r"@\s*([A-Za-z]+)\s*([{(])").match(text, at)
        if not m:
            i = at + 1
            continue
        kind, i = m.group(1).lower(), m.end()
        closer = "}" if m.group(2) == "{" else ")"
        if kind in ("comment", "string", "preamble"):
            depth, j = 1, i
            while j < len(text) and depth:
                depth += 1 if text[j] == m.group(2) else -1 if text[j] == closer else 0
                j += 1
            i = j
            continue
        km = re.compile(r"\s*([^,\s{}()]+)\s*,").match(text, i)
        if not km:
            raise BibError(f"an @{kind} entry has no key")
        key, i = km.group(1), km.end()
        fields: dict[str, str] = {}
        while True:
            while i < len(text) and (text[i].isspace() or text[i] == ","):
                i += 1
            if i >= len(text):
                raise BibError(f"the entry {key} is never closed")
            if text[i] == closer:
                i += 1
                break
            fm = re.compile(r"([A-Za-z][A-Za-z0-9_+-]*)\s*=").match(text, i)
            if not fm:
                raise BibError(f"the entry {key} has a field that cannot be read")
            value, i = _value(text, fm.end())
            fields[fm.group(1).lower()] = value
        out.append({"key": key, "type": kind, "fields": fields})


def to_source(item: dict[str, Any]) -> dict[str, Any]:
    """A parsed entry as a source: {handle, uid, edition_uid, plack_uid, plack_edition, type, title, authors, ..., extra}."""
    raw = dict(item["fields"])
    known = {bib: name for name, bib in FIELDS}
    source: dict[str, Any] = {"handle": item["key"], "type": untex(raw.pop("curodavtype", "")) or _FROM_BIB.get(item["type"], "other"),
                              "authors": parse_names(raw.pop("author", "")), "editors": untex(raw.pop("editor", "")),
                              "title": untex(raw.pop("title", ""))}
    uid, _, edition = untex(raw.pop("curodavid", "")).partition("@")
    plack, _, plack_edition = untex(raw.pop("plackid", "")).partition("@")
    source.update(uid=uid, edition_uid=edition, plack_uid=plack, plack_edition=plack_edition)
    words = untex(raw.pop("keywords", ""))
    source["keywords"] = [w.strip() for w in re.split(r"[,;]", words) if w.strip()]
    extra = {}
    for name, value in raw.items():
        if name in known:
            source[known[name]] = untex(value)
        elif name in _READ_ALSO:
            target = _READ_ALSO[name]
            if not source.get(target):
                source[target] = untex(value)
        else:
            extra[name] = value
    if extra:
        source["extra"] = extra
    return source
