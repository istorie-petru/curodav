"""FastAPI dependencies shared by all routers, chiefly a per-request SQLite
connection."""

from __future__ import annotations

from contextlib import contextmanager

import hashlib
import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Iterator

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from fastapi.templating import Jinja2Templates
from jinja2 import pass_context
from jinja2.ext import Extension
from markupsafe import Markup, escape

from . import db, habit_heatmap, i18n, habit_view, recurrence_expand, recurrence_text, tags, terminology, uploads
from .header_views import header_views, settings_group

WEEK_START_KEY = "calendar_week_start"
TIME_FORMAT_KEY = "display_time_format"
SHOW_LABEL_ICONS_KEY = "show_label_icons"
FOUR_WEEK_POSITION_KEY = "calendar_four_week_position"
# 1.6 ("Configurable terminology", open-priority.md § Schedule &
# recurrence rework): "standard" (default) or "playful" -- which set of
# labels the recurrence editor's holiday-calendar/weekend-exclusion
# controls use. Presentation-layer only, per the spec: "the database,
# APIs, synchronization logic, and internal documentation keep neutral
# terminology" -- the underlying fields (holiday_calendar/exclude_
# saturday/exclude_sunday) never change name or meaning; only their
# on-screen label does. Same memoized app_meta pattern as every other
# display preference here.
# One merged "Terminology" setting (4.3.0) drives every playful wording
# (recurrence labels, habit streaks, ...). The stored key keeps its old
# name so no data moves; the retired habit key is only a fallback read.
RECURRENCE_TERMINOLOGY_KEY = "recurrence_terminology"
TERMINOLOGY_KEY = RECURRENCE_TERMINOLOGY_KEY
HABIT_STREAK_TERMINOLOGY_KEY = "habit_streak_terminology"
EDIT_MODE_KEY = "edit_mode_enabled"
ACCENT_COLOR_KEY = "accent_color"
# Same 8 keys/names/hex values as Pineart's own accent picker -- see
# DESIGN_SYSTEM.md for the shared spec and the contrast-ratio reasoning
# (each hex is minimally darkened from the "obvious" brand color so it
# clears 4.5:1 against white text, since both apps put white text on a
# filled accent button). "blue" is this app's own pre-existing default
# accent; "red" is Pineart's -- keeping both as options in both apps
# means neither app's existing users see their color disappear. Green is
# the default when nothing has been chosen.
ACCENT_PRESETS = [
    {"key": "blue", "name": i18n.N_("Blue"), "hex": "#0070eb"},
    {"key": "red", "name": i18n.N_("Red"), "hex": "#e42735"},
    {"key": "purple", "name": i18n.N_("Purple"), "hex": "#7857ff"},
    {"key": "green", "name": i18n.N_("Green"), "hex": "#1b8849"},
    {"key": "teal", "name": i18n.N_("Teal"), "hex": "#0d8177"},
    {"key": "orange", "name": i18n.N_("Orange"), "hex": "#b95d18"},
    {"key": "pink", "name": i18n.N_("Pink"), "hex": "#d6336c"},
    {"key": "indigo", "name": "Indigo", "hex": "#4c51bf"},
]
ACCENT_PRESET_BY_KEY = {p["key"]: p for p in ACCENT_PRESETS}
DEFAULT_ACCENT_KEY = "green"

# Colour themes (Settings > Appearance > Theme): a palette on top of the
# light/dark mode. Stored per account; the accent is stored per theme.
COLOR_THEME_KEY = "color_theme"
# Light, dark or the system's (Settings > Appearance > Mode): one choice per account, read by every web app.
COLOR_MODE_KEY = "color_mode"
HEADER_LOOK_KEY = "header_look"  # Settings > Appearance > Header bar: "" (the banner or the accent) or "calm"
COLOR_MODES = ("system", "light", "dark")
THEMES = [
    {"key": "fidelity", "name": "Fidelity"},
    {"key": "redpine", "name": "Redpine"},
    {"key": "nord", "name": "Nord"},
    {"key": "gruvbox", "name": "Gruvbox"},
    {"key": "black", "name": "Black"},
    {"key": "white", "name": "White"},
]
THEME_KEYS = {t["key"] for t in THEMES}
DEFAULT_THEME = "fidelity"
THEME_ALIASES = {"curodav": "fidelity", "oled": "black"}  # keys stored before the rename
DARK_ONLY_THEMES = {"black"}
LIGHT_ONLY_THEMES = {"white"}
THEME_ACCENT_PRESETS = {
    # Pineart's red, a shade deeper so text on it stays readable; indigo lifted to show on the dark bark.
    "redpine": [{"key": "pine", "name": "Pine red", "hex": "#dc2f3d"}]
    + [{**p, "hex": "#585dc3"} if p["key"] == "indigo" else p for p in ACCENT_PRESETS if p["key"] != "red"],
    "fidelity": ACCENT_PRESETS,
    "black": ACCENT_PRESETS,
    "white": ACCENT_PRESETS,
    "nord": [
        {"key": "cyan", "name": "Frost cyan", "hex": "#88c0d0"},
        {"key": "blue", "name": "Frost blue", "hex": "#81a1c1"},
        {"key": "deep-blue", "name": "Deep blue", "hex": "#708fb5"},
        {"key": "teal", "name": i18n.N_("Teal"), "hex": "#8fbcbb"},
        {"key": "green", "name": i18n.N_("Green"), "hex": "#a3be8c"},
        {"key": "yellow", "name": i18n.N_("Yellow"), "hex": "#e4b963"},
        {"key": "orange", "name": i18n.N_("Orange"), "hex": "#d08770"},
        {"key": "red", "name": i18n.N_("Red"), "hex": "#c7757d"},
        {"key": "purple", "name": i18n.N_("Purple"), "hex": "#b48ead"},
    ],
    "gruvbox": [
        {"key": "orange", "name": i18n.N_("Orange"), "hex": "#da5f0f"},
        {"key": "yellow", "name": i18n.N_("Yellow"), "hex": "#d79921"},
        {"key": "red", "name": i18n.N_("Red"), "hex": "#e6534d"},
        {"key": "green", "name": i18n.N_("Green"), "hex": "#98971a"},
        {"key": "aqua", "name": "Aqua", "hex": "#689d6a"},
        {"key": "blue", "name": i18n.N_("Blue"), "hex": "#4a8f92"},
        {"key": "purple", "name": i18n.N_("Purple"), "hex": "#b76e90"},
    ],
}
THEME_DEFAULT_ACCENT = {"redpine": "pine", "fidelity": "green", "black": "green", "white": "green", "nord": "cyan", "gruvbox": "orange"}


def accent_meta_key(theme: str) -> str:
    """The app_meta key holding the accent chosen for one theme (Curodav keeps the original key)."""
    return ACCENT_COLOR_KEY if theme == DEFAULT_THEME else f"{ACCENT_COLOR_KEY}_{theme}"


