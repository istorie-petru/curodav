"""The routers and file types of the core apps (Notebook, Library, Finance, Academic, Accounts), declared in one place so main.py names no module.

Declaration order is mount order. The citation routers come before the notebook one because the notebook router has paths that would catch theirs.
"""

from __future__ import annotations
from . import i18n

from . import art, book_find, captures, module_kit, modules, music, teaching, teaching_docs, music_care, music_listening, video  # noqa: F401  they register their module and schemas
from .texign import jobs as texign_jobs  # noqa: F401  registers the Texign module, its table and its worker
from .atlas import jobs as atlas_jobs  # noqa: F401  registers the Atlas module, its table and its worker


def _r(path: str, name: str):
    def load():
        import importlib

        return getattr(importlib.import_module(path, __package__), name)

    return load


modules.route("library", _r(".routers.sound", "router"))
modules.route("library", _r(".routers.sound_care", "router"))
modules.route("library", _r(".routers.pineart", "router"))
modules.route("library", _r(".routers.plack", "router"))
modules.route("library", _r(".routers.opds", "router"))
modules.route("captures", _r(".routers.captures", "router"))
modules.route("captures", _r(".routers.captures_web", "router"))
modules.route("library", _r(".routers.media", "router"))
modules.route("notebook", _r(".routers.notebook_highlights", "router"))
modules.route("library", _r(".routers.media", "settings_router"))
modules.route("library", _r(".routers.media", "calibre_router"))
modules.route("library", _r(".routers.notebook", "legacy_citations_router"))
modules.route("library", _r(".routers.notebook", "citations_router"))
modules.route("notebook", _r(".routers.notebook", "glossary_router"))
modules.route("notebook", _r(".routers.notebook_export", "router"))
modules.route("notebook", _r(".routers.notebook_markdown", "router"))
modules.route("notebook", _r(".routers.notebook", "router"))
modules.route("notebook", _r(".routers.notebook", "field_settings_router"))
modules.route("notebook", _r(".routers.notebook", "frontmatter_settings_router"))
modules.route("texign", _r(".texign.router", "router"))
modules.route("texign", _r(".texign.api", "router"))
modules.route("texign", _r(".texign.page", "router"))
modules.route("texign", _r(".routers.settings_apps", "pdf_router"), guard=False)  # before Texign's /{view}; open while Documents or Atlas is on
modules.route("texign", _r(".routers.settings_apps", "moved_router"), guard=False)
modules.route("texign", _r(".texign.page", "settings_router"))
modules.route("atlas", _r(".atlas.page", "router"))
modules.route("texign", _r(".routers.settings_apps", "documents_router"))
modules.route("captures", _r(".routers.settings_apps", "captures_router"))
modules.route("notebook", _r(".routers.settings_apps", "feeds_router"), guard=False)
modules.route("finance", _r(".routers.finance", "router"))
modules.route("finance", _r(".routers.finance", "settings_router"))
modules.route("finance", _r(".routers.finance", "old_settings_router"), guard=False)
modules.route("library", _r(".routers.explorer_books", "router"))
modules.route("notebook", _r(".routers.explorer_files", "router"), guard=False)
modules.route("notebook", _r(".routers.explorer_feeds", "router"), guard=False)
modules.route("notebook", _r(".routers.feeds_page", "router"), guard=False)
modules.route("notebook", _r(".routers.settings_sidebar", "router"), guard=False)
modules.route("notebook", _r(".routers.explorer_open", "router"), guard=False)
modules.route("notebook", _r(".routers.explorer", "router"), guard=False)  # lists notes and entries of whichever of Notebook and Library is on


def _explorer_redirect(path, params):
    from .routers.explorer import legacy_page

    return legacy_page(path, params)


modules.redirect(_explorer_redirect)
for _name in ("app_router", "router", "legacy_router", "notes_router"):
    modules.route("academic", _r(".university", _name), guard=False)  # these routers check the module themselves
for _name in ("router", "legacy_router"):
    modules.route("academic", _r(".university_discipline", _name), guard=False)
modules.route("teaching", _r(".routers.teaching", "router"))
modules.route("teaching", _r(".routers.teaching", "settings_router"))
modules.route("library", _r(".routers.settings_libraries", "router"), guard=False)
for _name in ("router", "settings_router"):
    modules.route("library", _r(".routers.music", _name))
for _name in ("router", "settings_router"):
    modules.route("accounts", _r(".routers.accounts", _name), guard=False)

for _file_type in (
    modules.FileType("note", "Note", "notebook", (".cnote",), "notebook", "editor"),
    modules.FileType("markdown", "Markdown", "notebook", (".md",), "file-text", "editor"),
    modules.FileType("pdf", "PDF", "notebook", (".pdf",), "file-text", "pdf"),
    modules.FileType("book", "Book", "library", (".epub", ".mobi"), "book", "reader"),
    modules.FileType("image", "Image", "library", (".jpg", ".jpeg", ".png", ".svg", ".webp"), "image", "image"),
    modules.FileType("audio", "Audio", "library", (".mp3", ".flac", ".wav", ".ogg"), "music", "audio"),
    modules.FileType("video", "Video", "library", (".mp4", ".mkv", ".webm"), "film", "video"),
):
    modules.register_file_type(_file_type)


def _library_search(conn, q, limit):
    from . import db

    needle = q.lower()
    hits = [c for c in db.list_citations(conn) if needle in (c.get("title") or "").lower()][:limit]
    return [{"title": c["title"], "url": f"/library/{c['uid']}", "subtitle": i18n.N_("Library")} for c in hits]


def _finance_search(conn, q, limit):
    from . import finance

    rows = finance.list_transactions(conn, {"q": q, "sort": "date", "dir": "desc"}, limit=limit)
    return [{"title": t.get("description") or "Transaction", "url": f"/finance/transactions/{t['uid']}/edit", "subtitle": "Finance · " + (t.get("date") or "")} for t in rows]


modules.search_provider("library", _library_search)
modules.search_provider("finance", _finance_search)


def _captures_search(conn, q, limit):
    from . import captures_search

    return [{k: h[k] for k in ("title", "url", "subtitle")} for h in captures_search.hits(conn, q, limit)]


modules.search_provider("captures", _captures_search)
