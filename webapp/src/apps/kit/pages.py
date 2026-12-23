"""The templates of an app worker: its own folder first, then the kit's sign-in pages, then Curodav's shared parts (the icon
sprite, the header bar, the inputs). The globals are the few those parts call, worked out without the hub's database: the page
speaks the signed-in account's language, and its styles and scripts load from the hub's /static on the same address.
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup, escape

from ... import i18n

SRC = Path(__file__).resolve().parents[2]
KIT = Path(__file__).resolve().parent / "templates"
STATIC = SRC / "static"
language: ContextVar[str] = ContextVar("app_language", default=i18n.DEFAULT)  # the signed-in account's choice; the worker points i18n at it


def speak_account_language() -> None:
    """In a worker process: text is made in the signed-in account's language (the hub's settings are not there to read)."""
    i18n.resolver = language.get


def static_url(filename: str) -> str:
    """The hub serves /static on the same address; the file's time in the address makes a changed file load fresh."""
    try:
        return f"/static/{filename}?v={int((STATIC / filename).stat().st_mtime)}"
    except OSError:
        return f"/static/{filename}"


@lru_cache(maxsize=1)
def _icon_names() -> frozenset[str]:
    sprite = (SRC / "templates" / "_icons_sprite.html").read_text(encoding="utf-8")
    library = (STATIC / "icons" / "lucide-library.svg").read_text(encoding="utf-8")
    return frozenset(re.findall(r'<symbol id="icon-([a-z0-9-]+)"', sprite)) | frozenset(re.findall(r'<symbol id="([a-z0-9-]+)"', library))


def icon(name: str, cls: str = "") -> Markup:
    name = name if name in _icon_names() else "tag"
    return Markup(f'<svg class="icon{" " + cls if cls else ""}" aria-hidden="true"><use href="#icon-{name}"></use></svg>')


def _literal(text: str, **variables) -> Markup:
    out = Markup(i18n.translate(text))
    return out % {k: escape(v) for k, v in variables.items()} if variables else out


def _plural(singular: str, plural: str, n: int, **variables) -> Markup:
    out = Markup(i18n.ngettext(singular, plural, n))
    return out % {k: escape(v) for k, v in {"num": n, **variables}.items()} if "%(" in singular + plural else out


def _tr(value):
    return value if isinstance(value, Markup) or not isinstance(value, str) else i18n.translate(value)


def templates(own: Path) -> Jinja2Templates:
    env = Environment(loader=FileSystemLoader([str(own), str(KIT), str(SRC / "templates")]), extensions=["jinja2.ext.i18n"], autoescape=True)
    pages = Jinja2Templates(env=env)
    env.globals.update(_=_literal, gettext=_literal, ngettext=_plural, static_url=static_url, icon=icon, language=lambda request=None: language.get(),
                       csp_nonce=lambda: "", color_theme=lambda request=None: "fidelity", color_mode=lambda request=None: "system",
                       week_start=lambda request=None: "monday")
    env.filters["tr"] = _tr

    from jinja2 import pass_context

    @pass_context
    def nonce(ctx) -> str:
        request = ctx.get("request")
        return getattr(request.state, "csp_nonce", "") if request is not None else ""

    env.globals["csp_nonce"] = nonce
    return pages