def stored_theme(raw: str | None) -> str:
    """A stored theme value as a current theme key (old keys renamed, unknown values the default)."""
    raw = THEME_ALIASES.get(raw or "", raw or "")
    return raw if raw in THEME_KEYS else DEFAULT_THEME
HIDE_SLEEP_HOURS_KEY = "planner_hide_sleep_hours"
PAGE_HEADER_BANNER_SCOPE = db.PAGE_HEADER_BANNER_SCOPE
_BASE_DIR = Path(__file__).resolve().parent
_STATIC_DIR = _BASE_DIR / "static"


class _DropHtmlComments(Extension):
    """Developer notes written as <!-- --> never reach the browser."""

    def preprocess(self, source, name, filename=None):
        return re.sub(r"<!--.*?-->", "", source, flags=re.S)


templates = Jinja2Templates(directory=str(_BASE_DIR / "templates"), extensions=[_DropHtmlComments, "jinja2.ext.i18n"])
templates.env.install_gettext_callables(i18n.translate, i18n.ngettext, newstyle=True)


def _literal(text: str, **variables) -> Markup:
    """`{{ _("Save") }}`: for literal text written in a template only, never for data (that is the `tr` filter). The
    literal was HTML where it stood, so it stays HTML; variables are escaped."""
    out = Markup(i18n.translate(text))
    return out % variables if variables else out


def _literal_plural(singular: str, plural: str, n: int, **variables) -> Markup:
    return Markup(i18n.ngettext(singular, plural, n)) % {k: escape(v) for k, v in {"num": n, **variables}.items()} if "%(" in singular + plural else Markup(i18n.ngettext(singular, plural, n))


templates.env.globals["_"] = templates.env.globals["gettext"] = _literal
templates.env.globals["ngettext"] = _literal_plural


def _static_url(filename: str) -> str:
    """Cache-busting for static assets. Every template used to reference
    `/static/style.css`/`/static/app.js` etc. with no version string, so a
    browser that had already cached an old copy kept serving it until a
    hard refresh forced a bypass -- exactly the friction reported after a
    session of repeated CSS/JS edits. Appending the file's mtime as a
    query string means the *URL itself* changes the moment the file
    changes, so a normal (non-hard) reload always fetches the new version
    -- the browser has no way to conflate the old and new URLs.

    Deliberately re-stats the file on every call rather than caching the
    computed version in memory: this process doesn't run with `--reload`
    (see main.py's `uvicorn.run(..., reload=False)`), but static files are
    still served fresh off disk per-request regardless -- if the version
    string were computed once and cached, editing a static file while the
    server keeps running would serve new *content* at a URL that never
    changed, silently reintroducing the exact staleness this exists to
    fix. `Path.stat()` is a single cheap syscall, not a file read, so
    doing this per-request costs nothing meaningful at this app's scale.

    Falls back to an unversioned URL if the file can't be stat'd (e.g. a
    typo'd filename) rather than raising -- a missing query string just
    means "no cache-busting," not a reason to fail the whole page render.
    """
    try:
        version = int((_STATIC_DIR / filename).stat().st_mtime)
    except OSError:
        return f"/static/{filename}"
    return f"/static/{filename}?v={version}"


templates.env.globals["static_url"] = _static_url


def _icon(name: str, cls: str = "") -> Markup:
    """Renders a `<use>` reference into the sprite in
        templates/_icons_sprite.html (included once in base.html) -- registered
        as a Jinja global (rather than a per-template `{% from %} import`) so
        every template can call `{{ icon('trash') }}` with no per-file
        boilerplate, including ones that `{% extends %}` base.html (a child
        template's own top-level scope doesn't automatically inherit a parent
        template's macro imports, but Jinja globals are visible everywhere).
        See _icons_sprite.html's own header comment for why this is a local,
        inline sprite instead of an external icons.svg + cross-file <use>.
    """
    extra = f" {cls}" if cls else ""
    if name not in _sprite_icon_names():
        name = "tag"
    return Markup(f'<svg class="icon{extra}" aria-hidden="true"><use href="#icon-{name}"></use></svg>')


_SPRITE_NAMES: frozenset[str] | None = None


def _sprite_icon_names() -> frozenset[str]:
    """Every `icon-<name>` symbol id in templates/_icons_sprite.html plus every
    id of the full Lucide library (static/icons/lucide-library.svg, loaded in by
    static/icon_library.js), parsed on first use and cached for the process (the sprite only
    changes with a deploy, which restarts the server)."""
    global _SPRITE_NAMES
    if _SPRITE_NAMES is None:
        import re

        text = (_BASE_DIR / "templates" / "_icons_sprite.html").read_text(encoding="utf-8")
        library = (_BASE_DIR / "static" / "icons" / "lucide-library.svg").read_text(encoding="utf-8")
        _SPRITE_NAMES = frozenset(re.findall(r'<symbol id="icon-([a-z0-9-]+)"', text)) | frozenset(
            re.findall(r'<symbol id="([a-z0-9-]+)"', library))
    return _SPRITE_NAMES


templates.env.globals["icon_exists"] = lambda name: bool(name) and name in _sprite_icon_names()


templates.env.globals["icon"] = _icon


def _raise_error(message: str) -> None:
    raise ValueError(message)


templates.env.globals["raise_error"] = _raise_error
templates.env.globals["header_views"] = header_views
templates.env.globals["settings_group"] = settings_group


@pass_context
def _csp_nonce(ctx) -> str:
    """`{{ csp_nonce() }}` for every real inline `<script>`/`<style>` tag
        left in the templates. Registered as a
        Jinja global rather than templates reaching into `request.state`
        directly, same reasoning as `icon`/`static_url` above: one place to
        read from, and it stays usable from a child template that only
        `{% extends %}` base.html. `SecurityHeadersMiddleware` (security_
        headers.py) is what actually generates the nonce and stashes it on
        `scope["state"]["csp_nonce"]` before this app even runs -- by the
        time a template renders, `request.state.csp_nonce` is always already
        set for every real HTTP request. Only falls back to `""` for the rare
        context with no nonce at all (e.g. a template rendered directly in a
        unit test with a hand-built request, no SecurityHeadersMiddleware in
        the stack) rather than raising -- a missing nonce there just means
        the rendered tag's `nonce=""` attribute won't match any real CSP
        header, not a reason to fail the render.
    """
    request = ctx.get("request")
    if request is None:
        return ""
    return getattr(request.state, "csp_nonce", "")


templates.env.globals["csp_nonce"] = _csp_nonce


# Same 16 names as routers/labels.py's COLORS -- not imported directly,
# since deps.py is imported by every router including labels.py itself
# (importing back would be circular); duplicated here as a short, stable
# list rather than restructuring the import graph just for this.
_STABLE_COLOR_NAMES = (
    "red", "orange", "yellow", "lime", "green", "mint", "teal", "cyan",
    "blue", "indigo", "purple", "magenta", "pink", "brown", "gray", "slate",
)


