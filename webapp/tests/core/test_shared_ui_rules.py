"""Core tests for the shared web tools in static/ui/ (plan-shared-web-tools-2026-12-06.md).

- Feedback and the floating menu live once, in static/ui/, and ship in bundle_a for the main app.
- A confirm always settles: Escape and the toast's X resolve it, so no caller waits forever.
- Every floating menu registers with the one registry, so only one is open at a time.
- Sound and Pineart use these tools instead of building their own toast, confirm, menu, window or icon set.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STATIC_DIR = ROOT / "webapp" / "src" / "static"
UI_DIR = STATIC_DIR / "ui"
PINEART_SRC = ROOT / "tools" / "pineart-web" / "src"
TEMPLATES = ROOT / "webapp" / "src" / "templates"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_shared_ui_scripts_are_in_the_main_bundle():
    bundle = _read(STATIC_DIR / "bundle_a.js")
    for name in ("ui/feedback", "ui/menu", "ui/modal"):
        assert (UI_DIR / (name.split("/")[1] + ".js")).exists()
        assert f"/* {name}.js */" in bundle, f"{name}.js is missing from bundle_a.js"


def test_toast_reports_its_dismissal_so_a_confirm_always_settles():
    toast = _read(STATIC_DIR / "toast.js")
    feedback = _read(UI_DIR / "feedback.js")
    assert "onDismiss" in toast, "toast.js must call onDismiss when a toast goes away"
    assert re.search(r"onDismiss:\s*\(\)\s*=>\s*resolve\(false\)", feedback), "CCUI.confirm must resolve false on dismissal"


def test_the_shared_menu_closes_on_outside_click_escape_scroll_and_another_floating_element():
    menu = _read(UI_DIR / "menu.js")
    for needle in ('"pointerdown"', '"Escape"', '"scroll"', "openFloating", "function place"):
        assert needle in menu, f"ui/menu.js lacks {needle}"
    for entry_field in ("icon", "checked", "danger"):
        assert f"entry.{entry_field}" in menu, f"menu entries must support {entry_field}"
    assert "CCUI.floating.open" in _read(STATIC_DIR / "app.js"), "the action menu must register with the one registry"


def test_the_shared_window_stacks_and_gives_escape_to_the_top_one():
    modal = _read(UI_DIR / "modal.js")
    for needle in ('"Escape"', "stack.length", "modal-overlay", "modal-header", "modal-body", "modal-footer", "modal-handle"):
        assert needle in modal, f"ui/modal.js lacks {needle}"


def test_sound_uses_the_shared_toast_confirm_and_menu():
    offenders = []
    for path in sorted((STATIC_DIR / "sound").glob("*.js")):
        text = _read(path)
        for banned in ("ccConfirmSheet", "window.ccToast", "menu.remove()", "ccConfirmOpen"):
            if banned in text:
                offenders.append(f"{path.name}: {banned}")
    assert not offenders, f"Sound must go through CCUI: {offenders}"
    page = _read(TEMPLATES / "sound.html")
    for script in ("ui/feedback.js", "ui/menu.js"):
        assert script in page, f"sound.html must load {script}"


def test_pineart_uses_the_shared_window_toast_menu_and_icons():
    offenders = []
    for path in sorted(PINEART_SRC.rglob("*.ts")):
        text = _read(path)
        for banned in ("modal-backdrop", "toastStack", "action-menu-panel", "sheet-handle"):
            if banned in text:
                offenders.append(f"{path.name}: {banned}")
        if path.name == "icons.ts" and "<path" in text:
            offenders.append("icons.ts: drawn icons (use the Lucide sprite)")
    assert not offenders, f"Pineart must use the shared tools: {offenders}"
    page = _read(TEMPLATES / "pineart.html")
    for script in ("toast.js", "ui/feedback.js", "ui/menu.js", "ui/modal.js", "icon_library.js"):
        assert script in page, f"pineart.html must load {script}"
    built = _read(STATIC_DIR / "pineart" / "pineart.js")
    assert "CCUI.modal.open" in built and "modal-backdrop" not in built, "static/pineart/pineart.js is stale: run tools/pineart-web/build.mjs"


def test_tokens_live_in_one_file_and_every_app_page_loads_it():
    tokens = _read(STATIC_DIR / "tokens.css")
    assert "--accent" in tokens and "--bg-elevated" in tokens
    assert "--bg-elevated:" not in _read(STATIC_DIR / "style.css"), "style.css must not define tokens; they live in tokens.css"
    for page in ("base.html", "sound.html", "pineart.html", "login.html", "setup.html"):
        assert "tokens.css" in _read(TEMPLATES / page), f"{page} must load tokens.css before style.css"
    assert "tokens.css" in _read(STATIC_DIR / "sw.js"), "the service worker must precache tokens.css"


def test_pineart_defines_no_colours_of_its_own():
    css = _read(PINEART_SRC / "styles.css")
    root = css[css.index(":root {"):css.index("}", css.index(":root {"))]
    assert not re.search(r"--color-[a-z0-9-]+:\s*#", root), "Pineart's colours must come from the main tokens"
    assert "[data-palette=" not in css, "Pineart must not carry its own copies of the themes"
    for old in ("btn-filled", "btn-outlined", "btn-tonal", "btn-error-tonal"):
        assert old not in "".join(_read(p) for p in PINEART_SRC.rglob("*.ts")), f"{old} is the shared button now"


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
    assert "data-pineart-import" in menu and 'href="#/settings"' in menu
    main = _read(PINEART_SRC / "main.ts")
    assert "openImportModal" in main and "toggleAddImagesMenu" not in main, "Import opens the upload window, not the file chooser"
    assert "Import images" in _read(STATIC_DIR / "pineart" / "pineart.js"), "static/pineart/pineart.js is stale: run tools/pineart-web/build.mjs"


def test_dropped_folders_are_read_once_for_every_app_without_freezing_the_page():
    drop = _read(UI_DIR / "drop.js")
    for needle in ("webkitGetAsEntry", "createReader", "readEntries", "setTimeout", "skipped"):
        assert needle in drop, f"ui/drop.js lacks {needle}"
    for page in ("pineart.html", "captures.html"):
        assert "ui/drop.js" in _read(TEMPLATES / page), f"{page} must load ui/drop.js"
    assert "CCUI.dropped" in _read(UI_DIR / "fields.js"), "the shared upload box and page drop walk folders with ui/drop.js"
    for source in (STATIC_DIR / "pineart" / "pineart.js", STATIC_DIR / "captures" / "captures.js"):
        text = _read(source)
        assert "folders: true" in text and "createReader" not in text, f"{source.name} must use the shared folder walk"
    assert "No pictures found" in _read(STATIC_DIR / "pineart" / "pineart.js")


# The web apps (Sound, Plack, Pineart, Captures) are drawn in the browser; they use the script twins of Curodav's own
# parts in static/ui/ (fields.js, inspector.js) instead of copies (István 2026-12-17).
APP_SCRIPTS = [*sorted((STATIC_DIR / "sound").glob("*.js")), *sorted((STATIC_DIR / "plack").glob("*.js")),
               *sorted((STATIC_DIR / "captures").glob("*.js")), STATIC_DIR / "pineart" / "pineart.js"]
APP_PAGES = ("sound.html", "plack.html", "pineart.html", "captures.html")


def test_the_web_apps_load_curodavs_shared_parts():
    for page in APP_PAGES:
        text = _read(TEMPLATES / page)
        for script in ("ui/modal.js", "ui/drop.js", "date_time_fields.js", "ui/fields.js", "ui/inspector.js"):
            assert script in text, f"{page} must load {script}"
        assert "data-week-start" in text, f"{page} must tell the day picker the first day of the week"


def test_the_web_apps_build_no_copies_of_curodavs_parts():
    banned = {
        '"dtf-value"': "a day field of its own: use CCUI.dateField",
        '"dtf dtf-date"': "a day field of its own: use CCUI.dateField",
        'class: "upload-zone"': "an upload box of its own: use CCUI.upload",
        '"modal-overlay': "a window of its own: use CCUI.modal",
        '"drop-overlay"': "a page drop of its own: use CCUI.pageDrop",
        'type: "date"': "the browser's date box: use CCUI.dateField",
        '"crop-frame"': "a crop editor of its own: use CCCrop.open",
    }
    offenders = [f"{path.parent.name}/{path.name}: {why}" for path in APP_SCRIPTS for needle, why in banned.items() if needle in _read(path)]
    assert not offenders, offenders


def test_the_shared_rows_show_saving_and_saved_and_put_the_old_value_back_on_a_refusal():
    inspector = _read(UI_DIR / "inspector.js")
    for needle in ("CCUI.savingSign", "sign.done()", "sign.failed()", "CCUI.dateField", "CCUI.menu.open", "addDetail"):
        assert needle in inspector, f"ui/inspector.js lacks {needle}"
    assert "CCUI.savingSign" in _read(STATIC_DIR / "view_inline.js"), "Curodav's own rows show the same Saving/Saved sign"
    for path in (STATIC_DIR / "plack" / "plack.js", STATIC_DIR / "sound" / "details.js", STATIC_DIR / "captures" / "captures.js", STATIC_DIR / "pineart" / "pineart.js"):
        assert "CCUI.inspector()" in _read(path), f"{path.name} must show its item with the shared rows"


def test_one_crop_editor_serves_curodav_and_the_web_apps():
    crop = _read(STATIC_DIR / "avatar_cropper.js")
    for needle in ("window.CCCrop", "ratios", "rotate", "zoom", "cropper-preview", "output === \"box\""):
        assert needle in crop, f"avatar_cropper.js lacks {needle}"
    assert "CCCrop.open" in _read(STATIC_DIR / "pineart" / "pineart.js"), "Pineart crops with Curodav's editor"
    assert "avatar_cropper.js" in _read(TEMPLATES / "pineart.html")

