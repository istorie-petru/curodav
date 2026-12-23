"""Marks English text in the page scripts for translation: `el.textContent = "Saved"` becomes `t("Saved")`.

    python scripts/i18n_mark_js.py      # every script but the vendored ones and the bundles; safe to run again

Toasts need nothing: toast() sends its text through ccPhrase, which translates it. Text built with `${}` is left
for a person.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "src" / "static"
SKIP = re.compile(r"/(vendor|foliate|i18n)/|bundle_[abc]\.js$|/i18n\.js$|/ui/kit(\.js$|/)")
S = r'"([A-Z][^"\\\n]*[a-z][^"\\\n]*)"|\'([A-Z][^\'\\\n]*[a-z][^\'\\\n]*)\''
RULES = [
    re.compile(r"(\.(?:textContent|innerText|title|placeholder|ariaLabel)\s*=\s*)(?:" + S + r")(?=\s*[;,)\n])"),
    re.compile(r"(setAttribute\(\s*[\"'](?:aria-label|title|placeholder|data-label)[\"']\s*,\s*)(?:" + S + r")(?=\s*\))"),
    re.compile(r"(\b(?:label|title|text|hint|empty|placeholder|ariaLabel|tooltip|confirm|confirmLabel|actionLabel)\s*:\s*)(?:" + S + r")(?=\s*[,}\n])"),
    re.compile(r"(\b(?:textContent|title|ariaLabel|placeholder)\s*=\s*[^;?\n]{1,80}?\?\s*)(?:" + S + r")(?=\s*:)"),
    re.compile(r"(\b(?:textContent|title|ariaLabel|placeholder)\s*=\s*[^;?\n]{1,80}?\?\s*(?:t\([^()]*\)|\"[^\"]*\"|'[^']*')\s*:\s*)(?:" + S + r")(?=\s*[;\n)])"),
]


# A script with a local `t` (a loop variable, an arrow's argument) calls the global one as window.t.
LOCAL_T = re.compile(r"\b(?:const|let|var)\s+t\b|\(\s*t\s*[,)]|[,(]\s*t\s*\)|\bt\s*=>|function\s*\w*\s*\([^)]*\bt\b")


def mark(src: str) -> str:
    name = "window.t" if LOCAL_T.search(src) else "t"
    lines = src.split("\n")
    for i, line in enumerate(lines):
        if re.search(r"\b(?:ccToast\w*|toast)\(", line):
            continue  # toasts translate in ccPhrase, after their playful wording
        for rule in RULES:
            line = rule.sub(lambda m: m.group(1) + name + '("' + (m.group(2) or m.group(3)).replace('"', '\\"') + '")', line)
        lines[i] = line
    return "\n".join(lines)


def main() -> None:
    paths = [Path(p) for p in sys.argv[1:]] or sorted(p for p in STATIC.rglob("*.js") if not SKIP.search(str(p)))
    changed = 0
    for path in paths:
        src = path.read_text(encoding="utf-8")
        new = mark(src)
        if new != src:
            path.write_text(new, encoding="utf-8")
            changed += 1
    print(f"{changed} scripts changed")


if __name__ == "__main__":
    main()