def _stable_color(seed: str) -> str:
    """A flat neutral cover for every contact would read as "nothing was
        designed here"; a name-derived color instead gives each contact a
        stable, distinct identity across visits without adding a real color
        field/picker to the contact model. Seed on `contact.uid` (stable for
        the contact's lifetime), not `full_name` (would jump on a rename).
    """
    digest = hashlib.md5(seed.encode("utf-8")).hexdigest()
    return _STABLE_COLOR_NAMES[int(digest, 16) % len(_STABLE_COLOR_NAMES)]


templates.env.globals["stable_color"] = _stable_color


def _avatar(contact: dict | None, cls: str = "", lazy: bool = False) -> Markup:
    """Renders a contact's (or the app user's own profile) avatar -- their
        uploaded photo if they have one, otherwise the same initials-in-a-
        circle fallback every avatar spot used before photos existed. One
        global (registered the same way as `icon()` above, for the same
        reason) instead of duplicating this if/else across contacts_list.html,
        contact_detail.html, contact_form.html's photo preview,
        settings_your_profile.html's profile-picture row, and _page_banner.html's
        dashboard-header avatar -- all five now render the exact same markup
        for "this photo," which is the actual UI-consistency fix, not just
        five separately-hand-matched copies of similar-looking HTML.
    """
    contact = contact or {}
    classes = f"avatar-circle {cls}".strip()
    photo_url = contact.get("photo_url")
    photo_b64 = contact.get("photo_b64")
    loading_attrs = ' loading="lazy" decoding="async"' if lazy else ""
    if photo_url:
        return Markup(f'<img class="{classes}" src="{escape(photo_url)}" alt=""{loading_attrs}>')
    if photo_b64:
        # `photo_type` is normally one of this app's own known-safe values
        # (routers/contacts.py's upload allowlist), but a contact synced in
        # from another CardDAV client could carry an arbitrary TYPE=...
        # param -- re-validate against the same fixed set rather than
        # trusting it into a `data:image/...` URI unescaped. `photo_b64`
        # itself is base64 (a fixed safe alphabet), so it doesn't need the
        # same treatment.
        photo_type = str(contact.get("photo_type") or "").lower()
        if photo_type not in ("jpeg", "png", "gif", "webp"):
            photo_type = "jpeg"
        return Markup(f'<img class="{classes}" src="data:image/{photo_type};base64,{escape(photo_b64)}" alt="">')
    seed = contact.get("uid") or contact.get("full_name") or "?"
    color_name = _stable_color(str(seed))
    initial = escape((contact.get("full_name") or "?")[:1].upper())
    return Markup(
        f'<span class="{classes} avatar-colored" data-style="--tile-swatch:var(--cal-bg-{color_name}, var(--cal-bg-blue));">{initial}</span>'
    )


templates.env.globals["avatar"] = _avatar


def reminder_text(minutes) -> str:
    """One reminder in words, the short way (app_defaults.reminder_text)."""
    from . import app_defaults
    return app_defaults.reminder_text(minutes)


templates.env.globals["reminder_text"] = reminder_text
templates.env.globals["upload_limit"] = uploads.label


def _sidebar_groups(request: Request) -> list[dict]:
    """The nav rail's space section. Every space gets an entry
        that links to its page (/groups/<name>); its `children` are all its tags (no pins), revealed by the entry's chevron in the
        expanded rail. A Jinja global rather than per-route context because base.html
        renders on every page. Broad try/except with a short-lived connection
        for the same reasons as before: a bare test Request has no `.app`, and
        a DB error should degrade to an empty section, not a 500.
    """
    if hasattr(request.state, "_cc_sidebar_groups"):
        return request.state._cc_sidebar_groups  # base.html asks more than once; the rail is built once per page
    try:
        with _request_conn(request) as conn:
            groups = sorted((g for g in db.list_groups(conn) if g["sidebar_show"]),
                            key=lambda g: (g["sidebar_order"] == 0, g["sidebar_order"], g["name"].lower()))
            from urllib.parse import quote

            for g in groups:
                g["children"] = [{**t, "href": f"/groups/{quote(g['name'], safe='')}?tag={quote(t['name'], safe='')}", "path": f"/groups/{g['name']}",
                                  "abbreviation": ""} for t in g["labels"] if not t.get("archived_at")]
            request.state._cc_sidebar_groups = groups
            return groups
    except Exception:
        return []


templates.env.globals["sidebar_groups"] = _sidebar_groups


@contextmanager
def _request_conn(request: Request):
    """The request's own database connection when it has one (every route does), else a short-lived one. The helpers a template calls
    (sidebar, settings, pills) used to open a connection each, which on a busy page was dozens per request."""
    held = getattr(request.state, "_cc_db", None)
    if held is not None:
        yield held
        return
    with db.connect(request.app.state.settings.db_path, reuse_schema=True) as conn:
        yield conn



def _university_app_name(request: Request = None) -> str:
    """What the Academic app is called in the sidebar (University until 2026-12-23); the user can rename it in the Academic settings."""
    try:
        return _cached_app_meta(request, "academic_app_name", "Academic") or "Academic"
    except Exception:
        return "Academic"


templates.env.globals["university_app_name"] = _university_app_name




_PAGE_META_KEYS: tuple[str, ...] = (WEEK_START_KEY, TIME_FORMAT_KEY, SHOW_LABEL_ICONS_KEY, FOUR_WEEK_POSITION_KEY, EDIT_MODE_KEY, ACCENT_COLOR_KEY, COLOR_THEME_KEY, COLOR_MODE_KEY, HEADER_LOOK_KEY, *(accent_meta_key(t) for t in THEME_KEYS if t != DEFAULT_THEME), TERMINOLOGY_KEY,
                                     HABIT_STREAK_TERMINOLOGY_KEY, "academic_app_name", i18n.INTERFACE_KEY, i18n.REGION_KEY)  # what every page reads


def _cached_app_meta(request: Request, key: str, default: str) -> str:
    """Reads one app_meta value, memoized on `request.state` for the rest
    of that single request -- week_start()/time_format() below (and the
    fmt_time/fmt_hour filters, which call time_format() once per event/
    hour-label rendered) would otherwise open a fresh sqlite connection
    once per call, which on a page showing dozens of events is dozens of
    redundant round trips for a value that cannot change mid-request.
    `request.state` is a plain per-request namespace (Starlette), safe to
    stash arbitrary attributes on -- nothing here persists across
    requests. Same broad try/except + graceful default as sidebar_groups()
    above, for the same reason (this app's own test suite constructs bare
    `Request({...})` objects with no real ASGI `app` in scope)."""
    cache_attr = "_cc_app_meta_cache"
    cache = getattr(request.state, cache_attr, None)
    if cache is None:
        cache = {}
        setattr(request.state, cache_attr, cache)
    if key in cache and cache[key] is not None:
        return cache[key]
    try:
        if not getattr(request.state, "_cc_app_meta_loaded", False):
            # Every page asks for a handful of settings (week start, time format, accent, terminology ...): one connection and one
            # query for all of them instead of a connection each.
            setattr(request.state, "_cc_app_meta_loaded", True)
            with _request_conn(request) as conn:
                marks = ", ".join("?" for _ in _PAGE_META_KEYS)
                loaded = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_meta WHERE key IN (" + marks + ")", _PAGE_META_KEYS)}  # only placeholders
            for known in _PAGE_META_KEYS:
                cache[known] = loaded.get(known)
        if key in _PAGE_META_KEYS:
            value = cache.get(key) or default
        else:
            with _request_conn(request) as conn:
                value = db.get_app_meta(conn, key) or default
    except Exception:
        value = default
    cache[key] = value
    return value


