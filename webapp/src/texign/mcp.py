"""Texign's MCP tools, thin wrappers over `service`. They are listed only while the module is on. Nothing is deleted through MCP."""

from __future__ import annotations

from typing import Any

from .. import access_tokens
from ..api_write import EditError
from . import service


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
    "bibliography, theme, cover (none, plain, modern), colophon (1 or 0). Anything left out comes from the defaults. See document_options.")}


def tools(tool) -> list:
    """The Tool records, built with mcp_server's own class."""
    return [
        tool("build_document", "Build a PDF",
             "Queues a Texign PDF of notes and Markdown files and returns the build; follow it with get_build. Give spec, or text "
             "such as '--article a.md, Some note --tag university --cite chicago', or a saved recipe (spec then changes it). The PDF "
             "is saved in Files under Home/Documents/Exports.",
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
