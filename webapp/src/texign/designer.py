"""Documents made in the designer (features/texign.md, István 2026-12-10): a document is a stack of modules kept as one file,
`<name>.document.json`, in C: > α > Documents. Each module is a part of the printed document: a cover, the title, contents, notes,
a map, a picture, a table, exercises and their answers, a glossary, the bibliography, a colophon, plain text, an appendix or a
page break. The designer shows it as paper (preview), and Texign prints it (latex, built in the background by jobs.py).
"""

from __future__ import annotations

import base64
import html
import io
import json
import re
import sqlite3
from datetime import date
from html.parser import HTMLParser
from pathlib import PurePosixPath

from .. import db, explorer_files, i18n, map_figures, notebook_latex, notebook_markdown
from ..db import notebook as db_notebook
from . import building, cover_rules, pages, questions, settings, sources, themes
from . import notes_copy
from . import parts as made

SUFFIX = ".document.json"
FOLDER = "Collections/Notes/Documents"  # α > Documents (α > Documents before 2026-12-17)
VERSION = 1
MAX_BYTES = 1_000_000
MAX_MODULES = 200
PICTURES = (".png", ".jpg", ".jpeg")

# type: (label, icon, what it is)
MODULES = {
    "cover": (i18n.N_("Cover"), "book-image", i18n.N_("A full first page with the title, author and cover details")),
    "title": (i18n.N_("Title"), "heading", i18n.N_("The title, subtitle, author and date at the top")),
    "contents": (i18n.N_("Contents"), "list", i18n.N_("The table of contents")),
    "chapters": (i18n.N_("Chapters from tags"), "library-big", i18n.N_("One chapter per tag, its notes as sections, with key terms and a self-check")),
    "text": (i18n.N_("Text"), "align-left", i18n.N_("A heading and text written here, in Markdown")),
    # a note is copied in as text, never linked (István 2026-12-17): "notes" is only the Add a part tile and what older files held
    "notes": (i18n.N_("From a note"), "notebook", i18n.N_("A note's text copied into the document, to change here as you like")),
    "map": (i18n.N_("Map"), "map", i18n.N_("A map from Atlas, which moved to Cphy: one line in older documents")),
    "picture": (i18n.N_("Picture"), "image", i18n.N_("A picture from Files, with a caption")),
    "table": (i18n.N_("Table"), "table", i18n.N_("A table typed here")),
    "exercises": (i18n.N_("Exercises"), "pencil", i18n.N_("Questions with room to answer")),
    "question": (i18n.N_("Question"), "pen-line", i18n.N_("One question with room to answer: choice, true or false, matching, fill in, short or long")),
    "answers": (i18n.N_("Answer key"), "check-square", i18n.N_("The answers to every exercise above")),
    "grid": (i18n.N_("Answer grid"), "grid-3x3", i18n.N_("A sheet of its own where pupils only mark the letter of each answer, for the exercises above")),
    "glossary": (i18n.N_("Glossary"), "book-open", i18n.N_("The entries of the notes in this document, with their definitions")),
    "bibliography": (i18n.N_("Bibliography"), "library", i18n.N_("The works cited, and the sources of the maps")),
    "appendix": (i18n.N_("Appendix"), "paperclip", i18n.N_("Notes printed after the main text, lettered A, B, C")),
    "colophon": (i18n.N_("Last page"), "info", i18n.N_("A last page with the cover details")),
    "pagebreak": (i18n.N_("Page break"), "scissors", i18n.N_("The next part starts on a new page")),
    "quote": (i18n.N_("Quote or source"), "quote", i18n.N_("A quotation or a primary source, with its author and reference")),
    "wordbank": (i18n.N_("Word bank"), "type", i18n.N_("A box of words to choose from")),
    "divider": (i18n.N_("Divider"), "minus", i18n.N_("A line, dots or some space between parts")),
    "section": (i18n.N_("Section"), "square", i18n.N_("A box that holds other parts: a title, points, a frame")),
    "columns": (i18n.N_("Columns"), "columns", i18n.N_("Parts side by side, or text flowing over two or more columns")),
    "bank": (i18n.N_("Questions from the bank"), "shuffle", i18n.N_("Questions of one type drawn from the question bank, different in every variant")),
    **made.MODULES,
}
# Blocks inside blocks (István 2026-12-12): a section holds parts; columns hold one list of parts per column. Three levels at most.
CONTAINERS = ("section", "columns")
INSIDE = ("text", "notes", "map", "picture", "table", "question", "bank", "quote", "wordbank", "divider", "section", "columns", "pagebreak", *made.MODULES)
TEACHING_ONLY = ("bank",)  # offered only while the question bank is (it is retired since 2026-12-17: bank_on)


def bank_on() -> bool:
    """The question bank is retired (István 2026-12-17) until it comes back as an app of its own: no bank parts, no exams from the
    bank, no bank keywords or self-check questions. Documents that drew on it were written out as plain worksheets (teaching_docs)."""
    return False
# Every part's own layout (2026-12-12): its width and alignment, the space around it, and on which print it shows.
LAYOUT = {"width": ("full", "three", "half", "third"), "align": ("left", "center", "right"), "space": ("normal", "tight", "loose"), "show": ("both", "sheet", "answers")}
WIDTH_FRACTION = {"three": "0.75", "half": "0.5", "third": "0.33"}
NO_LAYOUT = ("cover", "contents", "colophon", "pagebreak", "grid", "title", "section", "columns", "bibliography", "glossary", "chapters")
DIVIDERS = ("line", "dots", "stars", "space")
MAX_DEPTH = 3
NUMBERING = ("none", "roman", "arabic", "letter", "auto")  # "auto": as the worksheet's Section numbers
FRAMES = ("none", "line", "filled")
BOX_COLORS = {"gray": "6B7280", "green": "15803D", "blue": "1D4ED8", "teal": "0F766E", "purple": "7E22CE", "red": "B91C1C", "orange": "C2410C",
              "yellow": "A16207", "accent": ""}
WIDTHS = {"1:1": (1, 1), "2:1": (2, 1), "1:2": (1, 2), "3:1": (3, 1), "1:3": (1, 3), "1:1:1": (1, 1, 1), "2:1:1": (2, 1, 1), "1:2:1": (1, 2, 1),
          "1:1:1:1": (1, 1, 1, 1)}
GAPS = {"narrow": "4mm", "normal": "7mm", "wide": "11mm"}
COL_ALIGN = ("top", "middle", "bottom")


# Styles (István 2026-12-12): a style sets the conventional parts of a document in one go (title, contents, chapter openings,
# bibliography, heading face, boxes, running head) and the heading levels, size and spacing it starts from. Each style belongs to
# one scope, and a document is offered only the styles of its own: papers and books, or the classroom. Every style has a
# print-friendly twin: ink and greys only, no filled bands (look_latex turns the colours to grey, the band becomes two rules).
STYLES = {
    "texign": {"name": i18n.N_("Texign"), "scope": "papers", "title": "texign", "contents": "texign", "chapter": "texign", "bibliography": "texign",
               "face": "sans", "callouts": "bar", "runhead": "texign", "numbers": "muted", "preset": {"h1": "number", "h2": "number", "h3": "number"}},
    "academic": {"name": i18n.N_("Academic style"), "scope": "papers", "title": "academic", "contents": "leaders", "chapter": "centred", "bibliography": "academic",
                 "face": "serif", "callouts": "lines", "runhead": "centred", "numbers": "ink", "preset": {"h1": "number", "h2": "number", "h3": "plain"}},
    "classroom": {"name": i18n.N_("Classroom"), "scope": "classroom", "title": "band", "contents": "chapters", "chapter": "big", "bibliography": "texign",
                  "face": "sans", "callouts": "bar", "runhead": "texign", "numbers": "accent", "preset": {"h1": "number", "h2": "number", "h3": "plain"}},
}
# Ceremony and Bold (István 2026-12-17 21:16): diplomas, invitations and programmes; posters and slides that shout.
STYLES["ceremony"] = {"name": i18n.N_("Ceremony"), "scope": "papers", "title": "exam", "contents": "leaders", "chapter": "centred", "bibliography": "academic",
                      "face": "serif", "callouts": "lines", "runhead": "centred", "numbers": "ink", "preset": {"h1": "plain", "h2": "plain", "h3": "plain"}, "frame": True}
STYLES["bold"] = {"name": i18n.N_("Bold look"), "scope": "papers", "title": "band", "contents": "chapters", "chapter": "big", "bibliography": "texign",
                  "face": "sans", "callouts": "bar", "runhead": "texign", "numbers": "accent", "preset": {"h1": "number_line", "h2": "number", "h3": "plain"}, "heavy": True}
_PRINT_NAMES = {"texign": i18n.N_("Texign, print friendly"), "academic": i18n.N_("Academic style, print friendly"), "classroom": i18n.N_("Classroom, print friendly"),
                "ceremony": i18n.N_("Ceremony, print friendly"), "bold": i18n.N_("Bold look, print friendly")}
STYLES = {k: v for key, style in STYLES.items() for k, v in ((key, style), (f"{key}-print", {**style, "name": _PRINT_NAMES[key], "print": True}))}
SCOPES = {"papers": i18n.N_("Papers and books"), "classroom": i18n.N_("Classroom")}
CLASSROOM_KINDS = ("exercises", "question", "bank", "answers", "grid", "wordbank", "chapters")
# what the Layout row of a conventional part offers; "" follows the style
PART_LAYOUTS = {  # plain names (István 2026-12-20: "more layout variations, renamed"); the keys stay, files keep them
    "title": {"": i18n.N_("As the style"), "texign": i18n.N_("Classic: left, with the author and date"), "centred": i18n.N_("Centred, with the author and date"),
              "exam": i18n.N_("Centred, without the author"), "plain": i18n.N_("Title only"), "split": i18n.N_("Split: title left, author and date right"),
              "band": i18n.N_("Band: a soft coloured band behind it"), "table": i18n.N_("School header: school and subject left, class and teacher right"),
              "academic": i18n.N_("Title page (a page of its own in a book)")},
    "contents": {"": i18n.N_("As the style"), "texign": i18n.N_("Numbers on the right"), "leaders": i18n.N_("Dot leaders"), "chapters": i18n.N_("Chapters only, large")},
    "bibliography": {"": i18n.N_("As the style"), "texign": i18n.N_("Primary sources, then the rest"), "academic": i18n.N_("Sources and works, apart"), "single": i18n.N_("One list")},
}
CHAPTER_LAYOUTS = {"": i18n.N_("As the style"), "texign": i18n.N_("Number on top, left"), "centred": i18n.N_("Centred"), "big": i18n.N_("Large number")}
# The Title part's own details (István 2026-12-12: titles far more customisable, worksheets above all): a line of details under the
# title (or a header table above it), the name line's fields, a grade box and where the line goes, and a few lines of instructions.
TITLE_DETAILS = ("school", "subject", "cls", "teacher", "time")
THESIS = ("institution", "faculty", "programme", "kind", "supervisor", "place")  # the Title part's details for a thesis title page


# Kind, Style and Theme (István 2026-12-12, rework plan documents-builder/rework-plan-2026-12-12.md): the Kind says what a document
# is and which parts it has; the Style (look "density") how dense its pages are; the Theme (look "style", a key of STYLES) how it looks.
# Print friendly is one switch (look "print") that picks the theme's print-friendly twin.
KINDS = {"worksheet": i18n.N_("Worksheet"), "article": i18n.N_("Article"), "book": i18n.N_("Book"),
         # documents made from zero (István 2026-12-17): a letter or request, a form to fill in, a poster (flyer, diploma, programme), a plan
         # (landscape tables over pages), a CV and slides
         "letter": i18n.N_("Letter"), "form": i18n.N_("Form"), "poster": i18n.N_("Poster"), "plan": i18n.N_("Plan"), "cv": i18n.N_("CV"), "slides": i18n.N_("Slides")}
# What New offers (István 2026-12-20, from the "features worth it" audit): worksheets, articles, books, plans and slides (plain,
# LaTeX-presentation slides, kept by István's wish). Letters, forms, posters (diplomas, invitations) and CVs are better made in free
# tools (Canva for Education, LibreOffice, Europass), so they are no longer offered; their kinds stay in KINDS so documents made
# before still open, print and keep their parts.
NEW_KINDS = ("worksheet", "article", "book", "plan", "slides")
KIND_SETUP = {  # LaTeX class, theme and style a kind starts from, and the look it sets beside them
    "worksheet": {"doc_class": "article", "theme": "classroom", "density": "compact", "look": {"pts_rule": "type"}},
    "article": {"doc_class": "article", "theme": "texign", "density": "normal", "look": {}},
    "book": {"doc_class": "book", "theme": "texign", "density": "normal", "look": {}},
    "letter": {"doc_class": "article", "theme": "texign", "density": "normal", "look": {"h1": "plain", "h2": "plain", "h3": "plain"}},
    "form": {"doc_class": "article", "theme": "classroom", "density": "compact", "look": {"h1": "plain", "h2": "plain", "h3": "plain"}},
    "poster": {"doc_class": "article", "theme": "ceremony", "density": "normal", "look": {"h1": "plain", "h2": "plain", "h3": "plain", "orientation": "landscape", "fit": True}},
    "plan": {"doc_class": "article", "theme": "texign", "density": "compact", "look": {"orientation": "landscape", "margins": "narrow", "h1": "plain", "h2": "plain", "h3": "plain"}},
    "cv": {"doc_class": "article", "theme": "texign", "density": "compact", "look": {"h1": "line", "h2": "plain", "h3": "plain"}},
    "slides": {"doc_class": "article", "theme": "texign", "density": "normal", "look": {"paper": "slides", "margins": "narrow", "size": "larger", "h1": "plain", "h2": "plain", "h3": "plain", "face": "screen", "fit": True}},
}
# a dated list is a CV's work and studies, an invitation's programme, a timeline on a slide (2026-12-18: not only in a CV)
_COMMON = ("title", "text", "quote", "table", "picture", "section", "columns", "divider", "pagebreak", "callout", "terms", "logo", "dated")
KIND_PARTS = {  # an article has no exercises; a book has exercises only as a self-check (no answer sheet, grid or bank)
    "worksheet": _COMMON + ("nameline", "question", "wordbank", "answers", "grid", "bank", "fields"),
    "article": _COMMON + ("contents", "bibliography", "appendix", "signature", "placedate", "cover"),
    "book": _COMMON + ("contents", "bibliography", "appendix", "cover", "colophon", "question"),
    "letter": _COMMON + ("addresses", "signature", "placedate", "fields"),
    "form": _COMMON + ("fields", "signature", "placedate", "addresses"),
    "poster": _COMMON + ("bigtext", "signature", "placedate"),
    "plan": _COMMON + ("signature", "placedate", "fields"),
    "cv": _COMMON + ("signature", "placedate"),
    "slides": _COMMON + ("bigtext",),
}
OLD_PARTS = ("chapters", "glossary")  # still read in older files (copied into text and terms when one opens), never offered
# Removed with Atlas (moved to Cphy, AT-22, 2026-12-20): kept in older files, shown and printed as one quiet line, never offered or added.
REMOVED_PARTS = ("map",)
PART_GROUPS = {  # how Add a part groups them (like All apps)
    "write": (i18n.N_("Write"), ("text", "notes", "quote", "callout", "table", "terms", "bigtext", "dated")),
    "pictures": (i18n.N_("Pictures"), ("picture", "logo")),
    "letters": (i18n.N_("Sign and fill in"), ("addresses", "fields", "signature", "placedate")),
    "questions": (i18n.N_("Questions"), ("question", "wordbank", "grid", "answers", "bank")),
    "frame": (i18n.N_("Front and back"), ("cover", "title", "nameline", "contents", "bibliography", "appendix", "colophon")),
    "arrange": (i18n.N_("Arrange"), ("section", "columns", "divider", "pagebreak")),
}
DENSITY = {  # the Style: what each sets; Normal and Loose give papers room between blocks (\texignairy)
    "compact": {"name": i18n.N_("Compact"), "look": {"size": "normal", "spacing": "single", "margins": "normal"}, "airy": False, "gap": "0.45"},
    "normal": {"name": i18n.N_("Normal"), "look": {"size": "normal", "spacing": "relaxed", "margins": "normal"}, "airy": True, "gap": "0.95"},
    "loose": {"name": i18n.N_("Loose"), "look": {"size": "large", "spacing": "onehalf", "margins": "wide"}, "airy": True, "gap": "1.5"},
}
THEME_KEYS = ("h1", "h2", "h3")  # what a theme sets in the look beside its own layouts


def kind_of_doc(doc: dict) -> str:
    """The document's kind; an older document's from its class, its theme and its parts."""
    kind = doc.get("kind")
    if kind in KINDS:
        return kind
    if (doc.get("design") or {}).get("doc_class") == "book":
        return "book"
    look = doc.get("look") or {}
    theme = str(look.get("style") or "").removesuffix("-print")
    if theme in STYLES and theme != "classroom":
        return "article"
    if theme == "classroom" or any(m.get("type") in CLASSROOM_KINDS for m in walk(doc.get("modules") or [])):
        return "worksheet"
    return "article"