def _four_week_position_from_value(value: str | None) -> int:
    """Shared parse for the "4-Week view: current week" position: "1".."4" -> 1..4, anything else
        (unset, tampered, an old DB that never wrote it) -> 1, the default
        (current week on the first row). Used by both _four_week_position
        below (the per-request reader) and routers/settings.py (the setting's
        own page context + POST validation), so the two can't drift on what a
        bad value means.
    """
    try:
        pos = int(value)
    except (TypeError, ValueError):
        return 1
    return pos if 1 <= pos <= 4 else 1


def _four_week_position(request: Request) -> int:
    """Which of the four rows the Calendar 4-Week view's current week
    occupies (1-4) -- read by routers/calendar.py's four_week_view to
    compute where the 28-day window starts relative to the anchor week."""
    return _four_week_position_from_value(_cached_app_meta(request, FOUR_WEEK_POSITION_KEY, "1"))


def _week_start(request: Request) -> str:
    """"monday" (default, matches this app's original hardcoded behavior
    -- an existing install with nothing ever set here sees no change) or
    "sunday". Read by routers/calendar.py's month/week grid builders
    (_week_bounds/_month_grid) and calendar_month.html's weekday header
    order."""
    return _cached_app_meta(request, WEEK_START_KEY, "monday")


templates.env.globals["week_start"] = _week_start


def _time_format(request: Request) -> str:
    """"24h" (default, matches this app's original hardcoded HH:MM
    display) or "12h". Exposed as a Jinja global (for the rare template
    that needs the raw value, e.g. base.html's `data-time-format` body
    attribute for static/calendar.js's/schedule_grid.js's drag-preview
    labels) -- most templates should use the `fmt_time`/`fmt_hour`
    filters below instead of calling this directly."""
    return _cached_app_meta(request, TIME_FORMAT_KEY, "24h")


templates.env.globals["time_format"] = _time_format


def _show_label_icons(request: Request) -> bool:
    """Whether label icons render next to label names. Reads the
        app_meta flag via the same per-request-memoized helper as
        week_start()/time_format(). Off is the default: labels show as
        plain text pills until the user turns the toggle on.
    """
    return _cached_app_meta(request, SHOW_LABEL_ICONS_KEY, "") == "1"


templates.env.globals["show_label_icons"] = _show_label_icons


def _edit_mode_enabled(request: Request) -> bool:
    """Whether the widget grid's editing controls (move/resize/reorder/
        delete a widget, New widget, Reset layout, Add/Change banner) are on. routers/dashboard.py's widget_page_context already reads
        this flag directly for the pages that actually render the widget grid
        (Dashboard/Space/Project/Label) -- this Jinja global exists so
        base.html, which renders on *every* page, can expose the current
        state to static/command_palette.js without needing every route to thread it through its
        own context dict. Same per-request-memoized app_meta pattern as
        show_label_icons() above.
    """
    return _cached_app_meta(request, EDIT_MODE_KEY, "") == "1"


templates.env.globals["edit_mode_enabled"] = _edit_mode_enabled


def _color_theme(request: Request) -> str:
    """The signed-in user's colour theme key; an unknown stored value reads as the default."""
    key = _cached_app_meta(request, COLOR_THEME_KEY, DEFAULT_THEME)
    key = THEME_ALIASES.get(key, key)
    return key if key in THEME_KEYS else DEFAULT_THEME


_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def theme_accent(theme: str, stored: str | None) -> dict:
    """The accent for a theme: one of its presets, a custom colour stored as "custom:#rrggbb", or the theme's default
    when the stored key is not one of them."""
    if stored and stored.startswith("custom:") and _HEX_RE.match(stored[7:]):
        return {"key": "custom", "name": "Custom", "hex": stored[7:].lower()}
    presets = {p["key"]: p for p in THEME_ACCENT_PRESETS[theme]}
    return presets.get(stored or "", presets[THEME_DEFAULT_ACCENT[theme]])


def account_look(conn) -> dict:
    """The account's theme key and accent hex, for the phone apps (GET /api/v1/profile)."""
    theme = stored_theme(db.get_app_meta(conn, COLOR_THEME_KEY))
    return {"theme": theme, "accent": theme_accent(theme, db.get_app_meta(conn, accent_meta_key(theme)) or "")["hex"]}


def _accent_color_hex(request: Request) -> str:
    """The hex value for the signed-in user's accent in the current theme (Settings > Appearance's "Accent colour").
    Memoized per request like the other app_meta globals; base.html calls it on every page, so it never raises."""
    theme = _color_theme(request)
    return theme_accent(theme, _cached_app_meta(request, accent_meta_key(theme), ""))["hex"]


def _accent_text_color(request: Request) -> str:
    """Ink for text on a filled accent: white or near-black, whichever reads better."""
    from .readability import text_for

    return text_for(_accent_color_hex(request))


templates.env.globals["color_theme"] = _color_theme


def _color_mode(request: Request) -> str:
    """The account's light/dark choice: "system", "light" or "dark"."""
    mode = _cached_app_meta(request, COLOR_MODE_KEY, "system")
    return mode if mode in COLOR_MODES else "system"


templates.env.globals["color_mode"] = _color_mode


def _header_look(request: Request) -> str:
    """The header bar's look (István 2026-12-21): "banner" (the profile banner, else the accent) or "calm" (the page's own colour)."""
    return "calm" if _cached_app_meta(request, HEADER_LOOK_KEY, "") == "calm" else "banner"


templates.env.globals["header_look"] = _header_look


def _web_app_links(request: Request) -> list[dict]:
    """The web apps the profile menu links to (Settings > Modules)."""
    from . import web_apps

    settings = getattr(getattr(getattr(request, "app", None), "state", None), "settings", None)
    if settings is None:  # a page rendered outside the app
        return []
    return [a for a in web_apps.listed(settings.db_path, request.url.scheme) if a["menu"]]


templates.env.globals["web_app_links"] = _web_app_links
templates.env.globals["accent_text_color"] = _accent_text_color
templates.env.globals["accent_color_hex"] = _accent_color_hex


