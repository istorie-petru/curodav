"""Core tests for the component kit (rules/components.md): static/ui/kit builds every window, menu, picker and placement once.

A page writes a tag (<cd-window>, <cd-menu>, <cd-choice>...) or calls a service (cd.toast, cd.confirm, cd.place, cd.contextMenu).
These tests fail when a page, a template or a web app builds its own again.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
STATIC, TEMPLATES, KIT = SRC / "static", SRC / "templates", SRC / "static" / "ui" / "kit"
SKIP = {"vendor", "foliate", "fonts", "icons", "i18n", "kit"}
BUILT = {"bundle_a.js", "bundle_b.js", "bundle_c.js", "sw.js"}
APPS = ("sound", "plack", "pineart", "captures")
_JS_COMMENTS = re.compile(r"/\*.*?\*/|(?<![:\"'\\])//[^\n]*", re.S)
_HTML_COMMENTS = re.compile(r"\{#.*?#\}|<!--.*?-->", re.S)

# Scripts that set a left or top by hand, with the reason: page geometry (a bar on a grid, a block in a masonry, the thing under the
# pointer in a drag), never a floating panel. Anything that opens on a button, a click or a field is placed by cd.place.
GEOMETRY = {
    "app.js": "the dashboard's masonry",
    "calendar.js": "events on the day grid",
    "calendar_now.js": "the line of the current time",
    "calendar_month_drag.js": "the bar under the pointer",
    "timeline.js": "bars on the timeline",
    "library_book_reader.js": "the thumb and marks of the progress bar",
    "captures/captures.js": "the month marks and thumb of the timeline's scrubber",
    "documents/designer.js": "numbered marks on a picture",
    "notebook/notebook_tiptap_toolbar.js": "the tint and the grip beside a block",
    "pineart/pineart.js": "the masonry and the tag graph",
    "sound/game.js": "the two handles of a range",
}


def _scripts():
    """Every script of ours outside the kit, without its comments."""
    for path in sorted(STATIC.rglob("*.js")):
        rel = path.relative_to(STATIC)
        if SKIP & set(rel.parts) or path.name in BUILT or rel.as_posix() == "ui/kit.js":
            continue
        yield rel.as_posix(), _JS_COMMENTS.sub("", path.read_text(encoding="utf-8"))


def _templates():
    for path in [*sorted(TEMPLATES.rglob("*.html")), *sorted((SRC / "apps").rglob("*.html"))]:
        yield path.name, _HTML_COMMENTS.sub("", path.read_text(encoding="utf-8"))


def _find(pattern: str, sources, but=()):
    rx = re.compile(pattern)
    return [f"{name}: {m.group(0)}" for name, text in sources if name not in but for m in rx.finditer(text)]


def test_no_page_builds_its_own_window():
    own = r"""<dialog\b|createElement\(["']dialog["']\)|\bh\(["']dialog["']|\.showModal\(|class(?:Name)?["']?\s*[:=]\s*["'][^"']*\bmodal-(?:overlay|dialog|backdrop)\b"""
    found = _find(own, _scripts()) + _find(own, _templates()) + _find(r'class="modal-(?:header|body|footer)\b', _templates())
    assert not found, f"a window is <cd-window> or cd.window(...): {found}"


def test_no_page_builds_its_own_menu_or_dropdown():
    own = r"""class(?:Name)?["']?\s*[:=]\s*["'][^"']*\b(?:multiselect-(?:trigger|option)|dtf-value|bottom-sheet)\b"""
    found = _find(own, _scripts()) + _find(own, _templates())
    assert not found, f"a menu is <cd-menu> or cd.menu(...), a dropdown <cd-choice>: {found}"


def test_right_click_and_long_press_go_through_one_context_menu():
    found = _find(r"""["']contextmenu["']|\boncontextmenu\b""", _scripts()) + _find(r"\boncontextmenu\b", _templates())
    assert not found, f"use cd.contextMenu(target, items): {found}"
    context = (KIT / "context.js").read_text(encoding="utf-8")
    for needle in ('"contextmenu"', '"pointerdown"', "keyboard", "touch"):
        assert needle in context, f"kit/context.js must answer {needle}"
    for app in APPS:
        text = "".join(t for name, t in _scripts() if name.startswith(app + "/"))
        assert "cd.contextMenu(" in text, f"{app}: its items need the same menu on a right click and a long press"


def test_no_floating_panel_is_placed_by_hand():
    by_hand = r"""\.style\.(?:top|left|right|bottom)\s*=[^=]|setProperty\(["'](?:top|left|right|bottom)["']"""
    found = sorted({f.split(":")[0] for f in _find(by_hand, _scripts())})
    new = [name for name in found if name not in GEOMETRY]
    assert not new, f"place a floating panel with cd.place or cd.popover (rule F15): {new}"
    gone = [name for name in GEOMETRY if name not in found]
    assert not gone, f"no longer sets a position, take it out of GEOMETRY: {gone}"


def test_a_placed_panel_also_registers_so_only_one_is_open():
    registers = ("cd.floating.open(", "NotebookFloating.open(", "cd.menu(", "cd.popover(")
    found = [name for name, text in _scripts() if "cd.place(" in text and not any(r in text for r in registers)]
    assert not found, f"register a panel placed with cd.place through cd.floating.open, or use cd.popover: {found}"


def test_the_placement_knows_the_usable_area_and_flips():
    place = (KIT / "place.js").read_text(encoding="utf-8")
    for needle in ("visualViewport", "safe-area", '"above"', '"left"'):
        assert needle in place, f"kit/place.js lacks {needle}"


def test_nothing_uses_the_names_the_kit_replaced():
    old = r"\b(?:CCUI|CCModal|CCCrop|CCDateField|CCDateTime|CCSearchField|ccToast|ccConfirmSheet|ccConfirmOpen|ccEmptyState)\b"
    found = _find(old, _scripts()) + _find(old, _templates())
    assert not found, f"these are services of cd now: {found}"


def test_every_page_loads_the_kit_before_its_own_scripts():
    for page in ("base.html", *(f"{app}.html" for app in APPS), "oauth_consent.html"):
        text = (TEMPLATES / page).read_text(encoding="utf-8")
        assert "ui/kit.js" in text and "ui/kit.css" in text, f"{page} must load the kit"
        own = re.search(r"static_url\(\s*'(?:sound|plack|pineart|captures)/\w+\.js'", text)
        assert not own or text.index("ui/kit.js") < own.start(), f"{page}: the kit comes first"


def test_the_kit_uses_plain_elements_without_shadow_dom():
    for path in KIT.glob("*.js"):
        assert "attachShadow" not in path.read_text(encoding="utf-8"), path.name


def test_every_element_a_page_writes_exists_and_keeps_its_place_before_it_is_drawn():
    kit = "".join(p.read_text(encoding="utf-8") for p in KIT.glob("*.js"))
    known = {"cd-" + n for n in re.findall(r'cd\.define\("([a-z-]+)"', kit)} | {"cd-" + n for n in re.findall(r'customElements\.define\("cd-([a-z-]+)"', kit)}
    # Parts an element reads and replaces; they are never drawn themselves.
    parts = {"cd-option", "cd-app"}
    used = {m for _, text in _templates() for m in re.findall(r"<(cd-[a-z-]+)", text)}
    assert not used - known - parts, f"no such element in static/ui/kit: {sorted(used - known - parts)}"
    css = "".join(p.read_text(encoding="utf-8") for p in KIT.glob("*.css"))
    assert ":not(:defined)" in css, "kit.css reserves the size of what is not drawn yet, so nothing jumps"


def test_a_confirm_always_settles():
    feedback = (KIT / "feedback.js").read_text(encoding="utf-8")
    assert "onDismiss" in feedback and "resolve(false)" in feedback


def test_dropped_folders_are_read_once_for_every_app_without_freezing_the_page():
    readers = [name for name, text in _scripts() if "createReader" in text or "webkitGetAsEntry" in text]
    assert not readers, f"use cd.dropped or <cd-page-drop folders>: {readers}"
    kit = "".join(p.read_text(encoding="utf-8") for p in KIT.glob("*.js"))
    for needle in ("webkitGetAsEntry", "createReader", "readEntries", "setTimeout"):
        assert needle in kit, needle


def test_a_refused_save_puts_the_old_value_back_and_says_so():
    rows = (KIT / "rows.js").read_text(encoding="utf-8")
    for needle in ("cd-save", "wait", "cd.saving", ".failed()"):
        assert needle in rows, f"kit/rows.js lacks {needle}"


def test_a_panels_search_box_stays_put_while_its_list_scrolls():
    """István 2026-12-21: the search box of a dropdown scrolled away with the list, or the list showed through it. Every box that searches
    or adds inside a panel is its fixed head or foot, and an open panel keeps its side."""
    css = (KIT / "kit.css").read_text(encoding="utf-8")
    assert re.search(r"cd-panel-head, \.cd-panel-foot\)\{position:sticky;[^}]*background:", css)
    for name in ("choice.js", "menu.js", "pickers.js"):
        text = (KIT / name).read_text(encoding="utf-8")
        assert "cd-panel-head" in text or "cd-panel-foot" in text, name
    place = (KIT / "place.js").read_text(encoding="utf-8")
    assert "o.keep || o.side" in place and "seen(info.anchor)" in place
