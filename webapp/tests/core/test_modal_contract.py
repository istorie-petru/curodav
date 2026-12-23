"""Core tests for the modal contract (rules/modals-and-inputs.md): every modal template calls the `modal` macro from `_modal.html`, which
writes one <cd-window>. Back is an attribute of the window (its header chevron), Cancel is the kit's, Archive and Delete sit in the
header's ⋯ menu. EXEMPT_PAGES lists the pages that also open as a window (Settings pages, Taxonomy) and keep their own layout.
"""

import re
from pathlib import Path

import pytest

from cd_tags import slot, tag
from src.deps import templates

TEMPLATES = Path(__file__).resolve().parents[2] / "src" / "templates"
EXEMPT_PAGES = {
    "library_reader_missing.html",
    "library_reader_book.html",
    "settings_appearance.html",
    "settings_data_maintenance.html",
   
    "settings_general.html",
    "settings_library.html",
    "settings_notebook.html",
    "settings_notebook_list.html",
    "settings_notifications.html",
    "settings_university.html",
    "settings_your_profile.html",
    "taxonomy.html",
}


def _modal_templates() -> dict[str, str]:
    skip = {"base.html", "_modal.html"}
    return {p.name: p.read_text() for p in TEMPLATES.glob("*.html") if "modal-target" in p.read_text() and p.name not in skip}


def _render(kind, args=""):
    source = "{% from '_modal.html' import modal %}{% call modal(kind='" + kind + "', title='T'" + (", " + args if args else "") + ") %}BODY{% endcall %}"
    return templates.env.from_string(source).render()


def _window(kind, args=""):
    return tag(_render(kind, args), "cd-window", id="modal-target")


def test_every_modal_calls_the_macro():
    bare = {n for n, t in _modal_templates().items() if not re.search(r'import modal\b', t)}
    assert bare - EXEMPT_PAGES == set(), f"Modals must call the modal macro: {sorted(bare - EXEMPT_PAGES)}"
    assert EXEMPT_PAGES - bare == set(), f"Migrated, remove from the exempt list: {sorted(EXEMPT_PAGES - bare)}"


def test_unknown_kind_or_size_is_refused():
    with pytest.raises(ValueError):
        _render("dialog")
    with pytest.raises(ValueError):
        _render("action", "size='huge'")


def test_back_is_the_windows_own_and_only_when_given():
    window = _window("action", "back='/x', back_name='X', form='f'")
    assert (window["back"], window["back-name"]) == ("/x", "X")
    assert "back" not in _window("action", "form='f'")


def test_view_has_no_save_so_the_kit_shows_done():
    window = _window("view", "edit_url='/e'")
    assert "form" not in window and "save" not in window
    assert "/e" in tag(window.inner, "cd-menu", slot="more").inner


def test_archive_and_delete_wait_in_the_header_menu_of_every_kind():
    retire = "retire=[{'action': 'archive', 'url': '/a', 'restore_url': '/r'}, {'action': 'delete', 'url': '/d', 'mode': 'confirm', 'label': 'x'}]"
    for kind in ("view", "new", "action"):
        inner = _window(kind, retire).inner
        menu = tag(inner, "cd-menu", slot="more").inner
        assert menu.index("Archive") < menu.index("Delete"), kind
        assert "Archive" not in inner.replace(menu, "") and "Delete" not in inner.replace(menu, ""), kind


def test_a_questions_choices_are_the_footers_buttons_the_red_one_last():
    """One sentence, Cancel, then a form for each answer; only the last may be the dangerous one (kinds.md, István 2026-12-21)."""
    footer = slot(_window("question", "choices=[{'label': 'Only this one', 'action': '/one', 'fields': {'day': '2026-12-22'}}, {'label': 'All', 'action': '/all', 'undo': 'All events'}]").inner, "extra")
    assert footer.index('action="/one"') < footer.index('action="/all"') and 'name="day" value="2026-12-22"' in footer
    assert footer.count("danger") == 1 and footer.index("danger") > footer.index('action="/all"')
    with pytest.raises(ValueError):
        _render("question", "form='f'")