def _profile_info(request: Request) -> dict | None:
    """What the header's avatar menu needs: the nickname, the profile picture and whether someone is signed in. Memoized per request
    like the header banner."""
    cache_attr = "_cc_profile_info_cache"
    if hasattr(request.state, cache_attr):
        return getattr(request.state, cache_attr)
    try:
        from . import auth

        with _request_conn(request) as conn:
            photo = db.get_profile_photo(conn)
            name = db.get_app_meta(conn, "dashboard_display_name") or ""
        profile = {"name": name, "photo": photo, "signed_in": auth.SESSION_COOKIE in request.cookies}
    except Exception:
        profile = None
    setattr(request.state, cache_attr, profile)
    return profile


templates.env.globals["profile_info"] = _profile_info


def _page_header_banner(request: Request) -> dict | None:
    """The banner behind every page's header bar: the profile's (db.header_banner), its dict carrying `scope`. Same per-request-
        memoized-connection, broad-try/except-on-a-bare-test-Request pattern
        as _cached_app_meta below, but returns a banner dict (or None)
        straight from db.get_page_banner instead of a plain string, so it
        isn't built on top of that helper. Called by _page_header_narrow.html
        (imported `with context`, so `request` is in scope at the call site)
        -- every standard page gets this for free without its own route
        needing to fetch and thread it through its context dict.
    """
    cache_attr = "_cc_page_header_banner_cache"
    if hasattr(request.state, cache_attr):
        return getattr(request.state, cache_attr)
    try:
        with _request_conn(request) as conn:
            banner = db.header_banner(conn)
    except Exception:
        banner = None
    setattr(request.state, cache_attr, banner)
    return banner


templates.env.globals["page_header_banner"] = _page_header_banner


def _terminology(request: Request) -> str:
    """"standard" (default) or "playful": the one wording setting for the
    whole app. Presentation-layer only; the underlying fields never change.
    A retired per-feature habit-streak value still counts as playful until
    the merged setting is saved once."""
    value = _cached_app_meta(request, TERMINOLOGY_KEY, "")
    if value:
        return value
    return _cached_app_meta(request, HABIT_STREAK_TERMINOLOGY_KEY, "standard")


_recurrence_terminology = _terminology
_habit_streak_terminology = _terminology
templates.env.globals["terminology"] = _terminology


def _language(request: Request | None = None) -> str:
    """The interface language ("en" or "ro"), one choice per account (Settings > General > Language)."""
    if request is None:
        request = terminology.current_request.get()
    if request is None:
        return i18n.DEFAULT
    return i18n.normalise(_cached_app_meta(request, i18n.INTERFACE_KEY, i18n.DEFAULT))


def _region(request: Request | None = None) -> str:
    """Region format: the language dates and numbers are written in ("en" or "ro")."""
    if request is None:
        request = terminology.current_request.get()
    if request is None:
        return i18n.region()
    own = _cached_app_meta(request, i18n.REGION_KEY, "")
    return own if own in i18n.LANGS else _language(request)


i18n.resolver = _language


def _region_own() -> str | None:
    request = terminology.current_request.get()
    return _cached_app_meta(request, i18n.REGION_KEY, "") if request is not None else None


i18n.region_resolver = _region_own


def _output_own(feature: str) -> str | None:
    request = terminology.current_request.get()
    return _cached_app_meta(request, f"language_{feature}", "") if request is not None else None


i18n.output_resolver = _output_own
templates.env.globals["region"] = _region
templates.env.globals["language"] = _language
templates.env.globals["N_"] = i18n.N_


def _tr(value):
    """Translates a text that came from code (a macro's label argument, a Python constant). Unlike `_()`, which is for
    literals only, it never marks its input safe: Markup passes through untouched, a plain string stays a plain string
    and is escaped as usual."""
    if isinstance(value, Markup) or not isinstance(value, str):
        return value
    return i18n.translate(value)


templates.env.filters["tr"] = _tr
templates.env.filters["ldate"] = lambda value, fmt: i18n.strftime(value, fmt) if value else ""
templates.env.filters["num"] = lambda value, decimals=None: i18n.number(value, decimals)


def _phrase(text):
    """Playful wording for `text` when the Terminology setting is playful; otherwise `text` unchanged."""
    request = terminology.current_request.get()
    if request is None or not isinstance(text, str):
        return text
    return terminology.localized(text, i18n.current(), _terminology(request) == "playful")


templates.env.filters["phrase"] = _phrase


def _md(text) -> Markup:
    """A long text field's Markdown (static/md_field.js writes it) as safe HTML in a `.md-view`; plain text keeps its lines."""
    if not text:
        return Markup("")
    from .log import get_logger
    from .notebook_html import blocks_to_html
    from .notebook_markdown import markdown_to_blocks

    try:
        inner = blocks_to_html(markdown_to_blocks(str(text)))
    except Exception:
        get_logger(__name__).exception("md filter could not read a text")
        inner = str(escape(text)).replace("\n", "<br>")
    return Markup(f'<div class="md-view">{inner}</div>')


templates.env.filters["md"] = _md
templates.env.globals["recurrence_terminology"] = _terminology
templates.env.globals["weekend_choice"] = recurrence_expand.weekend_choice
templates.env.globals["habit_streak_terminology"] = _habit_streak_terminology


def _habit_streak_text(request: Request, days, unit: str = "day") -> str:
    """The Habits group's streak readout (_habit_row.html), phrased per
    HABIT_STREAK_TERMINOLOGY_KEY -- "3 day streak" (standard) or "This
    week has been full" (playful) for the same `current_streak` integer
    either way. `days` arrives as whatever _habit_group_items stored
    (an int already, but tolerate None/a stray float defensively rather
    than letting a template render crash on a bad value)."""
    try:
        days_int = int(days or 0)
    except (TypeError, ValueError):
        days_int = 0
    playful = _habit_streak_terminology(request) == "playful"
    return habit_heatmap.streak_text(days_int, playful, unit or "day")


templates.env.globals["habit_streak_text"] = _habit_streak_text


def _recurrence_label(rrule) -> str:
    """"Daily"/"Weekly"/"Monthly"/"Yearly"/"Custom" for an RRULE string --
    see habit_heatmap.recurrence_label's own docstring for why this never
    renders the raw "FREQ=DAILY" text. A plain jinja global (no request
    needed, unlike habit_streak_text) since the phrasing doesn't depend on
    any per-app terminology setting."""
    return habit_heatmap.recurrence_label(rrule)


templates.env.globals["recurrence_label"] = _recurrence_label
templates.env.filters["recurrence_text"] = recurrence_text.describe


def _habit_cadence_label(task) -> str:
    return habit_view.cadence_label(task or {})


templates.env.globals["habit_cadence_label"] = _habit_cadence_label
templates.env.globals["habit_repeat_choice"] = habit_view.repeat_choice
templates.env.globals["habit_look"] = habit_view.habit_look
templates.env.globals["habit_icons"] = habit_view.habit_icon_choices
templates.env.globals["habit_colors"] = habit_view.HABIT_COLORS


