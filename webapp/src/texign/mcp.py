"""Texign's MCP tools, thin wrappers over `service`. They are listed only while the module is on. Nothing is deleted through MCP."""

from __future__ import annotations

from typing import Any

from .. import access_tokens
from ..api_write import EditError
from . import doc_guide, doc_tools, service


def _need_notes(token: dict) -> None:
    if token and not access_tokens.has_scope(token, "read:notes"):
        raise EditError("forbidden", "This needs the read:notes scope too")


def _writes(call):
    def run(conn, args: dict[str, Any], token: dict[str, Any]):
        _need_notes(token)
        return call(conn, args)

    return run


def _s(description: str) -> dict[str, Any]:
    return {"type": "string", "description": description}


_SPEC = {"type": "object", "description": (
    "What to build: sources (list of 'note:<uid or title>', 'tag:<name>', 'space:<name>', 'file:<path.md>'), title, doc_class "
    "(article or book), lang (ro, en, fr), notes (foot, margin, end), citations (chicago, academia, ...), sides, together, "
    "bibliography, theme, cover (none, plain, modern), colophon (1 or 0), and for books notenumbers (chapter: restart each chapter, "
    "or run) and endnotes (chapter: end of each chapter, or book: one list at the end under a heading per chapter). Anything left out comes from the defaults. See document_options.")}


_DOC = _s("The document: its uid, its path in Files (α/Documents/….document.json) or its exact title.")
_PARTS = {"type": "array", "items": {"type": "object"}, "description": (
    "Parts in reading order, each an object with a type and its fields; sections hold 'children', columns hold 'cols' (a list per "
    "column). document_guide topics 'parts' and 'questions' give every field.")}
_STEPS = {"type": "array", "items": {"type": "object"}, "description": (
    "Applied in order, all or none. Each has 'do': "
    "set {title, subtitle, author, date, keywords, kind, theme, style, print_friendly, colors, lang, look:{}, design:{}, details:{}, exam:{}}; "
    "add {part or parts, then where: after:<id> | before:<id> | into:<section or columns id> (+ column:<n>), else at the end}; "
    "change {id, fields:{…}} (a question's fields go in fields.item); move {id, after|before|into(+column)}; remove {id} (a part, "
    "never the document); restore {version} (a version get_document lists, kept before each edit).")}
_SETUP = {
    "kind": _s("worksheet, article, book, plan or slides."), "theme": _s("texign, academic or classroom; the kind's own when left out."),
    "style": _s("compact, normal or loose; the kind's own when left out."), "lang": _s("The document's language, such as ro or en."),
    "subtitle": _s("A subtitle."), "author": _s("The author; the cover details' when left out."),
    "keywords": {"type": "array", "items": {"type": "string"}, "description": "Keywords of the whole document (the bank's, for worksheets)."},
    "look": {"type": "object", "description": "Only the look choices to change (document_guide topic 'look')."},
    "exam": {"type": "object", "description": "For exams from the bank: variants, overlap, shuffle, total, duplex."},
    "print_friendly": {"type": "boolean", "description": "Ink and greys only."},
    "colors": _s("The colour palette: texign or one of the user's own themes."),
}


