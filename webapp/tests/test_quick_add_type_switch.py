"""The New window's tabs: the footer's Create sends the form of the open one, and a title typed under one goes along to the other.

There is no JS test harness in this repo, so this runs static/quick_add.js under node with a minimal fake DOM."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "src" / "static" / "quick_add.js"

HARNESS = r"""
const listeners = {};
const mk = (extra) => Object.assign({ dataset: {}, classList: { toggle() {} }, attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, focus() {} }, extra);
const titles = { task: mk({ value: "Buy bread" }), event: mk({ value: "" }) };
const panels = ["task", "event"].map((k) => mk({ dataset: { quickAddPanel: k }, querySelector: () => titles[k] }));
const container = mk({ dataset: { active: "task" }, querySelectorAll: (sel) => (sel.includes("title") ? Object.values(titles) : panels) });
const save = mk({});
const button = mk({ dataset: { qaKindBtn: "event" } });
global.document = {
  addEventListener: (type, fn) => { listeners[type] = fn; },
  querySelector: (sel) => (sel === ".quick-add-panel.is-active" ? panels.find((p) => p.dataset.quickAddPanel === container.dataset.active) : null),
  querySelectorAll: () => [button],
  getElementById: (id) => (id === "quick-add-panels" ? container : id === "quick-add-save" ? save : null),
};
global.window = { matchMedia: () => ({ matches: false, addEventListener() {} }) };
global.cd = { onContent: (fn) => fn() };
require(process.argv[1]);
listeners.click({ target: { closest: () => button } });
console.log(JSON.stringify({ active: container.dataset.active, form: save.attrs.form, title: titles.event.value }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_event_tab_sends_the_event_form_and_takes_the_title_along():
    out = subprocess.run(["node", "-e", HARNESS, str(SCRIPT)], capture_output=True, text=True, check=True).stdout
    assert out.strip() == '{"active":"event","form":"event-form","title":"Buy bread"}'
