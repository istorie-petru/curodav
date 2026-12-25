"""The modules that plug into the app: each has a key, a title and the Settings page that owns what it manages.

A module registers itself once (`register`). Its manifest says what it contributes: its routers (`route`, mounted by `mount` with the
module guard so core never names a module), the file types it opens in the explorer (`register_file_type`) and an optional worker
process that Curodav starts and stops (`register_worker`, run by `module_workers.py`). It may also add a page type (`register_page_type`) that a shelf can use, with its own
render function, and a Settings entry under Modules. A module that manages a shelf marks it (`label_config.managed_by`); the
shared shelf and tag edit functions then refuse changes from anyone else (`tags.assert_writable`). The app holds no
module-specific code. A module is off until it is turned on in Settings, General (stored in the database), or listed in the `CC_MODULES`
environment variable (comma separated keys), which forces it on.
"""

from __future__ import annotations
from . import i18n

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Module:
    key: str
    title: str
    settings_url: str
    icon: str = "puzzle"
    description: str = ""
    version: str = "1"


@dataclass(frozen=True)
class PageType:
    key: str
    label: str
    module: str
    render: Callable[..., Any]  # render(conn, request, name, label) -> Response, for a shelf set to this page type


@dataclass(frozen=True)
class FileType:
    """A kind of item the explorer lists: a real file by its extensions, or a virtual file by its own extension."""
    key: str
    label: str
    module: str
    extensions: tuple[str, ...] = ()
    icon: str = "file"
    viewer: str = ""  # the viewer that opens it: editor, pdf, image, audio, video, text, reader, download


@dataclass(frozen=True)
class Worker:
    """A separate process Curodav starts while the module is on and stops with the app."""
    module: str
    command: tuple[str, ...]
    cwd: str = ""
    env: tuple[tuple[str, str], ...] = ()
    prepare: Callable[[], dict[str, str]] | None = None  # more environment, worked out each time it starts (an app's port, data folder and secret)


@dataclass(frozen=True)
class Route:
    module: str
    loader: Callable[[], Any]  # returns an APIRouter, imported only when the app is built
    guard: bool = True  # False for a router that checks the module itself


MODULES: dict[str, Module] = {}
FILE_TYPES: dict[str, FileType] = {}
WORKERS: dict[str, Worker] = {}
ROUTES: list[Route] = []
REDIRECTS: list[Callable[[str, Any], str | None]] = []
MIGRATIONS: list[tuple[str, str, Callable[[Any], None]]] = []  # (module, key, apply(conn)), applied once each in declaration order
SEARCHES: dict[str, Callable[[Any, str, int], list[dict]]] = {}  # module -> search(conn, q, limit) for the global search
PAGE_TYPES: dict[str, PageType] = {}


def register(module: Module) -> Module:
    """Title and description show in the reader's language (i18n.Text); they still compare and store as the English."""
    from dataclasses import replace

    module = replace(module, title=i18n.N_(str(module.title)), description=i18n.N_(str(module.description)) if module.description else "")
    MODULES[module.key] = module
    return module


def register_page_type(page_type: PageType) -> PageType:
    PAGE_TYPES[page_type.key] = page_type
    return page_type


def register_file_type(file_type: FileType) -> FileType:
    FILE_TYPES[file_type.key] = file_type
    return file_type


def register_worker(worker: Worker) -> Worker:
    WORKERS[worker.module] = worker
    return worker


def route(module: str, loader: Callable[[], Any], guard: bool = True) -> None:
    """Declares one router of a module. Routers mount in declaration order, which matters where a path catches another's."""
    ROUTES.append(Route(module, loader, guard))


def mount(app) -> None:
    from fastapi import Depends

    for r in ROUTES:
        app.include_router(r.loader(), dependencies=[Depends(required(r.module))] if r.guard else [])
    _redirect_middleware(app)


def migration(module: str, key: str, apply: Callable[[Any], None]) -> None:
    """Declares one schema change of a module. Each module has its own series, recorded per module, so modules never share or
    reserve numbers; a change is applied once, in the order declared, whether or not the module is switched on."""
    MIGRATIONS.append((module, key, apply))


def run_migrations(conn) -> list[str]:
    """Applies the modules' pending changes and returns them as "module:key". A failing change is rolled back and stops the run."""
    from datetime import datetime, timezone

    conn.execute("CREATE TABLE IF NOT EXISTS module_migrations (module TEXT NOT NULL, key TEXT NOT NULL, applied_at TEXT NOT NULL, PRIMARY KEY (module, key))")
    done = {(r[0], r[1]) for r in conn.execute("SELECT module, key FROM module_migrations")}
    applied = []
    for module, key, apply in MIGRATIONS:
        if (module, key) in done:
            continue
        try:
            apply(conn)
            conn.execute("INSERT INTO module_migrations (module, key, applied_at) VALUES (?, ?, ?)", (module, key, datetime.now(timezone.utc).isoformat()))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        applied.append(f"{module}:{key}")
    return applied