def test_enter_answers_yes_to_a_delete_prompt_and_esc_says_no():
    """István 2026-12-22: Enter presses Delete in every delete prompt, as it confirms the others. The Question window and a
    script's danger window start on the red button, the "Please confirm" toast on its yes; Esc still closes each."""
    from pathlib import Path

    kit = Path(__file__).resolve().parents[2] / "src/static/ui/kit"
    window, feedback = (kit / "window.js").read_text(), (kit / "feedback.js").read_text()
    assert '[...footer.querySelectorAll(".btn.danger")].pop()' in window
    assert 'o.danger && footer.querySelector(".modal-done.danger")' in window
    assert 'document.querySelector(".toast-confirm .toast-confirm-ok")' in feedback and "ok.focus(" in feedback
    assert 'e.key !== "Escape" || !openConfirm' in feedback and 'if (e.key === "Escape")' in window


def test_split_primary_never_holds_a_destructive_action():
    inner = _window("action", "form='f', save_options=[{'label': 'Save all', 'icon': 'check-square', 'form': 'f', 'name': 'scope', 'value': 'all'}]").inner
    options = tag(inner, "cd-menu", slot="options").inner
    assert "Save all" in options and "Delete" not in options and "Archive" not in options


def test_a_window_with_a_form_says_create_for_a_new_object_and_save_for_an_existing_one():
    assert _window("action", "form='f', creating=true")["save"] == "Create"
    assert _window("action", "form='f'")["save"] == "Save"
    assert _window("find", "form='f', save_label='Merge'")["save"] == "Merge"


def test_a_view_keeps_every_action_but_done_in_one_menu():
    """Calm by default (mockups/calm-2026-12-11): Done is the one button; Delete waits last in the three-dots menu."""
    inner = _window("view", "retire=[{'action': 'delete', 'url': '/d', 'mode': 'confirm', 'label': 'x'}], done_menu=[{'label': 'Duplicate', 'icon': 'copy', 'form_action': '/dup'}]").inner
    menu = tag(inner, "cd-menu", slot="more").inner
    assert menu.index("Duplicate") < menu.index("<hr>") < menu.index("Delete")
    assert "Delete" not in inner.replace(menu, "") 
    options = "[{'label': 'This event', 'url': '/d1'}, {'label': 'All events', 'url': '/d2'}]"
    split = _window("view", "retire=[{'action': 'delete', 'url': '/s', 'mode': 'link', 'label': 'x', 'options': " + options + "}]").inner
    assert "btn-split" not in split and "Delete: This event" in split and "Delete: All events" in split


def test_an_organisation_window_keeps_its_actions_in_the_header_menu():
    inner = _window("view", "menu=[{'label': 'Delete', 'icon': 'trash', 'danger': true, 'form_action': '/d', 'confirm': 'x'}]").inner
    menu = slot(inner, "menu")
    assert 'action="/d"' in menu and 'action="/d"' not in inner.replace(menu, "")


def test_the_kit_draws_header_body_and_footer_in_that_order():
    """What no template writes any more: static/ui/kit/window.js owns Cancel, Done and the order of the footer."""
    kit = (TEMPLATES.parent / "static" / "ui" / "kit" / "window.js").read_text()
    for part in ("modal-header", "modal-body", "modal-footer", "modal-header-back", "data-modal-cancel", "modal-done"):
        assert part in kit, part


def test_a_view_windows_actions_sit_in_its_header_and_the_kit_hides_empty_rows():
    """⋯ goes beside Close and the footer keeps Done alone; an editable row with only its quiet text waits under "Add a detail"."""
    from pathlib import Path

    kit = Path(__file__).resolve().parents[2] / "src/static/ui/kit"
    window, rows = (kit / "window.js").read_text(), (kit / "rows.js").read_text()
    assert 'class: "modal-header-menu" }, unwrap("menu"), unwrap("more"))' in window
    assert 'kids.push(unwrap("more"))' not in window
    assert "function hideEmptyRows" in rows and "function openNewRows" in rows


def test_the_web_apps_edit_windows_are_rows_like_the_hubs():
    """Sound's playlist, Plack's collection and Pineart's board, link, category and rule: cd.rows, ⋯ with Delete, no Delete in the footer."""
    from pathlib import Path

    static = Path(__file__).resolve().parents[2] / "src/static"
    kit = (static / "ui/kit/rows.js").read_text()
    assert "cd.rows = " in kit and "cd.openRow = " in kit
    pineart, plack = (static / "pineart/pineart.js").read_text(), (static / "plack/plack.js").read_text()
    assert pineart.count("menu: ") >= 4 and "delete-link" not in pineart
    assert 'cd.rows(t("Collection")' in plack
    assert 'S.win({ title: p ? "Edit playlist" : "New playlist", kind: p ? "view" : "new"' in (static / "sound/extras.js").read_text()
