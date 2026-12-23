"""Lists the texts marked for translation and which ones a language still lacks.

    python scripts/i18n_extract.py            # per area: marked / translated into Romanian
    python scripts/i18n_extract.py --missing notebook   # the untranslated texts of one area, as JSON to fill in

Marked texts: `_("...")` and `ngettext("...", ...)` in templates, `N_("...")`, `gettext("...")` and `_("...")` in
Python, `t("...")`, `tr("...")` (the kit) and `tn("...", ...)` in scripts. Each file belongs to one area (AREAS below), and each area has
its own catalog file src/i18n/<lang>/<area>.json.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
AREAS = [  # first match of a file's name wins; anything else is "core"
    ("settings", r"^settings|^_settings|defaults|app_defaults"),
    ("notebook", r"notebook|^note|journal|citation|endnote|wikilink|md_field|editor"),
    ("library", r"library|book|reader|opds|entry|entries|calibre|media|explorer_books"),
    ("calendar", r"calendar|event|recurrence|holiday|schedule|series|reminder|time_block"),
    ("tasks", r"task|habit|quick"),
    ("contacts", r"contact|people|person"),
    ("finance", r"finance|purse|money|account_"),
    ("accounts", r"^accounts|vault|secret"),
    ("academic", r"universit|academic|semester|discipline|course_sheet|grade|attendance"),
    ("teaching", r"teach"),
    ("documents", r"texign|document"),
    ("explorer", r"explorer|files|volume|syncthing"),
    ("media", r"music|sound|video|pineart|art_|art\.|captures|photo|player|lyrics"),
    ("feeds", r"feed|article|link"),
]
PATTERNS = {
    ".html": [r'\b_\(\s*"((?:[^"\\]|\\.)*)"', r"\b_\(\s*'((?:[^'\\]|\\.)*)'", r'\bngettext\(\s*"((?:[^"\\]|\\.)*)"'],
    ".py": [r'\bN_\(\s*"((?:[^"\\]|\\.)*)"', r'\bgettext\(\s*"((?:[^"\\]|\\.)*)"', r'\b_\(\s*"((?:[^"\\]|\\.)*)"', r'\bngettext\(\s*"((?:[^"\\]|\\.)*)"'],
    ".js": [r'(?<![\w.])(?:window\.|cd\.)?tr?\(\s*"((?:[^"\\]|\\.)*)"', r'\b(?:ccToast\w*|toast)\(\s*\{[^}]*?\b(?:message|title)\s*:\s*"((?:[^"\\]|\\.)*)"(?!\s*\+)', r'\btoast\(\s*"((?:[^"\\]|\\.)*)"(?!\s*\+)', r"(?<![\w.])t\(\s*'((?:[^'\\]|\\.)*)'", r'(?<![\w.])tn\(\s*"((?:[^"\\]|\\.)*)"'],
}
SKIP = re.compile(r"/(vendor|foliate|__pycache__|i18n)/|bundle_[abc]\.js$|/ui/kit\.js$")


def area_of(path: Path) -> str:
    name = path.name if path.parent.name in ("templates", "static", "src", "routers") else f"{path.parent.name}_{path.name}"
    for area, pattern in AREAS:
        if re.search(pattern, name):
            return area
    return "core"


def unescape(text: str) -> str:
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    return re.sub(r"\\(.)", r"\1", text)


def marked() -> dict[str, dict[str, list[str]]]:
    """{area: {text: [files]}}"""
    found: dict[str, dict[str, list[str]]] = {}
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in PATTERNS or SKIP.search(str(path)):
            continue
        source = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".html":  # text defaults of macro parameters: label='Date'
            for sig in re.findall(r"\{%-? macro \w+\((.*?)\) -?%\}", source, re.S):
                for name, text in re.findall(r"(\w+)='([A-Z][^']*)'", sig):
                    if re.match(r"(label|hint|title|placeholder|empty|text|caption|noun|aria_label|\w+_label|\w+_title|label_\w+|\w+_text)$", name):
                        found.setdefault(area_of(path), {}).setdefault(text, []).append(str(path.relative_to(SRC)))
        if path.suffix == ".html":  # literals inside {{ ('A' if x else 'B')|tr }}
            for expr in re.findall(r"\{\{ \((.*?)\)\|tr \}\}", source):
                for lit in re.findall(r"'([A-Z][^']*)'|\"([A-Z][^\"]*)\"", expr):
                    text = lit[0] or lit[1]
                    found.setdefault(area_of(path), {}).setdefault(text, []).append(str(path.relative_to(SRC)))
        for pattern in PATTERNS[path.suffix]:
            for m in re.finditer(pattern, source):
                text = unescape(m.group(1))
                if text.strip():
                    found.setdefault(area_of(path), {}).setdefault(text, []).append(str(path.relative_to(SRC)))
    return found


def missing(lang: str = "ro") -> dict[str, list[str]]:
    sys.path.insert(0, str(SRC.parent))
    from src import i18n

    have = i18n.catalog(lang)
    return {area: sorted(t for t in texts if t not in have) for area, texts in marked().items()}


def main() -> None:
    args = sys.argv[1:]
    if args[:1] == ["--missing"]:
        area = args[1]
        print(json.dumps({t: "" for t in missing()[area]}, ensure_ascii=False, indent=1))
        return
    texts = marked()
    lack = missing()
    for area in sorted(texts):
        print(f"{area:10} {len(texts[area]):5} marked, {len(texts[area]) - len(lack[area]):5} in Romanian")


if __name__ == "__main__":
    main()
