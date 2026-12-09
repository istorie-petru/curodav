"""English and Romanian.

English is the source language: the English text in the code is the key, and `ro/*.json` holds one file of
translations per area ({"English": "Română"}). A text with no translation shows in English, so nothing breaks while a
catalog is incomplete.

Pages use `_("...")` / `ngettext(...)` (Jinja's i18n extension, installed in deps.py), Python uses `i18n.gettext` and
marks module-level constants with `N_("...")` so the extractor finds them, scripts use `t("...")` (static/i18n.js,
fed by the generated static/i18n/<lang>.js).

The interface language is one choice per account (Settings > General > Language). Each output that leaves Curodav as a
document (Texign PDFs, Atlas maps, citations, exports) has its own choice, "Same as interface" by default.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Callable, Iterator

DIR = Path(__file__).resolve().parent
DEFAULT = "en"
LANGS = {"en": "English", "ro": "Română"}

INTERFACE_KEY = "language"
# Dates and numbers have their own choice (István, 2026-12-09): "" = follow the interface language.
REGION_KEY = "region_format"
# Outputs whose language can differ from the interface's. Their app_meta key is "language_<feature>"; "" = same as interface.
FEATURES = {
    "documents": "Documents (Texign PDFs)",
    "atlas": "Atlas maps",
    "citations": "Citations and bibliographies",
    "exports": "Exports and printouts",
}

_forced: ContextVar[str | None] = ContextVar("i18n_forced", default=None)
# Set by deps.py: the interface language of the request being served, or None outside a request.
resolver: Callable[[], str | None] = lambda: None
region_resolver: Callable[[], str | None] = lambda: None
# Set by deps.py: an output's own Language card choice for the request being served ("" or None = same as interface).
output_resolver: Callable[[str], str | None] = lambda feature: None


class Text(str):
    """English text from code that shows in the reader's language: it is a plain str (compares, hashes, stores and
    serialises as the English), and a template prints it translated (`__html__`)."""

    __slots__ = ()

    def __html__(self) -> str:
        from markupsafe import escape

        return str(escape(translate(str(self))))


def N_(text: str) -> Text:
    """Marks a text from code (a label in a list, a menu, a constant) for translation where it is shown."""
    return Text(text)


@lru_cache(maxsize=None)
def catalog(lang: str) -> dict:
    """Every translation for a language, all area files merged; English has none."""
    merged: dict = {}
    folder = DIR / lang
    if lang == DEFAULT or not folder.is_dir():
        return merged
    for path in sorted(folder.glob("*.json")):
        merged.update({k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items() if v})
    return merged


def normalise(lang: str | None) -> str:
    return lang if lang in LANGS else DEFAULT


def current() -> str:
    """The language text is being made in now: a forced one (an export), else the interface's, else English."""
    forced = _forced.get()
    if forced:
        return forced
    try:
        return normalise(resolver())
    except Exception:
        return DEFAULT


def region() -> str:
    """The language dates and numbers are written in: a forced one (an export), else Region format, else the interface's."""
    forced = _forced.get()
    if forced:
        return forced
    try:
        own = region_resolver()
    except Exception:
        own = None
    return own if own in LANGS else current()


def output(feature: str) -> str:
    """The language an output (see FEATURES) is made in while a request is served: a forced one, else its own choice,
    else the interface's. Outside a request use output_language(conn, feature)."""
    forced = _forced.get()
    if forced:
        return forced
    try:
        own = output_resolver(feature)
    except Exception:
        own = None
    return own if own in LANGS else current()


@contextmanager
def using(lang: str | None) -> Iterator[str]:
    """Makes everything inside speak `lang`, e.g. a PDF export in its own output language."""
    token = _forced.set(normalise(lang))
    try:
        yield normalise(lang)
    finally:
        _forced.reset(token)


def translate(text: str, lang: str | None = None) -> str:
    if not isinstance(text, str) or not text:
        return text
    value = catalog(normalise(lang) if lang else current()).get(text)
    if isinstance(value, list):
        value = value[0]
    return value or text


def gettext(text: str, **variables) -> str:
    out = translate(text)
    return out % variables if variables else out


