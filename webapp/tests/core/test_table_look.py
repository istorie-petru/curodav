"""Core test for the one table look (rules/components.md K14, ui/kit/table.css; István 2026-12-23 "uniform the tables look").

Every table of data, in the hub and in the apps, carries the class cd-table, and no page or app gives tables sizes, heads or
lines of its own again. A table without heads used as a plain list (a widget's links) is not a table of data.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
STATIC, TEMPLATES = SRC / "static", SRC / "templates"
SKIP = {"vendor", "foliate", "fonts", "icons", "i18n", "kit", "notebook", "documents"}  # note and document tables are content
BUILT = {"bundle_a.js", "bundle_b.js", "bundle_c.js", "sw.js", "kit.js", "kit.css"}
_COMMENTS = re.compile(r"\{#.*?#\}|<!--.*?-->|/\*.*?\*/", re.S)


def _files(pattern, root):
    for path in sorted(root.rglob(pattern)):
        rel = path.relative_to(root)
        if SKIP & set(rel.parts) or path.name in BUILT:
            continue
        yield rel.as_posix(), _COMMENTS.sub("", path.read_text())


def test_every_data_table_in_a_template_is_a_cd_table():
    bad = []
    for name, text in _files("*.html", TEMPLATES):
        for m in re.finditer(r"<table\b[^>]*>", text):
            body = text[m.end(): text.find("</table>", m.end())]
            if "<th" in body and "cd-table" not in m.group(0):
                bad.append(f"{name}: {m.group(0)}")
    assert not bad, "A table with heads takes class=\"cd-table\" (rules/components.md K14):\n" + "\n".join(bad)


def test_every_table_a_script_builds_is_a_cd_table():
    bad = []
    for name, text in _files("*.js", STATIC):
        for m in re.finditer(r"h\(\s*[\"']table[\"']\s*,\s*([^)]*)", text):
            if "cd-table" not in m.group(1):
                bad.append(f"{name}: {m.group(0)[:80]}")
        for m in re.finditer(r"class:\s*[\"'][^\"']*\b(explorer-table|snd-table)\b[^\"']*[\"']", text):
            if "cd-table" not in m.group(0):
                bad.append(f"{name}: {m.group(0)[:80]}")
    assert not bad, "A table a script builds takes the class cd-table (rules/components.md K14):\n" + "\n".join(bad)


def test_old_table_classes_set_no_look_of_their_own():
    """The old classes may set columns and wrapping, never head or row sizes, borders, uppercase or the head band."""
    banned = re.compile(r"text-transform\s*:\s*uppercase|border(-top|-bottom)?\s*:|height\s*:|background\s*:|font-size\s*:")
    bad = []
    for name, text in _files("*.css", STATIC):
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
            sel, decl = rule.group(1), rule.group(2)
            if any(re.search(r"\." + c + r"\b[^,]*\b(th|td|thead|tr)\b", sel) for c in ("plk-table", "teach-table", "pa-bm-table")) and banned.search(decl):
                bad.append(f"{name}: {sel.strip()[:80]}")
    assert not bad, "Table sizes, lines and heads come from ui/kit/table.css only (rules/components.md K14):\n" + "\n".join(bad)


def test_the_kit_holds_the_table_look():
    css = (STATIC / "ui" / "kit" / "table.css").read_text()
    for part in (".cd-table-head", ".cd-table-row", "position:sticky", "--cd-table-row-h"):
        assert part in css, part
