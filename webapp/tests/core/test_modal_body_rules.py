"""Core tests for what a modal body may contain (rules/modals-and-inputs.md).

The modals are rendered through the real app on seeded data and found by following every `data-modal` link from the
main pages, so a rule broken inside a partial is caught as the user would see it. ALLOWED lists, per rule, the
modal routes that still break it; it only shrinks.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from cd_tags import tag

SEED = Path(__file__).resolve().parents[2] / "scripts" / "seed_preview.py"
START = [
    "/", "/tasks", "/calendar", "/contacts", "/habits", "/finance/transactions", "/notebook", "/library",
    "/notebook/glossary", "/settings/labels", "/settings/holidays", "/settings/time-blocks", "/settings/finance-accounts",
    "/quick/add", "/tasks/new", "/events/new", "/contacts/new", "/settings/labels/new", "/habits/new",
    "/groups/new", "/finance/transactions/new", "/settings/finance/new", "/notebook/new", "/library/new",
    "/notebook/glossary/new", "/settings/notebook/new", "/settings/holidays/new", "/settings/time-blocks/new",
    "/export/import-modal", "/settings/academic", "/university/disciplines/Biology",
    "/settings/academic/discipline/new", "/settings/academic/evaluation/new?discipline=Biology",
    "/settings/academic/slot/new?discipline=Biology", "/settings/academic/reading/new?discipline=Biology",
    "/settings/academic/homework/new?discipline=Biology", "/settings/academic/sheet/Biology",
    "/settings/academic/attendance/Biology", "/settings/academic/grades?discipline=Biology", "/settings/profile-photo/upload",
    "/settings/library",
    "/settings/notebook?view=entry-types", "/settings/notebook?view=subjects", "/settings/notebook?view=fields",
]
# Pages that also open as a modal keep their own layout (modals-and-inputs.md, Modal kinds).
PAGES = (r"/settings(/[a-z-]+)?$", r"/taxonomy", r"/dashboard/customize", r"/library$", r"/library/filters", r"/banners/editor", r"/settings/library/maintenance")
ALLOWED: dict[str, set[str]] = {
    "placeholder": set(),
    "hint": set(),
    "checkbox": set(),
    "paragraph": set(),
    "native": set(),
    "unlabelled-button": set(),
    "details": set(),
    "wordy-shelf": set(),
}


def _shape(url: str) -> str:
    path, _, query = url.partition("?")
    keys = sorted(part.split("=")[0] for part in query.split("&") if part)
    return re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "N", path) + ("?" + "&".join(keys) if keys else "")


@pytest.fixture(scope="module")
def modals(tmp_path_factory):
    path = tmp_path_factory.mktemp("modal-body") / "cache.sqlite"
    subprocess.run([sys.executable, str(SEED), str(path)], check=True, capture_output=True)
    os.environ["CC_DB_PATH"] = str(path)
    os.environ["CC_SKIP_AUTH"] = "1"
    modules = os.environ.get("CC_MODULES")
    os.environ["CC_MODULES"] = "university"
    from src import db, main, university_plan
    from src.routers.labels import COLORS

    with db.connect(path) as conn:
        uid = university_plan.save_semester(conn, uid=None, name="Autumn", shelf_name="", start_date="2026-10-05", end_date="2027-02-14", class_end_date="2026-12-18")
        university_plan.save_discipline(conn, university_plan.get_semester(conn, uid), old="", name="Biology", color="green", icon="leaf", teacher_names="Dr Ionescu", colors=COLORS)
        conn.commit()

    found: dict[str, str] = {}
    seen: set[str] = set()
    queue = list(START)
    with TestClient(main.create_app(), base_url="http://127.0.0.1") as client:
        while queue:
            url = queue.pop(0)
            if _shape(url) in seen:
                continue
            seen.add(_shape(url))
            response = client.get(url)
            if response.status_code != 200 or "text/html" not in response.headers.get("content-type", ""):
                continue
            text = response.text
            for match in re.finditer(r'<a\b[^>]*\bdata-modal\b[^>]*>|data-modal="(/[^"]+)"', text):
                href = match.group(1) or (re.search(r'href="(/[^"]*)"', match.group(0)) or [None, None])[1]
                if href and "/delete" not in href and _shape(unescape(href)) not in seen:
                    queue.append(unescape(href))
            if 'id="modal-target"' in text and not any(re.fullmatch(p, url.split("?")[0]) for p in PAGES):
                found[_shape(url)] = tag(text, "cd-window", id="modal-target").inner
    if modules is None:
        os.environ.pop("CC_MODULES")
    else:
        os.environ["CC_MODULES"] = modules
    assert len(found) > 25, sorted(found)
    return found


def _offenders(modals, test) -> set[str]:
    return {url for url, body in modals.items() if test(body)}


def _check(modals, rule, test):
    found = _offenders(modals, test)
    assert not found - ALLOWED[rule], f"{rule} in modal bodies: {sorted(found - ALLOWED[rule])}"
    assert not ALLOWED[rule] - found, f"Fixed, remove from ALLOWED[{rule!r}]: {sorted(ALLOWED[rule] - found)}"


def test_no_placeholder_text(modals):
    _check(modals, "placeholder", lambda b: "placeholder=" in b)


def test_no_hint_text(modals):
    _check(modals, "hint", lambda b: "field-hint" in b or "settings-hint" in b)


def _stray_checkbox(body: str) -> bool:
    for m in re.finditer(r'<input type="checkbox"(?![^>]*role="switch")[^>]*>', body):
        before = body[max(0, m.start() - 300):m.start()]
        if "weekday" in before:
            continue
        return True
    return False


def test_yes_or_no_is_a_switch(modals):
    _check(modals, "checkbox", _stray_checkbox)


def _without_user_text(body: str) -> str:
    """The body without the text a person wrote (a long text field shown by the `md` filter), whose paragraphs are theirs."""
    while (start := body.find('<div class="md-view">')) != -1:
        depth, at = 0, start
        for m in re.finditer(r"<(/?)div\b", body[start:]):
            depth += -1 if m.group(1) else 1
            if depth == 0:
                at = start + m.end()
                break
        body = body[:start] + body[body.find(">", at) + 1:]
    return body


def test_no_explaining_paragraphs(modals):
    _check(modals, "paragraph", lambda b: len([p for p in re.findall(r"<p\b[^>]*>", _without_user_text(b)) if 'role="status"' not in p and "modal-sentence" not in p]) > 0 or b.count("modal-sentence") > 1)


def test_no_native_pickers(modals):
    _check(modals, "native", lambda b: re.search(r'<select\b|<datalist\b|type="(date|time|datetime-local|color|range)"', b) is not None)


def test_every_icon_button_and_dropdown_is_named(modals):
    def unnamed(body):
        buttons = re.findall(r'<button\b[^>]*class="[^"]*icon-btn[^"]*"[^>]*>', body)
        return any("aria-label" not in b for b in buttons)

    _check(modals, "unlabelled-button", unnamed)


def test_a_shelf_is_a_noun(modals):
    """A shelf names the field; a format, an example or an instruction in brackets is hint text in disguise."""
    def wordy(body):
        labels = re.findall(r"<label\b[^>]*>\s*([^<]{1,160})<", body)
        # a unit in brackets, such as "Weight (%)", is part of the name
        return any(re.search(r"\([^)]{4,}\)", label) or "e.g." in label.lower() for label in labels)

    _check(modals, "wordy-shelf", wordy)


def test_details_is_one_section_and_only_on_a_long_form(modals):
    def wrong(body):
        sections = len(re.findall(r'<details class="form-details[ "]', body))
        if not sections:
            return False
        nested = re.search(r'<details class="form-details[^"]*"[^>]*>(?:(?!</details>).)*<details class="form-details', body, re.S)
        forms = max(1, body.count("<form"))
        untitled = body.count("<span>Details</span>")
        return bool(nested) or untitled > forms or sections > 4 * forms or body.count('class="field') < 6

    _check(modals, "details", wrong)


INPUTS = {"textarea", "select", "cd-choice", "cd-tags", "cd-look", "cd-date-field", "cd-time-field", "cd-date-time-field", "cd-switch", "cd-upload", "cd-reminders", "cd-recurrence", "cd-stepper", "cd-slider"}
VOID = {"area", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Rows(HTMLParser):
    """Counts what a person can fill in per row, and per line (`vf-part`) of a menu of parts (`cd-parts`), which counts as one input of
    its row. A line outside such a menu counts in the row that opens it; a hidden part and what a component holds do not count."""

    def __init__(self, body: str):
        super().__init__()
        self.stack: list[tuple[str, str]] = []  # (tag, what it is)
        self.open: list[list] = []  # [label, inputs]
        self.rows: list[list] = []
        self.group = None
        self.feed(body)

    def handle_starttag(self, name, attrs):
        a = dict(attrs)
        within = {kind for _, kind in self.stack}
        classes = (a.get("class") or "").split()
        kind = ""
        if "hidden" in a or a.get("slot") == "show":
            kind = "hidden"
        elif name == "cd-row" or "vf-row" in classes or ("vf-part" in classes and "parts" in within):
            kind = "row"
            self.open.append([a.get("label") or " ".join(classes), 0])
        elif name == "cd-parts":
            if self.open and not within & {"hidden", "input"}:
                self.open[-1][1] += 1
            kind = "parts"
        elif name in INPUTS or (name == "input" and a.get("type") not in ("hidden", "file")):
            group = (a.get("name"), a.get("type")) if a.get("type") == "radio" else None  # one choice, several buttons
            again = group is not None and group == self.group
            self.group = group
            if self.open and not again and not within & {"hidden", "input"}:
                self.open[-1][1] += 1
            kind = "input"
        if name not in VOID:
            self.stack.append((name, kind))
        elif kind == "row":
            self.rows.append(self.open.pop())

    def handle_endtag(self, name):
        if name not in {n for n, _ in self.stack}:
            return
        while True:
            closed, kind = self.stack.pop()
            if kind == "row":
                self.rows.append(self.open.pop())
            if closed == name:
                return


def test_a_row_holds_one_input(modals):
    """One input per row, always (István, 2026-12-09 and 2026-12-21), and a clicked row reveals one: parts useful alone are rows of
    their own, parts that only make sense together are one menu."""
    crowded = {f"{url}: {label} ({n})" for url, body in modals.items() for label, n in _Rows(body).rows if n > 1}
    assert not crowded, f"rows with more than one input: {sorted(crowded)}"
    assert sum(n for body in modals.values() for _, n in _Rows(body).rows) > 100  # the counter still sees the inputs


def test_row_labels_are_short(modals):
    """A label fits the label column in English and in Romanian; longer words belong in the value or nowhere."""
    from src import i18n

    labels = {unescape(m) for body in modals.values() for m in re.findall(r'<cd-row\b[^>]*?\blabel="([^"]+)"', body)}
    assert len(labels) > 40
    long = {f"{label} / {there}" for label in labels for there in [i18n.catalog("ro").get(label, label)] if max(len(label), len(there)) > 16}
    assert not long, sorted(long)
