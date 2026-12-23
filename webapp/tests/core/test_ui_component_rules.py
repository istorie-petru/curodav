"""Core tests for the search, input and modal rules (rules/frontend-conventions.md).

- One search box: every search or add box is the `search_input` macro in
  `_inputs.html` or `cd("search-field")` in a script, so the magnifier, the
  look and the aria-label are never rebuilt by hand.
- No native browser controls: no `<select>`, `<datalist>` or native date, time,
  colour or range input, in a template or in a script. A choice is the custom
  dropdown, a date or time is the date and time field.
- No placeholder text in a script-built input (Settings entries are the only
  place hint text lives).
- Windows, menus, placement and right click are in test_component_kit.py.
"""

import re
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[2] / "src"
TEMPLATES_DIR = SRC_DIR / "templates"
STATIC_DIR = SRC_DIR / "static"
_COMMENTS = re.compile(r"\{#.*?#\}|<!--.*?-->", re.S)
_JS_COMMENTS = re.compile(r"/\*.*?\*/|(?<![:\"'])//[^\n]*", re.S)

# Where a native control may still appear (none today).
NATIVE_CONTROL_TEMPLATES: set[str] = set()
# A script that sets a placeholder, with the reason.
# ui/kit/feedback.js: the typed phrase of the reset-database question (a Settings action) is its only hint.
# ui/kit/header.js: the header search's "Search in X" hint is the canon placeholder
# (written by _header_bar.html before the bar became an element).
# ui/kit/rows.js: the quiet words of an empty input in a window row, gone while the cursor is in it (canon 2.4, 2026-12-21).
PLACEHOLDER_SCRIPTS = {"ui/kit/feedback.js", "ui/kit/header.js", "ui/kit/rows.js"}


def _templates():
    for path in sorted(TEMPLATES_DIR.glob("*.html")):
        yield path.name, _COMMENTS.sub("", path.read_text(encoding="utf-8"))


def _scripts():
    for path in sorted(STATIC_DIR.rglob("*.js")):
        if "vendor" in path.parts or path.name.startswith("bundle_") or path == STATIC_DIR / "ui" / "kit.js":  # bundles repeat the scripts they join
            continue
        yield path.relative_to(STATIC_DIR).as_posix(), _JS_COMMENTS.sub("", path.read_text(encoding="utf-8"))


def test_search_boxes_are_only_built_by_the_search_component():
    offenders = []
    for name, text in _templates():
        if name == "_inputs.html":
            continue
        if "search-field" in text:
            offenders.append(f"{name}: hand-built search-field")
        if re.search(r"""type\s*=\s*["']search["']|\},\s*'search'\)""", text):
            offenders.append(f"{name}: native type=search")
        if re.search(r"text_input\(\{[^}]*(?i:search)[^}]*\}", text):
            offenders.append(f"{name}: a search box built with text_input")
    assert not offenders, f"Use search_input from _inputs.html: {offenders}"


def test_script_built_search_boxes_are_the_kit_element():
    offenders = []
    for name, text in _scripts():
        builds_input = 'createElement("input")' in text or "createElement('input')" in text
        labelled_search = re.search(r"""aria-label["']\s*,\s*["'](?:Search|Link to)""", text)
        if builds_input and labelled_search and 'cd("search-field"' not in text:
            offenders.append(name)
    assert not offenders, f"A script-built search box is cd('search-field'): {offenders}"


def test_no_native_select_datalist_or_picker_inputs_in_templates():
    native = re.compile(
        r"<select\b|<datalist\b|select_input|"
        r"""type\s*=\s*["']?(?:date|time|datetime-local|month|week|color|range)\b|"""
        r"""type\s*=\s*['"](?:date|time|datetime-local|month|week|color|range)['"]|"""
        r"""\},\s*['"](?:date|time|datetime-local|month|week|color|range)['"]\)"""
    )
    offenders = sorted(name for name, text in _templates() if name not in NATIVE_CONTROL_TEMPLATES and native.search(text))
    assert not offenders, f"Native controls are not allowed (custom dropdown, date and time fields): {offenders}"