def plural_index(lang: str, n: int) -> int:
    """Romanian has three forms: 1 carte, 2 cărți (and 0, 1-19 endings), 20 de cărți (and 101-119 excepted)."""
    if lang == "ro":
        if n == 1:
            return 0
        if n == 0 or 1 <= n % 100 <= 19:
            return 1
        return 2
    return 0 if n == 1 else 1


def ngettext(singular: str, plural: str, n: int, **variables) -> str:
    """The catalog keeps plurals under the singular as a list ["1 form", "few form", "many form"]."""
    lang = current()
    value = catalog(lang).get(singular)
    if isinstance(value, list) and value:
        out = value[min(plural_index(lang, n), len(value) - 1)]
    else:
        out = singular if n == 1 else plural
    variables.setdefault("num", n)
    return out % variables if "%(" in out else out


def interface_language(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (INTERFACE_KEY,)).fetchone()
    return normalise(row[0] if row else None)


def output_language(conn: sqlite3.Connection, feature: str) -> str:
    """The language a feature's output is made in: its own choice, or the interface's."""
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (f"language_{feature}",)).fetchone()
    own = row[0] if row else ""
    return own if own in LANGS else interface_language(conn)


# ---- Dates ----------------------------------------------------------------------------------------------------------

MONTHS = {
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"),
    "ro": ("ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"),
}
MONTHS_SHORT = {
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    "ro": ("ian.", "feb.", "mar.", "apr.", "mai", "iun.", "iul.", "aug.", "sept.", "oct.", "nov.", "dec."),
}
DAYS = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "ro": ("luni", "marți", "miercuri", "joi", "vineri", "sâmbătă", "duminică"),
}
DAYS_SHORT = {
    "en": ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    "ro": ("lun.", "mar.", "mie.", "joi", "vin.", "sâm.", "dum."),
}


def month(n: int, short: bool = False, lang: str | None = None) -> str:
    return (MONTHS_SHORT if short else MONTHS)[normalise(lang or region())][n - 1]


def day(weekday: int, short: bool = False, lang: str | None = None) -> str:
    return (DAYS_SHORT if short else DAYS)[normalise(lang or region())][weekday]


def strftime(value, fmt: str, lang: str | None = None) -> str:
    """`value.strftime(fmt)` with day and month names (%a %A %b %B) in the region format's language."""
    lang = normalise(lang or region())
    names = {"%a": DAYS_SHORT[lang][value.weekday()], "%A": DAYS[lang][value.weekday()],
             "%b": MONTHS_SHORT[lang][value.month - 1], "%B": MONTHS[lang][value.month - 1]}
    fmt = re.sub(r"%[aAbB]", lambda m: names[m.group(0)].replace("%", "%%"), fmt)
    return value.strftime(fmt)


def date_range(start, end) -> str:
    """"Dec 07 – Jan 03, 2027" / "07 dec. – 03 ian. 2027"."""
    if region() == "ro":
        return f"{start.day:02d} {month(start.month, True)} – {end.day:02d} {month(end.month, True)} {end.year}"
    return f"{start.strftime('%b %d')} – {end.strftime('%b %d, %Y')}"


def long_date(d) -> str:
    """"Wed, Dec 9, 2026" / "mie., 9 dec. 2026"."""
    if region() == "ro":
        return f"{day(d.weekday(), True)}, {d.day} {month(d.month, True)} {d.year}"
    return f"{d.strftime('%a, %b')} {d.day}, {d.year}"


def short_date(d) -> str:
    """"Dec 9" / "9 dec."."""
    return f"{d.day} {month(d.month, True)}" if region() == "ro" else f"{d.strftime('%b')} {d.day}"


def number(value, decimals: int | None = None, lang: str | None = None) -> str:
    """1,234.5 in English, 1.234,5 in Romanian."""
    try:
        text = f"{float(value):,.{decimals}f}" if decimals is not None else f"{value:,}"
    except (TypeError, ValueError):
        return str(value)
    if normalise(lang or region()) == "ro":
        text = text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return text


def script_catalog(lang: str) -> str:
    """static/i18n/<lang>.js: the catalog for scripts, written by scripts/build_static_bundle.py."""
    body = json.dumps(catalog(lang), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return ("/* generated by scripts/build_static_bundle.py from src/i18n/" + lang + "/*.json -- edit those, not this file */\n"
            "window.CURODAV_I18N = " + body + ";\n")
