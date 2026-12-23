"""Runs the tests a change needs: the core tests, plus the tests tied to the changed files, in parallel.

    ./check.sh                      changed files (uncommitted, untracked and commits since origin/main)
    ./check.sh --files a.py b.js    only these files (a thread checks its own work in a shared tree)
    ./check.sh --full               the whole suite
    ./check.sh --list               show the chosen tests, run nothing
    ./check.sh ... -- -x -k name    anything after -- goes to pytest
    ./check.sh --no-speed           skip the speed check

When the tests pass and a changed file is server code (src/*.py or a template), the speed check runs too (./measure.sh
--check, about 15 s): no route or page may run more queries than measure/budget.json allows, nor get much slower. After a
change that rightly adds queries or makes something faster, write the budget again: ./measure.sh --check --write-budget.

A test file is tied to a changed file when it imports the changed module, or when its name shares a word with the
changed file's path (src/routers/captures_web.py and static/captures/albums.js both pick test_captures*.py).
Workers: 2 by default, 4 with --full; CHECK_WORKERS overrides both (0 runs in one process).
"""

from __future__ import annotations

import argparse
import ast
import os
import subprocess
import sys
from pathlib import Path

WEBAPP = Path(__file__).resolve().parent.parent
TESTS = WEBAPP / "tests"
# Words too common in paths to tie a test to a change.
GENERIC = {
    "static", "templates", "partials", "routers", "tests", "test", "init", "main", "base", "style", "bundle", "index",
    "shared", "common", "page", "pages", "view", "views", "modal", "modals", "macros", "core", "utils", "helpers",
    "html", "css", "web", "app", "api", "db", "src", "data", "list", "edit", "new", "rows", "row", "inputs",
}
# Files nearly every test goes through: a change here is checked by the full suite (in the cloud or GitHub CI).
WIDE = {
    "src/main.py", "src/db/__init__.py", "src/db/core.py", "src/db/schema.py", "src/deps.py", "src/config.py",
    "tests/conftest.py", "pyproject.toml", "../uv.lock", "src/templates/base.html", "src/static/style.css",
}


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=WEBAPP, capture_output=True, text=True)
    return [line for line in out.stdout.splitlines() if line.strip()] if out.returncode == 0 else []


def changed_files() -> list[str]:
    """Paths relative to webapp/: work in the tree, new files, and commits not yet on origin/main."""
    top = Path(git("rev-parse", "--show-toplevel")[0])
    names = set(git("diff", "--name-only", "HEAD")) | set(git("ls-files", "--others", "--exclude-standard", "--full-name"))
    base = git("merge-base", "HEAD", "origin/main")
    if base:
        names |= set(git("diff", "--name-only", base[0], "HEAD"))
    rel = set()
    for name in names:
        path = top / name
        try:
            rel.add(str(path.relative_to(WEBAPP)))
        except ValueError:
            if path.name == "uv.lock":
                rel.add("../uv.lock")
    return sorted(rel)


def module_name(path: str) -> str | None:
    p = Path(path)
    if p.suffix != ".py" or p.parts[0] != "src":
        return None
    parts = list(p.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imported_modules(test_file: Path) -> set[str]:
    try:
        tree = ast.parse(test_file.read_text())
    except (SyntaxError, UnicodeDecodeError):
        return set()
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    return {name for name in found if name == "src" or name.startswith("src.")}


def words(path: str) -> set[str]:
    p = Path(path)
    pieces = list(p.parts[:-1]) + [p.stem]
    out = set()
    for piece in pieces:
        for word in piece.replace("-", "_").split("_"):
            word = word.lower()
            if len(word) >= 4 and word not in GENERIC:
                out.add(word)
    return out


def select(files: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Returns (test files to run, reasons to show, wide files that only the full suite covers)."""
    test_files = sorted(p for p in TESTS.rglob("test_*.py") if p.parent.name != "core")
    imports = {p: imported_modules(p) for p in test_files}
    chosen: dict[Path, str] = {}
    wide = [f for f in files if f in WIDE]
    for f in files:
        path = WEBAPP / f
        if f.startswith("tests/") and path.name.startswith("test_") and path.suffix == ".py":
            if path.exists() and path.parent.name != "core":
                chosen.setdefault(path, "changed itself")
            continue
        mod = module_name(f)
        for test in test_files:
            if test in chosen:
                continue
            if mod and any(name == mod or name.startswith(mod + ".") for name in imports[test]):
                chosen[test] = f"imports {mod}"
            elif f.startswith("tests/") and f.endswith(".py") and Path(f).stem in test.read_text():
                chosen[test] = f"uses {f}"
        if not f.startswith("src/"):
            continue
        tied = words(f.removeprefix("src/"))
        for test in test_files:
            if test not in chosen and tied & set(test.stem.removeprefix("test_").split("_")):
                chosen[test] = f"shares a word with {f}"
    rel = sorted(str(p.relative_to(WEBAPP)) for p in chosen)
    reasons = [f"{str(p.relative_to(WEBAPP))}  ({why})" for p, why in sorted(chosen.items())]
    return rel, reasons, wide


def main() -> int:
    argv = sys.argv[1:]
    extra: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, extra = argv[:cut], argv[cut + 1:]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--files", nargs="+")
    ap.add_argument("--no-speed", action="store_true")
    args = ap.parse_args(argv)
    files: list[str] = []

    env = dict(os.environ, PYTHONPATH="src")
    workers = os.environ.get("CHECK_WORKERS", "4" if args.full else "2")
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    if args.full:
        targets = ["tests"]
        print("==> Full suite")
    else:
        files = [str(Path(f).resolve().relative_to(WEBAPP)) if Path(f).is_absolute() else f.removeprefix("webapp/")
                 for f in (args.files or changed_files())]
        targets, reasons, wide = select(files)
        print(f"==> {len(files)} changed file(s); core tests plus {len(targets)} tied test file(s)")
        for line in reasons:
            print("    " + line)
        if wide:
            print("!!> Shared code changed (" + ", ".join(wide) + "): run ./check.sh --full in the cloud before release.")
        targets = ["tests/core", *targets]
        if args.list:
            return 0
        if len(targets) < 6:
            workers = "0"
    if workers != "0":
        cmd += ["-n", workers]
    code = subprocess.run(cmd + targets + extra, cwd=WEBAPP, env=env).returncode
    server = args.full or any(f.startswith("src/") and (f.endswith(".py") or "/templates/" in f) for f in files)
    if code == 0 and server and not args.no_speed and os.environ.get("CHECK_SPEED", "1") != "0":
        print("==> Speed check (./measure.sh --check)")
        code = subprocess.run([str(WEBAPP / "measure.sh"), "--check"], cwd=WEBAPP).returncode
        if code:
            print("!!> Over the speed budget. If the change rightly needs it: ./measure.sh --check --write-budget, and say why in the commit.")
    return code


if __name__ == "__main__":
    sys.exit(main())