def density_of(doc: dict) -> str:
    value = (doc.get("look") or {}).get("density") or ""
    return value if value in DENSITY else KIND_SETUP[kind_of_doc(doc)]["density"]


def style_of(doc: dict) -> str:
    """The document's theme as a STYLES key, its print-friendly twin when Print friendly is on; an older document's from its kind."""
    look = doc.get("look") or {}
    key = str(look.get("style") or "")
    base = key.removesuffix("-print") if key.removesuffix("-print") in STYLES else KIND_SETUP[kind_of_doc(doc)]["theme"]
    if look.get("face") == "screen":  # Ink only is a print choice; a screen face keeps its colours
        return base
    return f"{base}-print" if look.get("print") or key.endswith("-print") else base


def screen_title(doc: dict, m: dict | None) -> bool:
    """A Screen face's article or book opens on a coloured first page (István 2026-12-20), unless its Title part picks a layout
    or a Cover part comes first."""
    return (face_of(doc) == "screen" and kind_of_doc(doc) in ("article", "book") and not (m or {}).get("layout")
            and not any(x["type"] == "cover" for x in walk(doc["modules"])))


PICTURE_COVERS = ("photo",)  # the covers built on a picture


def cover_of(design: dict) -> str:
    """The Cover part's design: one of Settings' covers, Modern where none is picked."""
    return design.get("cover") if design.get("cover") in settings.COVERS and design.get("cover") != "none" else "modern"


def face_of(doc: dict) -> str:
    return "screen" if (doc.get("look") or {}).get("face") == "screen" else "print"


def face_colors(doc: dict) -> dict | None:
    """The colours the theme's face sets (FACES), or None where the colour theme stays."""
    return FACES[style_of(doc).removesuffix("-print")][face_of(doc)]


