"""Core tests for the header bar (<cd-header-bar>, static/ui/kit/header.js), István 2026-12-21: one bar on every Curodav
page and web app. Templates write only the tag, its attributes and slotted children; the element builds the bar. Up shows
only where a page has a real parent (never "Up to Home"), the web apps' search searches that app only, and the bar's look
(banner or calm) is a Settings > Appearance choice."""

import json
import re
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[2] / "src"
TEMPLATES_DIR = SRC_DIR / "templates"
KIT_DIR = SRC_DIR / "static" / "ui" / "kit"
_COMMENTS = re.compile(r"\{#.*?#\}", re.S)


def _template(name: str) -> str:
    return _COMMENTS.sub("", (TEMPLATES_DIR / name).read_text(encoding="utf-8"))


def test_the_bar_is_a_kit_element():
    js = (KIT_DIR / "header.js").read_text(encoding="utf-8")
    assert re.search(r"class HeaderBar extends cd\.Element", js)
    assert 'cd.define("header-bar", HeaderBar)' in js
    css = (KIT_DIR / "header.css").read_text(encoding="utf-8")
    assert "cd-header-bar:not(:defined)" in css  # its size is held before the script runs


def test_no_template_writes_the_bars_inner_markup():
    # The element draws .page-header-narrow, its actions and the search form; a template writing them would draw a second bar.
    offenders = []
    for path in sorted(TEMPLATES_DIR.glob("*.html")):
        text = _COMMENTS.sub("", path.read_text(encoding="utf-8"))
        if re.search(r'class="[^"]*\bpage-header-narrow(-actions)?\b(?!-)', text) or "header-bar-search" in text:
            offenders.append(path.name)
    assert offenders == [], f"Write <cd-header-bar> and let header.js build the bar: {offenders}"


def test_the_shared_macros_write_the_element():
    assert "<cd-header-bar" in _template("_page_header_narrow.html")
    assert "<cd-header-bar" in _template("_app_header.html")
    assert 'slot="search-spec"' in _template("_header_bar.html")


def test_web_apps_have_no_up_to_home_and_no_app_chip():
    app = _template("_app_header.html")
    assert "up-href" not in app and "Up to" not in app
    bar = _template("_header_bar.html")
    assert "header-app-chip" not in bar and "data-header-chip" not in bar


def test_up_never_points_home():
    page = _template("_page_header_narrow.html")
    # Crumbs that lead to "/" are not a parent (Library, Citations lost "Up to Home").
    assert "!= '/'" in page or "!= \"/\"" in page


def test_a_web_apps_search_never_offers_search_everything():
    js = (KIT_DIR / "header.js").read_text(encoding="utf-8")
    # The look-in-everything link is drawn only when the spec allows it and the bar is not an app's.
    assert 'flag("everything") && !a("app")' in js


def test_the_search_spec_is_json(tmp_path):
    from src.deps import templates

    html = templates.env.from_string(
        '{% from "_header_bar.html" import header_bar with context %}{{ header_bar(action="/sound", label="Sound", live=true) }}'
    ).render(request=None)
    spec = json.loads(re.search(r"data-hb='([^']*)'", html).group(1).replace("&#39;", "'"))
    assert spec["action"] == "/sound" and spec["live"] is True and spec["everything"] is False


def test_the_header_look_is_a_setting():
    from src import deps

    assert deps.HEADER_LOOK_KEY in deps._PAGE_META_KEYS
    assert "/settings/appearance/header" in _template("settings_appearance.html")
