"""Core tests for what every page and web app shares besides the component kit (test_component_kit.py): the tokens, the theme and
the avatar menu."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STATIC_DIR = ROOT / "webapp" / "src" / "static"
UI_DIR = STATIC_DIR / "ui"
TEMPLATES = ROOT / "webapp" / "src" / "templates"
APP_SCRIPTS = [*sorted((STATIC_DIR / "sound").glob("*.js")), *sorted((STATIC_DIR / "plack").glob("*.js")),
               *sorted((STATIC_DIR / "captures").glob("*.js")), STATIC_DIR / "pineart" / "pineart.js"]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_tokens_live_in_one_file_and_every_app_page_loads_it():
    tokens = _read(STATIC_DIR / "tokens.css")
    assert "--accent" in tokens and "--bg-elevated" in tokens
    assert "--bg-elevated:" not in _read(STATIC_DIR / "style.css"), "style.css must not define tokens; they live in tokens.css"
    for page in ("base.html", "sound.html", "pineart.html", "login.html", "setup.html"):
        assert "tokens.css" in _read(TEMPLATES / page), f"{page} must load tokens.css before style.css"
    assert "tokens.css" in _read(STATIC_DIR / "sw.js"), "the service worker must precache tokens.css"


def test_pineart_defines_no_colours_of_its_own():
    css = _read(STATIC_DIR / "pineart" / "pineart.css")
    root = css[css.index(":root {"):css.index("}", css.index(":root {"))]
    assert not re.search(r"--color-[a-z0-9-]+:\s*#", root), "Pineart's colours must come from the main tokens"
    assert "[data-palette=" not in css, "Pineart must not carry its own copies of the themes"


def test_one_theme_loader_reads_the_accounts_mode_and_no_page_keeps_its_own():
    assert (UI_DIR / "theme.js").exists()
    for page in ("base.html", "sound.html", "pineart.html", "login.html", "setup.html", "oauth_consent.html"):
        text = _read(TEMPLATES / page)
        assert "ui/theme.js" in text, f"{page} must load the one theme loader"
        assert "data-mode=" in text, f"{page} must carry the account's mode on <html>"
        assert "commandCenterWeb.theme" not in text and "cc-sound-mode" not in text and "artboard.theme" not in text, f"{page} keeps its own theme choice"
    for path in list((STATIC_DIR / "sound").glob("*.js")) + [STATIC_DIR / "app.js"]:
        assert "localStorage.getItem(THEME_KEY)" not in _read(path) and "cc-sound-theme" not in _read(path), path.name


def test_pineart_import_and_settings_live_in_the_avatar_menu_not_the_ribbon():
    page = _read(TEMPLATES / "pineart.html")
    assert "addImagesBtn" not in page and "settingsBtn" not in page, "the ribbon no longer holds Import or Settings"
    menu = _read(TEMPLATES / "_header_profile.html")
    assert "data-pineart-import" in menu and "'#/settings', 'settings', 'Pineart settings'" in menu


def test_the_web_apps_tell_the_day_picker_the_first_day_of_the_week():
    for page in ("sound.html", "plack.html", "pineart.html", "captures.html"):
        assert "data-week-start" in _read(TEMPLATES / page), page


def test_the_web_apps_build_no_copies_of_curodavs_parts():
    banned = {
        'class: "upload-zone"': 'an upload box of its own: use cd("upload")',
        '"drop-overlay"': 'a page drop of its own: use cd("page-drop")',
        'type: "date"': 'the browser\'s date box: use cd("date-field")',
        '"crop-frame"': "a crop editor of its own: use cd.crop",
    }
    offenders = [f"{path.parent.name}/{path.name}: {why}" for path in APP_SCRIPTS for needle, why in banned.items() if needle in _read(path)]
    assert not offenders, offenders
    for path in (STATIC_DIR / "plack" / "plack.js", STATIC_DIR / "sound" / "details.js", STATIC_DIR / "captures" / "captures.js", STATIC_DIR / "pineart" / "pineart.js"):
        assert 'cd("inspector")' in _read(path), f"{path.name} must show its item with the shared rows"
