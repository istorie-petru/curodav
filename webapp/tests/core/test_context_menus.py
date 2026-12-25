"""Right click opens a menu only for the thing under the pointer (István 2026-12-22): an event, a task, a file, a track, a
picture, a row. The header, the side bars, a window and its rows, and empty places keep the browser's own menu.

Every place that adds a right-click menu is listed here with what it is for. A new one must be added to ALLOWED on purpose,
after checking that it answers only on its own items. Read statically: no browser.
"""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "src" / "static"
GENERATED = re.compile(r"(^|/)(bundle_[^/]*\.js|ui/kit\.js|vendor/|editor-bundle/)")

# file -> number of cd.contextMenu(...) calls, each for named items only
ALLOWED = {
    "app.js": 1,  # an event or a task link on a page (calendar, Home): its window's ⋯ menu
    "explorer.js": 1,  # a file or folder in the list; the folder's own menu only on the list's empty part
    "captures/people.js": 1,  # a person ([data-person])
    "captures/captures.js": 2,  # the picture shown; a picture tile or an album link
    "care/table.js": 1,  # a row of Library care (Sound and Plack)
    "sound/sound.js": 1,  # a track card
    "sound/menus.js": 1,  # a song line, a queued song, the playing song, a playlist, album or artist link
    "sound/extras.js": 1,  # a song line
    "plack/plack.js": 1,  # an item ([data-uid]) or a collection link
    "pineart/pineart.js": 5,  # a board card, a version, the picture shown, a picture card
    "pineart/reader.js": 3,  # an article row, a feed row in Your feeds, a bookmark row
}


def _sources() -> dict[str, str]:
    out = {}
    for path in STATIC.rglob("*.js"):
        rel = path.relative_to(STATIC).as_posix()
        if not GENERATED.search(rel) and rel != "ui/kit/context.js":
            out[rel] = path.read_text(encoding="utf-8")
    return out


def test_every_right_click_menu_is_listed():
    found = {rel: text.count("cd.contextMenu(") for rel, text in _sources().items() if "cd.contextMenu(" in text}
    assert found == ALLOWED, "a right-click menu was added or removed: list it in ALLOWED with what it is for"


def test_no_page_listens_to_contextmenu_itself():
    own = [rel for rel, text in _sources().items() if re.search(r"""addEventListener\(\s*["']contextmenu|oncontextmenu""", text)]
    assert own == [], "right click goes through cd.contextMenu (ui/kit/context.js), never a listener of its own"


def test_the_kit_stops_at_containers_and_skips_page_menus():
    kit = (STATIC / "ui" / "kit" / "context.js").read_text(encoding="utf-8")
    for container in (".modal-body", "#modal-overlay", "nav", "aside", "[class*=sidebar]", ".settings-field-row", "cd-header-bar", "header", "form", ".vi-rows"):
        assert container in kit, f"a right click inside {container} must not climb to a menu around it"
    for page_menu in (".header-profile", ".vf-add-detail"):
        assert page_menu in kit, f"{page_menu} is a page's menu, never a row's"