def test_no_native_controls_built_by_scripts():
    native = re.compile(
        r"""createElement\(["'](?:select|datalist)["']\)|<select\b|<datalist\b|"""
        r"""\.type\s*=\s*["'](?:date|time|datetime-local|month|week|color|range)["']|"""
        r"""type=["'](?:date|time|datetime-local|month|week|color|range)["']"""
    )
    offenders = sorted(name for name, text in _scripts() if native.search(text))
    assert not offenders, f"Scripts must not build native controls: {offenders}"


def test_scripts_do_not_set_placeholder_text():
    placeholder = re.compile(r"""\.placeholder\s*=|placeholder=["']""")
    offenders = sorted(
        name for name, text in _scripts() if placeholder.search(text) and name not in PLACEHOLDER_SCRIPTS
    )
    assert not offenders, f"Use an aria-label, not placeholder text: {offenders}"


def test_modal_input_rows_never_wrap():
    css = re.sub(r"/\*.*?\*/", "", (STATIC_DIR / "style.css").read_text(encoding="utf-8"), flags=re.S)
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    wrapping = [sel.strip() for sel, body in rules if "flex-wrap:wrap" in body.replace(" ", "") and ".modal-body" in sel]
    assert not wrapping, f"Modal rows must not wrap: {wrapping}"


def test_archive_button_lives_only_in_the_edit_footer():
    offenders = []
    for name, text in _templates():
        if name == "_icons_sprite.html":
            continue
        if re.search(r"""action="[^"]*/(un)?archive\b[^"]*"[^>]*>\s*<button[^>]*class="btn""", text):
            offenders.append(name)
    assert not offenders, f"Archive is an icon-only footer button (the modal's `retire`): {offenders}"


def test_empty_states_are_only_built_by_the_empty_state_component():
    """An empty list, page or dropdown uses `empty_state`, so its icon, title and action look the same everywhere."""
    offenders = [
        name
        for name, text in _templates()
        if name not in ("_empty_state.html", "_empty_state_row.html") and re.search(r'class="(?:[^"]*\s)?empty-state[\s"]', text)
    ]
    assert not offenders, f"hand-built empty state in: {offenders}; use the empty_state macro"


def test_scripts_build_empty_states_only_with_the_shared_helper():
    """A script that shows "nothing here" makes the same element, cd("empty")."""
    offenders = [
        name
        for name, text in _scripts()
        if re.search(r"className\s*=\s*[\"'][^\"']*(?:empty-state|-empty)[\"']", text)
    ]
    assert not offenders, f"hand-built empty state in: {offenders}; use cd(\"empty\")"


def test_a_dropdown_gets_its_search_box_only_above_seven_items():
    """Seven items fit on screen without searching; more than seven need the search box, with no per-site flag."""
    choice = (STATIC_DIR / "ui" / "kit" / "choice.js").read_text(encoding="utf-8")
    assert "const SEARCH_ABOVE = 7;" in choice and "count > SEARCH_ABOVE" in choice


# Each canonical row's own markup, and the one template that may contain it.
CANONICAL_ROW_MARKUP = {
    "cd-look": "_look_picker.html",
    "cd-recurrence": "_form_rows.html",
    "cd-reminders": "_form_rows.html",
}


def test_canonical_rows_are_only_built_by_their_macro():
    """The look picker, recurrence and reminder rows are written once, so a hand-built copy cannot drift from them."""
    offenders = [
        f"{name} ({marker})"
        for name, text in _templates()
        for marker, owner in CANONICAL_ROW_MARKUP.items()
        if name != owner and f"<{marker}" in text
    ]
    assert not offenders, f"hand-built canonical row: {offenders}"