def _label_icon(request: Request, label: str) -> str:
    """The icon name (e.g. "star") a label should render next to its
    name, or "" when there is none -- the one helper every label pill
    uses so the setting is honored in exactly one place. Honors the
    toggle: when "Show icons next to labels" is off (the default), this
    always returns "" so every label pill collapses to its plain name
    regardless of whether the label has an icon assigned. When on, it
    returns the label's assigned icon from `label_config` (matched case-
    insensitively, since labels are deduped case-insensitively), or ""
    if the label has none -- a label without an icon stays text-only.
    Resolved icons are memoized on `request.state` per request (labels
    repeat heavily on Tasks/Calendar pages; a cached lookup makes the
    second and third mention of the same label free). Same broad
    try/except + graceful "" as sidebar_groups() above, for the same
    reason (this app's own test suite constructs bare Request({...})
    objects with no real ASGI app in scope)."""
    if not _show_label_icons(request):
        return ""
    cache_attr = "_cc_label_icon_cache"
    cache = getattr(request.state, cache_attr, None)
    if cache is None:
        cache = {}
        setattr(request.state, cache_attr, cache)
    if label in cache:
        return cache[label]
    try:
        with _request_conn(request) as conn:
            cfg = db.effective_label_config_ci(conn, label or "")
            icon_name = cfg.get("icon") or ""
    except Exception:
        icon_name = ""
    cache[label] = icon_name
    return icon_name


templates.env.globals["label_icon"] = _label_icon


def _label_color(request: Request, label: str) -> str:
    """The `.cal-*` swatch name (e.g. "teal") a label's own pill should
    paint with -- the read side of the same `label_config.color` field
    the picker in `_color_swatch_picker.html` writes. Unlike `_label_icon`
    above, this is NOT gated behind the "Show icons next to labels"
    toggle -- color isn't an opt-in decoration, every label already has
    one (`_LABEL_CONFIG_DEFAULTS["color"]` is "blue", so an unconfigured
    label resolves to the same blue every `.cell-tag tag-blue` hardcode
    used to paint everywhere, before this existed -- purely additive for
    any label that's actually picked a color). Same per-request memoize +
    broad try/except-on-bare-Request pattern as `_label_icon`, own cache
    attr so the two never fight over one dict shape."""
    cache_attr = "_cc_label_color_cache"
    cache = getattr(request.state, cache_attr, None)
    if cache is None:
        cache = {}
        setattr(request.state, cache_attr, cache)
    if label in cache:
        return cache[label]
    try:
        with _request_conn(request) as conn:
            cfg = db.effective_label_config_ci(conn, label or "")
            color = cfg.get("color") or "blue"
    except Exception:
        color = "blue"
    cache[label] = color
    return color


templates.env.globals["label_color"] = _label_color


def _university_locked(request: Request, kind: str, uid: str) -> bool:
    """Whether the University module owns this item's title and description (a class or an exam)."""
    from . import modules, university_plan
    if not uid or not modules.is_enabled("academic"):
        return False
    try:
        with _request_conn(request) as conn:
            return university_plan.is_locked(conn, kind, uid)
    except Exception:
        return False


templates.env.globals["university_locked"] = _university_locked


def _photo_of(c: dict) -> dict:
    """A contact's own uid, name and photo address: enough for avatar(), without the photo's bytes."""
    out = {"uid": c["uid"], "full_name": c.get("full_name") or ""}
    if c.get("photo_b64"):
        out["photo_url"] = f"/contacts/{c['uid']}/photo?v={c.get('photo_version') or ''}"
    return out


def _contact_items(request: Request) -> list[dict]:
    """Every contact as {uid, name, person}, for the People row's dropdown: `person` draws the avatar beside the name."""
    try:
        with _request_conn(request) as conn:
            return [{"uid": c["uid"], "name": c["full_name"] or "Unnamed", "person": _photo_of(c)} for c in db.list_contacts(conn)]
    except Exception:
        return []


def _where_items(request: Request, location: str = "", meeting_url: str = "") -> dict:
    """What the Where row picks from (István 2026-12-22): the places used lately, the contacts' addresses (with their photo) and
    Online. A place typed as "New place" is saved on the event, so it comes back here as a recent one. `picked` is the value
    that starts ticked: the event's own place, or "__online__" for a meeting link."""
    location, meeting_url = (location or "").strip(), (meeting_url or "").strip()
    recent: list[str] = []
    people: list[dict] = []
    try:
        with _request_conn(request) as conn:
            recent = [r[0] for r in conn.execute(
                "SELECT TRIM(location) AS place FROM events WHERE TRIM(COALESCE(location, '')) NOT IN ('', 'None', 'Nothing') "
                "GROUP BY place ORDER BY MAX(COALESCE(updated_at, start_at)) DESC LIMIT 8")]
            rows = conn.execute(
                "SELECT c.uid, c.full_name, c.photo_b64, c.photo_version, a.street, a.city, a.region, a.postal_code, a.country "
                "FROM contact_addresses a JOIN contacts c ON c.uid = a.contact_uid WHERE c.archived_at IS NULL AND c.deleted_at IS NULL "
                "ORDER BY c.full_name COLLATE NOCASE, a.position").fetchall()
            for r in rows:
                line = ", ".join(p for p in (r["street"], " ".join(x for x in (r["postal_code"], r["city"]) if x), r["region"], r["country"]) if p and p.strip())
                if line:
                    people.append({"value": line, "name": r["full_name"] or "Unnamed", "person": _photo_of(dict(r))})
    except Exception:
        pass
    picked = location or ("__online__" if meeting_url else "")
    if location and location not in recent and location not in [p["value"] for p in people]:
        recent.insert(0, location)
    return {"recent": recent, "people": people, "picked": picked, "link": meeting_url}


templates.env.globals["where_items"] = _where_items


def _object_contact_uids(request: Request, object_type: str, object_id: str) -> list[str]:
    """The uids of the contacts a task or event already involves."""
    if not object_id:
        return []
    try:
        with _request_conn(request) as conn:
            return [c["uid"] for c in db.list_object_contacts(conn, object_type, object_id)]
    except Exception:
        return []


def _object_contacts(request: Request, object_type: str, object_id: str) -> list[dict]:
    try:
        with _request_conn(request) as conn:
            return db.list_object_contacts(conn, object_type, object_id)
    except Exception:
        return []


templates.env.globals["object_contacts"] = _object_contacts
templates.env.globals["contact_items"] = _contact_items
templates.env.globals["object_contact_uids"] = _object_contact_uids


def _project_label_names(request: Request) -> frozenset[str]:
    """Every project label's name: the task and
        event detail modals show an item's project on its own "Project" row,
        matching the forms' separate Project dropdown, instead of as one more
        pill under Labels. A Jinja global so those templates don't need every
        detail route to pass db.project_picker_context. Memoized per request;
        empty on any DB error (a bare test Request has no `.app`), which just
        means everything shows under Labels as before.
    """
    cached = getattr(request.state, "_cc_project_names", None)
    if cached is not None:
        return cached
    try:
        with _request_conn(request) as conn:
            names = frozenset(p["name"] for p in db.list_project_labels(conn))
    except Exception:
        names = frozenset()
    request.state._cc_project_names = names
    return names


