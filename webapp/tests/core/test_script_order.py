"""The web apps' scripts run in a set order: what a script takes from another file at its start is already there."""

import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
STATIC = SRC / "static"
PAGES = {
    "sound": SRC / "templates" / "sound.html",
    "plack": SRC / "templates" / "plack.html",
    "pineart": SRC / "templates" / "pineart.html",
    "captures": SRC / "templates" / "captures.html",
}


def _scripts(page: Path) -> list[tuple[str, str]]:
    """(attributes, file) of every script of the page, in order."""
    return re.findall(r"<script\b([^>]*?)src=\"\{\{ static_url\('([^']+)'\) \}\}\"", page.read_text())


@pytest.mark.parametrize("app", PAGES)
def test_scripts_run_in_the_order_they_are_written(app):
    page = PAGES[app].read_text()
    assert not re.findall(r"<script\b[^>]*\b(?:async|defer|type=\"module\")[^>]*\bsrc=", page)
    files = [name for _, name in _scripts(PAGES[app])]
    kit = files.index("ui/kit.js")
    own = [i for i, name in enumerate(files) if name.startswith((f"{app}/", "care/"))]
    assert own and files.index("i18n.js") < kit < min(own) and files.index("api/connect.js") < min(own)


@pytest.mark.parametrize("app", PAGES)
def test_a_part_taken_at_the_start_of_a_script_comes_from_an_earlier_one(app):
    files = [name for _, name in _scripts(PAGES[app]) if name.startswith((f"{app}/", "care/"))]
    text = {name: (STATIC / name).read_text() for name in files}
    made_in = {part: name for name in files for part in re.findall(r"^  window\.(cc\w+) = ", text[name], re.M)}
    late = [
        f"{name} needs {part} of {made_in[part]}"
        for name in files
        for line in re.findall(r"^  (?:const|let) .*$", text[name], re.M) if "=>" not in line
        for part in re.findall(r"\bwindow\.(cc\w+)", line)
        if part in made_in and files.index(made_in[part]) >= files.index(name)
    ]
    assert not late


def test_sound_draws_nothing_before_all_its_scripts_ran():
    """The library kept from the last visit can be read before picks.js has run; the first page then failed on window.ccPicks."""
    text = (STATIC / "sound" / "sound.js").read_text()
    assert 'document.addEventListener("DOMContentLoaded", ran' in text
    assert "Promise.all([keptLibrary(), scriptsRan]).then(" in text
    assert 'scriptsRan.then(() => window.addEventListener("hashchange"' in text
