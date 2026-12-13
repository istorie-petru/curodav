"""Rule F15: every floating menu in every web app is placed by CCUI.place and registers with CCUI.floating.

So a menu opens below or above its button (or beside it, for a submenu or a side panel), whichever side has room, and
opening one closes any other: only one is ever visible. The shared code lives in static/ui/menu.js.
"""

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "src" / "static"
SKIP_DIRS = {"vendor", "foliate", "fonts", "icons", "i18n"}
REGISTERS = ("CCUI.floating.open", "CCUI.menu.open", "NotebookFloating.open")
# A panel's top worked out by hand from its button's bottom edge: the old way, which never flipped above.
HAND_PLACED = re.compile(r"(style\.top\s*=|setProperty\(\s*[\"']--[\w-]*top[\"'])[^;\n]*\.bottom\s*\+")


def _scripts():
    for path in sorted(STATIC.rglob("*.js")):
        rel = path.relative_to(STATIC)
        if SKIP_DIRS & set(rel.parts) or path.name.startswith("bundle_") or path.name == "sw.js":
            continue
        yield rel, path.read_text(encoding="utf-8")


def test_every_placed_panel_also_registers_so_only_one_is_open():
    offenders = [str(rel) for rel, text in _scripts() if "CCUI.place(" in text and not any(r in text for r in REGISTERS)]
    assert not offenders, f"a script that places a floating panel must register it with CCUI.floating.open: {offenders}"


def test_no_script_places_a_menu_under_its_button_by_hand():
    offenders = []
    for rel, text in _scripts():
        if rel.as_posix() == "ui/menu.js":
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if HAND_PLACED.search(line):
                offenders.append(f"{rel}:{n}")
    assert not offenders, f"place floating menus with CCUI.place (rule F15), not by hand: {offenders}"


def test_the_positioner_flips_both_ways_and_the_registry_keeps_parents():
    menu = (STATIC / "ui" / "menu.js").read_text(encoding="utf-8")
    for needle in ('below: "above"', 'right: "left"', "panel.contains(at)", "place,", "floating: { open: openFloating"):
        assert needle in menu, f"ui/menu.js lacks {needle}"