templates.env.globals["project_label_names"] = _project_label_names


def _tag_picker(request: Request, object_type: str, object_id: str, old_labels: list[str]) -> dict:
    """Options and picks of the Tag dropdown (tags.picker); the old labels alone when the DB cannot be read."""
    try:
        with _request_conn(request) as conn:
            return tags.picker(conn, object_type, object_id, list(old_labels or []))
    except Exception:
        names = list(old_labels or [])
        return {"items": [{"uid": n, "name": n} for n in names], "selected": names}


templates.env.globals["tag_picker"] = _tag_picker


def _format_time_value(value: str, fmt: str) -> str:
    """Shared formatting core for the two filters below -- accepts either
        a full ISO datetime or a bare "HH:MM" string
        (schedule_classes.html's start_time/end_time columns store just the
        latter). Anything that doesn't parse as a plausible HH:MM is returned
        unchanged rather than raising -- a display filter degrading to "the
        original value" on bad input is a much smaller problem than a broken
        page.
    """
    if not value:
        return ""
    time_part = value[11:16] if "T" in value else value[:5]
    if len(time_part) < 4 or time_part[2] != ":":
        return value
    try:
        hh = int(time_part[:2])
        mm = time_part[3:5]
        int(mm)
    except ValueError:
        return value
    if fmt != "12h":
        return f"{hh:02d}:{mm}"
    period = "AM" if hh < 12 else "PM"
    hh12 = hh % 12 or 12
    return f"{hh12}:{mm} {period}"


@pass_context
def _fmt_time(ctx, value: str) -> str:
    """Jinja filter: `{{ e.start_at | fmt_time }}` instead of the old
    `{{ e.start_at[11:16] }}` slicing repeated across every calendar/
    schedule/widget template -- reads the "24-hour time" Settings >
    General preference via the request already in every template's own
    context (Jinja2Templates always injects "request"), so call sites
    don't need to separately fetch and pass the format themselves.
    `@pass_context` is what gives a *filter* (normally just a plain
    value-in-value-out function) access to that context at all."""
    request = ctx.get("request")
    fmt = _time_format(request) if request is not None else "24h"
    return _format_time_value(value, fmt)


templates.env.filters["fmt_time"] = _fmt_time


_DTF_DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_DTF_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _dtf_date(value) -> str:
    """"Wed, Dec 9, 2026" / "mie., 9 dec. 2026", matching the date picker in scripts."""
    try:
        d = date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return ""
    if i18n.region() == "ro":
        return f"{i18n.day(d.weekday(), True)}, {d.day} {i18n.month(d.month, True)} {d.year}"
    return f"{_DTF_DOW[d.weekday()]}, {_DTF_MON[d.month - 1]} {d.day}, {d.year}"


templates.env.filters["dtf_date"] = _dtf_date


def _short_date(value) -> str:
    """"Tue 3 Nov", with the year only when it is not this year's: for tables where a long date would wrap."""
    try:
        d = date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return ""
    from . import clock

    year = "" if d.year == clock.today().year else f" {d.year}"
    return f"{i18n.day(d.weekday(), True)} {d.day} {i18n.month(d.month, True)}{year}"


templates.env.filters["short_date"] = _short_date


def _items_query(values: dict) -> str:
    """A dict as a query string, leaving out empty values."""
    from urllib.parse import urlencode

    return urlencode({k: v for k, v in values.items() if v})


templates.env.filters["items_query"] = _items_query
templates.env.filters["combine"] = lambda base, over: {**base, **over}


def _short_day(value) -> str:
    """"19 Oct", with the year only when it is not this year's: the shortest date there is."""
    from . import clock

    try:
        d = date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return ""
    return f"{d.day} {i18n.month(d.month, True)}" + ("" if d.year == clock.today().year else f" {d.year}")


templates.env.filters["short_day"] = _short_day


@pass_context
def _fmt_hour(ctx, hour: int) -> str:
    """Jinja filter for the time-grid gutter labels (Calendar Week/Day,
    Schedule) -- `{{ h | fmt_hour }}` instead of `"%02d:00"|format(h)`,
    same 24h/12h preference as fmt_time above, just for a bare hour
    integer (0-23) rather than a stored time value."""
    request = ctx.get("request")
    fmt = _time_format(request) if request is not None else "24h"
    if fmt != "12h":
        return f"{hour:02d}:00"
    period = "AM" if hour < 12 else "PM"
    hour12 = hour % 12 or 12
    return f"{hour12} {period}"


templates.env.filters["fmt_hour"] = _fmt_hour


def _fmt_birthday(value: str | None) -> str:
    """No @pass_context
        needed (unlike fmt_time/fmt_hour) -- birthday display has no per-request
        Settings preference the way 24h/12h time format does, it's a pure
        function of the stored value (db.format_contact_birthday).
    """
    return db.format_contact_birthday(value)


templates.env.filters["fmt_birthday"] = _fmt_birthday


def _relative_date(value: str | None) -> str:
    """Today/Tmw/Yest for the immediate cases (the
        ones worth naming instead of counting), otherwise "5 Sep" -- same
        day-drop-year-unless-different convention static/datetime_picker.js's
        own `.dtp--compact` fmtDate already established for the Tasks table's
        Date column; this
        is that same convention's server-rendered equivalent for read-only
        widget text rather than an editable picker's trigger label.
    """
    if not value:
        return value
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        return value
    today = date.today()
    delta = (d - today).days
    if delta == 0:
        return i18n.gettext("Today")
    if delta == 1:
        return i18n.gettext("Tmw")
    if delta == -1:
        return i18n.gettext("Yest")
    day_month = f"{d.day} {i18n.month(d.month, True)}"
    return day_month if d.year == today.year else f"{day_month} {d.year}"


templates.env.filters["relative_date"] = _relative_date


def _day(value: str | None) -> str:
    """`relative_date` with whole words, for a window's rows: "Tomorrow" and "Yesterday", where a table's narrow column has "Tmw" and "Yest"."""
    try:
        away = (date.fromisoformat(value[:10]) - date.today()).days if value else 0
    except ValueError:
        away = 0
    return {1: i18n.gettext("Tomorrow"), -1: i18n.gettext("Yesterday")}.get(away) or _relative_date(value)


templates.env.filters["day"] = _day


def _holiday_date(value: str | None) -> str:
    """Jinja filter for the Holidays table's Date Range column -- same
        Today/Tmw/"5 Sep" shorthand as `relative_date` for an ordinary
        full-date holiday, or db.format_holiday_date's "25 Dec" for a
        year-agnostic "--MM-DD" one (there's no real year to be relative to,
        so relative_date's own ValueError fallback would otherwise just print
        the raw "--MM-DD" unchanged).
    """
    if db.is_year_agnostic_holiday_date(value):
        return db.format_holiday_date(value)
    return _relative_date(value)