def tools(tool) -> list:
    """The Tool records, built with mcp_server's own class."""
    return [
        tool("document_guide", "How to build a good document",
             "Read this before creating or changing a document: how a good worksheet, exam, article, book, plan or slides is built in "
             "Curodav, the house rules, and every part, question type and look choice. topic: start (the "
             "default), worksheet, exam, article, book, maker (plan, slides), parts, questions, look, values "
             "(every allowed value as JSON).",
             {"topic": _s("start, worksheet, exam, article, book, maker, parts, questions, look or values.")}, (),
             lambda c, a, _t: doc_guide.guide(c, a.get("topic") or "start"), scope="read:files"),
        tool("list_documents", "List documents", "Designed documents in α > Documents, newest change first: uid, title, kind, parts.",
             {"q": _s("Words in the title."), "kind": _s("worksheet, article, book, letter, form, poster, plan, cv, slides or exam.")}, (),
             lambda c, a, _t: doc_tools.listing(c, a.get("q") or "", a.get("kind") or ""), scope="read:files"),
        tool("get_document", "Read a document",
             "A document's outline (every part's id, type, depth and one line), its revision (edit_document needs it), total points, "
             "the problems to fix before printing and the kept versions. show: full (also the whole document JSON, the default), "
             "outline, or markdown (the text as Markdown).",
             {"document": _DOC, "show": _s("full, outline or markdown.")}, ("document",),
             lambda c, a, _t: doc_tools.get(c, a["document"], a.get("show") or "full"), scope="read:files"),
        tool("create_document", "Create a document",
             "Creates a worksheet, article or book in α > Documents with all its parts in one go and returns its outline and "
             "problems. Read document_guide first. A Title part is added at the top when none is given.",
             {"title": _s("The title; also the file's name."), "parts": _PARTS, **_SETUP}, ("title",),
             lambda c, a, _t: doc_tools.create(c, a), scope="write:files"),
        tool("edit_document", "Change a document",
             "Changes a document in steps, all or none, after keeping the version before. Name the revision get_document gave: when "
             "the user changed it since, nothing is changed. Returns the new outline, revision and problems.",
             {"document": _DOC, "revision": _s("The revision get_document or the last edit returned."), "steps": _STEPS},
             ("document", "revision", "steps"),
             lambda c, a, _t: doc_tools.edit(c, a["document"], a["revision"], a["steps"]), scope="write:files"),
        tool("copy_document", "Copy a document", "A copy of a document beside it, to change without touching the original.",
             {"document": _DOC, "title": _s("The copy's title; 'Copy of …' when left out.")}, ("document",),
             lambda c, a, _t: doc_tools.duplicate(c, a["document"], a.get("title") or ""), scope="write:files"),
        tool("print_document", "Print a document",
             "Queues the PDF of a designed document: what sheet (the default), answers (the answer sheet) or exam (a ZIP of every "
             "variant and the answers). Follow it with get_build.",
             {"document": _DOC, "what": _s("sheet, answers or exam.")}, ("document",),
             lambda c, a, _t: doc_tools.print_document(c, a["document"], a.get("what") or "sheet"), scope="write:files"),
        tool("build_document", "Build a PDF",
             "Queues a Texign PDF of notes and Markdown files and returns the build; follow it with get_build. Give spec, or text "
             "such as '--article a.md, Some note --tag university --cite chicago', or a saved recipe (spec then changes it). The PDF "
             "is saved in Files under α/Documents/Exports.",
             {"spec": _SPEC, "text": _s("The short text form."), "recipe": _s("A saved recipe's name.")}, (),
             _writes(lambda c, a: service.build(c, {**(a.get("spec") or {}), **({"text": a["text"]} if a.get("text") else {})}, a.get("recipe") or "", "mcp")),
             scope="write:files"),
        tool("check_document", "Check a document before building",
             "Reads the sources of a spec, recipe or text form without building and lists what to fix (unknown sources, links to missing "
             "notes, figures without a caption, skipped heading levels, empty notes) with the word count, reading minutes and pages.",
             {"spec": _SPEC, "text": _s("The short text form."), "recipe": _s("A saved recipe's name.")}, (),
             lambda c, a, _t: service.check(c, {**(a.get("spec") or {}), **({"text": a["text"]} if a.get("text") else {})}, a.get("recipe") or "")),
        tool("set_cover_details", "Change cover details",
             "Changes what a cover and a colophon print: author, organization, department, role, contact, version, status, location, "
             "copyright (a year), docid. Empty text clears one.",
             {"details": {"type": "object", "description": "Only the details to change."}}, ("details",),
             _writes(lambda c, a: service.change_front(c, a["details"])), scope="write:files"),
        tool("get_build", "Check a build", "State (queued, running, done or failed), the file in Files once done, or why it failed.",
             {"id": _s("The build's id.")}, ("id",), lambda c, a, _t: service.job(c, a["id"])),
        tool("list_builds", "List builds", "Recent builds, newest first.", {}, (), lambda c, a, _t: service.builds(c)),
        tool("document_options", "Document options", "The allowed choices, the defaults, the themes with their colours and the source forms.",
             {}, (), lambda c, a, _t: service.options(c)),
        tool("list_recipes", "List document recipes", "Saved specs that can be built again by name.", {}, (),
             lambda c, a, _t: service.recipes(c), scope="read:files"),
        tool("save_recipe", "Save a document recipe", "Saves a spec under a name in Files; a recipe of that name is replaced.",
             {"name": _s("The recipe's name."), "spec": _SPEC}, ("name", "spec"),
             _writes(lambda c, a: service.save_recipe(c, a["name"], a["spec"])), scope="write:files"),
        tool("set_document_settings", "Change document defaults",
             "Changes the choices new documents start from: doc_class, lang, notes, citations, sides, together, bibliography, theme, format.",
             {"settings": {"type": "object", "description": "Only the choices to change."}}, ("settings",),
             _writes(lambda c, a: service.change_settings(c, a["settings"])), scope="write:files"),
        tool("save_theme", "Save a document theme",
             "Adds or changes a theme of the user's: colors holds hex values for any of ink, muted, rule, accent, example, remark, "
             "warning, source; the rest come from base. Colours too light to read on white are refused.",
             {"name": _s("Lowercase letters, digits, hyphens."), "colors": {"type": "object", "description": "Colour name to hex."},
              "base": _s("The theme a new one starts from.")}, ("name", "colors"),
             _writes(lambda c, a: service.save_theme(c, a["name"], a["colors"], a.get("base") or "texign")), scope="write:files"),
    ]