def search_provider(module: str, search: Callable[[Any, str, int], list[dict]]) -> None:
    """A module's contribution to the global search: search(conn, q, limit) returns [{title, url, subtitle}]."""
    SEARCHES[module] = search


def search(conn, q: str, limit: int = 5) -> list[dict]:
    """Results from every enabled module's search provider, in module order."""
    out: list[dict] = []
    for module, find in SEARCHES.items():
        if is_enabled(module):
            out += [{**r, "module": module} for r in find(conn, q, limit)][:limit]
    return out


def redirect(rule: Callable[[str, Any], str | None]) -> None:
    """Sends a browser that opens an old page to its replacement. Only page loads are redirected (an HTML navigation, not a fetch or
    a fragment), and `?classic=1` opens the old page as it was."""
    REDIRECTS.append(rule)


def _redirect_middleware(app) -> None:
    from starlette.responses import RedirectResponse

    @app.middleware("http")
    async def _module_redirects(request, call_next):
        if (request.method == "GET" and REDIRECTS and "text/html" in request.headers.get("accept", "")
                and not request.headers.get("x-requested-with") and request.query_params.get("classic") != "1"):
            for rule in REDIRECTS:
                target = rule(request.url.path, request.query_params)
                if target:
                    return RedirectResponse(target, status_code=307)
        return await call_next(request)


def file_types() -> dict[str, FileType]:
    """The file types of the enabled modules."""
    return {k: t for k, t in FILE_TYPES.items() if t.module in enabled_keys()}


def get(key: str) -> Module:
    return MODULES.get(key) or Module(key, key.capitalize(), "/settings")


STORE_KEY = "modules_enabled"
_stored: set[str] = set()  # the modules turned on in Settings, read from the database at start and kept in step by `set_enabled`


LEGACY_KEYS = {"university": "academic"}  # the University module was renamed Academic; old settings and environments keep working


def forced_keys() -> set[str]:
    return {LEGACY_KEYS.get(k.strip(), k.strip()) for k in os.environ.get("CC_MODULES", "").split(",") if k.strip()}


def load_stored(conn) -> None:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (STORE_KEY,)).fetchone()
    _stored.clear()
    _stored.update(LEGACY_KEYS.get(k, k) for k in ((row[0] if row else "") or "").split(",") if k)


def set_enabled(conn, key: str, on: bool) -> None:
    """Turns a module on or off for good: the choice is stored in the database and takes effect at once."""
    if key not in MODULES:
        raise KeyError(key)
    (_stored.add if on else _stored.discard)(key)
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (STORE_KEY, ",".join(sorted(_stored))))
    conn.commit()


def enabled_keys() -> set[str]:
    return forced_keys() | _stored


def is_enabled(key: str) -> bool:
    return key in MODULES and key in enabled_keys()


def settings_items() -> list[tuple[str, str]]:
    """The Settings entries of the enabled modules, as (title, url)."""
    return [(m.title, m.settings_url) for m in MODULES.values() if m.key in enabled_keys() and not m.settings_url.startswith(OWN_SETTINGS)]


# Settings pages of their own on the Settings home, not tabs under Modules (István 2026-12-12: Documents = PDF engine)
OWN_SETTINGS = ("/settings/pdf-engine", "/settings/web-apps")  # Settings > Web apps holds Plack (the Library) and Captures (2026-12-13)


def page_types() -> dict[str, str]:
    """Page type key to label for the enabled modules' page types."""
    return {k: p.label for k, p in PAGE_TYPES.items() if p.module in enabled_keys()}


CORE_APPS = (("notebook", i18n.N_("Notebook"), "/settings/notebook", "notebook", "Notes, journal, entries and citations"),
             ("library", i18n.N_("Plack"), "/settings/web-apps/plack", "book-open", "Books, films and other works, with reading and watching progress"),
             ("finance", i18n.N_("Finance"), "/settings/finance", "dollar-sign", "Accounts and transactions"),
             # Pineart stands on its own (István 2026-12-24): the pictures you collect, and Feeds' articles and bookmarks.
             ("pineart", "Pineart", "/settings/web-apps/pineart", "image", "Pictures you collect, boards, and your feeds and bookmarks"))
for _key, _title, _url, _icon, _description in CORE_APPS:
    register(Module(_key, _title, _url, icon=_icon, description=_description))


def required(key: str):
    """A route dependency: the page exists only while the module is on."""
    from fastapi import HTTPException

    def check() -> None:
        if not is_enabled(key):
            raise HTTPException(404, "Not found")

    return check