templates.env.filters["holiday_date"] = _holiday_date


def _format_datetime_value(value: str, fmt: str) -> str:
    """Shared formatting core for the fmt_dt filter below -- one stored ISO
        timestamp rendered human-readably as "Aug 25, 2026, 8:57 PM" (12h pref)
        or "Aug 25, 2026, 20:57" (24h pref). Aware timestamps are converted to
        the server's local zone first (a backup made at 22:57 UTC should read
        as the wall-clock time it was actually made at); naive ones are taken
        as-is. Anything that doesn't parse is returned unchanged -- same
        "display filter degrades to the original value" rule as
        _format_time_value above.
    """
    if not value:
        return value
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return value
    if dt.tzinfo is not None:
        dt = dt.astimezone()
    date_part = f"{dt.day} {i18n.month(dt.month, True)} {dt.year}" if i18n.region() == "ro" else f"{dt.strftime('%b')} {dt.day}, {dt.year}"
    hh = dt.hour % 12 or 12
    minute = f"{dt.minute:02d}"
    if fmt != "12h":
        return f"{date_part}, {dt.hour:02d}:{minute}"
    period = "AM" if dt.hour < 12 else "PM"
    return f"{date_part}, {hh}:{minute} {period}"


@pass_context
def _fmt_dt(ctx, value: str) -> str:
    """Jinja filter for whole-datetime display ("Aug 25, 2026, 8:57 PM")
        -- Data & Maintenance's backup facts. Same @pass_context
        12h/24h-preference read as fmt_time above.
    """
    request = ctx.get("request")
    fmt = _time_format(request) if request is not None else "24h"
    return _format_datetime_value(value, fmt)


templates.env.filters["fmt_dt"] = _fmt_dt


def _fmt_address(addr: dict) -> str:
    """Same "pure function of the stored
        value, no per-request Settings preference" shape as fmt_birthday above.
    """
    return db.format_contact_address(addr)


templates.env.filters["fmt_address"] = _fmt_address


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    with db.connect(request.app.state.settings.db_path, reuse_schema=True) as conn:
        from . import event_series

        event_series.ensure_horizon_daily(conn)  # open-ended series get their next occurrences created, once a day
        request.state._cc_db = conn  # what the page's own helpers (sidebar, settings, pills) read through, instead of a connection each
        try:
            yield conn
        finally:
            request.state._cc_db = None


# Async-CRUD dual-mode responses (features/async-crud.md): every mutation
# endpoint keeps its plain-HTML 303 Redirect default (a form works with no
# JS at all), but returns JSON when the request carries `X-Requested-With:
# fetch` (static/async_crud.js always sends it). Read via a FastAPI Header
# param (default None) rather than a Request object because this suite's
# direct-call tests invoke the router functions as plain Python functions
# without building a Request -- those keep getting the redirect default.
def wants_json(x_requested_with: str | None) -> bool:
    return x_requested_with == "fetch"


def validation_response(error: dict, x_requested_with: str | None, back: str):
    """A refused input: the structured 422 for fetch (shown as a toast), else a redirect with the message."""
    from urllib.parse import urlencode

    if wants_json(x_requested_with):
        return JSONResponse({"detail": [{"loc": ["body", error["field"]], "msg": error["message"]}]}, status_code=422)
    return RedirectResponse(url=f"{back}?{urlencode({'error': error['message']})}", status_code=303)


def respond(
    x_requested_with: str | None,
    redirect_url: str,
    *,
    status_code: int = 200,
    **payload,
):
    if wants_json(x_requested_with):
        return JSONResponse({"ok": True, **payload}, status_code=status_code)
    return RedirectResponse(url=redirect_url, status_code=303)


def _discipline_href(request: Request, tag: dict) -> str:
    """The page of a University discipline for a tag carrying a semester's code, else "" (the tag then links where it always did)."""
    label, name = (tag.get("code") or ""), (tag.get("name") or "")
    if not label or not name:
        return ""
    cache = getattr(request.state, "_cc_discipline_hrefs", None)
    if cache is None:
        cache = {}
        request.state._cc_discipline_hrefs = cache
    if label not in cache:
        cache[label] = ""
        try:
            from urllib.parse import quote

            with _request_conn(request) as conn:
                row = conn.execute("SELECT shelf_name FROM university_semesters WHERE shelf_name = ? COLLATE NOCASE", (label,)).fetchone()
                if row:
                    cache[label] = f"/university/disciplines/"
        except Exception:
            pass
    if not cache[label]:
        return ""
    from urllib.parse import quote
    return cache[label] + quote(name, safe="")


templates.env.globals["discipline_href"] = _discipline_href


def _university_menu(request: Request, kind: str, uid: str) -> list:
    """Menu entries opening the way of evaluating and the grading, for an exam event or task; [] otherwise."""
    from . import modules, university_context
    if not uid or not modules.is_enabled("academic"):
        return []
    try:
        known = getattr(request.state, "_exam_items", None)
        if known is None:  # read once per request: a task list asks this for every row
            with _request_conn(request) as conn:
                known = university_context.exam_item_uids(conn)
            request.state._exam_items = known
        if uid not in known.get(kind, ()):
            return []
        with _request_conn(request) as conn:
            return university_context.menu_for(conn, kind, uid)
    except Exception:
        return []


templates.env.globals["university_menu"] = _university_menu


def _view_today() -> str:
    """Today as an ISO date, for the view windows that gray out past items."""
    from . import clock
    return clock.today().isoformat()


templates.env.globals["view_today"] = _view_today


def _module_on(key: str) -> bool:
    from . import modules

    return modules.is_enabled(key)


templates.env.globals["module_on"] = _module_on


def _sidebar_apps(request: Request) -> list[dict]:
    """The sidebar's app links, in the order and with the ones shown that Settings, Appearance, Sidebar chose (sidebar_apps.py)."""
    if hasattr(request.state, "_cc_sidebar_apps"):
        return request.state._cc_sidebar_apps
    from . import modules, sidebar_apps

    try:
        with _request_conn(request) as conn:
            rows = sidebar_apps.layout(conn, modules.is_enabled)
    except Exception:
        rows = [{"key": a.key, "name": a.name, "icon": a.icon, "href": a.href, "tabs": a.tabs, "shown": True, "fixed": False} for a in sidebar_apps.APPS
                if a.key not in sidebar_apps.WEB_APPS and (not a.module or modules.is_enabled(a.module))]
    for row in rows:
        if row["key"] == "university":
            row["name"] = _university_app_name(request)
    request.state._cc_sidebar_apps = rows
    return rows


templates.env.globals["sidebar_apps"] = _sidebar_apps


def _sidebar_app_groups(request: Request) -> list[dict]:
    """Every app that is on, under the headings of the sidebar's "All apps" (sidebar_apps.grouped)."""
    from . import sidebar_apps

    return sidebar_apps.grouped(_sidebar_apps(request))


templates.env.globals["sidebar_app_groups"] = _sidebar_app_groups