def printed_parts(doc: dict) -> dict:
    """The document as it prints: parts its kind does not have are kept in the file but left out (a removed part prints its line)."""
    allowed = KIND_PARTS[kind_of_doc(doc)] + REMOVED_PARTS

    def keep(items):
        out = []
        for m in items:
            if m["type"] not in allowed:
                continue
            if m["type"] == "section":
                m = {**m, "children": keep(m["children"])}
            elif m["type"] == "columns":
                m = {**m, "cols": [keep(c) for c in m["cols"]]}
            out.append(m)
        return out

    modules = keep(doc["modules"])
    if kind_of_doc(doc) == "slides":  # every top-level section is a slide of its own
        tops = [k for k, m in enumerate(modules) if m["type"] == "section"]
        modules = [{**m, "newpage": True} if k in tops[1:] or (k in tops[:1] and k > 0) else m for k, m in enumerate(modules)]
    look = {**clean_look({}), **(doc.get("look") or {})}
    worksheet = kind_of_doc(doc) == "worksheet"
    if worksheet:
        modules = _with_points(modules, look, (doc.get("design") or {}).get("lang") or "")
    numerals = [0]

    qgap = look.get("qspace") if worksheet and look.get("qspace") in QSPACE else ""

    def unfold(items, depth):
        out = []
        for m in items:
            if m["type"] == "question":
                after = bool(out) and bool(out[-1].get("question"))  # more room only between questions, not under a heading
                m = {**{k: m[k] for k in LAYOUT if k in m}, "id": m["id"], "type": "exercises", "title": "", "items": [m["item"]], "question": True,
                     **({"qnext": True} if after else {}), **({"qgap": qgap} if qgap and after else {})}
            elif m["type"] == "section":
                numbering = m["numbering"]
                if numbering == "auto":
                    numbering = look["secnum"] if worksheet and depth == 0 else "none"
                m = {**m, "numbering": numbering, "children": unfold(m["children"], depth + 1)}
                if worksheet and depth == 0 and numbering != "none":
                    k = numerals[0]
                    numerals[0] += 1
                    if look["qnumbers"] == "section":  # questions start again at 1 in each numbered section; the key reads II.3
                        m["restart"] = {"roman": _ROMAN[k % 20], "arabic": str(k + 1), "letter": "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[k % 26]}[numbering]
            elif m["type"] == "columns":
                m = {**m, "cols": [unfold(c, depth + 1) for c in m["cols"]]}
            out.append(m)
        return out

    return {**doc, "modules": unfold(modules, 0)}


# Worksheet points (István 2026-12-12): a rule gives every question its points unless it was typed by hand ("fixed") or the question
# has marking criteria; where the points show on the sheet is one choice, and the answer sheet's barem always has them.
PTS_NUMBERS = {"pts_each": 1, "pts_total": 100, "pts_start": 0, "pt_choice": 1, "pt_truefalse": 1, "pt_matching": 1, "pt_ordering": 1,
               "pt_cloze": 1, "pt_short": 2, "pt_long": 5}
WORKSHEET_KEYS = ("pts_rule", "pts_show", "qnumbers", "secnum", "qspace", *PTS_NUMBERS)


def automatic(it: dict, look: dict) -> bool:
    return look.get("pts_rule", "manual") != "manual" and not it.get("fixed") and not it.get("criteria") and not it.get("bank") and it["type"] != "text"


def type_points(it: dict, look: dict) -> float:
    per = float(look.get("pt_" + it["type"], 1) or 0)
    if it["type"] == "matching":
        return per * max(1, sum(1 for a, b in it.get("pairs") or [] if a.strip() or b.strip()))
    if it["type"] == "cloze":
        return per * max(1, len(questions._BLANK.findall(it.get("q") or "")))
    return per


def auto_points(items: list[dict], look: dict) -> dict:
    """The points the worksheet's rule gives each automatic question, by its id."""
    rule = look.get("pts_rule", "manual")
    auto = [it for it in items if automatic(it, look)]
    if rule == "each":
        return {it["id"]: float(look["pts_each"]) for it in auto}
    if rule == "type":
        return {it["id"]: type_points(it, look) for it in auto}
    if rule == "total" and auto:
        rest = sum(float(it.get("points") or 0) for it in items if it["type"] != "text" and not automatic(it, look))
        share = max(0.0, float(look["pts_total"]) - float(look["pts_start"]) - rest) / len(auto)
        return {it["id"]: round(share, 2) for it in auto}
    return {}


def points_rule(pts: list[float], look: dict, lang: str = "") -> str:
    """A section heading's points: "(10 × 1p)" when its questions are worth the same, "(12p)" otherwise (István 2026-12-12)."""
    pts = [p for p in pts if p]
    if not pts:
        return ""
    n, p = (len(pts), pts[0]) if len(set(pts)) == 1 else (1, sum(pts))
    if look.get("points") == "short":
        worth = f"{p:g}p"
    else:
        worth = i18n.translate(i18n.N_("1 point") if p == 1 else i18n.N_("%(a)s points"), lang or None).replace("%(a)s", f"{p:g}")
    return f"({n} × {worth})" if n > 1 else f"({worth})"


def _with_points(modules: list[dict], look: dict, lang: str = "") -> list[dict]:
    items = [m["item"] for m in walk(modules) if m["type"] == "question"]
    given = auto_points(items, look)
    hide = look.get("pts_show") in ("section", "none")

    def fix(it):
        it = {**it, "points": given.get(it["id"], it.get("points") or 0)}
        if hide:  # off the sheet, still in the barem
            it.update(key_points=it["points"], points=0)
        return it

    def run(mods, depth):
        out = []
        for m in mods:
            if m["type"] == "question":
                m = {**m, "item": fix(m["item"])}
            elif m["type"] == "section":
                m = {**m, "children": run(m["children"], depth + 1)}
                if look.get("pts_show") == "section" and not m["points"]:
                    m["rule"] = points_rule([x["item"].get("key_points", 0) for x in walk(m["children"]) if x["type"] == "question"], look, lang)
                elif look.get("pts_show") == "none":
                    m["points"] = 0
            elif m["type"] == "columns":
                m = {**m, "cols": [run(c, depth + 1) for c in m["cols"]]}
            out.append(m)
        return out

    return run(modules, 0)


def look_defaults(conn: sqlite3.Connection | None, kind: str, theme: str, density: str, saved: dict | None = None) -> dict:
    """What a look is when nothing was changed: Texign's own, then the defaults saved for this kind in Settings > Documents, then what
    the kind, the theme and the style set. The panel marks every choice that differs from it."""
    own = True
    if saved is None:
        own = conn is not None and saved_default(conn, f"{LOOK_KEY}_{kind}") is not None
        saved = kind_default(conn, kind) if conn is not None else {}
    blank_look = clean_look({})
    # a default saved for this kind counts whole; the older one for every kind only where it changed something
    base = {k: v for k, v in clean_look(saved).items() if k not in ("style", "density", "print") and k not in THEME_KEYS and k not in DENSITY["normal"]["look"]
            and (own or v != blank_look[k]) and (k in saved or k not in WORKSHEET_KEYS)}
    out = {**clean_look({}), **KIND_SETUP[kind]["look"], **base}
    out.update(STYLES[theme]["preset"])
    out = {k: v for k, v in out.items() if k not in ("size", "spacing")}
    out.update(DENSITY[density]["look"], style=theme, density=density, print=bool(clean_look(saved).get("print")))
    return {**clean_look({}), **out}


def layout_of(doc: dict, m: dict | None, part: str) -> str:
    """How a conventional part prints: its own Layout row, else the style's; "bandline" is the print-friendly band."""
    style = STYLES[style_of(doc)]
    if part == "chapter":
        value = (doc.get("look") or {}).get("chapter") or style["chapter"]
    else:
        value = ((m or {}).get("layout") or "") or style[part]
    return "bandline" if value == "band" and style.get("print") else value


# The look of one document (István 2026-12-12): page, type, colour, header and footer, watermark, a name line. Each choice
# that is left at its default prints exactly as Texign's class does.
FONTS = {  # key: (name, serif or main family files, sans family files) -- in TeX Live's fonts-extra or bundled in texign/fonts, all with ș and ț
    # Texign's own is IBM Plex (István 2026-12-12 kept it, with the compact layout). A look saved before then says "plex":
    # no longer a key, it falls back to the default, the same fonts.
    "texign": (i18n.N_("IBM Plex (Texign's own)"), None, None),
    "literata": ("Literata and Noto Sans", ("Literata", "Regular", "Italic", "SemiBold", "SemiBoldItalic", "ttf"), ("NotoSans", "Regular", "Italic", "SemiBold", "SemiBoldItalic", "ttf")),
    "inter": ("Inter", ("Inter", "Regular", "Italic", "SemiBold", "SemiBoldItalic", "ttf"), ("Inter", "Regular", "Italic", "SemiBold", "SemiBoldItalic", "ttf")),
    "libertinus": ("Libertinus", ("LibertinusSerif", "Regular", "Italic", "Bold", "BoldItalic"), ("LibertinusSans", "Regular", "Italic", "Bold", "Bold")),
    "garamond": ("EB Garamond", ("EBGaramond", "Regular", "Italic", "Bold", "BoldItalic"), None),
    "sourceserif": ("Source Serif", ("SourceSerifPro", "Regular", "RegularIt", "Bold", "BoldIt"), None),
    "fira": ("Fira Sans", ("FiraSans", "Regular", "Italic", "Bold", "BoldItalic"), ("FiraSans", "Regular", "Italic", "Bold", "BoldItalic")),
    "atkinson": ("Atkinson Hyperlegible", ("Atkinson-Hyperlegible", "Regular-102", "Italic-102", "Bold-102", "BoldItalic-102"),
                 ("Atkinson-Hyperlegible", "Regular-102", "Italic-102", "Bold-102", "BoldItalic-102")),
}
# TeX Live 2025's atkinson package ships Atkinson Hyperlegible Next under new file names; 2024 (Debian 13) has the -102 files.
FONTS_RENAMED = {"Atkinson-Hyperlegible": ("AtkinsonHyperlegibleNext", "Regular", "RegularItalic", "Bold", "BoldItalic")}


def _font_line(cmd: str, fam: tuple) -> str:
    name, up, it, bf, bfit, *ext = fam
    return cmd + "{" + name + "}[Extension=." + (ext[0] if ext else "otf") + ",UprightFont=*-" + up + ",ItalicFont=*-" + it + ",BoldFont=*-" + bf + ",BoldItalicFont=*-" + bfit + "]"


LOOK_CHOICES = {
    "paper": {"a4": "A4", "a5": "A5", "letter": "Letter", "slides": i18n.N_("Slides (16:9)")},
    "orientation": {"portrait": i18n.N_("Portrait"), "landscape": i18n.N_("Landscape")},
    "face": {"print": i18n.N_("Paper"), "screen": i18n.N_("Screen")},  # what the document is made for (István 2026-12-17)
    "margins": {"normal": i18n.N_("Normal"), "narrow": i18n.N_("Narrow"), "wide": i18n.N_("Wide")},
    "font": {k: v[0] for k, v in FONTS.items()},
    "size": {"normal": i18n.N_("Normal"), "small": i18n.N_("Small"), "large": i18n.N_("Large"), "larger": i18n.N_("Large print")},
    "spacing": {"single": i18n.N_("Single"), "relaxed": i18n.N_("Relaxed"), "onehalf": i18n.N_("One and a half"), "double": i18n.N_("Wide")},
    "style": {"": "", **{k: v["name"] for k, v in STYLES.items() if not v.get("print")}},
    "density": {"": "", **{k: v["name"] for k, v in DENSITY.items()}},
    "chapter": CHAPTER_LAYOUTS,
    # each heading level with or without its number, with or without a line under it (István 2026-12-12)
    **{h: {"number": i18n.N_("Number"), "number_line": i18n.N_("Number and a line"), "line": i18n.N_("A line"), "plain": i18n.N_("Plain")}
       for h in ("h1", "h2", "h3")},
    # how questions and exercises are labelled (István 2026-12-12: "Exercițiul 1. I. ..." read as triple numbering)
    "questions": {"letters": "a), b), c)", "numbers": "1., 2., 3."},
    "exercise": {"number": i18n.N_("Exercise 1 and the title"), "short": i18n.N_("1. and the title"), "title": i18n.N_("Title only"), "section": i18n.N_("A section: I. the title (10 × 1p), questions 1. 2. 3.")},
    "points": {"words": i18n.N_("(2 points)"), "short": "2p"},
    "room": {"sheet": i18n.N_("On the sheet"), "none": i18n.N_("None, answers on separate paper")},
    "truefalse": {"show": i18n.N_("True and False beside the question"), "none": i18n.N_("Nothing, the pupil marks the answer elsewhere")},
    "sections": {"arabic": "1, 2, 3", "roman": "I, II, III"},
    "emphasis": {"weight": i18n.N_("Bold and colour"), "case": i18n.N_("Letter case only")},
    # a worksheet's own (István 2026-12-12): how questions get their points, where they show, how sections and questions are numbered
    "pts_rule": {"manual": i18n.N_("Typed for each question"), "each": i18n.N_("The same for every question"), "type": i18n.N_("By question type"),
                 "total": i18n.N_("Split a total")},
    "pts_show": {"beside": i18n.N_("Beside each question"), "section": i18n.N_("On each section heading"), "none": i18n.N_("Nowhere on the sheet")},
    "qnumbers": {"section": i18n.N_("Start again in each section"), "run": i18n.N_("Run through the sheet")},
    "secnum": {"roman": "I, II, III", "arabic": "1, 2, 3", "letter": "A, B, C", "none": i18n.N_("None")},
    # room between one question and the next (István 2026-12-20: "sometimes it's too crowded"), on top of the Spacing
    "qspace": {"normal": i18n.N_("Usual"), "more": i18n.N_("More"), "most": i18n.N_("Most")},
}
QSPACE = {"more": 0.5, "most": 1.0}  # extra room above a question that follows a question, in lines
HEADING_LEVELS = {"h1": "section", "h2": "subsection", "h3": "subsubsection"}
LOOK_DEFAULT = {"style": "", "density": "", "print": False, "chapter": "", "questions": "letters", "exercise": "number", "points": "words", "room": "sheet", "truefalse": "show", "sections": "arabic", "emphasis": "weight", "pts_rule": "manual", "pts_show": "beside", "qnumbers": "section", "secnum": "roman", "qspace": "normal", "h1": "number", "h2": "number", "h3": "number", "paper": "a4", "orientation": "portrait", "face": "print", "fit": False, "margins": "normal", "font": "texign", "size": "normal", "spacing": "single", "accent": "",
                "bw": False, "watermark": "", "first": False, "header": ["", "", ""], "footer": ["", "", ""]}
SIZES = {"small": "9.5pt", "normal": "", "large": "13pt", "larger": "14pt"}
SPACING = {"single": "", "relaxed": "1.15", "onehalf": "1.3", "double": "1.45"}
MARGINS = {"narrow": "hmargin=16mm,top=16mm,bottom=20mm", "wide": "hmargin=38mm,top=30mm,bottom=32mm", "normal": ""}
TOKENS = ("page", "pages", "title", "author", "date", "name", "variant", "total")
LOOK_DEFAULT.update({"pts_each": 1, "pts_total": 100, "pts_start": 0, "pt_choice": 1, "pt_truefalse": 1, "pt_matching": 1, "pt_ordering": 1,
                     "pt_cloze": 1, "pt_short": 2, "pt_long": 5})
LOOK_KEY = "documents_look_default"  # before kinds; read as every kind's default until one is saved for it


def clean_look(data) -> dict:
    data = data if isinstance(data, dict) else {}
    twin = str(data.get("style") or "").endswith("-print")  # a look saved before Print friendly was a switch
    if twin:
        data = {**data, "style": str(data["style"]).removesuffix("-print")}
    out = {k: _pick(data.get(k), LOOK_CHOICES[k], LOOK_DEFAULT[k]) for k in LOOK_CHOICES}
    out["print"] = bool(data.get("print")) or twin or bool(data.get("bw"))  # Black and white folded into Print friendly
    accent = str(data.get("accent") or "")
    out["accent"] = accent if re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else ""
    for key, default in PTS_NUMBERS.items():
        try:
            out[key] = round(max(0.0, min(1000.0, float(data.get(key, default)))), 2)
        except (TypeError, ValueError):
            out[key] = default
    out.update(bw=False, first=bool(data.get("first")), watermark=_line(data.get("watermark"))[:40],
               fit=bool(data.get("fit")))  # Fit on one page: each page's parts grow or shrink to fill it (a diploma, a poster, a slide)
    for key in ("header", "footer"):
        three = data.get(key) if isinstance(data.get(key), list) else []
        out[key] = [_line(x)[:120] for x in (three + ["", "", ""])[:3]]
    return out


def saved_default(conn: sqlite3.Connection, key: str) -> dict | None:
    try:
        raw = db.get_app_meta(conn, key)
        return clean_look(json.loads(raw)) if raw else None
    except ValueError:
        return None


def kind_default(conn: sqlite3.Connection, kind: str) -> dict:
    """The look saved as this kind's default (Settings > Documents), else the one saved before kinds existed, else Texign's own."""
    return saved_default(conn, f"{LOOK_KEY}_{kind}") or saved_default(conn, LOOK_KEY) or clean_look({})


def default_look(conn: sqlite3.Connection, kind: str = "article") -> dict:
    """The look a new document of this kind starts from: its saved default with the theme and style it names (or the kind's own)."""
    saved = kind_default(conn, kind)
    theme = (saved.get("style") or "") or KIND_SETUP[kind]["theme"]
    density = (saved.get("density") or "") or KIND_SETUP[kind]["density"]
    return look_defaults(conn, kind, theme, density)


def save_default_look(conn: sqlite3.Connection, look: dict, kind: str = "") -> None:
    db.set_app_meta(conn, f"{LOOK_KEY}_{kind}" if kind in KINDS else LOOK_KEY, json.dumps(clean_look(look)))


def reset_default_look(conn: sqlite3.Connection, kind: str) -> None:
    db.set_app_meta(conn, f"{LOOK_KEY}_{kind}", "")


def defaults_table(conn: sqlite3.Connection) -> dict:
    """Every kind x theme x style's defaults, for the panel to mark changed choices and to follow a switch of kind, theme or style."""
    return {k: {t: {d: look_defaults(conn, k, t, d) for d in DENSITY} for t in STYLES if not STYLES[t].get("print")} for k in KINDS}


def quote_lines(body: str) -> str:
    """A quotation keeps its lines (verse, a letter, a list of articles): a single line break is a line break, not a space."""
    return re.sub(r"(?<![\n\\ ])\n(?!\n)", "  \n", (body or "").replace("\r", ""))


def _furniture(text: str, doc: dict) -> str:
    """A header or footer slot as LaTeX: its words escaped, its {tokens} as the page number, the page count, the title..."""
    esc = notebook_latex.escape
    out, last = [], 0
    for m in re.finditer(r"\{(" + "|".join(TOKENS) + r")\}", text):
        out.append(esc(text[last:m.start()]))
        out.append({"page": r"{\pagemark}", "pages": r"{\pageref*{\texignlast}}", "title": esc(doc["title"]), "author": esc(doc.get("author") or ""),
                    "date": esc(doc.get("date") or ""), "name": r"\rule[-1pt]{45mm}{0.4pt}", "variant": r"{\texignvariant}",
                    "total": r"{\texigntotalpoints}"}[m.group(1)])
        last = m.end()
    out.append(esc(text[last:]))
    return "".join(out)


def look_latex(look: dict, doc: dict, palette_names: list[str]) -> list[str]:
    """The preamble lines that give a document its look; nothing for the choices left at Texign's own."""
    out = []
    geo = [] if look["paper"] == "a4" else ["papersize={254mm,142.875mm}"] if look["paper"] == "slides" else [look["paper"] + "paper"]
    if look["orientation"] == "landscape" and look["paper"] != "slides":  # slides are wide already
        geo.append("landscape")
    if MARGINS[look["margins"]]:
        geo.append(MARGINS[look["margins"]])
    if geo:
        out.append(r"\geometry{" + ",".join(geo) + "}")
    if SIZES[look["size"]]:
        out.append(r"\KOMAoptions{fontsize=" + SIZES[look["size"]] + "}")
    if SPACING[look["spacing"]]:
        out.append(r"\linespread{" + SPACING[look["spacing"]] + "}")
    _, main, sans = FONTS[look["font"]]
    for cmd, fam in ((r"\setmainfont", main), (r"\setsansfont", sans)):
        if fam:
            line = _font_line(cmd, fam)
            if fam[0] in FONTS_RENAMED:  # the file name differs between TeX Live years: take whichever is installed
                name, up, *_, ext = (*fam, "otf") if len(fam) == 5 else fam
                line = r"\IfFontExistsTF{" + name + "-" + up + "." + ext + "}{" + line + "}{" + _font_line(cmd, FONTS_RENAMED[fam[0]]) + "}"
            out.append(line)
    for key, level in HEADING_LEVELS.items():
        if look[key] != "number":
            out.append(r"\texignheading{" + level + "}{" + ("true" if "number" in look[key] else "false") + "}{" + ("true" if "line" in look[key] else "false") + "}")
    if look["questions"] == "numbers":
        out.append(r"\texignquestionnumbers{numbers}")
    if look["exercise"] != "number":
        out.append(r"\texignexerciselabel{" + {"title": "false", "section": "section"}.get(look["exercise"], "short") + "}")
    if look["points"] == "short":
        out.append(r"\texignpointsstyle{short}")
    if look["room"] == "none":
        out.append(r"\texignanswerroom{none}")
    if look["sections"] == "roman":
        out.append(r"\texignsectionnumbers{roman}")
    if look["accent"]:
        out.append(r"\definecolor{accent}{HTML}{" + look["accent"].lstrip("#").upper() + "}")
    if look["bw"] or STYLES[style_of(doc)].get("print"):  # Print friendly: ink and greys only
        out += [r"\definecolor{" + n + "}{gray}{" + ("0" if n in ("ink", "accent") else "0.35" if n in ("muted", "remark", "source", "example", "warning") else "0.75") + "}"
                for n in palette_names]
    if look["emphasis"] == "case":
        out.append(r"\texignemphasis{case}")
    if look["watermark"]:
        out += [r"\usepackage{draftwatermark}", r"\DraftwatermarkOptions{text={" + notebook_latex.escape(look["watermark"]) + "},color=black!7,fontsize=3.2cm,angle=45}"]
    slots = look["header"] + look["footer"]
    if not any(slots) and kind_of_doc(doc) == "worksheet":
        out.append(r"\clearpairofpagestyles")  # a worksheet has no page numbers unless its header or footer asks for them
    if any(slots):
        if any("{pages}" in x for x in slots):
            out.append(r"\usepackage{lastpage}")
            out.append(r"\providecommand\texignlast{LastPage}")
        out.append(r"\clearpairofpagestyles")
        for cmd, text in zip((r"\ihead", r"\chead", r"\ohead", r"\ifoot", r"\cfoot", r"\ofoot"), slots):
            if text:
                out.append(cmd + ("*" if look["first"] else "") + "{" + _furniture(text, doc) + "}")
    if look["first"]:
        out.append(r"\AddToHook{cmd/maketitle/after}{\thispagestyle{plain.scrheadings}}")
    return out


def face_latex(doc: dict, look: dict) -> list[str]:
    return pages.face_latex(STYLES[style_of(doc)], face_colors(doc) or {}, look, face_of(doc) == "screen")


NAME_WORDS, name_line, _grid_latex = made.NAME_WORDS, made.name_line, made.grid_latex  # the name line and the answer grid live in parts.py
FACES, BLOCKS, PX_PER_MM, fit_pages, _recipe_types, photo_look = pages.FACES, pages.BLOCKS, pages.PX_PER_MM, pages.fit_pages, pages.recipe_types, pages.photo_look


def page_box(doc: dict) -> dict:
    return pages.page_box({**clean_look({}), **(doc.get("look") or {})}, (doc.get("design") or {}).get("doc_class") or "article")


def question_labels(look: dict, items: list[dict] | None = None, title: str = ""):
    """The labels of an exercise's questions, as the look numbers them: a) b) c) or 1. 2. 3.; none for an exercise of one question;
    1. 2. 3. in an exercise printed as a section."""
    one = items is not None and sum(1 for it in items if it["type"] != "text") == 1
    if (look or {}).get("exercise") == "section" and title and not one:
        return iter(f"{n}." for n in range(1, 200))
    if one:
        return iter([""] * 4)
    if (look or {}).get("questions") == "numbers":
        return iter(f"{n}." for n in range(1, 200))
    return iter(f"{c})" for c in "abcdefghijklmnopqrstuvwxyz" * 4)


def style_latex(doc: dict, look: dict) -> list[str]:
    """The preamble lines that give the conventional parts the layout of the document's style, or of their own Layout row."""
    esc = notebook_latex.escape
    lang = doc["design"]["lang"] if doc["design"]["lang"] in i18n.LANGS else None
    style = STYLES[style_of(doc)]
    first = lambda kind: next((m for m in walk(doc["modules"]) if m["type"] == kind), None)  # noqa: E731
    out = [r"\usepackage{texign-styles}"]
    # the Spacing (István 2026-12-20, "make spacing a thing"): the gap between blocks, the title block's included, in lines: Compact
    # 0.45, Normal 0.95, Loose 1.5; Normal and Loose also put it between paragraphs
    dens = DENSITY[density_of(doc)]
    out.append((r"\texignairy[" if dens["airy"] else r"\texigngapsize{") + dens["gap"] + ("]" if dens["airy"] else "}"))
    if style["face"] == "serif":
        out.append(r"\texignface{serif}")
    if style["numbers"] == "accent":
        out.append(r"\texignnumbers{accent}")
    if style["callouts"] == "lines":
        out.append(r"\texigncallouts{lines}")
    if style["runhead"] == "centred":
        out.append(r"\texignrunhead{centred}")
    title, contents, bib = layout_of(doc, first("title"), "title"), layout_of(doc, first("contents"), "contents"), layout_of(doc, first("bibliography"), "bibliography")
    if screen_title(doc, first("title")):
        title = "screen"
    if title != "texign":
        out.append(r"\texigntitle{" + title + "}")
    if contents != "texign":
        out.append(r"\texigncontents{" + contents + "}")
    if doc["design"]["doc_class"] == "book" and layout_of(doc, None, "chapter") != "texign":
        out.append(r"\texignchapter{" + layout_of(doc, None, "chapter") + "}")
    if bib != "texign":
        out.append(r"\texignbiblio{" + bib + "}{" + esc(i18n.translate("Sources", lang)) + "}{" + esc(i18n.translate("Works and studies", lang)) + "}")
    return out


def total_points(doc: dict) -> float:
    """The points of every question written in the document, or an exam's total when it draws from the bank."""
    if questions.bank_parts(doc["modules"]):
        return float(doc.get("exam", {}).get("total") or 0)
    if any(m["type"] == "question" for m in walk(doc["modules"])):
        doc = printed_parts(doc)
    start = float((doc.get("look") or {}).get("pts_start") or 0) if kind_of_doc(doc) == "worksheet" else 0.0
    return start + sum(float(it.get("key_points", it.get("points")) or 0) for m in walk(doc["modules"]) if m["type"] == "exercises" for it in m.get("items") or [])


def header_sides(m: dict, details: list[str]) -> tuple[list[str], list[str]]:
    """A header table: the school and the subject at the left, the class, the teacher, the time and the points at the right."""
    left = [m[k] for k in ("school", "subject") if m.get(k)]
    return left, details[len(left):]


def title_details(m: dict, doc: dict, lang: str = "") -> list[str]:
    """The Title part's line of details: school, subject, class, teacher, time allowed, and the total points when asked."""
    out = [m.get(k, "") for k in TITLE_DETAILS if m.get(k)]
    if m.get("total"):
        total = total_points(doc)
        if total:
            out.append(i18n.translate(i18n.N_("1 point") if total == 1 else i18n.N_("%(a)s points"), lang or None).replace("%(a)s", f"{total:g}"))
    return out


def walk(modules: list) -> list[dict]:
    """Every part of a document, the ones inside sections and columns too, in reading order."""
    out = []
    for m in modules or []:
        out.append(m)
        if m.get("type") == "section":
            out += walk(m.get("children") or [])
        elif m.get("type") == "columns":
            for col in m.get("cols") or []:
                out += walk(col)
    return out
DESIGN = ("doc_class", "theme", "notes", "citations", "sides", "lang", "cover")
DETAILS = settings.FRONT
TEMPLATES = {
    "article": (i18n.N_("Article"), ["title", "text"], "article"),
    "book": (i18n.N_("Book"), ["cover", "contents", "text", "terms", "colophon"], "book"),
    "worksheet": (i18n.N_("Worksheet"), ["nameline", "title", "text", "question", "pagebreak", "answers"], "article"),
    "exam": (i18n.N_("Exam from the bank"), ["nameline", "title", "bank", "bank"], "article"),
    "handout": (i18n.N_("Handout"), ["nameline", "title", "text", "picture", "table"], "article"),
    "thesis": (i18n.N_("Thesis"), ["title", "contents", "text", "text", "text", "bibliography", "appendix"], "book"),
    "recap": (i18n.N_("Recap book"), ["title", "contents", "text", "terms"], "book"),
    "blank": (i18n.N_("Blank"), ["title"], "article"),
}


TEMPLATE_STYLE = {"thesis": "academic", "recap": "classroom", "worksheet": "classroom", "exam": "classroom", "handout": "classroom"}
TEMPLATE_KIND = {"worksheet": "worksheet", "exam": "worksheet", "handout": "worksheet", "book": "book", "thesis": "book", "recap": "book"}  # else article
TEMPLATE_HEADINGS = {"thesis": {3: i18n.N_("Introduction"), 5: i18n.N_("Conclusions")}}  # the Text parts a template names
# What New gives each kind (István 2026-12-17: New is a menu of kinds): the parts a blank one starts with, each with its own settings.
KIND_START = {
    "worksheet": [("nameline", {}), ("title", {}), ("question", {})],  # a new worksheet opens on its first question, ready to type (István 2026-12-20)
    "article": [("title", {}), ("text", {})],
    "book": [("title", {}), ("contents", {}), ("text", {})],
    "letter": [("addresses", {"number": True}), ("title", {"layout": "exam"}), ("text", {}), "placesign"],
    "form": [("title", {"layout": "exam"}), ("text", {}), ("fields", {"rows": [{"label": i18n.N_("Name"), "kind": "line", "options": "", "n": 1},
                                                                              {"label": i18n.N_("Date"), "kind": "date", "options": "", "n": 1}]}), "placesign_blank"],
    "poster": ["diploma"],
    "plan": [("title", {}), ("table", {"long": True, "headings": True, "rows": [["", "", "", ""], ["", "", "", ""]]}), "placesign"],
    "cv": [("title", {}), ("text", {}), ("dated", {"title": i18n.N_("Experience")}), ("dated", {"title": i18n.N_("Education")}), ("terms", {"title": i18n.N_("Skills")})],
    "slides": [("title", {}), ("section", {"frame": "none", "numbering": "none", "children": [("bigtext", {"size": "large"}), ("text", {})]}),
               ("section", {"frame": "none", "numbering": "none", "children": [("bigtext", {"size": "large"}), ("text", {})]})],
}


def build_parts(recipe: list, lang: str, count: list | None = None) -> list[dict]:
    """Parts made from a recipe of (type, settings), a block's key standing for its parts; words in the document's language."""
    count = count if count is not None else [0]
    tr = lambda w: i18n.translate(w, lang if lang in i18n.LANGS else None)  # noqa: E731

    def make(kind_, extra) -> dict:
        count[0] += 1
        m = _new_module(kind_, count[0])
        for key, value in extra.items():
            if key == "children":
                m["children"] = build_parts(value, lang, count)
            elif key == "cols":
                m["cols"] = [build_parts(c, lang, count) for c in value]
            elif key == "rows" and kind_ == "fields":
                m["rows"] = [{**r, "label": tr(r["label"])} for r in value]
            elif key in ("title", "role", "text"):
                m[key] = tr(value)
            else:
                m[key] = value
        return m

    out = []
    for step in recipe:
        if isinstance(step, str):
            out += build_parts(BLOCKS[step][3], lang, count)
        else:
            out.append(make(*step))
    return out


class DocumentError(ValueError):
    """A document that cannot be read, saved or printed, with a message for the user."""


# --------------------------------------------------------------------------- the file

def _new_module(kind: str, n: int) -> dict:
    out = {"id": f"m{n}", "type": kind}
    if kind == "notes" or kind == "appendix":
        out["sources"] = []
    elif kind == "text":
        out.update(heading="", body="")
    elif kind in ("map", "picture"):
        out.update(src="", caption="")
    elif kind == "cover":
        out["src"] = ""  # a picture for the covers that hold one (Waves, Window, Poster)
    elif kind == "table":
        out.update(caption="", headings=True, rows=[["", ""], ["", ""]])
    elif kind == "question":
        out["item"] = questions.new_item("short", n)
    elif kind == "bank":
        out.update(questions.clean_bank({"qtype": "choice" if n % 2 == 0 else "short", "count": 5}))
    elif kind == "quote":
        out.update(body="", author="", ref="")
    elif kind == "wordbank":
        out.update(title="", words="", shuffle=False)
    elif kind == "divider":
        out.update(style="line", size="normal")
    elif kind == "section":
        out.update(title="", numbering="auto", points=0, frame="line", color="accent", keep=False, newpage=False, children=[])
    elif kind == "columns":
        out.update(mode="side", widths="1:1", gap="normal", rule=False, align="top", cell_align=["left", "left"], cols=[[], []])
    elif kind == "chapters":
        out.update(sources=[], intro=True, terms=True, check=True)
    elif kind in PART_LAYOUTS:
        out["layout"] = ""
    elif kind in made.MODULES:
        out.update(made.new(kind))
    return out


def blank(conn: sqlite3.Connection, title: str, template: str = "article", kind: str = "") -> dict:
    """A new document: of a kind with only a Title part (New in the designer, István 2026-12-12), or from one of TEMPLATES (the
    Teaching move and the API); its look is the kind's default from Settings > Documents."""
    kind = kind if kind in KINDS else TEMPLATE_KIND.get(template, "article")
    _, kinds, _ = TEMPLATES.get(template, TEMPLATES["article"])
    chosen = settings.get(conn)
    design = {k: chosen[k] for k in DESIGN if k in chosen}
    design["doc_class"] = KIND_SETUP[kind]["doc_class"]
    design["cover"] = "modern" if "cover" in kinds else "none"
    look = default_look(conn, kind)
    if template in TEMPLATE_STYLE and not kind_default(conn, kind).get("style"):
        theme = TEMPLATE_STYLE[template]
        look = {**look, **{k: v for k, v in look_defaults(conn, kind, theme, look["density"]).items() if k in THEME_KEYS or k == "style"}}
    if template == "exam":
        look["header"] = ["", "", "{variant}"]
    return {"version": VERSION, "uid": new_uid(), "exam": questions.clean_exam({}), "keywords": [], "title": title.strip() or "Untitled", "subtitle": "", "author": settings.front(conn).get("author", ""),
            "date": date.today().isoformat(), "created": date.today().isoformat(), "printed": {"count": 0}, "design": design, "look": look,
            "details": {}, "kind": kind, "modules": kind_start(kind, design["lang"]) if template == "blank" else _template_parts(conn, template, kinds, design["lang"])}


def kind_start(kind: str, lang: str) -> list[dict]:
    """The parts a blank document of this kind starts with (KIND_START), their words in the document's language."""
    return build_parts(KIND_START.get(kind, KIND_START["article"]), lang)


def _template_parts(conn: sqlite3.Connection, template: str, kinds: list[str], lang: str) -> list[dict]:
    """A template's parts; a thesis's Title part takes its institution, faculty and place from the cover details."""
    parts = [_new_module(k, n) for n, k in enumerate(kinds, 1)]
    for n, heading in TEMPLATE_HEADINGS.get(template, {}).items():
        parts[n - 1]["heading"] = i18n.translate(heading, lang if lang in i18n.LANGS else None)
    if template == "thesis":
        front = settings.front(conn)
        parts[0].update(institution=front.get("organization", ""), faculty=front.get("department", ""), place=front.get("location", ""),
                        kind=i18n.translate("Bachelor's thesis", lang if lang in i18n.LANGS else None))
    return parts


def name_line_apart(data: dict) -> dict:
    """The name line is a part of its own (István 2026-12-20: "the Name, class, date thing should be separate"). A document from
    before, whose look switched it on for its Title part, gets a Name line part where the line printed: above the title or under it."""
    look = data.get("look") if isinstance(data.get("look"), dict) else {}
    if not look.get("nameline"):
        return data
    modules = [m for m in (data.get("modules") or []) if isinstance(m, dict)]
    data = {**data, "look": {k: v for k, v in look.items() if k != "nameline"}, "modules": modules}
    at = next((k for k, m in enumerate(modules) if m.get("type") == "title"), None)
    if at is None or any(m.get("type") == "nameline" for m in modules):
        return data
    title = modules[at]
    fields = title.get("name_fields") if isinstance(title.get("name_fields"), list) else ["name", "cls", "date"]
    part = {"id": f"{title.get('id') or 'm'}n", "type": "nameline", "fields": fields, "grade": bool(title.get("grade"))}
    modules.insert(at + 1 if title.get("name_pos") == "below" else at, part)
    return data


def normalize(conn: sqlite3.Connection, data: dict, copy_notes: bool = True) -> dict:
    """A document as saved: known fields only, design choices that exist, at most MAX_MODULES modules of known types. Notes
    linked the way older documents did are copied in as text (`copy_notes` False keeps them, for the version kept before)."""
    if not isinstance(data, dict):
        raise DocumentError("A document is an object")
    if copy_notes and notes_copy.linked_notes(data.get("modules")):
        lang = str(((data.get("design") or {}) if isinstance(data.get("design"), dict) else {}).get("lang") or "")
        data = {**data, "modules": notes_copy.copy_notes_in(conn, data["modules"], lang)}
    data = name_line_apart(data)
    allowed = settings.allowed(conn)
    chosen = settings.get(conn)
    design = data.get("design") if isinstance(data.get("design"), dict) else {}
    clean_design = {}
    for key in DESIGN:
        value = str(design.get(key, chosen.get(key, "")))
        clean_design[key] = value if value in allowed[key] else chosen[key]
    details = data.get("details") if isinstance(data.get("details"), dict) else {}
    modules = _clean_list(made.split_signatures(_unfold_exercises(data.get("modules"), 0)), 0, set(), [0, set()])
    kind = kind_of_doc({**data, "design": design, "modules": modules})
    clean_design["doc_class"] = KIND_SETUP[kind]["doc_class"]  # the Kind decides the class: a book is a book
    return {"version": VERSION, "title": _line(data.get("title")) or "Untitled", "subtitle": _line(data.get("subtitle")),
            "author": _line(data.get("author")), "date": _line(data.get("date"))[:10], "design": clean_design, "look": clean_look(data.get("look")),
            "details": {k: _line(details.get(k)) for k in DETAILS if _line(details.get(k))}, "modules": modules,
            "created": _line(data.get("created"))[:10], "printed": cover_rules.clean_printed(data.get("printed")),
            "uid": re.sub(r"[^a-f0-9]", "", str(data.get("uid") or ""))[:16] or new_uid(), "exam": questions.clean_exam(data.get("exam")),
            "keywords": questions.words(data.get("keywords")), "kind": kind,
            **({"ai": True} if data.get("ai") else {})}  # written or changed by an assistant, until István saves it in the editor (doc_tools)


def _unfold_exercises(items, depth: int) -> list:
    """An Exercises part (several questions in one block, before 2026-12-12) becomes a Section with its title holding one Question
    part per question (its text items become Text parts); untitled with one question, or too deep for a section, they stay in place."""
    out = []
    for m in (items if isinstance(items, list) else []):
        if not isinstance(m, dict):
            continue
        kind = m.get("type")
        if kind == "section":
            m = {**m, "children": _unfold_exercises(m.get("children"), depth + 1)}
        elif kind == "columns":
            m = {**m, "cols": [_unfold_exercises(c, depth + 1) for c in (m.get("cols") or [])]}
        elif kind == "exercises":
            mid = str(m.get("id") or "x")[:14]
            parts = []
            for k, it in enumerate(m.get("items") or [], 1):
                if not isinstance(it, dict):
                    continue
                if it.get("type") == "text":
                    parts.append({"id": f"{mid}-{k}", "type": "text", "heading": "", "body": str(it.get("q") or "")})
                else:
                    parts.append({"id": f"{mid}-{k}", "type": "question", "item": {**it, "id": it.get("id") or f"q{k}"}, **{key: m[key] for key in LAYOUT if key in m}})
            title = _line(m.get("title"))
            if not parts:  # an empty Exercises part keeps its place as an empty question
                parts.append({"id": f"{mid}-1", "type": "question", "item": {"type": "short"}})
            if (title or len(parts) > 1) and depth < MAX_DEPTH:
                out.append({"id": m.get("id"), "type": "section", "title": title, "numbering": "none", "points": 0, "frame": "none", "color": "accent",
                            "keep": False, "newpage": False, "children": parts})
                continue
            out += ([{"id": f"{mid}-0", "type": "text", "heading": title, "body": ""}] if title else []) + parts
            continue
        out.append(m)
    return out


def new_uid() -> str:
    import secrets

    return secrets.token_hex(8)


def _clean_list(items, depth: int, ids: set, count: list) -> list[dict]:
    """Parts of one list (the document's, a section's or a column's): known types, unique ids, at most MAX_MODULES in all."""
    out = []
    for m in (items if isinstance(items, list) else []):
        if count[0] >= MAX_MODULES:
            break
        if not isinstance(m, dict) or m.get("type") not in MODULES or (depth and m["type"] not in INSIDE):
            continue
        if m["type"] in CONTAINERS and depth + 1 > MAX_DEPTH:
            continue
        count[0] += 1
        mid = str(m.get("id") or f"m{count[0]}")[:20]
        while mid in ids:
            mid += "x"
        ids.add(mid)
        clean = _clean_module({**m, "id": mid})
        if clean["type"] == "question" and len(count) > 1:  # a question's id is unique in the document: the bank follows it by it
            while clean["item"]["id"] in count[1]:
                clean["item"]["id"] += "x"
            count[1].add(clean["item"]["id"])
        if m["type"] == "section":
            clean["children"] = _clean_list(m.get("children"), depth + 1, ids, count)
        elif m["type"] == "columns":
            n = len(WIDTHS[clean["widths"]])
            cols = [c if isinstance(c, list) else [] for c in (m.get("cols") or [])][:n]
            cols += [[] for _ in range(n - len(cols))]
            clean["cols"] = [_clean_list([x for x in c if not (isinstance(x, dict) and x.get("type") == "pagebreak")], depth + 1, ids, count) for c in cols]
        out.append(clean)
    return out


def _pick(value, allowed, default):
    value = str(value or "")
    return value if value in allowed else default


def _line(value) -> str:
    return " ".join(str(value or "").split())[:300]


def _clean_module(m: dict) -> dict:
    kind = m["type"]
    out = {"id": m["id"], "type": kind}
    if kind in ("notes", "appendix"):
        out["sources"] = [str(s)[:300] for s in (m.get("sources") or []) if isinstance(s, str) and s.strip()][:200]
    if kind in ("text", "appendix"):
        out["heading"] = _line(m.get("heading"))
        out["body"] = str(m.get("body") or "")[:200_000]
    if kind == "text":
        if m.get("headings") == "keep":  # the text's headings as written, not fitted under the part's place
            out["headings"] = "keep"
        if m.get("from"):  # the note it was copied from, by title: offered as its heading, never printed on its own
            out["from"] = _line(m.get("from"))
    if kind == "cover":
        out["src"] = str(m.get("src") or "")[:300]
    if kind in ("map", "picture"):
        out["src"] = str(m.get("src") or "")[:300]
        out["caption"] = _line(m.get("caption"))
        labels = []
        for lb in (m.get("labels") or [])[:40]:
            if isinstance(lb, dict):
                try:
                    x, y = max(0.0, min(100.0, float(lb.get("x")))), max(0.0, min(100.0, float(lb.get("y"))))
                except (TypeError, ValueError):
                    continue
                labels.append({"x": round(x, 1), "y": round(y, 1), "a": _line(lb.get("a"))[:120]})
        out["labels"] = labels
        out["label_lines"] = bool(m.get("label_lines", True))
    if kind == "quote":
        out.update(body=str(m.get("body") or "")[:20_000], author=_line(m.get("author")), ref=_line(m.get("ref")))
    if kind == "wordbank":
        out.update(title=_line(m.get("title")), words=" ".join((", ".join(map(str, m["words"])) if isinstance(m.get("words"), list) else str(m.get("words") or "")).split())[:2000], shuffle=bool(m.get("shuffle")))
    if kind == "divider":
        out.update(style=_pick(m.get("style"), DIVIDERS, "line"), size=_pick(m.get("size"), ("small", "normal", "large"), "normal"))
    if kind == "table":
        rows = [[str(c or "")[:500] for c in (r if isinstance(r, list) else [])][:12] for r in (m.get("rows") or [])][:100]
        out.update(caption=_line(m.get("caption")), headings=bool(m.get("headings")), rows=[r for r in rows if r] or [[""]])
    if kind == "exercises":
        out.update(title=_line(m.get("title")), items=questions.clean_items(m.get("items")))
    if kind == "question":
        item = m.get("item") if isinstance(m.get("item"), dict) and m["item"].get("type") != "text" else {"type": "short"}
        out["item"] = questions.clean_item(item, 1, set()) or questions.new_item("short", 1)
    if kind == "bank":
        out.update(questions.clean_bank(m))
    if kind in ("answers", "grid", "glossary", "bibliography", "contents"):
        out["title"] = _line(m.get("title"))
    if kind == "answers":  # one answer a line, or all of them run on ("3. B (1p)   4. C (2p)"); grouped under each section (István 2026-12-12)
        out.update(flow=_pick(m.get("flow"), ("lines", "inline"), "lines"), by_section=bool(m.get("by_section")))
    if kind in PART_LAYOUTS:
        out["layout"] = _pick(m.get("layout"), PART_LAYOUTS[kind], "")
    if kind == "title":
        out.update({k: _line(m.get(k))[:200] for k in THESIS})
        out.update({k: _line(m.get(k))[:120] for k in TITLE_DETAILS})
        out.update(total=bool(m.get("total")), instructions=str(m.get("instructions") or "")[:4000])
    if kind == "chapters":
        out.update(sources=[str(x)[:300] for x in (m.get("sources") or []) if isinstance(x, str) and x.startswith(("tag:", "space:"))][:60],
                   intro=bool(m.get("intro", True)), terms=bool(m.get("terms", True)), check=bool(m.get("check", True)))
    if kind not in NO_LAYOUT:
        for key, allowed in LAYOUT.items():
            out[key] = _pick(m.get(key), allowed, allowed[0])
    if kind == "section":
        points = str(m.get("points") or "0")
        out.update(title=_line(m.get("title")), numbering=_pick(m.get("numbering"), NUMBERING, "none"),
                   points=max(0, min(1000, int(points) if points.isdigit() else 0)), frame=_pick(m.get("frame"), FRAMES, "line"),
                   color=_pick(m.get("color"), BOX_COLORS, "accent"), keep=bool(m.get("keep")), newpage=bool(m.get("newpage")),
                   head=_pick(m.get("head"), ("heading", "label"), "heading"))
    if kind == "columns":
        out.update(mode=_pick(m.get("mode"), ("side", "flow"), "side"), widths=_pick(m.get("widths"), WIDTHS, "1:1"),
                   gap=_pick(m.get("gap"), GAPS, "normal"), rule=bool(m.get("rule")), align=_pick(m.get("align"), COL_ALIGN, "top"))
        cells = m.get("cell_align") if isinstance(m.get("cell_align"), list) else []
        n = len(WIDTHS[out["widths"]])
        out["cell_align"] = [_pick(x, LAYOUT["align"], "left") for x in (cells + ["left"] * n)[:n]]  # each column's own alignment
    if kind == "table":
        out["long"] = bool(m.get("long"))  # runs over pages, its header row on each (a Plan's tables start so)
    if kind in made.MODULES:
        out.update(made.clean(m))
    return out


def _root(conn: sqlite3.Connection):
    home = explorer_files.resolve(conn, FOLDER)
    if home is None:
        raise DocumentError("Files is not set up on this server")
    home.mkdir(parents=True, exist_ok=True)
    return home


def _check_path(path: str) -> str:
    path = explorer_files.alias(path)
    if not path.startswith(FOLDER + "/") or not path.endswith(SUFFIX) or ".." in PurePosixPath(path).parts:
        raise DocumentError("A document is a .document.json file in α > Documents")
    return path


def listing(conn: sqlite3.Connection) -> list[dict]:
    """Every document in α > Documents and its folders, the newest change first."""
    try:
        root = _root(conn)
    except DocumentError:
        return []
    out = []
    for p in root.rglob("*" + SUFFIX):
        rel = p.relative_to(root)
        if any(part.startswith(".") for part in rel.parts) or not p.is_file() or p.stat().st_size > MAX_BYTES:
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            data = {}
        mods = [m.get("type") for m in walk(data.get("modules") or []) if isinstance(m, dict)]
        out.append({"path": f"{FOLDER}/{rel.as_posix()}", "title": str(data.get("title") or p.name[: -len(SUFFIX)]),
                    "subtitle": str(data.get("subtitle") or ""), "modules": len(mods), "kinds": mods,
                    "doc_class": (data.get("design") or {}).get("doc_class", "article"), "changed": p.stat().st_mtime,
                    "uid": str(data.get("uid") or ""), "kind": kind_of(mods, data)})
    out.sort(key=lambda d: -d["changed"])
    return out


def kind_of(kinds: list, data: dict) -> dict:
    """The pill a document shows in lists: an exam from the bank (with its number of variants), a worksheet, a book or an article."""
    if "bank" in kinds:
        n = questions.clean_exam(data.get("exam"))["variants"]
        return {"key": "exam", "label": i18n.gettext("Exam · %(a)s", a=n), "color": "purple"}
    kind = kind_of_doc(data)
    if kind == "worksheet":
        return {"key": "worksheet", "label": i18n.gettext("Worksheet"), "color": "green"}
    if kind == "book":
        return {"key": "book", "label": i18n.gettext("Book"), "color": "blue"}
    if kind in KIND_COLORS:
        return {"key": kind, "label": i18n.gettext(KINDS[kind]), "color": KIND_COLORS[kind]}
    return {"key": "article", "label": i18n.gettext("Article"), "color": "gray"}


KIND_COLORS = {"letter": "teal", "form": "orange", "poster": "pink", "plan": "yellow", "cv": "purple", "slides": "red"}


def load(conn: sqlite3.Connection, path: str) -> dict:
    """A document as the designer edits it. A file without its id (or a question without its own) gets one, written back once, so the
    question bank can follow its questions."""
    path = _check_path(path)
    found = explorer_files.resolve(conn, path)
    if found is None or not found.is_file():
        raise DocumentError("That document is no longer there")
    try:
        raw = json.loads(found.read_text(encoding="utf-8"))
        copied = isinstance(raw, dict) and notes_copy.linked_notes(raw.get("modules"))
        if copied:  # the document as it was, linked notes and all, is kept as a version before its notes are copied in
            from . import doc_tools

            doc_tools.keep_version(conn, normalize(conn, raw, copy_notes=False))
        doc = normalize(conn, raw)
    except ValueError as exc:
        raise DocumentError(f"The file is not a document: {exc}") from exc
    if isinstance(raw, dict) and (copied or raw.get("uid") != doc["uid"] or _ids(raw.get("modules")) != _ids(doc["modules"])):
        try:
            explorer_files.write_text(conn, path, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        except (PermissionError, OSError):
            pass
    return doc


def _ids(modules) -> list:
    return [(m.get("id"), [it.get("id") for it in (m.get("items") or [m.get("item")]) if isinstance(it, dict)]) for m in walk(modules or [])
            if isinstance(m, dict) and m.get("type") in ("exercises", "question")]


AFTER_SAVE: list = []  # callbacks (conn, path, doc) run after every save: teaching_docs keeps the question bank in step
AFTER_REMOVE: list = []  # callbacks (conn, doc) run after a document goes to the bin


def save(conn: sqlite3.Connection, path: str, data: dict, printed: dict | None = None) -> dict:
    """How often and when it was printed is kept from the file; only printing changes it."""
    path = _check_path(path)
    doc = normalize(conn, data)
    if printed is None:
        try:
            printed = load(conn, path)["printed"]
        except DocumentError:
            printed = doc["printed"]
    doc["printed"] = printed
    explorer_files.write_text(conn, path, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    for hook in AFTER_SAVE:
        hook(conn, path, doc)
    return doc


def mark_printed(conn: sqlite3.Connection, path: str, data: dict | None = None) -> dict:
    """Saves the document (as sent, or as it is on disk) one print further on: its version, dates and number come from this."""
    doc = {**normalize(conn, data), "printed": load(conn, path)["printed"]} if data else load(conn, path)
    doc = cover_rules.mark_printed(conn, doc)
    return save(conn, path, doc, doc["printed"])


def resolved(conn: sqlite3.Connection, doc: dict) -> tuple[dict, dict]:
    """The document with its rules worked out, and the cover details: the document's own over those in Settings."""
    return cover_rules.resolve(conn, doc, {**settings.front(conn), **doc["details"]})


def _write_new(conn: sqlite3.Connection, folder: str, doc: dict) -> str:
    """Saves a document under a free name made from its title: "Rivers", then "Rivers (2)"."""
    stem, n = file_name(doc)[:100], 1
    name = stem
    while (found := explorer_files.resolve(conn, f"{folder}/{name}{SUFFIX}")) is not None and found.exists():
        n += 1
        name = f"{stem} ({n})"
    return explorer_files.save_upload(conn, folder, name + SUFFIX, io.BytesIO((json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode()))


def create(conn: sqlite3.Connection, title: str, template: str = "article", kind: str = "") -> str:
    """A new document file; its name is the title."""
    _root(conn)
    return _write_new(conn, FOLDER, blank(conn, title, template, kind))


def duplicate(conn: sqlite3.Connection, path: str) -> str:
    doc = load(conn, path)
    doc["title"] = i18n.gettext("Copy of %(a)s", a=doc["title"])
    doc.update(created=date.today().isoformat(), printed={"count": 0}, uid=new_uid())
    new = _write_new(conn, str(PurePosixPath(_check_path(path)).parent), doc)
    for hook in AFTER_SAVE:
        hook(conn, new, doc)
    return new


def remove(conn: sqlite3.Connection, path: str) -> None:
    try:
        doc = load(conn, path)
    except DocumentError:
        doc = None
    if not explorer_files.to_bin(conn, _check_path(path)):
        raise DocumentError("That document cannot be moved to the bin")
    for hook in AFTER_REMOVE:
        if doc:
            hook(conn, doc)


def find(conn: sqlite3.Connection, uid: str) -> str:
    """The path of the document with this id, or ""."""
    return next((d["path"] for d in listing(conn) if uid and d["uid"] == uid), "")


# --------------------------------------------------------------------------- what a module can be made of

def picture_choices(conn: sqlite3.Connection) -> list[dict]:
    """The pictures a part (or My details) can show: in α and Pictures, 400 at most."""
    pictures = []
    for top in (FOLDER.split("/Documents")[0], "Collections/Pictures"):
        root = explorer_files.resolve(conn, top)
        if root is None or not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.suffix.lower() in PICTURES and p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts):
                pictures.append({"uid": f"{top}/{p.relative_to(root).as_posix()}", "name": p.name})
            if len(pictures) >= 400:
                break
    return pictures


def choices(conn: sqlite3.Connection) -> dict:
    """What the pickers offer: notes, tags and Markdown files; pictures in α and Pictures; the themes."""
    pictures = picture_choices(conn)
    return {"sources": sources.choices(conn, []), "pictures": pictures,
            "themes": [{"uid": t["key"], "name": t["name"], "colors": t["colors"]} for t in themes.listing(conn)],
            "modules": [{"type": k, "label": v[0], "icon": v[1], "about": v[2], "kinds": list(KINDS) if k == "notes" else [x for x, offered in KIND_PARTS.items() if k in offered]}
                        for k, v in MODULES.items() if k not in OLD_PARTS + REMOVED_PARTS and (k not in TEACHING_ONLY or bank_on())],
            "qtypes": [{"uid": k, "name": i18n.gettext(v)} for k, v in questions.QTYPES.items()],
            "bank_types": [{"uid": k, "name": i18n.gettext(v)} for k, v in questions.OFFERED_BANK_TYPES.items()],
            "spaces": [{"uid": k, "name": i18n.gettext(v)} for k, v in questions.SPACES.items()],
            "scoring": [{"uid": k, "name": i18n.gettext(v)} for k, v in questions.SCORING.items()],
            "overlaps": [{"uid": k, "name": i18n.gettext(v)} for k, v in questions.OVERLAPS.items()],
            "teaching": bank_on(),
            "keywords": _bank_keywords(conn) if bank_on() else [],
            "styles": [{"uid": k, "name": i18n.gettext(v["name"]), "scope": v["scope"], "print": bool(v.get("print")), "preset": v["preset"], "face": v["face"],
                        "parts": {x: v[x] for x in PART_LAYOUTS}} for k, v in STYLES.items()],
            "scope_kinds": list(CLASSROOM_KINDS),
            "kinds": [{"uid": k, "name": i18n.gettext(v), "old": k not in NEW_KINDS} for k, v in KINDS.items()],
            "densities": [{"uid": k, "name": i18n.gettext(v["name"])} for k, v in DENSITY.items()],
            "themes_look": [{"uid": k, "name": i18n.gettext(v["name"])} for k, v in STYLES.items() if not v.get("print")],
            "groups": [{"key": k, "name": i18n.gettext(v[0]), "types": list(v[1])} for k, v in PART_GROUPS.items()],
            "blocks": [{"key": key, "name": i18n.gettext(name), "icon": ic, "about": i18n.gettext(about), "parts": build_parts(recipe, i18n.current()),
                        "kinds": [k for k, offered in KIND_PARTS.items() if _recipe_types(recipe) <= set(offered)]}
                       for key, (name, ic, about, recipe) in BLOCKS.items() if not key.endswith("_blank")],
            "defaults": defaults_table(conn),
            "design_defaults": {k: v for k, v in settings.get(conn).items() if k in DESIGN},
            "starts": {k: {"style": v["style"], "density": v["density"]} for k, v in ((k, default_look(conn, k)) for k in KINDS)},
            "layouts": {k: [{"uid": u, "name": i18n.gettext(n)} for u, n in v.items()] for k, v in {**PART_LAYOUTS, "chapter": CHAPTER_LAYOUTS}.items()}}


def _bank_keywords(conn: sqlite3.Connection) -> list[str]:
    """Every keyword of the question bank, for the Keywords dropdowns (István 2026-12-12)."""
    from .. import teaching

    seen: dict[str, str] = {}
    for q in teaching._records(conn, "question"):
        for w in (q.get("terms") or {}).get("keywords", []):
            seen.setdefault(str(w).casefold(), str(w))
    return sorted(seen.values(), key=str.casefold)[:400]


def _notes(conn: sqlite3.Connection, srcs: list[str]) -> list[dict]:
    try:
        return sources.resolve(conn, srcs) if srcs else []
    except sources.SourceError as exc:
        raise DocumentError(str(exc)) from exc


def _glossary(conn: sqlite3.Connection, uids: list[str]) -> list[dict]:
    """The entries attached to these notes, alphabetical, with their definitions."""
    if not uids:
        return []
    return db_notebook.entries_of_notes(conn, uids)


def _picture(conn: sqlite3.Connection, src: str) -> tuple[bytes, str] | None:
    path = explorer_files.resolve(conn, src) if src else None
    if path is None or not path.is_file() or path.suffix.lower() not in PICTURES or path.stat().st_size > 30_000_000:
        return None
    return path.read_bytes(), "jpg" if path.suffix.lower() in (".jpg", ".jpeg") else "png"


def _all_notes(conn: sqlite3.Connection, doc: dict) -> list[dict]:
    seen, out = set(), []
    for m in walk(doc["modules"]):
        if m["type"] in ("notes", "appendix"):
            for n in _notes(conn, m["sources"]):
                key = n.get("uid") or n["title"]
                if key not in seen:
                    seen.add(key)
                    out.append(n)
    return out


# --------------------------------------------------------------------------- printing (LaTeX for Texign)

def resolve_items(conn: sqlite3.Connection, items: list[dict]) -> list[dict]:
    """Questions as they print: one taken from the bank (written in another document) as it is written there, with this sheet's points."""
    if not any(it.get("bank") for it in items):
        return items
    from .. import module_kit as kit

    out = []
    for it in items:
        q = kit.get(conn, it["bank"]) if it.get("bank") else None
        out.append({**questions.from_record(q), "id": it["id"], "points": it["points"], "bank": it["bank"]} if q and q.get("kind") == "question" else it)
    return out


def exam_result(conn: sqlite3.Connection, doc: dict):
    """The variants of an exam (teaching_worksheet.Result), or None for a document without questions from the bank or without Teaching."""
    if not questions.bank_parts(doc["modules"]) or not bank_on():
        return None
    from .. import teaching_docs

    return teaching_docs.generate(conn, doc)


def _bank_items(variant: dict | None, m: dict) -> list[dict]:
    """The questions one variant drew for a bank part."""
    ob = next((b for b in (variant or {}).get("blocks", []) if b["block"]["id"] == m["id"]), None)
    return [questions.generated(i, m) for i in (ob or {}).get("items", [])]


def latex(conn: sqlite3.Connection, doc: dict, variant: str = "", exam=None, every: bool = False) -> tuple[str, notebook_latex.Collected]:
    """The whole document as Texign LaTeX, module by module, with what it needs beside it (pictures, maps, sources.bib).
    `variant` "answers" prints the answer sheet: answers filled in, parts marked "answer sheet only" shown, "sheet only" left out.
    An exam from the bank prints its first variant, or with `every` all of them one after the other, each from page 1 (and on an odd
    page when printed on both sides)."""
    from . import citations

    esc = notebook_latex.escape
    doc = printed_parts(doc)
    d = doc["design"]
    citer = citations.Citer(conn)
    collected = notebook_latex.Collected()
    kinds = [m["type"] for m in walk(doc["modules"])]
    book = d["doc_class"] == "book"
    sides = ",sides=one" if d["sides"] == "one" and book else ""
    head = [rf"\documentclass[lang={d['lang']},notes={d['notes']},citations={d['citations']}{sides}]{{texign-{d['doc_class']}}}"]
    answers = variant == "answers"
    if "exercises" in kinds or "bank" in kinds or any(m.get("labels") for m in walk(doc["modules"])):
        head.append(r"\usepackage{texign-exercises}")
        if answers:
            head.append(r"\ExplSyntaxOn \tl_gset:Nn \g_texign_answers_tl { show } \ExplSyntaxOff")
    head.append(r"\usepackage{footnotehyper}")
    if any(m["type"] == "table" and m.get("long") for m in walk(doc["modules"])) and not (doc.get("look") or {}).get("fit"):
        head.append(r"\usepackage{xltabular}")
    head.append(r"\providecommand\texignvariant{}")
    head.append(r"\providecommand\texigntotalpoints{}")
    if "bank" in kinds and exam is None:
        exam = exam_result(conn, doc)
    runs = (exam.variants if every else exam.variants[:1]) if exam and exam.variants else [None]
    doc, front = resolved(conn, doc)
    head += [rf"\title{{{esc(doc['title'])}}}", rf"\author{{{esc(doc['author'])}}}",
             r"\date{" + esc(notebook_latex._doc_date(doc["date"], d["lang"])) + "}"]
    if doc["subtitle"]:
        head.append(rf"\subtitle{{{esc(doc['subtitle'])}}}")
    if "cover" in kinds or "colophon" in kinds:
        line = notebook_latex._front(front)
        if line:
            head.append(line)
    palette = themes.palette(conn, d["theme"])
    look = doc.get("look") or clean_look({})
    faced = face_colors(doc) or {}  # the theme's Print or Screen face sets its own colours over the colour theme
    head[1:1] = [rf"\definecolor{{{name}}}{{HTML}}{{{value.lstrip('#').upper()}}}" for name, value in {**(palette or {}), **faced}.items()]
    head += style_latex(doc, look)
    head += look_latex(look, doc, list(themes.TOKENS))
    head += face_latex(doc, look)
    head.append(r"\begin{document}")

    body: list[str] = []
    token = notebook_latex._CITER.set(citer)
    counter = [0]
    appendix_started = [False]
    state: dict = {"variant": None, "exercise": 0, "key": [], "grid": []}
    lang = d["lang"] if d["lang"] in i18n.LANGS else ""

    def exercise(title: str, items: list[dict]) -> str:
        if not items:
            return ""
        state["exercise"] += 1
        letters = question_labels(look, items, title)
        state["labels"] = state.get("labels", 0) + 1
        label = f"texign-ex{state['labels']}"
        rows = [(next(letters), it) for it in items if it["type"] != "text"]
        on = [(x, it, questions.grid_rows(it, x, lang)) for x, it in rows]
        worth = lambda it: it.get("key_points", it.get("points")) or 0  # noqa: E731  (points kept off the sheet are still the barem's)
        state["key"].append((label, [(x, questions.answer_text(it, lang), worth(it), it.get("criteria") or [], bool(g)) for x, it, g in on]))
        state.setdefault("keysec", {})[label] = state.get("section", "")
        if len(rows) == 1 and not title:
            state.setdefault("inline", set()).add(label)
        # each grid row carries its share of the question's points: the filled grid is the marking key too (István 2026-12-12)
        state["grid"].append((label, [{**r, "points": worth(it) / len(g)} for x, it, g in on for r in g]))
        return questions.exercise_latex(title, items, answers, d["lang"], label, section=look.get("exercise") == "section", tf=look.get("truefalse") != "none")

    def render(mods: list, depth: int) -> list[str]:
        out: list[str] = []
        siblings = [x for x in mods if x["type"] == "section" and x["numbering"] != "none"]
        for m in mods:
            counter[0] += 1
            kind, prefix = m["type"], f"m{counter[0]}"
            if m.get("show") == ("sheet" if answers else "answers"):
                continue
            mark = len(out)
            level = (r"\chapter" if book else r"\section") if depth == 0 else (r"\section*" if book else r"\subsection*")
            if kind == "cover":
                got = _picture(conn, m["src"]) if m.get("src") and d["cover"] in PICTURE_COVERS else None
                if got:  # the picture as the cover reads it: its levels, and type and fades to suit it
                    fixed, tone = photo_look(got[0])
                    name = f"{prefix}-cover." + ("jpg" if fixed else got[1])
                    collected.images[name] = fixed or got[0]
                    out.append(rf"\texigncoverset{{picture={name},tone={tone['tone']},shadetop={tone['top']},shadefoot={tone['foot']}}}")
                out.append(rf"\texigncover[{cover_of(d)}]")
            elif kind == "title":
                if state["variant"]:
                    sub = " · ".join(x for x in (doc["subtitle"], state["variant"]["name"]) if x)
                    out.append(rf"\title{{{esc(doc['title'])}}}\author{{{esc(doc['author'])}}}\subtitle{{{esc(sub)}}}"
                               + r"\date{" + esc(notebook_latex._doc_date(doc["date"], d["lang"])) + "}")
                if layout_of(doc, m, "title") == "academic" and book:
                    year = (doc.get("date") or "")[:4]
                    fields = {k: m.get(k, "") for k in THESIS}
                    fields.update(year=year, supervisorlabel=i18n.translate("Supervisor:", lang or None), authorlabel=i18n.translate("Author:", lang or None))
                    out.append(r"\texignthesis{" + ",".join(f"{k}={{{esc(v)}}}" for k, v in fields.items()) + "}")
                details = title_details(m, doc, lang)
                if layout_of(doc, m, "title") == "table" and details:  # the details in a header table above the title
                    left, right = header_sides(m, details)
                    rows = [(esc(left[k]) if k < len(left) else "") + " & " + (esc(right[k]) if k < len(right) else "") for k in range(max(len(left), len(right)))]
                    out.append(r"\par\noindent{\sffamily\small\begin{tabular*}{\linewidth}{@{}l@{\extracolsep{\fill}}r@{}}" + r" \\ ".join(rows) + r"\end{tabular*}}\par\medskip")
                    details = []
                out.append(r"\maketitle")
                if details:
                    out.append(r"\par\noindent{\sffamily\small\color{muted}" + esc(" · ".join(details)) + r"}\par\medskip")
                if m.get("instructions"):
                    out.append(notebook_latex.blocks_to_latex(notebook_markdown.markdown_to_blocks(m["instructions"]), collected, prefix, 1))
            elif kind == "contents":
                out.append(r"\tableofcontents")
            elif kind == "pagebreak":
                out.append(r"\clearpage")
            elif kind == "colophon":
                out.append(r"\texigncolophon")
            elif kind == "text":
                if m["heading"]:
                    out.append(rf"{level}{{{esc(m['heading'])}}}")
                blocks = notebook_markdown.markdown_to_blocks(m["body"])
                out.append(notebook_latex.blocks_to_latex(blocks, collected, prefix, body_offset(m, depth, book, blocks)))
            elif kind in ("notes", "appendix"):
                if kind == "appendix" and not appendix_started[0]:
                    out.append(r"\appendix")
                    appendix_started[0] = True
                if kind == "appendix" and m.get("heading"):
                    out.append(rf"{level}{{{esc(m['heading'])}}}")
                    if m.get("body"):
                        out.append(notebook_latex.blocks_to_latex(notebook_markdown.markdown_to_blocks(m["body"]), collected, prefix, 1))
                for k, note in enumerate(_notes(conn, m["sources"]), 1):
                    out.append(rf"{level}{{{esc(note['title'] or 'Untitled')}}}")
                    out.append(notebook_latex.blocks_to_latex(note["blocks"], collected, f"{prefix}n{k}", 1))
            elif kind == "chapters":
                out += _chapters_latex(conn, m, collected, prefix, book, lang)
            elif kind == "map":  # removed with Atlas: one quiet line
                out.append(rf"\par\noindent\textit{{{esc(i18n.translate(map_figures.LINE, lang or None))}}}\par")
            elif kind == "picture":
                got = _picture(conn, m["src"])
                if got:
                    name = f"{prefix}-pic.{got[1]}"
                    collected.images[name] = got[0]
                    if m["labels"]:
                        out.append(_labelled_picture(name, m, answers))
                    else:
                        out.append(rf"\image[body]{{{name}}}{{{notebook_latex.inline(m['caption'])}}}")
            elif kind == "quote":
                text = notebook_latex.blocks_to_latex(notebook_markdown.markdown_to_blocks(quote_lines(m["body"])), collected, prefix, 1) or "~"
                if m["ref"]:
                    who = esc(m["ref"] + (f" ({m['author']})" if m["author"] else ""))
                    out.append(r"\begin{source}{" + who + "}\n" + text + "\n\\end{source}")
                else:
                    out.append(r"\begin{quotation}" + (f"[{esc(m['author'])}]" if m["author"] else "") + "\n" + text + "\n\\end{quotation}")
            elif kind == "wordbank":
                words = _bank_words(m)
                if words:
                    title = f",title={{{esc(m['title'])}}},fonttitle=\\sffamily\\bfseries\\small,coltitle=ink,colbacktitle=rule!40!paper" if m["title"] else ""
                    out.append(r"\begin{tcolorbox}[enhanced,colframe=rule,colback=paper,coltext=ink,boxrule=0.5pt,arc=1mm,halign=center" + title + "]\n"
                               + r"\quad{}".join(r"\mbox{" + esc(w) + "}" for w in words) + "\n\\end{tcolorbox}")
            elif kind == "divider":
                gap = {"small": "4pt", "normal": "10pt", "large": "22pt"}[m["size"]]
                out.append({"line": rf"\par\vspace{{{gap}}}\noindent\textcolor{{rule}}{{\rule{{\linewidth}}{{0.5pt}}}}\par\vspace{{{gap}}}",
                            "dots": rf"\par\vspace{{{gap}}}\noindent\textcolor{{rule}}{{\dotfill}}\par\vspace{{{gap}}}",
                            "stars": rf"\par\vspace{{{gap}}}\begin{{center}}\textcolor{{muted}}{{* \quad * \quad *}}\end{{center}}\par\vspace{{{gap}}}",
                            "space": {"small": r"\par\vspace{8pt}", "normal": r"\par\vspace{20pt}", "large": r"\par\vspace{44pt}"}[m["size"]]}[m["style"]])
            elif kind == "table":
                if m["caption"]:
                    # the caption stays with its table: no page break between them (center's own end invites one)
                    out.append(r"\par\addvspace{\topsep}{\centering\small\textit{" + notebook_latex.inline(m["caption"]) + r"}\par}\nopagebreak")
                rows = [[(("<b>" + c[1:].strip() + "</b>") if answers else "\u2002" * 10) if isinstance(c, str) and c.startswith("=") else c for c in r] for r in m["rows"]]
                if m.get("long") and not look.get("fit"):  # a page fitted to one page holds no table running over pages
                    out.append(notebook_latex._keep_notes(made.long_table(rows, m["headings"])))
                else:
                    out.append(notebook_latex._keep_notes(notebook_latex._table({"content": rows, "withHeadings": m["headings"]})))
            elif kind == "exercises":
                out.append(exercise(m["title"], resolve_items(conn, m["items"])))
            elif kind == "bank":
                out.append(exercise(m["title"], _bank_items(state["variant"], m)))
            elif kind == "answers":
                # with an answer grid, the filled grid is the key of what it holds: only the rest is listed here
                gridded = any(x["type"] == "grid" for x in walk(doc["modules"]))
                key_rows = [(label, [k for k in key if not (gridded and k[4])]) for label, key in state["key"]] if answers else []
                key_rows = [(label, key) for label, key in key_rows if key]
                if key_rows:  # the key prints on the answer sheet only, never on the pupils' copy
                    rows = [r"\clearpage", rf"\section*{{{esc(m['title'] or i18n.translate('Answers', lang or None))}}}"]
                    # compact: one line for an exercise of one question ("3.  B ... 2p"), its number over a), b) otherwise
                    rows.append(r"\begingroup\setlength\parskip{0pt plus 1pt}")
                    short = look.get("exercise", "number") != "number"
                    flow: list[str] = []  # the run-on paragraph being gathered (flow "inline")

                    def flush() -> None:
                        if flow:
                            rows.append(r"\par\addvspace{\texigngap}{\noindent\raggedright " + r"\hskip1.2em plus .5em\relax ".join(flow) + r"\par}")
                            flow.clear()
                    group = None
                    for label, key in key_rows:
                        sec = state.get("keysec", {}).get(label, "")
                        if m.get("by_section") and sec != group:
                            flush()
                            group = sec
                            if sec:
                                rows.append(r"\par\addvspace{\texigngap}\noindent{\sffamily\texignstrongfont " + esc(sec) + r"}\par\nopagebreak")
                        if m.get("flow") == "inline" and not any(k[3] for k in key):
                            # "3. B (1p)" or "5. a) X; b) Y (3p)": each exercise one piece of the paragraph (entries with criteria keep their lines)
                            num = r"\ref{" + label + "}."
                            said = "; ".join(((r"{\sffamily " + k[0] + "}~") if len(key) > 1 else "") + (notebook_latex.inline(html.escape(k[1])) if k[1] else "—") for k in key)
                            pts = sum(k[2] for k in key)
                            worth = (r"~{\sffamily\footnotesize " + (rf"(\qpts{{{pts:g}}})" if look.get("points") == "short" else rf"\qpts{{{pts:g}}}") + "}") if pts else ""
                            flow.append(r"\mbox{\sffamily\texignstrongfont\color{accent}" + num + r"}~" + said + worth)
                            continue
                        flush()
                        number = (r"\ref{" + label + "}.") if short or label in state.get("inline", ()) else (r"\texignexercisename~\ref{" + label + "}")
                        head = r"\par\addvspace{\texigngap}\noindent{\sffamily\texignstrongfont\color{accent}" + number + "}"
                        one = len(key) == 1
                        if not one:
                            rows.append(head + r"\par\nopagebreak")
                        for letter, text, pts, crit, _ in key:
                            answer = notebook_latex.inline(html.escape(text)) if text else "" if crit else r"\textcolor{muted}{\textit{" + esc(i18n.translate("Marked by the criteria", lang or None)) + "}}"
                            lead = (head + r"\enspace ") if one else (r"\noindent\hspace*{1.6em}{\sffamily\texignstrongfont " + letter + r"}\enspace ")
                            hang = r"\hangindent=" + ("1.6em" if one else "3.2em") + " "  # a long answer wraps under its text, the points stay on its last line
                            rows.append(lead + hang + answer + (rf"\unskip\nobreak\hfill\penalty50\hskip1em\null\nobreak\hfill{{\sffamily\footnotesize\qpts{{{pts:g}}}}}" if pts else "") + r"\par")
                            # the marking criteria, one a line: "presents two facts ... 0-4p" (István 2026-12-12, as a Bacalaureat barem)
                            indent = "1.6em" if one else "3.2em"
                            rows += [r"\noindent\hangindent=" + indent + r"\hspace*{" + indent + "}" + notebook_latex.inline(html.escape(c["t"]))
                                     + rf"\unskip\nobreak\hfill\penalty50\hskip1em\null\nobreak\hfill{{\sffamily\footnotesize\critpts{{{c['points']:g}}}}}\par" for c in crit]
                    flush()
                    start = float(look.get("pts_start") or 0) if kind_of_doc(doc) == "worksheet" else 0
                    if start:  # points from the start ("din oficiu"), the barem's last line
                        rows.append(r"\par\addvspace{\texigngap}\noindent{\sffamily\texignstrongfont " + esc(i18n.translate("Points from the start", lang or None))
                                    + rf"}}\hfill{{\sffamily\footnotesize\qpts{{{start:g}}}}}\par")
                    rows.append(r"\endgroup")
                    out.append("\n".join(rows))
            elif kind == "grid":
                out.append(_grid_latex(m, state["grid"], answers, look, lang))
            elif kind == "glossary":
                terms = _glossary(conn, [n["uid"] for n in _all_notes(conn, doc) if n.get("uid")])
                if terms:
                    title = m["title"] or i18n.translate("Glossary", d["lang"] if d["lang"] in i18n.LANGS else None)
                    items = "\n".join(rf"\item[{esc(t['term'])}] {notebook_latex.inline(html.escape(t['definition']))}" for t in terms)
                    out.append(rf"{level}*{{{esc(title)}}}" + "\n" + r"\begin{description}" + "\n" + items + "\n" + r"\end{description}")
            elif kind == "bibliography":
                out.append("%%BIBLIOGRAPHY%%")
            elif kind in made.MODULES:
                out.append(made.latex(m, front, lang, collected, prefix, lambda src: _picture(conn, src)))
            if kind not in NO_LAYOUT and len(out) > mark:
                out[mark:] = [_layout_latex(m, "\n\n".join(x for x in out[mark:] if x))]
            if kind == "section":
                if not depth:  # the answer key groups the exercises under their top-level section
                    state["section"] = section_label(m, siblings, lang)
                restart = (r"\setcounter{exercise}{0}\expandafter\gdef\csname p@exercise\endcsname{" + m["restart"] + ".}") if m.get("restart") else ""
                out.append(restart + _section_latex(m, render(m["children"], depth + 1), siblings, d))
                if not depth:
                    state["section"] = ""
            elif kind == "columns":
                out.append(_columns_latex(m, [render(c, depth + 1) for c in m["cols"]]))
        return out

    try:
        for k, run in enumerate(runs):
            state.update(variant=run, exercise=0, key=[], grid=[])
            if k:
                body.append(r"\clearpage" + (r"\ifodd\ReadonlyShipoutCounter\null\thispagestyle{empty}\clearpage\fi" if doc["exam"]["duplex"] else "")
                            + r"\setcounter{page}{1}\setcounter{exercise}{0}\setcounter{footnote}{0}")
            if run:
                body.append(rf"\def\texignvariant{{{esc(run['name'])}}}" + (rf"\def\texignlast{{texign-v{k}}}" if every else ""))
            if look.get("fit"):  # each page's parts fitted to it, growing or shrinking (a diploma, a poster, every slide)
                pages = fit_pages(doc["modules"])
                body += [(r"\clearpage" + "\n" if k else "") + r"\texignfit{" + "\n\n".join(x for x in render(page, 0) if x) + "}" for k, page in enumerate(pages)]
            else:
                body += render(doc["modules"], 0)
            if run and every:
                body.append(rf"\label{{texign-v{k}}}")
        if every and len(runs) > 1 and doc["exam"]["duplex"]:  # the stack ends on an even page too, so each copy is whole sheets
            body.append(r"\clearpage\ifodd\ReadonlyShipoutCounter\null\thispagestyle{empty}\clearpage\fi")
    finally:
        notebook_latex._CITER.reset(token)
    tail = [r"\printnotes"] if d["notes"] == "end" else []
    bib = citer.bib()
    if bib:
        collected.images["sources.bib"] = bib.encode("utf-8")
        head.insert(1, r"\addbibresource{sources.bib}")
    body = [(r"\printsources" if bib else "") if b == "%%BIBLIOGRAPHY%%" else b for b in body]
    return "\n".join(head) + "\n\n" + "\n\n".join(b for b in body if b) + "\n\n" + "\n".join(tail + [r"\end{document}"]) + "\n", collected


def _cites_anything(modules: list) -> bool:
    """Whether the parts cite a work (`[@handle]` in their text)."""
    return "[@" in json.dumps(modules, ensure_ascii=False)


def _chapter_notes(conn: sqlite3.Connection, source: str) -> list[dict]:
    try:
        return sources.resolve(conn, [source])
    except sources.SourceError:
        return []


def _self_check(conn: sqlite3.Connection, word: str, limit: int = 6) -> list[str]:
    """Questions of the bank that carry this keyword or tag, the first few, as plain text: none while the bank is retired."""
    return []  # the question bank is retired (bank_on)


def chapters_of(conn: sqlite3.Connection, m: dict, lang: str | None) -> list[dict]:
    """A recap book's chapters: one per tag (or space), named after it, its notes as sections in the order they were written, the key terms of those notes and a few
    questions from the bank that carry the tag."""
    out = []
    for source in m["sources"]:
        name = source.partition(":")[2]
        notes = sorted(_chapter_notes(conn, source), key=lambda n: ((n.get("doc") or {}).get("created_at") or "", (n["title"] or "").casefold()))
        uids = [n["uid"] for n in notes if n.get("uid")]
        out.append({"name": name, "notes": notes, "terms": _glossary(conn, uids) if m["terms"] else [],
                    "check": _self_check(conn, name) if m["check"] else []})
    return out


def _chapters_latex(conn: sqlite3.Connection, m: dict, collected, prefix: str, book: bool, lang: str) -> list[str]:
    esc = notebook_latex.escape
    tr = lambda w: esc(i18n.translate(w, lang or None))  # noqa: E731
    out = []
    for c, chapter in enumerate(chapters_of(conn, m, lang or None), 1):
        out.append((r"\chapter{" if book else r"\section{") + esc(chapter["name"]) + "}")
        if m["intro"] and chapter["notes"]:
            num = r"\the" + ("chapter" if book else "section")
            rows = [r"\texigninthisitem{" + num + "." + str(k) + "}{" + esc(n["title"] or "Untitled") + "}" for k, n in enumerate(chapter["notes"], 1)]
            out.append(r"\begin{texigninthis}{" + tr("In this chapter") + "}\n" + "\n".join(rows) + "\n\\end{texigninthis}")
        for k, note in enumerate(chapter["notes"], 1):
            out.append((r"\section{" if book else r"\subsection{") + esc(note["title"] or "Untitled") + "}")
            out.append(notebook_latex.blocks_to_latex(note["blocks"], collected, f"{prefix}c{c}n{k}", 1 if book else 2))
        if chapter["terms"]:
            items = "\n".join(r"\item[" + esc(t["term"]) + "] " + notebook_latex.inline(html.escape(t["definition"])) for t in chapter["terms"])
            out.append(r"\begin{texignkeyterms}{" + tr("Key terms") + "}\n" + items + "\n\\end{texignkeyterms}")
        if chapter["check"]:
            out.append(r"\begin{texignselfcheck}{" + tr("Check yourself") + "}\n" + "\n".join(r"\item " + esc(q) for q in chapter["check"]) + "\n\\end{texignselfcheck}")
    return out


_ROMAN = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX")


def section_label(m: dict, siblings: list[dict], lang: str = "") -> str:
    """A section's printed heading: its number among the numbered sections beside it, its title, its points."""
    words = []
    if m["numbering"] != "none" and m in siblings:
        k = siblings.index(m)
        words.append({"roman": _ROMAN[k % 20], "arabic": str(k + 1), "letter": "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[k % 26]}[m["numbering"]] + ".")
    if m["title"]:
        words.append(m["title"])
    head = " ".join(words)
    if m.get("rule"):
        head = f"{head} {m['rule']}" if head else m["rule"]
    elif m["points"]:
        pts = i18n.translate("%(a)s points", lang or None).replace("%(a)s", str(m["points"]))
        head = f"{head} · {pts}" if head else pts
    return head


def _layout_latex(m: dict, inner: str) -> str:
    """A part's width, alignment and the space around it, around its LaTeX; a part at full width and normal space is left as it is."""
    if not inner:
        return inner
    frac = WIDTH_FRACTION.get(m.get("width", "full"))
    if frac:
        box = rf"\begin{{minipage}}{{{frac}\linewidth}}" + "\n\\texignboxed\n" + inner + "\n\\end{minipage}"
        lead = {"left": r"\par\noindent", "center": r"\par\noindent\hfill", "right": r"\par\noindent\hfill"}[m.get("align", "left")]
        tail = r"\hfill\null\par" if m.get("align") == "center" else r"\par"
        inner = lead + box + tail
    elif m.get("align") in ("center", "right") and m["type"] in ("text", "quote", "notes", "bigtext", "logo", "callout", "terms", "signature", "placedate"):
        env = "center" if m["align"] == "center" else "flushright"
        inner = rf"\begin{{{env}}}" + "\n" + inner + "\n" + rf"\end{{{env}}}"
    if m.get("qgap") in QSPACE:
        inner = rf"\vspace{{{QSPACE[m['qgap']]}\baselineskip}}" + "\n" + inner
    if m.get("qnext"):  # one gap between two questions, as between the questions of one list (itemsep); a list's own \parskip is 0
        inner = r"\vspace{\texigngap}" + "\n" + inner
    space = m.get("space", "normal")
    if space == "tight":
        inner = r"\vspace{-6pt}" + "\n" + inner
    elif space == "loose":
        inner = r"\par\bigskip" + "\n" + inner + "\n" + r"\par\bigskip"
    return inner


def _bank_words(m: dict) -> list[str]:
    words = [w.strip() for w in m["words"].split(",") if w.strip()]
    if m["shuffle"]:
        import random

        random.Random(m["id"]).shuffle(words)  # the same order every print
    return words


def _labelled_picture(name: str, m: dict, answers: bool) -> str:
    """A picture with numbered marks on it (TikZ over the picture), then a numbered line to write each answer on."""
    marks = "\n".join(rf"\node[circle,fill=accent,text=white,inner sep=1.2pt,minimum size=13pt,font=\sffamily\bfseries\scriptsize] at ({lb['x'] / 100:.3f},{1 - lb['y'] / 100:.3f}) {{{k}}};"
                       for k, lb in enumerate(m["labels"], 1))
    pic = (r"\par\medskip\noindent\begin{tikzpicture}" + "\n"
           + rf"\node[anchor=south west,inner sep=0] (img) at (0,0) {{\includegraphics[width=\linewidth,height=0.45\textheight,keepaspectratio]{{{name}}}}};" + "\n"
           + r"\begin{scope}[x={(img.south east)},y={(img.north west)}]" + "\n" + marks + "\n" + r"\end{scope}\end{tikzpicture}\par")
    if m["caption"]:
        pic += "\n" + r"{\centering\sffamily\footnotesize\color{muted} " + notebook_latex.inline(m["caption"]) + r"\par}"
    if m["label_lines"]:
        rows = []
        for k, lb in enumerate(m["labels"], 1):
            fill = r"\textcolor{accent}{" + notebook_latex.escape(lb["a"]) + "}" if answers and lb["a"] else r"\textcolor{rule}{\rule[-1.5pt]{0.8\linewidth}{0.4pt}}"
            rows.append(rf"\noindent{{\sffamily\bfseries\color{{accent}}{k}.}}\enspace " + fill + r"\par\smallskip")
        pic += "\n\\medskip\n" + "\n".join(rows)
    return pic


def _section_latex(m: dict, inner: list[str], siblings: list[dict], design: dict) -> str:
    """A section as a tcolorbox: no frame, a line or a soft fill in its colour; it may keep to one page or start a new one."""
    color = "accent" if m["color"] == "accent" or not BOX_COLORS.get(m["color"]) else f"texign-box-{m['color']}"
    define = "" if color == "accent" else rf"\definecolor{{{color}}}{{HTML}}{{{BOX_COLORS[m['color']]}}}" + "\n"
    title = section_label(m, siblings, design.get("lang", ""))
    # what follows a box of text keeps the document's gap between blocks (István 2026-12-20: the abstract touched the next heading);
    # questions keep their tight 8pt, as worksheets were laid out
    asks = any(c.get("type") in ("question", "bank", "exercise") for c in m.get("children") or [])
    after = "8pt" if asks else r"{\ifdim\texigngap>8pt \texigngap\else 8pt\fi}"
    opts = ["enhanced", "breakable" if not m["keep"] else "", "before skip=8pt", f"after skip={after}", "left=3mm", "right=3mm", "top=2mm", "bottom=2mm"]
    if m["frame"] == "none":
        opts += ["blank", "left=0mm", "right=0mm"]
    elif m["frame"] == "line":
        opts += [f"colframe={color}", "colback=paper", "boxrule=0.6pt", "arc=1.5mm"]
    else:
        opts += ["frame hidden", f"colback={color}!8!paper", "arc=1.5mm"]
    body = "\n\n".join(x for x in inner if x) or "~"
    if title and m.get("head", "heading") == "heading":  # a heading one level under the document's own (István 2026-12-12)
        body = r"\subsection*{" + notebook_latex.escape(title) + "}\n" + body
    elif title:  # the small label in the section's colour
        opts += ["fonttitle=\\sffamily\\bfseries", f"coltitle={color}", "attach title to upper", "after title={\\par\\smallskip}"]
        opts.append("title={" + notebook_latex.escape(title) + "}")
    start = "\\clearpage\n" if m["newpage"] else ""
    opts.append("coltext=ink")  # a box inside another forgets the preamble's \tcbset{coltext=ink}: dark text on a Screen face's dark page
    return start + define + "\\begin{tcolorbox}[" + ",".join(o for o in opts if o) + "]\n\\texignboxed\n" + body + "\n\\end{tcolorbox}"


def _columns_latex(m: dict, cols: list[list[str]]) -> str:
    """Columns side by side (one minipage each, the gap between, a line if asked) or flowing (multicols, a column break after each list)."""
    gap = GAPS[m["gap"]]
    texts = ["\n\n".join(x for x in c if x) for c in cols]
    if m["mode"] == "flow":
        rule = "0.4pt" if m["rule"] else "0pt"
        inner = "\n\\columnbreak\n".join(t or "~" for t in texts)
        return (rf"{{\setlength{{\columnsep}}{{{gap}}}\setlength{{\columnseprule}}{{{rule}}}\def\columnseprulecolor{{\color{{rule}}}}"
                + "\n" + rf"\begin{{multicols}}{{{len(texts)}}}" + "\n\\texignboxed\n" + inner + "\n" + r"\end{multicols}}")
    weights = WIDTHS[m["widths"]]
    total = sum(weights)
    pos = {"top": "t", "middle": "c", "bottom": "b"}[m.get("align", "top")]
    n = len(weights)
    cells = (m.get("cell_align") or []) + ["left"] * n
    lead = {"left": r"\raggedright", "center": r"\centering", "right": r"\raggedleft"}
    out = ["\\par\\medskip\\noindent"]
    for k, (w, t) in enumerate(zip(weights, texts)):
        if k:
            out.append(r"\hfill{\color{rule}\vrule}\hfill" if m["rule"] else r"\hfill")
        width = rf"\dimexpr {w / total:.4f}\linewidth - {(n - 1) / n:.4f}\dimexpr {gap}\relax\relax"
        # each column keeps its own alignment: logos left, centre and right; two signatures each centred under its own column
        out.append(rf"\begin{{minipage}}[{pos}]{{{width}}}" + "\n\\texignboxed" + lead[cells[k]] + "\n" + (t or "~") + "\n" + r"\end{minipage}")
    out.append("\\par\\medskip")
    return "\n".join(out)


def markdown(conn: sqlite3.Connection, doc: dict) -> str:
    """The document as one Markdown file: its text, notes, tables and exercises; what only prints (cover, contents) is left out."""
    out = [f"# {doc['title']}"] + ([f"*{doc['subtitle']}*"] if doc["subtitle"] else [])
    me = {**settings.front(conn), **doc.get("details", {})}
    lang = doc["design"].get("lang") or ""
    exam = exam_result(conn, doc)
    first = exam.variants[0] if exam and exam.variants else None
    doc = printed_parts(doc)
    for m in walk(doc["modules"]):
        kind = m["type"]
        if kind == "text":
            out += ([f"## {m['heading']}"] if m["heading"] else []) + [m["body"]]
        elif kind in ("notes", "appendix"):
            for note in _notes(conn, m["sources"]):
                out += [f"## {note['title']}", notebook_markdown.blocks_to_markdown(note["blocks"])]
        elif kind == "picture" and m["src"]:
            out.append(f"![{m['caption']}]({m['src']})")
        elif kind == "map":
            out.append(f"*{i18n.gettext(map_figures.LINE)}*")
        elif kind == "table" and m["rows"]:
            rows = m["rows"]
            width = max(len(r) for r in rows)
            cells = [r + [""] * (width - len(r)) for r in rows]
            out.append("\n".join(["| " + " | ".join(cells[0]) + " |", "|" + " --- |" * width] + ["| " + " | ".join(r) + " |" for r in cells[1:]]))
        elif kind in ("exercises", "bank"):
            items = resolve_items(conn, m["items"]) if kind == "exercises" else _bank_items(first, m)
            out += ([f"## {m['title']}"] if m["title"] else []) + questions.markdown(items)
        elif kind in made.MODULES:
            out += made.markdown(m, me, lang)
        elif kind == "answers":
            ex = [it for x in walk(doc["modules"]) if x["type"] in ("exercises", "bank")
                  for it in (resolve_items(conn, x["items"]) if x["type"] == "exercises" else _bank_items(first, x))]
            out += [f"## {m['title'] or 'Answers'}"] + [f"{k}. {questions.answer_text(it)}" for k, it in enumerate([i for i in ex if i["type"] != "text"], 1)]
    return "\n\n".join(p for p in out if p) + "\n"


# --------------------------------------------------------------------------- the preview (paper in the designer)

_KEEP = {"b", "strong", "i", "em", "u", "s", "sup", "sub", "code", "mark", "br", "small"}


class _Clean(HTMLParser):
    """A note's inline markup with only harmless tags left; everything else becomes its text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "sup" and "cdx-footnote-ref" in (a.get("class") or "") and a.get("data-note"):
            # a footnote: its mark here, its text for the foot of the page the preview puts it on (as notes=foot prints)
            self.out.append(f'<sup class="dp-fn" data-note="{html.escape(clean(a["data-note"]))}">')
        elif tag in _KEEP:
            self.out.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in _KEEP and tag != "br":
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        self.out.append(html.escape(data))


def clean(markup: str) -> str:
    p = _Clean()
    p.feed(markup or "")
    p.close()
    return "".join(p.out)


def _items_html(items: list, ordered: bool) -> str:
    tag = "ol" if ordered else "ul"
    parts = []
    for it in items:
        text = (it.get("content") or it.get("text") or "") if isinstance(it, dict) else str(it)
        sub = _items_html(it.get("items") or [], ordered) if isinstance(it, dict) and it.get("items") else ""
        parts.append(f"<li>{clean(text)}{sub}</li>")
    return f"<{tag}>{''.join(parts)}</{tag}>"


def body_offset(m: dict, depth: int, book: bool, blocks: list[dict]) -> int:
    """Where a Text part's highest heading prints, 0 being a section (István 2026-12-20, heading normalisation): fitted just under
    the part's own place (its heading, the section or columns that hold it, a book's chapter), or as written (# a section)."""
    if m.get("headings") == "keep":
        used = [int((b.get("data") or {}).get("level") or 2) for b in blocks or [] if b.get("type") == "header"]
        return max(0, min(used, default=1) - 1)
    place = (-1 if book else 0) if depth == 0 else (0 if book else 1)  # the level its own heading prints at
    return max(0, place + (1 if m.get("heading") else 0))


def blocks_html(blocks: list[dict], level: int = 2) -> str:
    """A note's blocks as plain HTML for the paper preview (figures by their source, no scripts)."""
    out = []
    top = min((int((b.get("data") or {}).get("level") or 2) for b in blocks or [] if b.get("type") == "header"), default=1)
    for b in blocks or []:
        data, kind = b.get("data") or {}, b.get("type")
        if kind == "paragraph":
            out.append(f"<p>{clean(data.get('text', ''))}</p>")
        elif kind == "header":
            h = min(6, level + 1 + max(0, int(data.get("level") or 2) - top))  # as the print: the note's highest heading is a section
            out.append(f"<h{h}>{clean(data.get('text', ''))}</h{h}>")
        elif kind == "list":
            out.append(_items_html(data.get("items") or [], data.get("style") == "ordered"))
        elif kind == "quote":
            out.append(f"<blockquote>{clean(data.get('text', ''))}</blockquote>")
        elif kind == "callout":
            out.append(f"<aside class=\"dp-callout\"><b>{clean(data.get('title', ''))}</b> {clean(data.get('message', ''))}</aside>")
        elif kind == "code":
            out.append(f"<pre>{html.escape(data.get('code') or '')}</pre>")
        elif kind == "delimiter":
            out.append("<p class=\"dp-delim\">* * *</p>")
        elif kind == "table":
            out.append(_table_html(data.get("content") or [], bool(data.get("withHeadings"))))
        elif kind == "timeline":  # as texign-structures' timeline prints it: dates in a column, a dot per event on a line, the text beside
            rows = "".join(f'<div class="dp-tl-row"><span class="dp-tl-date">{html.escape(str(it.get("date") or ""))}</span><span class="dp-tl-dot"></span>'
                           f'<div class="dp-tl-text">{f"<b>{clean(it.get("title") or "")}</b>" if it.get("title") else ""}'
                           f'{f"<div>{clean(it.get("description") or "")}</div>" if it.get("description") else ""}</div></div>'
                           for it in data.get("items") or [] if isinstance(it, dict))
            out.append(f'<div class="dp-timeline">{rows}</div>')
        elif kind == "image":
            for img in data.get("images") or ([{"src": data["url"]}] if data.get("url") else []):
                src = img.get("src") or ""
                if map_figures.is_old(src):
                    out.append(f"<p class=\"dp-moved\">{html.escape(i18n.gettext(map_figures.LINE))}</p>")
                elif src.startswith("data:image/"):
                    out.append(f"<figure><img src=\"{html.escape(src)}\" alt=\"\">"
                               f"<figcaption>{clean(data.get('caption') or '')}</figcaption></figure>")
    return "\n".join(out)


def _table_html(rows: list, headings: bool, every_wraps: bool = False) -> str:
    """The preview's table, with the print's column widths: as in notebook_latex._table a short column keeps its text's width
    (class is-n) and the long ones share the rest of the line equally (is-x); a long table (`every_wraps`) shares it all."""
    rows = [r for r in rows if r]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    longest = [max((len(r[c]) if c < len(r) and isinstance(r[c], str) else 0) for r in rows) for c in range(width)]
    wraps = [every_wraps or n > notebook_latex.TABLE_SHORT for n in longest]
    share = f' data-style="width: {100 / sum(wraps):.2f}%"' if any(wraps) else ""
    out = []
    for i, r in enumerate(rows):
        cells = [(f'<span class="dp-answer-cell">{clean(c[1:])}</span>' if isinstance(c, str) and c.startswith("\x00") else clean(c if isinstance(c, str) else "")) for c in r] + [""] * (width - len(r))
        tag = "th" if headings and i == 0 else "td"
        out.append("<tr>" + "".join(f'<{tag} class="is-{"x" if wraps[c] else "n"}"{share if wraps[c] and i == 0 else ""}>{x}</{tag}>' for c, x in enumerate(cells)) + "</tr>")
    return "<table>" + "".join(out) + "</table>"


def preview(conn: sqlite3.Connection, doc: dict, answers: bool = False, variant: int = 0) -> dict:
    """What the paper preview shows, module by module: {id, type, html or fields}, the theme's colours and the outline. `answers`
    shows the answer sheet; an exam from the bank shows one of its variants."""
    doc = printed_parts(doc)
    d = doc["design"]
    colors = {**themes.BORDO, "paper": "#ffffff", "write": "#8c939a", **(themes.palette(conn, d["theme"]) or {}), **(face_colors(doc) or {})}
    doc, front = resolved(conn, doc)
    outline, key, grid = [], [], []
    state = {"numbered": 0, "exercise": 0, "prefix": "", "section": ""}
    lang = d["lang"] if d["lang"] in i18n.LANGS else ""
    exam = exam_result(conn, doc)
    shown = exam.variants[max(0, min(variant, len(exam.variants) - 1))] if exam and exam.variants else None
    short: dict[str, int] = {}
    for s_ in exam.shortages if exam else []:
        bid = questions.bank_parts(doc["modules"])[s_.block]["id"]
        short[bid] = short.get(bid, 0) + s_.missing

    def questions_part(part: dict, items: list[dict]) -> None:
        part["items"] = [questions.view(it, answers) for it in items]
        if items:
            state["exercise"] += 1
            part["number"] = state["exercise"]
            letters = question_labels(doc.get("look"), items, part.get("title") or "")
            pts = [it.get("points") or 0 for it in items if it["type"] != "text"]
            if any(pts) and (doc.get("look") or {}).get("exercise") == "section":  # the rule on its heading: "(10 × 1p)"
                short = (doc.get("look") or {}).get("points") == "short"
                each = len(set(pts)) == 1
                n, p = (len(pts), pts[0]) if each else (1, sum(pts))
                worth = f"{p:g}p" if short else (i18n.gettext("1 point") if p == 1 else i18n.gettext("%(a)s points", a=f"{p:g}"))
                part["rule"] = f"({n} × {worth})" if n > 1 else f"({worth})"
            rows = [(next(letters), it) for it in items if it["type"] != "text"]
            number, inline = f"{state['prefix']}{state['exercise']}", len(rows) == 1 and not part.get("title") and not part.get("bank")
            key.append({"number": number, "short": inline, "rows": [(x, questions.answer_text(it, lang), it.get("criteria") or []) for x, it in rows],
                        "points": sum(float(it.get("key_points", it.get("points")) or 0) for x, it in rows), "section": state["section"]})
            grid.append({"number": number, "short": inline, "rows": [r for x, it in rows for r in questions.grid_rows(it, x, lang)]})

    book = d["doc_class"] == "book"

    def one(m: dict, siblings: list[dict], depth: int = 0) -> dict:
        part = {"id": m["id"], "type": m["type"], "label": MODULES[m["type"]][0], **{k: m[k] for k in LAYOUT if k in m}, **{k: m[k] for k in ("qgap", "qnext") if m.get(k)}}
        if m["type"] in PART_LAYOUTS:
            part["layout"] = layout_of(doc, m, m["type"])
            if m["type"] == "title" and screen_title(doc, m):
                part["layout"] = "screen"
        if m["type"] == "title":
            part["thesis"] = {k: m.get(k, "") for k in THESIS}
            part["details"] = title_details(m, doc, lang)
            part["sides"] = header_sides(m, part["details"])
            part.update(instructions=blocks_html(notebook_markdown.markdown_to_blocks(m["instructions"])) if m.get("instructions") else "")
        kind = m["type"]
        try:
            if kind in ("notes", "appendix"):
                notes = _notes(conn, m["sources"])
                part["notes"] = []
                for note in notes:
                    state["numbered"] += 1
                    part["notes"].append({"title": note["title"], "number": state["numbered"], "html": blocks_html(note["blocks"])})
                    outline.append(note["title"])
                if kind == "appendix" and m.get("heading"):
                    outline.append(m["heading"])
                    part["heading"] = m["heading"]
                    part["html"] = blocks_html(notebook_markdown.markdown_to_blocks(m.get("body") or ""))
            elif kind == "text":
                part["heading"] = m["heading"]
                if m["heading"]:
                    outline.append(m["heading"])
                blocks = notebook_markdown.markdown_to_blocks(m["body"])
                part["html"] = blocks_html(blocks, 2 + body_offset(m, depth, book, blocks))  # body h3 = a section, as the print
            elif kind == "map":
                part["moved"], part["href"] = map_figures.LINE, map_figures.link(conn, m["src"])
            elif kind == "cover":
                part["design"] = cover_of(doc["design"])
                part["src"] = "/explorer/files/open?path=" + html.escape(m["src"]) if m.get("src") and part["design"] in PICTURE_COVERS else ""
                got = _picture(conn, m["src"]) if part["src"] else None
                part["tone"] = photo_look(got[0])[1] if got else {"tone": "light", "top": 0.55, "foot": 0.5, "levels": False}
            elif kind == "picture":
                part["src"] = "/explorer/files/open?path=" + html.escape(m["src"]) if m["src"] else ""
                part["caption"] = m["caption"]
                part["labels"], part["label_lines"] = m["labels"], m["label_lines"]
            elif kind == "quote":
                part.update(html=blocks_html(notebook_markdown.markdown_to_blocks(quote_lines(m["body"]))), author=m["author"], ref=m["ref"])
            elif kind == "wordbank":
                part.update(title=m["title"], words=_bank_words(m))
            elif kind == "divider":
                part.update(style=m["style"], size=m["size"])
            elif kind == "table":
                part["caption"] = m["caption"]
                part["html"] = _table_html([[("\x00" + c[1:].strip()) if isinstance(c, str) and c.startswith("=") else c for c in r] for r in m["rows"]], m["headings"], bool(m.get("long")))
            elif kind == "exercises":
                part["title"] = m["title"]
                questions_part(part, resolve_items(conn, m["items"]))
            elif kind == "bank":
                part.update(title=m["title"], bank=True, qtype=m["qtype"], count=m["count"], teaching=exam is not None)
                questions_part(part, _bank_items(shown, m))
                if m["qtype"] == "map":  # an old blank map, removed with Atlas
                    part["moved"], part["href"] = map_figures.LINE, map_figures.link(conn, "/atlas/maps/" + m["map"]) if m["map"] else ""
                part["short"] = short.get(m["id"], 0)
            elif kind == "grid":
                filled = [g for g in grid if g["rows"]]
                # a sheet of its own, as it prints: the name line, the title in the middle, the one line that says how
                part.update(title=m["title"], grid=filled, how=made.grid_how([r for g in filled for r in g["rows"]], lang) if filled else "",
                            names=[(f, i18n.translate(made.NAME_WORDS[f], lang or None)) for f in ("name", "cls", "date")])
            elif kind == "answers":
                start = float((doc.get("look") or {}).get("pts_start") or 0) if kind_of_doc(doc) == "worksheet" else 0
                groups: list[dict] = []  # the key under each top-level section's heading, when the part splits it (István 2026-12-12)
                for ex in key:
                    if not groups or (m.get("by_section") and groups[-1]["head"] != ex["section"]):
                        groups.append({"head": ex["section"] if m.get("by_section") else "", "key": []})
                    groups[-1]["key"].append({**ex, "flow": bool(m.get("flow") == "inline" and not any(r[2] for r in ex["rows"]))})
                part.update(title=m["title"], key=list(key), groups=groups, show="answers", start=start)  # the key prints on the answer sheet only
            elif kind == "glossary":
                part["title"] = m["title"]
                part["terms"] = _glossary(conn, [n["uid"] for n in _all_notes(conn, doc) if n.get("uid")])
            elif kind in ("bibliography", "contents"):
                part["title"] = m["title"]
                if kind == "bibliography":  # it prints only when a note cites a work or a map has a source (István 2026-12-20)
                    part["cited"] = _cites_anything(doc["modules"])
            elif kind == "chapters":
                part.update(intro=m["intro"], chapters=[])
                for chapter in chapters_of(conn, m, lang or None):
                    outline.append(chapter["name"])
                    part["chapters"].append({"name": chapter["name"], "terms": chapter["terms"], "check": chapter["check"],
                                             "notes": [{"title": n["title"] or "Untitled", "html": blocks_html(n["blocks"])} for n in chapter["notes"]]})
            elif kind in made.MODULES:
                part.update(made.preview(m, front, lang, blocks_html))
            elif kind == "section":
                if m.get("restart"):
                    state.update(exercise=0, prefix=m["restart"] + ".")
                part.update(title=m["title"], label=section_label(m, siblings, d.get("lang", "")), frame=m["frame"], color=m["color"],
                            keep=m["keep"], newpage=m["newpage"], head=m.get("head", "heading"), children=[one(x, [y for y in m["children"] if y["type"] == "section" and y["numbering"] != "none"], depth + 1) for x in m["children"]])
            elif kind == "columns":
                part.update(mode=m["mode"], widths=list(WIDTHS[m["widths"]]), gap=m["gap"], rule=m["rule"], align=m["align"], cell_align=m.get("cell_align") or [],
                            cols=[[one(x, [y for y in c if y["type"] == "section" and y["numbering"] != "none"], depth + 1) for x in c] for c in m["cols"]])
        except DocumentError as exc:
            part["error"] = str(exc)
        return part

    top = [y for y in doc["modules"] if y["type"] == "section" and y["numbering"] != "none"]
    parts = []
    for m in doc["modules"]:
        state["section"] = section_label(m, top, d.get("lang", "")) if m["type"] == "section" else ""
        parts.append(one(m, top))
    for p in parts:
        if p["type"] == "contents":
            p["outline"] = outline
    look = doc.get("look") or clean_look({})
    furniture = None
    if any(look["header"] + look["footer"]):
        furniture = {k: [_pieces(x, doc) for x in look[k]] for k in ("header", "footer")}
    elif STYLES[style_of(doc)]["runhead"] == "centred" and kind_of_doc(doc) != "slides":
        # \texignrunhead{centred}: the article's title (a book's chapter) centred on top, the page number at the foot
        top = [{"k": "chapter"}] if doc["design"]["doc_class"] == "book" else [{"t": doc["title"]}]
        furniture = {"header": [[], top, []], "footer": [[], [{"k": "page"}], []], "runhead": True}
    info = None
    if exam:
        info = {"names": [v["name"] for v in exam.variants], "index": exam.variants.index(shown) if shown else 0,
                "short": sum(s.missing for s in exam.shortages)}
    key = style_of(doc)
    style = {"key": key.removesuffix("-print"), "print": bool(STYLES[key].get("print")), "face": STYLES[key]["face"], "scope": "classroom" if kind_of_doc(doc) == "worksheet" else "papers", "kind": kind_of_doc(doc), "density": density_of(doc), "numbers": STYLES[key]["numbers"],
             "callouts": STYLES[key]["callouts"], "chapter": layout_of(doc, None, "chapter"), "points": total_points(doc), "year": (doc.get("date") or "")[:4],
             "made": face_of(doc), "frame": bool(STYLES[key].get("frame")), "heavy": bool(STYLES[key].get("heavy")), "page": page_box(doc)}
    written = notebook_latex._doc_date(doc.get("date") or "", (doc.get("design") or {}).get("lang") or "")  # as \date prints it
    return {"parts": parts, "colors": colors, "front": front, "doc": {**doc, "look": look, "written_date": written}, "furniture": furniture, "answers": answers, "exam": info, "style": style,
            "variant_name": shown["name"] if shown else ""}


def _pieces(text: str, doc: dict) -> list[dict]:
    """A header or footer slot for the pages preview: plain words, and {page}, {pages} and {name} kept as marks."""
    out, last = [], 0
    for m in re.finditer(r"\{(" + "|".join(TOKENS) + r")\}", text):
        out.append({"t": text[last:m.start()]})
        key = m.group(1)
        total = total_points(doc)
        points = (i18n.translate(i18n.N_("1 point") if total == 1 else i18n.N_("%(a)s points"), (doc.get("design") or {}).get("lang") or None) % {"a": f"{total:g}"}) if total else ""
        out.append({"k": key} if key in ("page", "pages", "name", "variant") else {"t": {"title": doc["title"], "author": doc.get("author") or "", "date": doc.get("date") or "", "total": points}[key]})
        last = m.end()
    out.append({"t": text[last:]})
    return [x for x in out if x.get("k") or x["t"]]


def picture_data(conn: sqlite3.Connection, src: str) -> str:
    got = _picture(conn, src)
    return f"data:image/{'jpeg' if got[1] == 'jpg' else 'png'};base64," + base64.b64encode(got[0]).decode() if got else ""


def pdf(conn: sqlite3.Connection, doc: dict, variant: str = "", exam=None, every: bool = False, on_stage=None) -> bytes:
    """The PDF Texign prints from the document (a build takes some seconds: jobs.py runs it in the background); `variant` "answers"
    prints the answer sheet, `every` all the variants of an exam. `on_stage` hears each step of the build as it starts."""
    import tempfile
    from pathlib import Path

    from .. import module_workers, notebook_export

    root = notebook_export.texign_root(conn)
    if root is None or not notebook_export.texign_ready(conn):
        raise DocumentError("Texign or TeX Live (LuaLaTeX, Biber) is not installed on the server. On a server run: sudo curodav-ctl texign install")
    source, collected = latex(conn, doc, variant, exam, every)
    with tempfile.TemporaryDirectory(prefix="curodav-document-") as tmp:
        folder = Path(tmp)
        (folder / "document.tex").write_text(source, encoding="utf-8")
        for name, data in collected.images.items():
            (folder / name).write_bytes(data)
        command = ["bash", str(root / "tools" / "texign-build"), str(folder / "document.tex")]
        if on_stage:
            code, log = building.run(command, folder, on_stage)
        else:
            code, log = module_workers.run_limited(command, cwd=folder, timeout=600)
        out = folder / "document.pdf"
        if code != 0 or not out.is_file():
            lines = [line.strip() for line in log.splitlines() if line.strip()]
            raise DocumentError("Texign could not print the document. " + " ".join(lines[-6:])[:600])
        return out.read_bytes()


def exam_zip(conn: sqlite3.Connection, doc: dict, on_stage=None) -> bytes:
    """An exam's print: every variant one after the other (each from page 1, on an odd page when printed on both sides) and the same
    with the answers filled in, each followed by its answer key when the exam has one."""
    import zipfile

    exam = exam_result(conn, doc)
    if exam is None or not exam.variants:
        raise DocumentError("Turn on the Teaching module to print the variants of an exam")
    name = file_name(doc)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        part = lambda sheet: (lambda step: on_stage(f"{sheet}:{step}")) if on_stage else None  # "exams:pass:2"
        z.writestr(f"{name} - " + i18n.gettext("exams") + ".pdf", pdf(conn, doc, "", exam, True, on_stage=part("exams")))
        z.writestr(f"{name} - " + i18n.gettext("answers") + ".pdf", pdf(conn, doc, "answers", exam, True, on_stage=part("answers")))
    return buffer.getvalue()


def tex_zip(conn: sqlite3.Connection, doc: dict) -> bytes:
    import zipfile

    source, collected = latex(conn, doc)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(file_name(doc) + ".tex", source)
        for name, data in collected.images.items():
            z.writestr(name, data)
    return buffer.getvalue()


def file_name(doc: dict) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", doc.get("title") or "Untitled").strip(" .")[:120] or "Untitled"