def test_no_bold_in_the_interface():
    """No bold (István, 2026-12-21): size and a muted colour say what matters. Only a window's title and the filled button
    are a little heavier; text a person wrote or prints (`--font-weight-text`, the paper of Documents) keeps its own."""
    heavy = re.compile(r"font-weight:\s*(?:bold|[5-9]00|var\(--font-weight-(?!regular|text|strong))|font:\s*[5-9]00")
    written = re.compile(r"tiptap|md-view|nb-raw|cm-|callout|nb-?fig|nb-ref|\.dp|dd-theme|\.sheet-|teach-doc|@font-face|\.tok-|footnote|\.cdx|kit\.css")
    found, strong = [], 0
    for path in sorted(STATIC_DIR.rglob("*.css")):
        name = path.relative_to(STATIC_DIR).as_posix()
        if "vendor" in name or "print" in name or name.startswith("notebook/") or name == "ui/kit.css":
            continue
        css = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            strong += "--font-weight-strong)" in rule[2] or "--font-weight-strong," in rule[2]
            if heavy.search(rule[2]) and not written.search(rule[1]):
                found.append(f"{name}: {rule[1].strip()[:80]}")
    assert not found, found
    assert strong <= 4, "only the window title and the filled button are heavier"


def test_no_broken_rule_in_the_stylesheets():
    """A leftover line outside a rule makes the browser drop the next rule whole: the date menu lost its background and its layer that way."""
    broken = []
    for path in sorted(STATIC_DIR.rglob("*.css")):
        if "vendor" in path.as_posix():
            continue
        css = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), path.read_text(encoding="utf-8"), flags=re.S)
        depth = 0
        for at in re.finditer(r"[{}]", css):
            depth += 1 if at[0] == "{" else -1
            if depth < 0:
                broken.append(f"{path.name}:{css[:at.start()].count(chr(10)) + 1}")
                depth = 0
        if depth:
            broken.append(f"{path.name}: a rule is not closed")
    assert not broken, broken


def test_floating_menus_are_above_every_window():
    """Every menu, dropdown and date picker opens through cd.popover, which puts it on one layer above windows, stacked windows and bars."""
    tokens = (STATIC_DIR / "tokens.css").read_text(encoding="utf-8")
    layers = {name: int(n) for name, n in re.findall(r"--z-([a-z-]+):\s*(\d+)", tokens)}
    assert layers["floating"] > max(n for name, n in layers.items() if name not in ("floating", "top"))
    kit = (STATIC_DIR / "ui" / "kit" / "kit.css").read_text(encoding="utf-8")
    assert ".cd-floats{z-index:var(--z-floating, 300) !important;}" in kit
    assert 'classList.add("is-open", "cd-floats")' in (STATIC_DIR / "ui" / "kit" / "place.js").read_text(encoding="utf-8")
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8") + kit
    for panel in ("dtf-panel", "multiselect-panel", "action-menu-panel", "parts-panel.is-open"):
        rule = re.search(r"(?:^|\n)\." + re.escape(panel) + r"\{([^}]*)\}", css)
        assert rule and "background:var(--bg-elevated)" in rule[1] and "border:1px" in rule[1] and "box-shadow" in rule[1], panel


def test_a_row_looks_the_same_open_and_closed():
    """Choice A (István, 2026-12-22): an open row draws its input on the closed words' line height, with the same chevron, and a yes or no is
    always its switch. scripts/measure_windows.js with ROWS=1 measures the rest in a browser."""
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    assert ".vf-row .vf-inline :is(input:not([type=checkbox]):not([type=radio]), textarea, .dtf, .dtf-input, .multiselect-trigger, .ms-summary){line-height:normal !important;}" in css
    assert ".vf-row .vf-inline :is(.dtf-btn, .filter-caret), .vf-chev{display:inline-flex !important;" in css  # one chevron, open and closed (2026-12-22)
    rows = (STATIC_DIR / "ui" / "kit" / "rows.js").read_text(encoding="utf-8")
    assert 'only[0].matches("cd-switch")' in rows and ":not([data-always])" in rows
